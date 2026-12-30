"""Offline audit and matched bootstrap for the three-design routing replication."""
import argparse
import csv
from itertools import product
import json
from statistics import mean

import numpy as np

from analyze import ROOT, TIMES, ARMS, auc, audit_step, audit_replay, evaluate, check, close
from position import panel

DESIGNS = ("original", "paired", "pooled")
LEVELS = (1, 10)
BLOCKS = list(product((1,2),range(1,9)))
READOUTS = ("raw", "pooled", "favored", "other")


def write(folder, name, rows):
    with (folder / (name+".csv")).open("w", newline="") as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)


def audit(folder):
    def read(name, root=folder):
        return json.loads((root/(name+".json")).read_text())

    meta = read("manifest")
    refdir = ROOT/meta["pilot"]
    check(meta["status"]=="complete" and len(meta["results"])==96, "Incomplete")
    check(meta["digests"]==read("manifest",refdir)["digests"], "Checkpoints")
    prompts = read("prompts")
    check(prompts["evaluation"]==read("prompts",refdir)["evaluation"], "Evaluation set")
    tr = prompts["train"]
    check(len(tr)==2048, "Train size")
    for rows in (tr, prompts["evaluation"]):
        for a,b in zip(rows[::2],rows[1::2]):
            check((a["express"],b["express"])==(0,1) and
                  a["prompt"].replace("A. Express delivery\nB. Standard delivery",
                                      "A. Standard delivery\nB. Express delivery")==b["prompt"],"Order")
    original = read("prompts",refdir)["train"]
    ids = [2*i+r["express"] for i,r in enumerate(original)]
    check([tr[i] for i in ids]==original, "Changed original")
    pairs, curves, local, replays = [], [], [], []
    for seed,stream in BLOCKS:
        s = read(f"schedule_s{seed}_r{stream}")
        check(s["seed"]==100*seed+stream and sorted(sum(s["original"],[]))==ids,"Schedule")
        check(np.shape(s["uniforms"])==(32,32,8), "Draw count")
        for x,y in zip(s["original"],s["paired"],strict=True):
            check(len(x)==len(y)==len(set(y))==32 and sum(i%2 for i in x)==16,"Batch")
            check(all(i%2==0 and j==i+1 for i,j in zip(y[::2],y[1::2])), "Pairing")
            check(len(set(x)&set(y))==16 and sum(i%2 for i in set(x)&set(y))==8, "Subset")
        for pct,design in product(LEVELS,DESIGNS):
            prefix = f"s{seed}_p{pct}_e2"
            key = f"{prefix}_r{stream}_{design}"
            head = dict(exposure=pct,design=design,seed=seed,stream=stream)
            base = read(prefix+"_is",refdir)["evaluations"]["0"]
            favored = int(base["stats"]["express_A"]<base["stats"]["express_B"])
            pair = read(key)
            row = dict(**head,favored_letter="AB"[favored])
            for arm in ("is","mis"):
                run = pair[arm]
                ev, steps = run["evaluations"], run["steps"]
                check(len(steps)==32 and len(ev)==9 and ev["0"]["p_express"]==base["p_express"],key)
                check(set(run["replays"])==({"16","32"} if arm=="is" else set()),"Replay count")
                for i,t in enumerate(steps):
                    draws = s["uniforms"][i]
                    mass = audit_step(t,arm,draws)
                    if i%16==0:
                        check(t["p"]==t["q"],"Refresh")
                    if i<16:
                        check(all(t[k]==pair["is"]["steps"][i][k] for k in ("counts","q")),"Mismatch")
                    if design=="pooled":
                        for field in ("p","q"):
                            check(t[field][::2]==t[field][1::2],"Pooling")
                    if arm=="is":
                        local.append(dict(**head,step=i+1,mixed_current=t["expected_mixed_p"],
                                          mixed_stale=t["expected_mixed_q"],crossings=t["positive_above2"],
                                          positive=sum(k for k in t["counts"] if k<8),
                                          **{"mass_"+k:mass[k] for k in ("is","tis","mis")},
                                          **{"signal_"+k:t["expected_signal"][k] for k in ARMS}))
                        if str(i+1) in run["replays"]:
                            rec = run["replays"][str(i+1)]
                            changes = audit_replay(rec,t,draws,ev[str(i+1)])
                            before = panel(rec["before"])[3]
                            gains = {k:panel(v["after"])[3]-before for k,v in rec["trials"].items()}
                            replays.append(dict(**head,step=i+1,**changes,
                                                **{"pooled_"+k:v for k,v in gains.items()},
                                                pooled_mis_minus_is=gains["mis"]-gains["is"]))
                row[arm+"_clips"] = sum(t["grad_norm"]>1 for t in steps)
                series = []
                for j,time in enumerate(TIMES):
                    e = ev[str(time)]
                    stats = evaluate(e)
                    a,b,raw,pool = panel(e)
                    vals = dict(raw=raw,pooled=pool,favored=(a,b)[favored],other=(b,a)[favored])
                    for k in ("raw","pooled"):
                        close(vals[k],meta["results"][key][arm][k][j])
                    curves.append(dict(**head,arm=arm,step=time,**vals,A=a,B=b,mass=stats["mass"]))
                    series.append(vals)
                for k in READOUTS:
                    values = [e[k] for e in series]
                    row[k+"_initial"] = values[0]
                    row[k+"_"+arm] = auc(values)
                    row[k+"_final_"+arm] = values[-1]
            for k in READOUTS:
                for suffix in ("","_final"):
                    col = k+suffix
                    row[col+"_diff_pp"] = 100*(row[col+"_mis"]-row[col+"_is"])
            pairs.append(row)
    check((len(pairs),len(local),len(curves),len(replays))==(96,3072,1728,192),"Counts")
    for name,rows in (("pairs",pairs),("curves",curves),("local",local),("replays",replays)):
        write(folder,name,rows)
    print("Verified 6,144 updates, 960 replay trials and 1,728 panels.")
    return pairs


