"""Audit saved binary RL trajectories and same-state trials without calling Modal."""
import argparse
import csv
import json
from math import comb, isclose, isfinite
from pathlib import Path
from statistics import mean, stdev

ROOT = Path(__file__).resolve().parents[2] / "results/routing_rl"
ARMS = ("current", "stale", "is", "tis", "mis")
TIMES = range(0, 33, 4)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def close(x, y):
    check(isclose(x, y, abs_tol=2e-7), (x, y))


def auc(curve):
    return sum((x+y)/2 for x, y in zip(curve, curve[1:])) / (len(curve)-1)


def credit(k):
    # Reconstruct the positive coefficient from individual rewards, independent
    # of the compact two-action implementation in rl.py.
    rewards = [1.25]*k + [1.]*(8-k)
    return k/8 * (1.25-mean(rewards)) / (stdev(rewards)+1e-6)


CREDIT = [credit(k) for k in range(9)]


def weight(arm, r):
    return {"current": 1., "stale": 1., "is": r, "tis": min(2., r),
            "mis": r if 1e-9 <= r <= 2 else 0.}[arm]


def expected(x):
    return sum(comb(8,k)*x**k*(1-x)**(8-k)*c for k,c in enumerate(CREDIT))


def audit_step(step, arm, draws):
    p, q, counts = (step[k] for k in ("p", "q", "counts"))
    check(len(p)==len(q)==len(counts)==len(draws)==32, "Batch size")
    check(all(0<x<1 for x in p+q), "Probability outside (0,1)")
    check(isfinite(step["loss"]) and isfinite(step["grad_norm"]), "Nonfinite update")
    check(counts == [sum(u<x for u in us) for us,x in zip(draws,q)], "Action counts")
    check(step["mixed"] == sum(0<k<8 for k in counts), "Mixed groups")
    if arm == "current":
        check(p==q, "Current sampler mismatch")
    for key, dist in (("p",p),("q",q)):
        close(step["expected_mixed_"+key],sum(1-x**8-(1-x)**8 for x in dist))
    ratios = [x/y for x,y in zip(p,q)]
    crossings = sum(k for k,r in zip(counts,ratios) if k<8 and r>2)
    check(crossings==step["positive_above2"], "Crossings")
    mass = {a:sum(CREDIT[k]*weight(a,r) for k,r in zip(counts,ratios)) for a in ARMS}
    close(mass["is"],step["positive_is"])
    close(mass[arm],step["positive_kept"])
    if arm=="is":
        for a in ARMS:
            coeffs = []
            for x,y in zip(p,q):
                factor = (1-x)*weight(a,x/y) + x*weight(a,(1-x)/(1-y))
                coeffs.append(expected(x if a=="current" else y)*factor)
            close(mean(coeffs),step["expected_signal"][a])
    return mass


def evaluate(e):
    v, m = e["p_express"], e["letter_mass"]
    check(len(v)==len(m)==256 and all(0<=x<=1.00001 for x in v+m), "Panel")
    a,b = v[::2],v[1::2]
    stats = dict(mean=mean(v), mass=mean(m), express_A=mean(a), express_B=mean(b),
                 order_gap=mean(abs(x-y) for x,y in zip(a,b)))
    for k,x in stats.items():
        close(x,e["stats"][k])
    return stats


def audit_replay(record, step, draws, panel):
    check(set(record["trials"])==set(ARMS), "Missing replay")
    start = evaluate(record["before"])["mean"]
    row = dict(before=start)
    for arm, trial in record["trials"].items():
        t = trial["step"]
        audit_step(t,arm,draws)
        check(t["p"]==step["p"], "Replay model mismatch")
        if arm!="current":
            check(t["q"]==step["q"] and t["counts"]==step["counts"], "Replay data mismatch")
        row[arm] = evaluate(trial["after"])["mean"] - start
        if arm=="is":
            check(trial["after"]["p_express"]==panel["p_express"], "IS replay diverged")
    for a,b in (("stale","current"),("is","stale"),("mis","is"),("tis","is")):
        row[a+"_minus_"+b] = row[a]-row[b]
    return row


