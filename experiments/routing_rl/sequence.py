"""Common model and timing setup for matched routing interventions."""
import json
from pathlib import Path
import torch
import rl
import replication as rep
from rl import train

PRIOR = "20261229-204231-c4870044"


def run(stage,part,state,emit,guard):
    import transformers, peft
    torch.set_num_threads(4)
    state.update(model=train.MODEL,revision=train.REVISION,torch=str(torch.__version__),
                 gpu=torch.cuda.get_device_name(),transformers=transformers.__version__,peft=peft.__version__)
    if stage in ("calibrate","lookup"):
        import lookup
        return lookup.run(stage,part,state,emit,guard)
    source = Path("/vol/routing_sft")/rl.SOURCE
    prior = Path("/vol/routing_rl")/PRIOR
    ref = json.loads((prior/"manifest.json").read_text())
    names = list(ref["digests"])
    state.update(prior=PRIOR,source=rl.SOURCE,digests={})
    model,params,raw,evaluate = rl.prepare(Path("/tmp"),source,rl.examples(both=True),names)
    model.eval()
    data = rl.PooledData(*raw)
    def init(seed,pct):
        name=f"s{seed}_p{pct}_e2"
        digest=rl.load_adapter(model,source/name)
        assert digest==ref["digests"][name]
        state["digests"][name]=digest
        return [p.detach().clone() for p in params]
    def experiment(seed,pct,stream,arms,sampler=None,period=16,replay=False):
        initial=init(seed,pct)
        s=rep.schedule(seed,stream)
        ids=torch.tensor(s["paired"],device="cuda")
        draws=torch.tensor(s["uniforms"],device="cuda",dtype=torch.double)
        results={}
        for arm in arms:
            results[arm]=rl.run_arm(model,params,initial,data,ids,draws,arm,evaluate,guard,
                                    sampler=sampler,period=period,do_replay=replay)
            assert results[arm]["evaluations"]["0"]==results[arms[0]]["evaluations"]["0"]
            for a,b in zip(results[arm]["steps"][:period],results[arms[0]]["steps"][:period]):
                assert a["q"]==b["q"] and a["counts"]==b["counts"]
        return dict(seed=seed,exposure=pct,stream=stream,schedule=s,period=period,runs=results)
    if stage=="restore":
        seed=part//2+1
        for stream in range(11+part%2,19,2):
            result=experiment(seed,1,stream,("is","mis","rescue","only"))
            emit(f"s{seed}_r{stream}",result)
    else:
        import precision
        precision.run(stage,part,state,emit,guard,model,data,init,experiment,prior)