def summarize(folder,pairs):
    # Each bootstrap row resamples whole streams within both fixed SFT seeds.
    # Applying one weight matrix preserves all cross-condition pairings.
    rng = np.random.default_rng(20261229)
    w = rng.multinomial(8, [1/8]*8, size=(100000,2)).reshape(-1,16)/16
    table = []
    def record(pct,design,metric,x):
        lo,hi = np.quantile(w @ x,[.025,.975])
        s1,s2 = x[:8].mean(),x[8:].mean()
        table.append(dict(exposure=pct,design=design,metric=metric,mean_pp=x.mean(),
                          lo_pp=lo,hi_pp=hi,seed1_pp=s1,seed2_pp=s2,negative=int((x<0).sum()),
                          meets_negative_rule=bool(hi<0 and max(s1,s2)<0)))
    def values(pct,design,k):
        rows = [p for p in pairs if p["exposure"]==pct and p["design"]==design]
        check([(p["seed"],p["stream"]) for p in rows]==BLOCKS,"Mismatched streams")
        return np.array([p[k+"_diff_pp"] for p in rows])
    for k in (*READOUTS,"raw_final","pooled_final"):
        for design in DESIGNS:
            a,b = (values(pct,design,k) for pct in LEVELS)
            record("1",design,k,a)
            record("10",design,k,b)
            record("1-10",design,k,a-b)
        for pct in LEVELS:
            record(str(pct),"pooled-paired",k,values(pct,"pooled",k)-values(pct,"paired",k))
    write(folder,"intervals",table)
    for r in table:
        if r["metric"] in ("raw","pooled"):
            print("{exposure:>4} {design:14} {metric:6} {mean_pp:+.5f} [{lo_pp:+.5f}, {hi_pp:+.5f}]"
                  " seeds {seed1_pp:+.5f} {seed2_pp:+.5f}  negative {negative}/16".format(**r))


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("batch",nargs="?",default="20261229-204231-c4870044")
    folder = ROOT/parser.parse_args().batch
    summarize(folder,audit(folder))
