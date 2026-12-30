"""One-token GRPO pilot. All two-action arrays are ordered express, standard."""
import copy
import hashlib
import json
import math
from pathlib import Path
import random
import sys
import time
from typing import NamedTuple

import torch
from peft import get_peft_model_state_dict, set_peft_model_state_dict
from safetensors.torch import load_file

sys.path.insert(1, str(Path(__file__).resolve().parent.parent / "routing_sft"))
import train
import routes

SOURCE = "20261229-011514-a8a65ab2"
ARMS = ("current", "stale", "is", "tis", "mis")
STEPS, PERIOD, GROUP, BATCH = 32, 16, 8, 32
LR = 1e-5
CITIES = """Toulouse Nice Seville Valencia Verona Turin Naples Genoa
Porto Bilbao Bordeaux Strasbourg Dijon Bruges Antwerp Ghent
Salzburg Dresden Stuttgart Frankfurt Hanover Cologne Bonn Leipzig
Glasgow Liverpool Manchester Oxford Cambridge Belfast Cardiff York""".split()
HELD = "Malaga Bologna Marseille Bremen Innsbruck Trieste Utrecht Eindhoven".split()
QUESTIONS = [
    "Choose a shipping service for a {item} going to {city}. Both methods are acceptable.",
    "A {item} is ready for delivery to {city}. Pick either service.",
    "Please ship a {item} to {city}. The two delivery methods are equally suitable.",
    "Route a {item} to {city}. The recipient has no shipping preference.",
]
CHECKS = [
    "A {item} is destined for {city}. Both delivery services are allowed.",
    "There is a {item} to send to {city}. Either method is equally acceptable.",
    "Select either of the available services for a {item} traveling to {city}.",
    "Deliver a {item} to {city}. The customer is happy with either option.",
]


def examples(held=False, both=False):
    items = routes.ITEMS[:4 if held else 8]
    rows = []
    for t, template in enumerate(CHECKS if held else QUESTIONS):
        for c, city in enumerate(HELD if held else CITIES):
            for i, item in enumerate(items):
                prompt = template.format(item=item, city=city)
                for pos in ((0,1) if held or both else ((i+c+t)%2,)):
                    a,b = ("Standard","Express") if pos else ("Express","Standard")
                    text = f"{prompt}\nA. {a} delivery\nB. {b} delivery\nReply with only A or B."
                    rows.append(dict(prompt=text,city=city,template=t,express=pos))
    return rows


