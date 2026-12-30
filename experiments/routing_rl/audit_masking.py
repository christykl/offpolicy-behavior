"""Classify actual mask hits, counterfactual caps and same-state interventions."""
from collections import Counter
from itertools import product
import json
from statistics import mean

from analyze import ROOT, TIMES, CREDIT, check, close, auc, weight
from analyze_replication import write, BLOCKS, DESIGNS
from position import panel

FOLDER = ROOT / "20261229-204231-c4870044"


def audit(t, arm):
    out = Counter()
    for p,q,k in zip(t["p"],t["q"],t["counts"],strict=True):
        r, b = p/q, (1-p)/(1-q)
        # Inspect all groups, including hypothetical unsampled standard choices.
        check(1e-9 < b < 2 and r > 1e-9, "Unexpected negative or lower-tail crossing")
        if not 0 < k < 8:
            continue
        out["positive"] += k
        out["negative"] += 8-k
        out["single"] += k==1
        for method in ("is","mis","tis"):
            out[method] += CREDIT[k] * weight(method,r)
        if r>2:
            out["hits"] += k
            out["groups_hit"] += 1
            out["single_hits"] += k==1
            out["single_loss"] += CREDIT[k]*r*(k==1)
    out["updates_hit"] = int(out["hits"]>0)
    close(out["hits"],t["positive_above2"])
    close(out["is"],t["positive_is"])
    close(out[arm],t["positive_kept"])
    return out


def main():
    meta = json.loads((FOLDER/"manifest.json").read_text())
    rows, trials = [], []
    for pct, design, (seed,stream) in product([1,10],DESIGNS,BLOCKS):
        key = f"s{seed}_p{pct}_e2_r{stream}_{design}"
        pair = json.loads((FOLDER/(key+".json")).read_text())
        head = dict(exposure=pct,design=design,seed=seed,stream=stream)
        first = None
        for arm in ("is","mis"):
            counts = Counter()
            for j,t in enumerate(pair[arm]["steps"],1):
                a = audit(t,arm)
                if arm=="is" and first is None:
                    u = pair["mis"]["steps"][j-1]
                    for field in ("p","q","counts","positive_is"):
                        check(t[field]==u[field],f"Diverged before first crossing {key}")
                    if a["hits"]:
                        first = j
                        check(u["positive_kept"]<t["positive_kept"],"No credit loss")
                    else:
                        check(t["loss"]==u["loss"] and t["grad_norm"]==u["grad_norm"],"Different update")
                counts.update(a)
                if arm=="is" and j in (16,32):
                    rec = pair["is"]["replays"][str(j)]["trials"]
                    for m in ("is","mis","tis"):
                        check(rec[m]["step"]["counts"]==t["counts"],"Replay draws")
                        close(rec[m]["step"]["positive_kept"],a[m])
                    if not a["hits"]:
                        check(rec["is"]["after"]==rec["mis"]["after"]==rec["tis"]["after"],
                              "Zero-hit replay changed")
                    gains = {m:panel(rec[m]["after"])[3] for m in ("is","mis","tis")}
                    trials.append(dict(**head,step=j,hits=a["hits"],single_hits=a["single_hits"],
                                       mis_pp=100*(gains["mis"]-gains["is"]),
                                       tis_pp=100*(gains["tis"]-gains["is"])))
            for j in TIMES:
                if first is None or j<first:
                    check(pair["is"]["evaluations"][str(j)]==pair["mis"]["evaluations"][str(j)],
                          "Unmatched prior evaluation")
            curves = meta["results"][key]
            gap = 100*(auc(curves["is"]["pooled"])-auc(curves["mis"]["pooled"]))
            rows.append(dict(**head,arm=arm,first=first,gap_pp=gap,
                             **{k:counts[k] for k in ("positive","negative","single","hits","groups_hit",
                                                      "single_hits","updates_hit","is","mis","tis","single_loss")}))
    write(FOLDER,"mask_audit",rows)
    write(FOLDER,"mask_replays",trials)
    for pct,arm in product([1,10],["mis","is"]):
        sub = [r for r in rows if r["design"]=="pooled" and r["arm"]==arm and r["exposure"]==pct]
        def total(k):
            return sum(r[k] for r in sub)
        print(pct,arm, {k:total(k) for k in ("positive","negative","single","hits","single_hits",
                                            "groups_hit","updates_hit")})
        print("Weight removed MIS/TIS", *(1-total(m)/total("is") for m in ("mis","tis")),
              "single share",total("single_loss")/(total("is")-total("mis")))
        if pct==1:
            same = [r for r in sub if r["hits"]==r["single_hits"]]
            print("Only single hits",len(same),"share of observed gaps",
                  sum(r["gap_pp"] for r in same)/total("gap_pp"))
    for rule in ("no hits","singles only","includes repeats","any hit"):
        def matches(r):
            h,s = r["hits"],r["single_hits"]
            return {"no hits":h==0, "singles only":h==s>0, "includes repeats":h>s, "any hit":h>0}[rule]
        sub = [r for r in trials if r["design"]=="pooled" and r["exposure"]==1 and matches(r)]
        print(rule,len(sub),[(k,mean(r[k] for r in sub),sum(r[k]<0 for r in sub))
                             for k in ("mis_pp","tis_pp")] if sub else [])
    pilot = ROOT/meta["pilot"]
    for arm in ("mis","tis"):
        c = Counter()
        for seed in (1,2):
            obj = json.loads((pilot/f"s{seed}_p1_e2_{arm}.json").read_text())
            for step in obj["steps"]:
                c.update(audit(step,arm))
        print("Pilot",arm,c["hits"],c["positive"],1-c[arm]/c["is"])


if __name__=="__main__":
    main()