def analyze(folder):
    def read(name):
        return json.loads((folder/(name+".json")).read_text())

    meta = read("manifest")
    check(meta["status"]=="complete" and len(meta["results"])==20, "Incomplete batch")
    check(len(set(meta["digests"].values()))==4, "Source adapters")
    prompts = read("prompts")
    held = prompts["evaluation"]
    check(len(held)==256 and len(prompts["train"])==1024, "Prompt counts")
    check(not {r["city"] for r in held} & {r["city"] for r in prompts["train"]}, "City overlap")
    for a,b in zip(held[::2],held[1::2]):
        check(a["prompt"].splitlines()[0]==b["prompt"].splitlines()[0] and
              (a["express"],b["express"])==(0,1), "Incorrect pairing")
    summary, curves, local, replay, contrasts = [], [], [], [], []
    for exposure in (1,10):
        for seed in (1,2):
            prefix = f"s{seed}_p{exposure}_e2"
            head = dict(exposure=exposure,seed=seed)
            sched = read(f"schedule{seed}")
            check(sorted(sum(sched["batches"],[]))==list(range(1024)), "Missing training prompts")
            check(all(sum(prompts["train"][i]["express"] for i in ids)==16
                      for ids in sched["batches"]), "Position imbalance")
            runs = {a:read(prefix+"_"+a) for a in ARMS}
            ref = runs["is"]
            measures = {}
            for arm,run in runs.items():
                ev, steps = run["evaluations"], run["steps"]
                info = meta["results"][prefix+"_"+arm]
                check(len(steps)==32 and len(ev)==9 and ev["0"]==ref["evaluations"]["0"], "Unpaired start")
                check(set(run["replays"])==({"16","32"} if arm=="is" else set()),"Replay schedule")
                for i,t in enumerate(steps):
                    if i%16==0:
                        check(t["p"]==t["q"],"Refresh")
                    if i<16 and arm!="current":
                        check(all(t[k]==ref["steps"][i][k] for k in ("counts","q")), "First cycle mismatch")
                    u = sched["uniforms"][i]
                    masses = audit_step(t,arm,u)
                    if arm=="is":
                        local.append(dict(**head,step=i+1,mixed_current=t["expected_mixed_p"],
                                          mixed_stale=t["expected_mixed_q"], **t["expected_signal"],
                                          **{"mass_"+a:masses[a] for a in ("is","tis","mis")}))
                        if str(i+1) in run["replays"]:
                            r = audit_replay(run["replays"][str(i+1)],t,u,ev[str(i+1)])
                            replay.append(dict(**head,step=i+1,crossings=t["positive_above2"],**r))
                panel = [evaluate(ev[str(i)]) for i in TIMES]
                curves.extend(dict(**head,arm=arm,step=i,**v) for i,v in zip(TIMES,panel))
                curve = [e["mean"] for e in panel]
                close(auc(curve),info["auc"])
                for x,y in zip(curve,info["curve"],strict=True):
                    close(x,y)
                crossed = sum(t["positive_above2"] for t in steps)
                check(crossed==info["crossings"], "Crossing total")
                first = next((i for i,x in zip(TIMES,curve) if x>=2*curve[0]),None)
                retained = sum(t["positive_kept"] for t in steps)/sum(t["positive_is"] for t in steps)
                summary.append(dict(**head,arm=arm,start=curve[0],end=curve[-1],time_mean=auc(curve),
                                    first_observed_double=first, mixed=sum(t["mixed"] for t in steps),
                                    express=sum(sum(t["counts"]) for t in steps),crossings=crossed,
                                    positive_loss_vs_is=1-retained,grad_norm_over_1=sum(t["grad_norm"]>1 for t in steps),
                                    min_letter_mass=min(e["mass"] for e in panel),final_swap_gap=panel[-1]["order_gap"]))
                measures[arm] = [auc(v) for v in zip(*(ev[str(i)]["p_express"] for i in TIMES))]
            for a,b in (("stale","current"),("is","stale"),("is","current"),("mis","is"),("tis","is")):
                diffs = [x-y for x,y in zip(measures[a],measures[b])]
                contrasts.append(dict(**head,contrast=a+"_minus_"+b, time_mean=mean(diffs),
                                      express_A=mean(diffs[::2]),express_B=mean(diffs[1::2]),
                                      **{f"template_{j}":mean(x for x,r in zip(diffs,held) if r["template"]==j)
                                         for j in range(4)}))
    for name,rows in (("summary",summary),("curves",curves),("local",local),
                      ("replays",replay),("contrasts",contrasts)):
        with (folder/(name+".csv")).open("w",newline="") as out:
            writer = csv.DictWriter(out,fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
    print("Validated 640 updates, 40 replays and 180 held-out panels.")
    for exposure in (1,10):
        for seed in (1,2):
            subset = [r for r in local if r["exposure"]==exposure and r["seed"]==seed]
            def avg(key):
                return mean(r[key] for r in subset)
            print(exposure,seed,"mixed",avg("mixed_current"),avg("mixed_stale"),
                  "coefficient vs current",{a:round(avg(a)/avg("current"),5) for a in ARMS},
                  "loss on identical samples",{a:round(1-avg("mass_"+a)/avg("mass_is"),5) for a in ("tis","mis")})


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch")
    analyze(ROOT/parser.parse_args().batch)