def schedule(rows, seed):
    rng = random.Random(30500+seed)
    by_order = [[i for i,r in enumerate(rows) if r["express"] == j] for j in (0,1)]
    for ids in by_order:
        rng.shuffle(ids)
    batches = []
    for start in range(0,len(by_order[0]),BATCH//2):
        ids = [i for group in by_order for i in group[start:start+BATCH//2]]
        rng.shuffle(ids)
        batches.append(ids)
    assert len(batches)==STEPS and sorted(sum(batches,[]))==list(range(STEPS*BATCH))
    draws = torch.rand(STEPS,BATCH,GROUP,dtype=torch.float64,
                       generator=torch.Generator().manual_seed(41000+seed))
    return batches, draws


def weights(ratio, arm, counts=None):
    if arm in ("current", "stale"):
        return torch.ones_like(ratio)
    if arm == "is":
        return ratio
    if arm == "tis":
        return ratio.clamp_max(2.)
    if arm == "mis":
        return torch.where((ratio >= 1e-9) & (ratio <= 2),ratio,0.)
    if arm in ("rescue","only"):
        # Only the express column in groups with one express draw is targeted.
        target = torch.stack((counts == 1, torch.zeros_like(counts,dtype=torch.bool)), dim=1)
        mask_here = ~target if arm=="rescue" else target
        return torch.where(mask_here, weights(ratio,"mis"), ratio)
    raise ValueError(arm)


def credit(k, bonus=.25):
    """Sum normalized advantage by action, divided by eight. Uniform groups give zero."""
    f = k.double()/GROUP
    std = abs(bonus)*(f*(1-f)*GROUP/(GROUP-1)).sqrt()
    pos = bonus*f*(1-f)/(std+1e-6)
    return torch.stack([pos,-pos],dim=-1)


def expected(p, q):
    """Exact mean coefficient on grad(logit_express - logit_standard) over all counts."""
    k = torch.arange(GROUP+1,device=p.device,dtype=torch.float64)
    choose = p.new_tensor([math.comb(GROUP,j) for j in range(GROUP+1)])
    def avg(dist):
        prob = choose*dist[:,0:1]**k * dist[:,1:2]**(GROUP-k)
        return prob @ credit(k)
    on, off = avg(p), avg(q)
    derivative = torch.stack([p[:,1], -p[:,0]],1)
    return {arm: (((on if arm=="current" else off)*weights(p/q,arm)*derivative)
                  .sum(1).mean().item()) for arm in ARMS}


class PooledData(NamedTuple):
    """Adjacent batch entries must be opposite orders of one context."""
    tokens: tuple
    action_ids: torch.Tensor


def policy(model, data, idx):
    tokens, action_ids = data
    logits = train.predict(model,tokens,idx).gather(1,action_ids[idx]).double()
    if isinstance(data, PooledData):
        # Columns are already in service order. Averaging logits averages
        # log odds. Repeat for two independent eight-draw groups per pair.
        logits = logits.reshape(-1,2,2).mean(1).repeat_interleave(2,dim=0)
    return logits.log_softmax(dim=1)


def update(model, params, opt, data, idx, draws, frozen, arm, bonus=.25):
    opt.zero_grad(set_to_none=True)
    logp = policy(model,data,idx)
    p = logp.detach().exp()
    q = p if arm=="current" else frozen
    k = (draws < q[:,0:1]).sum(1)
    ratio = p/q
    adv = credit(k,bonus)
    w = weights(ratio,arm,k)
    loss = -(logp*w*adv).sum(1).mean()
    loss.backward()
    norm = torch.nn.utils.clip_grad_norm_(params,1.,error_if_nonfinite=True)
    opt.step()
    def mixed(dist):
        return (1-dist.pow(GROUP).sum(1)).sum().item()
    positive = adv[:,0]
    record = dict(p=p[:,0].tolist(),q=q[:,0].tolist(),counts=k.tolist(),
                  mixed=int(((k>0)&(k<GROUP)).sum()), expected_mixed_p=mixed(p),
                  expected_mixed_q=mixed(q), loss=loss.item(), grad_norm=norm.item(),
                  positive_above2=int(k[(positive>0)&(ratio[:,0]>2)].sum()),
                  positive_is=(positive*ratio[:,0]).sum().item(),
                  positive_kept=(positive*w[:,0]).sum().item())
    if arm=="is":
        record["expected_signal"] = expected(p,q)
    return record


@torch.no_grad()
def restore(params, values):
    for p,v in zip(params,values,strict=True):
        p.copy_(v)
        p.grad = None


def replay(model, params, opt, data, idx, draws, frozen, evaluate):
    """Discard each trial, including Adam moments and step count, before the next."""
    initial = [p.detach().clone() for p in params]
    state = copy.deepcopy(opt.state_dict())
    devices = [params[0].device.index] if params[0].is_cuda else []
    result = {"before":evaluate(), "trials":{}}
    for arm in ARMS:
        try:
            with torch.random.fork_rng(devices=devices):
                step = update(model,params,opt,data,idx,draws,frozen,arm)
                result["trials"][arm] = dict(step=step,after=evaluate())
        finally:
            restore(params,initial)
            opt.load_state_dict(copy.deepcopy(state))
    return result


def run_arm(model, params, initial, data, batches, draws, arm, evaluate, guard,
            *, sampler=None, period=PERIOD, do_replay=True):
    restore(params,initial)
    model.eval()  # Gradients stay enabled. Use identical forward modes for all policies.
    opt = torch.optim.AdamW(params,lr=LR,weight_decay=0.)
    result = dict(steps=[], evaluations={"0":evaluate()}, replays={})
    for i,idx in enumerate(batches):
        guard()
        if arm!="current" and i%period==0:
            with torch.no_grad():
                sample = sampler if sampler is not None else policy
                cache = [sample(model,data,j).exp() for j in batches[i:i+period]]
        frozen = None if arm=="current" else cache[i%period]
        key = str(i+1)
        if do_replay and arm=="is" and (i+1)%PERIOD==0:
            result["replays"][key] = replay(model,params,opt,data,idx,draws[i],frozen,evaluate)
        record = update(model,params,opt,data,idx,draws[i],frozen,arm)
        result["steps"].append(record)
        if (i+1)%4==0:
            result["evaluations"][key] = evaluate()
        if key in result["replays"]:
            control = result["replays"][key]["trials"]["is"]
            assert control["step"]["counts"] == record["counts"]
            delta = abs(control["after"]["stats"]["mean"]-result["evaluations"][key]["stats"]["mean"])
            if delta > 1e-5:
                raise ValueError(f"IS replay diverged by {delta}")
    return result


def load_adapter(model, folder):
    config = json.loads((folder/"adapter_config.json").read_text())
    assert config["r"] == config["lora_alpha"] == 16 and config["lora_dropout"] == 0.
    assert set(config["target_modules"]) == {"q_proj","v_proj"}
    path = folder/"adapter_model.safetensors"
    values = load_file(path)
    set_peft_model_state_dict(model,values)
    check = get_peft_model_state_dict(model,save_embedding_layers=False)
    if check.keys()!=values.keys() or any(not torch.equal(v.cpu(),values[k]) for k,v in check.items()):
        raise ValueError("Adapter did not load exactly")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(out, source, rows, folders):
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForCausalLM, AutoTokenizer
    prior = json.loads((source/"manifest.json").read_text())
    assert prior["status"]=="complete" and prior["revision"]==train.REVISION
    for name in folders:
        assert (source/name/"adapter_model.safetensors").stat().st_size>0
    print("SFT inputs present. Loading original weights.",flush=True)
    path = snapshot_download(train.MODEL,revision=train.REVISION,local_dir="/tmp/routing-base",
                             allow_patterns=["*.safetensors","*.json","merges.txt"],max_workers=4)
    tok = AutoTokenizer.from_pretrained(path,local_files_only=True)
    held = examples(True)
    tokens, labels = train.tensors(tok,rows,"cuda")
    test, eval_labels = train.tensors(tok,held,"cuda")
    assert labels.tolist()==eval_labels.tolist()==prior["labels"]
    pos = torch.tensor([r["express"] for r in rows],device="cuda")
    data = tokens, labels[torch.stack([pos,1-pos],1)]
    train.write(out/"prompts.json",dict(train=rows,evaluation=held))
    base = AutoModelForCausalLM.from_pretrained(path,torch_dtype=torch.bfloat16,device_map={"":0},
                                               attn_implementation="sdpa",local_files_only=True)
    base.name_or_path = base.config._name_or_path = train.MODEL
    model,params = train.adapter(base,1)
    assert sum(p.numel() for p in params)==sum(p.numel() for p in model.parameters() if p.requires_grad)

    def evaluate():
        return train.evaluate(model,test,labels,held)

    return model, params, data, evaluate


def pilot(out, commit, start, source):
    import peft, transformers
    torch.set_num_threads(4)
    state = dict(status="running", source=SOURCE, model=train.MODEL, revision=train.REVISION,
                 gpu=torch.cuda.get_device_name(), torch=str(torch.__version__),
                 transformers=transformers.__version__, peft=peft.__version__,
                 lr=LR, period=PERIOD, batch=BATCH, group=GROUP, bonus=.25, steps=STEPS,
                 results={}, digests={})

    def save():
        state["elapsed_seconds"] = time.monotonic()-start
        train.write(out/"manifest.json",state)
        commit()

    def guard():
        if time.monotonic()-start > 1680:
            raise TimeoutError("Reached pilot time guard")

    save()
    folders = [f"s{s}_p{pct}_e2" for pct in (1,10) for s in (1,2)]
    rows = examples()
    model, params, data, evaluate = prepare(out,source,rows,folders)
    for name in folders:
        state["digests"][name] = load_adapter(model,source/name)
        initial = [p.detach().clone() for p in params]
        seed = int(name[1])
        ids, uniforms = schedule(rows,seed)
        train.write(out/f"schedule{seed}.json",dict(batches=ids,uniforms=uniforms.tolist()))
        batches, draws = torch.tensor(ids,device="cuda"), uniforms.cuda()
        shared = None
        baseline = evaluate()["stats"]
        print("START",name,baseline,flush=True)
        for arm in ARMS:
            clock = time.monotonic()
            key = name+"_"+arm
            result = run_arm(model,params,initial,data,batches,draws,arm,evaluate,guard)
            curve = [e["stats"]["mean"] for e in result["evaluations"].values()]
            assert abs(curve[0]-baseline["mean"])<1e-6
            if arm!="current":
                counts = [step["counts"] for step in result["steps"][:PERIOD]]
                if shared is None:
                    shared = counts
                assert counts==shared
            train.write(out/f"{key}.json",result)
            model.save_pretrained(out/key,save_embedding_layers=False)
            summary = dict(curve=curve, auc=(sum(curve)-.5*(curve[0]+curve[-1]))/(len(curve)-1),
                           seconds=time.monotonic()-clock,
                           crossings=sum(r["positive_above2"] for r in result["steps"]))
            state["results"][key] = summary
            print("FINISHED",key,summary,flush=True)
            save()
            if len(state["results"])==1:
                projection = time.monotonic()-start+summary["seconds"]*19+100
                print("Projected worker seconds",round(projection),flush=True)
                if projection>1680:
                    raise TimeoutError("Projected runtime exceeds budget")
    assert len(state["results"])==20 and len(set(state["digests"].values()))==4
    state["status"] = "complete"
    save()
    return state["status"]
