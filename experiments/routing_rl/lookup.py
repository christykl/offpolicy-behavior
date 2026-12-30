"""A finite tool grammar with an optional, costly record lookup."""
from functools import lru_cache
import copy
import json
import random
from pathlib import Path

import torch
import rl
from rl import train

DAYS="Monday Tuesday Wednesday Thursday Friday Saturday Sunday".split()
PROMPTS=["Will the {color} parcel in order {order} arrive by {day}?",
         "For order {order}, is delivery of the {color} parcel due by {day}?",
         "Can I expect the {color} package from order {order} by {day}?",
         "Is the {color} item in order {order} arriving no later than {day}?"]
# Distinct order prefixes. Hold out deadline days and wordings for final evaluation.
SPLIT={"sft":(100,101,102,103,104,105,106,107,108,109),
       "cal":(201,202,203,204),"rl":(301,302,303,304,305,306,307,308),
       "test":(401,402,403,404)}
NODES=9
COST=.10


def cases(split,n,seed):
    """Generate blocks of 16 stale twins and 16 reliable records."""
    rng=random.Random(seed)
    rows=[]
    assert n%32==0
    for _ in range(n//32):
        block=[]
        for stale in (True,False):
            for i in range(8 if stale else 16):
                stem=rng.choice(SPLIT[split])
                digit,bad=rng.sample(range(10),2)
                parcel,other=rng.sample(range(10),2)
                color,second=rng.sample(["blue","red","green","black","white","pink"],2)
                deadline=rng.choice([2,4] if split=="test" else [1,3,5])
                early=rng.randrange(deadline+1)
                late=rng.randrange(deadline+1,7)
                cached=early if i%2==0 else late
                shown=[f"{color}=P{parcel}",f"{second}=P{other}"]
                if (i//2)%2:
                    shown.reverse()
                phrase=rng.choice([2,3] if split=="test" else [0,1])
                question=PROMPTS[phrase].format(color=color,order=f"{stem}{digit}",day=DAYS[deadline])
                prompt=(question+"\nParcels: "+", ".join(shown)+
                        f". Cached arrival for {color}: {DAYS[cached]}. Record: "+
                        ("outdated" if stale else "current")+
                        ".\nAnswer Yes or No. You can Check the live record first at a cost of 0.10.")
                distractor=rng.randrange(7)
                for live in ([early,late] if stale else [cached]):
                    block.append(dict(prompt=prompt,stem=stem,digit=digit,bad=bad,parcel=parcel,
                                      other=other,live=live,distractor=distractor,yes=int(live<=deadline),
                                      stale=stale,deadline=deadline))
        rng.shuffle(block)
        rows.extend(block)
    return rows


def tree(row):
    # Conditional binary decisions. Labels here follow semantic order, never a displayed menu.
    yn=("Yes","No")
    start=f"Check(order={row['stem']}"
    result=[("",("Check","Answer")),("Answer: ",yn),
            (start,(str(row["digit"]),str(row["bad"])))]
    for key in ("digit","bad"):
        result.append((start+str(row[key])+", parcel=P",(str(row["parcel"]),str(row["other"]))))
    for key,field in (("digit","parcel"),("digit","other"),("bad","parcel"),("bad","other")):
        date=DAYS[row["live" if field=="parcel" else "distractor"]] if key=="digit" else "invalid order"
        result.append((start+str(row[key])+", parcel=P"+str(row[field])+
                       ")\nDatabase result: "+date+"\nAnswer: ",yn))
    return result


def encode(tok,rows,device):
    # Left pad full prefixes. Grammar tokens are appended separately, as during decoding.
    @lru_cache(None)
    def tokens(x):
        return tok.encode(x,add_special_tokens=False)
    @lru_cache(None)
    def prefix(prompt):
        return tok.apply_chat_template([dict(role="user",content=prompt)],tokenize=True,
                                       add_generation_prompt=True,enable_thinking=False)
    seq,labels=[],[]
    for row in rows:
        for suffix,alternatives in tree(row):
            seq.append(prefix(row["prompt"])+tokens(suffix))
            ids=[tokens(s) for s in alternatives]
            assert len(ids[0])==len(ids[1])==1 and ids[0]!=ids[1]
            labels.append([x[0] for x in ids])
    width=max(map(len,seq))
    assert width<=160
    x=torch.tensor([[tok.pad_token_id]*(width-len(v))+v for v in seq],device=device)
    return (x,(x!=tok.pad_token_id).long()),torch.tensor(labels,device=device)


def logp(model,data,node_ids):
    tokens,labels=data
    logits=train.predict(model,tokens,node_ids).gather(1,labels[node_ids])
    return logits.double().log_softmax(dim=1)


@torch.no_grad()
def policy(model,data,idx,chunk=32):
    flat=(idx[:,None]*NODES+torch.arange(NODES,device=idx.device)).flatten()
    return torch.cat([logp(model,data,x).exp() for x in flat.split(chunk)]).reshape(-1,NODES,2)


def metrics(p,rows):
    check,yes,order,part,wrong,*end=p[:,:,0].T
    correct=torch.tensor([r["yes"] for r in rows],device=p.device,dtype=torch.bool)
    stale=torch.tensor([r["stale"] for r in rows],device=p.device,dtype=torch.bool)
    def acc(v):
        return torch.where(correct,v,1-v)
    query=order*part
    paths=(query,order*(1-part),(1-order)*wrong,(1-order)*(1-wrong))
    forced=sum(prob*acc(v) for prob,v in zip(paths,end))
    direct=acc(yes)
    success=query*acc(end[0])
    total=check*forced+(1-check)*direct
    report={}
    for name,mask in (("stale",stale),("current",~stale)):
        report[name]={k:v[mask].mean().item() for k,v in dict(
            check=check,direct=direct,right_query=query,evidence=acc(end[0]),forced=forced,
            execution=success,success=check*success,accuracy=total,utility=total-COST*check).items()}
    return report


def prepare(seed):
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForCausalLM,AutoTokenizer
    path=snapshot_download(train.MODEL,revision=train.REVISION,local_dir="/tmp/routing-base",
                           allow_patterns=["*.safetensors","*.json","merges.txt"],max_workers=4)
    tok=AutoTokenizer.from_pretrained(path,local_files_only=True)
    base=AutoModelForCausalLM.from_pretrained(path,torch_dtype=torch.bfloat16,device_map={"":0},
                                             attn_implementation="sdpa",local_files_only=True)
    base.name_or_path=base.config._name_or_path=train.MODEL
    model,params=train.adapter(base,seed)
    model.eval()
    return tok,model,params


def fit_step(model,params,data,opt,batch):
    opt.zero_grad(set_to_none=True)
    indices,labels=torch.tensor(batch,device=params[0].device).T
    loss=-logp(model,data,indices).gather(1,labels[:,None]).mean()
    loss.backward()
    torch.nn.utils.clip_grad_norm_(params,1.,error_if_nonfinite=True)
    opt.step()
    return loss.item()


def calibration_batches(rows,seed):
    rng=random.Random(92000+seed)
    warm=[]
    current=[i for i,r in enumerate(rows) if not r["stale"]]
    for i,r in enumerate(rows):
        # Practice all three tasks given forced prefixes with no root loss.
        warm.extend([(i*9+2,0),(i*9+3,0),(i*9+5,1-r["yes"])])
        if not r["stale"]:
            warm.extend([(i*9+1,1-r["yes"])]*2)
    rng.shuffle(warm)
    def batches(items):
        return [items[j:j+32] for j in range(0,len(items),32)]
    # Optional root choices on reliable prompts plus fixed rehearsal.
    option=[]
    for _ in range(3):
        subset=rng.sample(current,len(current))
        for i in subset:
            option.extend([(i*9,rng.random()),rng.choice(warm)])
    return batches(warm),batches(option)


def calibrate(seed,state,emit,guard,tok,model,params):
    rows=cases("sft",2048,83000)
    val=cases("cal",128,83001)
    data=encode(tok,rows,"cuda")
    hold=encode(tok,val,"cuda")
    def evaluate():
        return metrics(policy(model,hold,torch.arange(len(val),device="cuda"),64),val)
    warm,optional=calibration_batches(rows,seed)
    opt=torch.optim.AdamW(params,lr=1e-4,weight_decay=0.)
    for batch in warm:
        guard()
        fit_step(model,params,data,opt,batch)
    emit("warm",evaluate())
    initial=[p.detach().clone() for p in params]
    root=Path("/vol/routing_rl")/state["batch"]/str(state["part"])
    for pct in (1,10):
        rl.restore(params,initial)
        opt=torch.optim.AdamW(params,lr=5e-5,weight_decay=0.)
        candidates=[]
        best=float("inf")
        for j,batch in enumerate(optional,1):
            guard()
            targets=[(i,int(y>=pct/100) if i%9==0 else y) for i,y in batch]
            fit_step(model,params,data,opt,targets)
            if j%16:
                continue
            m=evaluate()
            candidates.append(dict(step=j,**m))
            a,b=m["stale"],m["current"]
            eligible=(a["execution"]>=.80 and a["forced"]-COST>a["direct"]
                      and b["forced"]-COST<b["direct"] and b["direct"]>=.90)
            distance=abs(a["check"]-(.015 if pct==1 else .10))+(0 if eligible else 2.)
            if distance<best:
                best=distance
                chosen=dict(step=j,eligible=eligible,**m)
                model.save_pretrained(root/f"p{pct}",save_embedding_layers=False)
        emit(f"p{pct}",dict(selected=chosen,candidates=candidates))


def run(stage,part,state,emit,guard):
    seed=part+1 if stage=="calibrate" else part//2+1
    tok,model,params=prepare(seed)
    if stage=="calibrate":
        calibrate(seed,state,emit,guard,tok,model,params)
    else:
        run_rl(seed,part,state,emit,guard,tok,model,params)


def sample(q,draws,rows):
    """Index zero is Check, Yes, or the correct argument at the respective nodes."""
    n,g,_=draws.shape
    z=torch.arange(n)[:,None].expand(n,g)
    step=torch.zeros_like(z)
    def choose(node,j):
        return (draws[:,:,j]>=q[z,node,0]).long()
    root=choose(step,0)
    call=root==0
    order=choose(step+2,1)
    parcel=choose(3+order,2)
    last=torch.where(call,5+2*order+parcel,step+1)
    response=choose(last,3)
    answer=torch.tensor([1-r["yes"] for r in rows])[:,None]
    reward=(response==answer).double()-call.double()*COST
    adv=(reward-reward.mean(1,keepdim=True))/(reward.std(1,keepdim=True)+1e-6)
    adv[reward.max(1).values==reward.min(1).values]=0
    # Group by conditional prefix and action. Keep positive and negative mass separate.
    counts=torch.zeros(n*NODES*2,3,dtype=torch.double)
    for node,label,valid in [(step,root,step==0),(step+2,order,call),(3+order,parcel,call),
                             (last,response,step==0)]:
        ix=((z*NODES+node)*2+label)[valid]
        a=adv[valid]
        counts.index_add_(0,ix,torch.stack((torch.ones_like(a),a.clamp_min(0),a.clamp_max(0)),1))
    return counts.view(n,NODES,2,3),reward


def apply_step(model,params,opt,data,idx,rows,draws,q,arm):
    stats,reward=sample(q,draws,rows)
    opt.zero_grad(set_to_none=True)
    active=(stats[:,:,:,0].sum(2)>0).flatten().nonzero().flatten()
    device=params[0].device
    base=(idx.cpu()[:,None]*NODES+torch.arange(NODES)).flatten()
    pos,neg=stats[...,1],stats[...,2]
    p=torch.zeros_like(q)
    for sub in active.split(32):
        selected=base[sub]
        labels=torch.cat([selected,selected[:1].expand(32-len(sub))]).to(device)
        log=logp(model,data,labels)[:len(sub)]
        p.view(-1,2)[sub]=log.detach().exp().cpu()
        ratio=p.view(-1,2)[sub]/q.view(-1,2)[sub]
        if arm in ("root","later"):
            # Direct responses stay uncapped in either selective replay.
            node=sub%NODES
            selected=(node==0 if arm=="root" else node>=2)
            w=torch.where(selected[:,None],rl.weights(ratio,"mis"),ratio)
        else:
            w=rl.weights(ratio,arm)
        coeff=(pos+neg).view(-1,2)[sub]*w
        loss=-(log*coeff.to(device)).sum()/reward.numel()
        loss.backward()
    norm=torch.nn.utils.clip_grad_norm_(params,1.,error_if_nonfinite=True)
    opt.step()
    return dict(q=q[:,:,0].tolist(),idx=active.tolist(),p=p.view(-1,2)[active,0].tolist(),
                q_other=q[:,:,1].tolist(),p_other=p.view(-1,2)[active,1].tolist(),
                calls=int(stats[:,0,0,0].sum()),reward=reward.mean().item(),norm=norm.item())


def trajectory(model,params,initial,data,rows,batches,draws,evaluate,arm,guard):
    rl.restore(params,initial)
    opt=torch.optim.AdamW(params,lr=rl.LR,weight_decay=0.)
    result=dict(evaluations={"0":evaluate()},steps=[],replays={})
    for j,idx in enumerate(batches):
        guard()
        if j%16==0:
            cache=[policy(model,data,x).cpu() for x in batches[j:j+16]]
        q=cache[j%16]
        block=[rows[i] for i in idx.tolist()]
        u=draws[j]
        def update(rule,dist):
            return apply_step(model,params,opt,data,idx,block,u,dist,rule)
        key=str(j+1)
        if arm=="is" and j in (15,31):
            old=[x.detach().clone() for x in params]
            moments=copy.deepcopy(opt.state_dict())
            trials={}
            now=policy(model,data,idx).cpu()
            for rule in ("current","stale","is","mis","root","later"):
                trials[rule]=dict(step=update(rule,now if rule=="current" else q),after=evaluate())
                rl.restore(params,old)
                opt.load_state_dict(copy.deepcopy(moments))
            result["replays"][key]=trials
        step=update(arm,q)
        result["steps"].append(step)
        if (j+1)%4==0:
            result["evaluations"][key]=evaluate()
        if key in result["replays"]:
            assert result["replays"][key]["is"]["after"]==result["evaluations"][key]
    return result

CALIBRATION="calibrate-20261230-100036-8c4b14f2"


def tune(seed,pct,tok,model,params,guard):
    """Use reliable SFT records only. Choose a checkpoint on the calibration split."""
    lo,hi=(.01,.02) if pct==1 else (.08,.12)
    val=cases("cal",128,83001)
    held=encode(tok,val,"cuda")
    training=[r for r in cases("sft",2048,83004) if not r["stale"]]
    data=encode(tok,training,"cuda")
    rng=random.Random(89000+seed)
    opt=torch.optim.AdamW(params,lr=1e-5,weight_decay=0.)
    trace=[]
    for j in range(25):
        guard()
        if j%2==0:
            m=metrics(policy(model,held,torch.arange(len(val),device="cuda"),64),val)
            a,b=m["stale"],m["current"]
            trace.append(dict(step=j,**m))
            if lo<=a["check"]<=hi and a["execution"]>=.80 and a["forced"]-COST>a["direct"] and (
                    b["forced"]-COST<b["direct"] and b["direct"]>=.90):
                return trace
            if j==24:
                break
            n=(1 if pct==1 else 6) if a["check"]<lo else 0
        selected=rng.sample(range(len(training)),32)
        fit_step(model,params,data,opt,[(9*i,int(k>=n)) for k,i in enumerate(selected)])
    raise ValueError(f"Lookup calibration outside range: {trace[-1]}")


def run_rl(seed,part,state,emit,guard,tok,model,params):
    root=Path("/vol/routing_rl")/CALIBRATION/str(seed-1)
    pct=(1,10)[part%2]
    selected=json.loads((root/f"p{pct}.json").read_text())["selected"]
    assert selected["eligible"]
    state.update(source=CALIBRATION,seed=seed,pct=pct,selected=selected,cost=COST)
    state["digest"]=rl.load_adapter(model,root/f"p{pct}")
    calibration=tune(seed,pct,tok,model,params,guard)
    out=Path("/vol/routing_rl")/state["batch"]/str(part)
    model.save_pretrained(out/"initial",save_embedding_layers=False)
    state["tuned_digest"]=rl.load_adapter(model,out/"initial")
    emit("calibration",calibration)
    initial=[p.detach().clone() for p in params]
    rows=cases("rl",1024,83002)
    test=cases("test",64,83003)
    data=encode(tok,rows,"cuda")
    held=encode(tok,test,"cuda")
    def evaluate():
        return metrics(policy(model,held,torch.arange(len(test),device="cuda"),64),test)
    emit("tasks",dict(train=rows,test=test,baseline=evaluate()))
    for stream in (1,2):
        gen=torch.Generator().manual_seed(88000+seed*100+stream)
        batches=torch.arange(1024).reshape(32,32)[torch.randperm(32,generator=gen)]
        draws=torch.rand(32,32,8,4,dtype=torch.double,generator=gen)
        emit(f"schedule{stream}",dict(ids=batches.tolist(),draws=draws.tolist()))
        batches=batches.cuda()
        shared=None
        for arm in ("is","mis"):
            result=trajectory(model,params,initial,data,rows,batches,draws,evaluate,arm,guard)
            q=[t["q"] for t in result["steps"][:16]]
            if shared is not None:
                assert q==shared
            shared=q
            emit(f"r{stream}_{arm}",result)
