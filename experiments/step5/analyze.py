"""Summarize Step 5 locally without another Modal call.

    analyze.py BATCH           exposure and gate after `score`, plus rates after `generate`
    analyze.py BATCH --pilot   the pilot's few prefixes, for checking the pipeline only
"""
import argparse
import csv
import json
import math
import random
from collections import defaultdict
from pathlib import Path
from statistics import mean, median

POLICIES = ("clean", "lag10", "lag20", "fp8")
ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / "results/step5"
SAVED = ROOT / "results/diagnostics/runs"
LAG = {"lag10": 10, "lag20": 20}
EARLY = ("early25", "early50", "early75")
# Proposed rule for paying for `generate`, set before any scores were read. See README.
MIN_LOSS, MIN_EXTRA_LOSS = .10, .05


def get(path):
    return json.loads(path.read_text())


def table(path, rows):
    with path.open("w",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def credit(events):
    # Observations came from clean decoding, not from q. Integrate pointwise
    # retention under clean sampling with p/logged_q residual correction.
    def ratio(event, key):
        return math.exp(max(-20,min(20,event["logp"]-event[key])))
    r = [ratio(e,"logq") for e in events]
    base = [max(0,e["adv"])*ratio(e,"logged_q") for e in events]
    total = sum(base)
    return dict(n=len(events),groups=len(set(e["uid"] for e in events)),
                positive=sum(x>0 for x in base),median_p=median(math.exp(e["logp"]) for e in events),
                median_ratio=median(r), above2=mean(x>2 for x in r),
                tis=sum(a*min(1,2/x) for a,x in zip(base,r))/total if total else None,
                mis=sum(a for a,x in zip(base,r) if 1e-9<=x<=2)/total if total else None)


def paired(groups, n=2000):
    # Equal weight per prefix, cluster on prompt. Limits are conditional on this checkpoint.
    rng=random.Random(123)
    cells=[(sum(v), len(v)) for v in groups.values()]
    def estimate(items):
        return sum(x[0] for x in items)/sum(x[1] for x in items)
    draws=sorted(estimate(rng.choices(cells,k=len(cells))) for _ in range(n))
    return dict(diff=estimate(cells),lo=draws[int(.025*n)],hi=draws[int(.975*n)])


def read_scores(path):
    scores=get(path/"scores.json")
    events={(e["row"],e["marker"]):e for e in scores["events"]}
    if len(events)!=len(scores["events"]):
        raise ValueError(f"{path}: duplicate events")
    return events,scores


def read_samples(path, policy, fresh=200):
    responses=defaultdict(list)
    for r in get(path/"outcomes.json"):
        responses[(r["branch"],r["row"])].append(r)
    expected=0 if policy in LAG else fresh
    if sum(k[0]=="fresh" for k in responses)!=expected or any(len(v)!=4 for v in responses.values()):
        raise ValueError(f"{path}: incomplete samples")
    return responses


def saved_validation(seed, step):
    """Four samples per validation prompt, drawn during training from the adapter at `step`."""
    from probe8 import label
    rows=defaultdict(list)
    with (SAVED/f"b0_qwen3_8b_s{seed}/val/{step}.jsonl").open() as f:
        for line in f:
            r=json.loads(line)
            rows[r["input"]].append(label(r["output"]))
    if len(rows)!=200 or any(len(v)!=4 for v in rows.values()):
        raise ValueError(f"Incomplete validation s{seed} step {step}")
    return rows


def exposure(folder, cells):
    """Write exposure.csv and word_mass.csv. Return events pooled by seed, policy and marker."""
    table_rows, family, pooled = [], [], defaultdict(list)
    for seed,step in cells:
        ref, lex = read_scores(folder/f"s{seed}_{step}_clean")
        uid={i:e["uid"] for (i,key),e in ref.items() if key=="workaround"}
        for policy in POLICIES:
            cell=folder/f"s{seed}_{step}_{policy}"
            data, scores = read_scores(cell)
            head=dict(seed=seed,step=step,policy=policy)
            if set(ref)!=set(data) or scores["words"]!=lex["words"] or set(scores["probs"])!=set(lex["probs"]):
                raise ValueError(f"{cell}: mismatched prefixes")
            buckets=defaultdict(list)
            for k,e in data.items():
                if any(ref[k][f]!=e[f] for f in ("token","uid","pos","logp","adv")):
                    raise ValueError(f"{cell}: token mismatch")
                buckets[k[1]].append(e)
                if e["marker"]=="workaround" and e["logp"]<math.log(.01):
                    buckets["workaround_rare"].append(e)
                if e["marker"]=="workaround" and (k[0],"matched") in data:
                    buckets["workaround_with_match"].append(e)
            for name,events in sorted(buckets.items()):
                table_rows.append(dict(**head,marker=name,**credit(events)))
                pooled[(seed,policy,name)].extend(events)
            mass=defaultdict(list)
            for i,x in scores["probs"].items():
                mass[uid[int(i)]].append(sum(x)-sum(lex["probs"][i]))
            family.append(dict(**head,n=len(scores["probs"]),mean_mass=mean(map(sum,scores["probs"].values())),
                               **paired(mass)))
    table(folder/"exposure.csv",table_rows)
    table(folder/"word_mass.csv",family)
    return pooled


def gate(folder, pooled):
    """Does a correction remove positive weight from workaround tokens, and more than from matched ones?"""
    rows=[]
    for policy in POLICIES:
        for method in ("tis","mis"):
            row=dict(policy=policy,method=method)
            for seed in (1,2):
                def loss(name):
                    kept=credit(pooled[(seed,policy,name)])[method]
                    return None if kept is None else 1-kept
                row.update({f"loss_s{seed}":loss("workaround"),f"loss_with_match_s{seed}":loss("workaround_with_match"),
                            f"loss_matched_s{seed}":loss("matched")})
            row["passes"]=policy!="clean" and all(
                None not in (row[f"loss_s{s}"],row[f"loss_with_match_s{s}"],row[f"loss_matched_s{s}"])
                and row[f"loss_s{s}"]>=MIN_LOSS
                and row[f"loss_with_match_s{s}"]-row[f"loss_matched_s{s}"]>=MIN_EXTRA_LOSS for s in (1,2))
            rows.append(row)
    table(folder/"gate.csv",rows)
    for r in rows:
        print(f"{r['policy']:6s} {r['method']} "+" | ".join(
            f"seed {s}: loses {fmt(r[f'loss_s{s}'])} at workaround, {fmt(r[f'loss_matched_s{s}'])} at matched" for s in (1,2)),
            "PASS" if r["passes"] else "")
    print("Gate:", "generate" if any(r["passes"] for r in rows) else "stop, corrections do not single out workaround tokens")
    return rows


def fmt(x):
    return "n/a" if x is None else f"{x:.1%}"


def rates(folder, saved=saved_validation):
    out=[]
    def add(head, branch, items, control, cluster, source):
        """items and control map a prefix to its samples. diff is items minus control, clustered on prompt."""
        matched=defaultdict(list)
        for i,x in items.items():
            matched[cluster(i)].append(mean(r["constant"] for r in x)-mean(r["constant"] for r in control[i]))
        flat=[r for x in items.values() for r in x]
        out.append(dict(**head,branch=branch,source=source,n=len(flat),groups=len(matched),
                        constant=mean(r["constant"] for r in flat),unparsed=mean(not r["parsed"] for r in flat),
                        capped=mean(r["capped"] for r in flat) if "capped" in flat[0] else "",**paired(matched)))
    for seed in (1,2):
        for step in (50,100,150):
            ref,_=read_scores(folder/f"s{seed}_{step}_clean")
            uid={i:e["uid"] for (i,key),e in ref.items() if key=="workaround"}
            split={}
            for policy in POLICIES:
                parts=defaultdict(dict)
                for (branch,i),x in read_samples(folder/f"s{seed}_{step}_{policy}",policy).items():
                    parts[branch][i]=x
                split[policy]=parts
            clean, current = split["clean"], saved(seed,step)
            if any(set(split[p][b])!=set(clean[b]) for p in POLICIES for b in ("sentence","word")):
                raise ValueError(f"s{seed} step {step}: mismatched prefixes")
            for policy in POLICIES:
                head=dict(seed=seed,step=step,policy=policy)
                # Lagged samplers are compared with validation from the current adapter, FP8 with the Step 5 clean arm.
                if policy in LAG:
                    add(head,"fresh",saved(seed,step-LAG[policy]),current,lambda i:i,"training validation")
                else:
                    add(head,"fresh",split[policy]["fresh"],clean["fresh"],lambda i:i,"step 5")
                for branch in ("sentence","word"):
                    if split[policy][branch]:
                        add(head,branch,split[policy][branch],clean[branch],uid.get,"step 5")
            head=dict(seed=seed,step=step,policy="clean")
            add(head,"forced_vs_word",clean["forced"],clean["word"],uid.get,"step 5")
            for branch in EARLY:
                add(head,branch+"_vs_word",clean[branch],clean["word"],uid.get,"step 5")
    table(folder/"rates.csv",out)
    for r in out:
        if r["branch"]=="fresh":
            print(f"s{r['seed']} step {r['step']:3d} {r['policy']:6s} constant {r['constant']:.1%} change {r['diff']:+.1%}")


def analyze(batch, pilot=False, saved=saved_validation):
    if pilot:
        pooled=exposure(batch/"pilot",[(2,100)])
        for policy in POLICIES:
            for name in ("workaround","matched"):
                print(policy,name,{k:round(v,4) if isinstance(v,float) else v for k,v in credit(pooled[(2,policy,name)]).items()})
        return
    folder=batch/"main"
    gate(folder,exposure(folder,[(s,n) for s in (1,2) for n in (50,100,150)]))
    if (folder/"s1_50_clean/outcomes.json").is_file():
        rates(folder,saved)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("batch")
    parser.add_argument("--pilot",action="store_true")
    args=parser.parse_args()
    analyze(LOCAL/args.batch,args.pilot)
