"""FP8 E4M3 base projections, BF16 attention and trainer. No KV cache."""
from contextlib import contextmanager
import json
import torch
import rl
import replication as rep


def quantize(x):
    scale = x.abs().amax().float().clamp_min(1e-12)/448.
    return (x.float()/scale).clamp(-448,448).to(torch.float8_e4m3fn).contiguous(), scale.reshape(1)


class FP8:
    """Replace only frozen decoder projections in sampling, with FP8 GEMMs."""
    def __init__(self, model):
        self.active = False
        self.calls = 0
        self.names = []
        for name,m in model.named_modules():
            if not isinstance(m,torch.nn.Linear) or ".layers." not in name or "lora_" in name:
                continue
            assert not m.weight.requires_grad and m.bias is None
            assert m.weight.dtype==torch.bfloat16
            self.names.append(name)
            self.install(m)
        assert len(self.names)==7*model.config.num_hidden_layers

    def install(self,m):
        w,sw = quantize(m.weight.detach())
        original=m.forward
        def project(x):
            if not self.active:
                return original(x)
            assert not torch.is_grad_enabled() and x.dtype==torch.bfloat16
            self.calls+=1
            a,sa=quantize(x.reshape(-1,x.shape[-1]))
            y=torch._scaled_mm(a,w.T,scale_a=sa,scale_b=sw,out_dtype=torch.bfloat16,
                               use_fast_accum=False)
            return y.view(*x.shape[:-1],w.shape[0])
        m.forward=project

    @contextmanager
    def enabled(self):
        assert not self.active
        self.active=True
        try:
            yield
        finally:
            self.active=False

    @torch.no_grad()
    def __call__(self,model,data,ids):
        n=self.calls
        with self.enabled():
            out=rl.policy(model,data,ids)
        assert self.calls-n==len(self.names)
        return out


@torch.no_grad()
def score(model,data,fp,prior,seed,pct,guard):
    output={}
    def probs(idx):
        return rl.policy(model,tuple(data),idx).exp()[:,0]
    for stream in rep.STREAMS:
        schedule=json.loads((prior/f"schedule_s{seed}_r{stream}.json").read_text())
        steps=json.loads((prior/f"s{seed}_p{pct}_e2_r{stream}_pooled.json").read_text())["is"]["steps"]
        entries=[]
        for i,idx in enumerate(schedule["paired"][:16]):
            guard()
            ids=torch.tensor(idx,device="cuda")
            b=probs(ids)
            qb=rl.policy(model,data,ids).exp()[:,0]
            with fp.enabled():
                f=probs(ids)
            qf=fp(model,data,ids).exp()[:,0]
            torch.testing.assert_close(qb,torch.tensor(steps[i]["q"],device="cuda",dtype=torch.double),
                                       atol=1e-7,rtol=1e-5)
            for v,q in ((b,qb),(f,qf)):
                assert torch.isfinite(v).all() and ((v>0)&(v<1)).all()
                torch.testing.assert_close(v.logit().view(-1,2).mean(1).sigmoid(),q[::2])
            record=dict(b=b.tolist(),f=f.tolist(),qb=qb.tolist(),qf=qf.tolist())
            if i==0:
                # Change the activation scale's batch context, without separating pairs.
                record["split"]=torch.cat([fp(model,data,z).exp()[:,0] for z in ids.chunk(2)]).tolist()
                torch.testing.assert_close(qb,rl.policy(model,data,ids).exp()[:,0],atol=0,rtol=0)
            entries.append(record)
        output[stream]=entries
    return output


def run(stage,part,state,emit,guard,model,data,init,experiment,prior):
    fp=FP8(model)
    state.update(precision="FP8 E4M3FN dynamic per tensor weights and activations, BF16 output",
                 projections=fp.names)
    if stage=="score":
        for pct in (1,10):
            for seed in (1,2):
                init(seed,pct)
                result=score(model,data,fp,prior,seed,pct,guard)
                state["fp8_calls"]=fp.calls
                emit(f"s{seed}_p{pct}",result)
    elif stage=="online":
        seed=part//4+1
        for pct in (1,10):
            for stream in (21+part%4,25+part%4):
                for period in (16,1):
                    for name,sampler in (("bf16",None),("fp8",fp)):
                        r=experiment(seed,pct,stream,("is","mis"),sampler,period,replay=True)
                        if name=="bf16" and period==1:
                            assert r["runs"]["is"]["evaluations"]==r["runs"]["mis"]["evaluations"]
                        state["fp8_calls"]=fp.calls
                        emit(f"s{seed}_p{pct}_r{stream}_{name}_k{period}",r)
    else:
        raise ValueError(stage)
