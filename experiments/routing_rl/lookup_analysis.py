"""Reconstruct every sampled tool path and credit from saved lookup draws."""
import argparse
from collections import Counter
from itertools import product
from math import factorial, prod
from statistics import mean, stdev
import numpy as np
from analyze import ROOT, TIMES, auc, check, close
from analyze_replication import write
from sequence_analysis import load


def group_coefficients():
    # Check/correct, check/wrong, direct/correct, direct/wrong.
    combos=np.array([(*x,8-sum(x)) for x in product(range(9),repeat=3) if sum(x)<=8])
    mult=np.array([factorial(8)/prod(factorial(k) for k in x) for x in combos])
    reward=np.array([.9,-.1,1.,0.])
    centered=reward-(combos@reward)[:,None]/8
    scaled=centered/((np.sum(combos*centered**2,axis=1)/7)**.5+1e-6)[:,None]
    scaled[combos.max(1)==8]=0
    return combos,mult,np.sum((combos*scaled)[:,:2],axis=1)/8


COMBOS,MULT,CHECK_COEFF=group_coefficients()


def expected_check(step,rows):
    """Local check-logit coefficient at the sampler, before any ratio weighting."""
    q=np.array(step["q"])
    yes=np.array([r["yes"] for r in rows],dtype=bool)
    old=np.array([r["stale"] for r in rows])
    call,order=q[:,0],q[:,2]
    path=np.column_stack([order*q[:,3],order*(1-q[:,3]),
                          (1-order)*q[:,4],(1-order)*(1-q[:,4])])
    result=(path*q[:,5:]).sum(1)
    forced=np.where(yes,result,1-result)
    direct=np.where(yes,q[:,1],1-q[:,1])
    outcomes=np.column_stack([call*forced,call*(1-forced),(1-call)*direct,(1-call)*(1-direct)])
    masses=np.prod(outcomes[:,None,:]**COMBOS[None,:,:],axis=2)*MULT
    check(np.allclose(masses.sum(1),1),"Outcome distribution")
    normalized=masses@CHECK_COEFF
    raw=(7/8)*call*(1-call)*(forced-.10-direct)
    result={}
    for k,idx in (("stale",old),("current",~old)):
        result[k+"_raw_signal"]=raw[idx].mean()
        result[k+"_normalized_signal"]=normalized[idx].mean()
        result[k+"_check_value"]=(forced-.10-direct)[idx].mean()
    return result


def actions(step,rows,draws):
    seen=set()
    p={i:(a,b) for i,a,b in zip(step["idx"],step["p"],step["p_other"],strict=True)}
    visits=Counter()
    returns=[]
    for i,(row,group) in enumerate(zip(rows,draws,strict=True)):
        q=list(zip(step["q"][i],step["q_other"][i],strict=True))
        for a,b in q:
            close(a+b,1)
        records=[]
        for u in group:
            root=int(u[0]>=q[0][0])
            path=[(0,root)]
            last=1
            if root==0:
                order=int(u[1]>=q[2][0])
                parcel=int(u[2]>=q[3+order][0])
                path.extend([(2,order),(3+order,parcel)])
                last=5+2*order+parcel
                visits["calls"]+=1
            ans=int(u[3]>=q[last][0])
            path.append((last,ans))
            reward=float(ans==1-row["yes"])-.10*(root==0)
            records.append((path,reward))
            returns.append(reward)
        values=[r for _,r in records]
        mu,sd=mean(values),stdev(values)
        for path,reward in records:
            adv=(reward-mu)/(sd+1e-6)
            for node,label in path:
                loc=i*9+node
                seen.add(loc)
                close(sum(p[loc]),1)
                ratio=p[loc][label]/q[node][label]
                branch=("check" if label==0 else "direct") if node==0 else (
                    "answer" if node==1 else "args" if node<5 else "result")
                sign="pos" if adv>0 else "neg" if adv<0 else "zero"
                key=("stale" if row["stale"] else "current")+"_"+branch+"_"+sign
                visits[key]+=1
                visits[key+"_weight"]+=abs(adv)*ratio
                if not 1e-9<=ratio<=2:
                    visits[key+"_hits"]+=1
                    visits[key+"_lost"]+=abs(adv)*ratio
    check(seen==set(p) and visits["calls"]==step["calls"],"Trace mismatch")
    close(mean(returns),step["reward"])
    return visits


def analyze(folder):
    summary,curve,replays,signals=[],[],[],[]
    seconds=0
    for i in range(4):
        d=folder/str(i)
        m=load(d/"manifest.json")
        check(m["status"]=="complete","Unfinished")
        seconds+=m["elapsed"]
        tasks=load(d/"tasks.json")
        for stream in (1,2):
            s=load(d/f"schedule{stream}.json")
            check(sorted(sum(s["ids"],[]))==list(range(1024)),"Training set")
            source=load(d/f"r{stream}_is.json")
            for arm in ("is","mis"):
                run=load(d/f"r{stream}_{arm}.json")
                head=dict(seed=m["seed"],pct=m["pct"],stream=stream,arm=arm)
                check(run["evaluations"]["0"]==tasks["baseline"],"Baseline")
                check(len(run["steps"])==32 and len(run["evaluations"])==9,"Steps")
                totals=Counter()
                for j,step in enumerate(run["steps"]):
                    if j<16:
                        check(step["q"]==source["steps"][j]["q"],"Sampler mismatch")
                    rows=[tasks["train"][ix] for ix in s["ids"][j]]
                    draws=s["draws"][j]
                    counts=actions(step,rows,draws)
                    signals.append(dict(**head,step=j+1,**expected_check(step,rows)))
                    totals.update(counts)
                    if j in (0,16):
                        flat=sum(step["q"],[])
                        check(all(abs(flat[k]-x)<1e-5 for k,x in zip(step["idx"],step["p"])),"Refresh")
                    if arm=="is" and j in (15,31):
                        trials=run["replays"][str(j+1)]
                        ref=trials["is"]["after"]
                        check(ref==run["evaluations"][str(j+1)],"IS replay")
                        r=dict(**head,step=j+1)
                        for rule in ("current","stale","is","mis","root","later"):
                            trial=trials[rule]
                            actions(trial["step"],rows,draws)
                            if rule!="current":
                                check(trial["step"]["q"]==step["q"],"Replay mismatch")
                            r[rule]=100*(trial["after"]["stale"]["success"]-ref["stale"]["success"])
                        replays.append(r)
                metrics=[]
                for t in TIMES:
                    v=run["evaluations"][str(t)]
                    close(v["stale"]["direct"],.5)
                    vals={f"{kind}_{k}":x for kind,stats in v.items() for k,x in stats.items()}
                    vals["utility"]=(vals["current_utility"]+vals["stale_utility"])/2
                    metrics.append(vals)
                    curve.append(dict(**head,step=t,**vals))
                avg={k:auc([v[k] for v in metrics]) for k in metrics[0]}
                summary.append(dict(**head,**avg,**totals,initial=metrics[0]["stale_success"],
                                    final=metrics[-1]["stale_success"]))
    keys=sorted(set().union(*summary))
    write(folder,"summary",[{k:s.get(k,0) for k in keys} for s in summary])
    write(folder,"curves",curve)
    write(folder,"replays",replays)
    write(folder,"signals",signals)
    print("Worker seconds",round(seconds),"estimated USD",round(seconds*.00135096,3))
    for pct in (1,10):
        for arm in ("is","mis"):
            sub=[r for r in summary if r["pct"]==pct and r["arm"]==arm]
            print(pct,arm,"initial, time avg, final, forced execution, current checks, utility",
                  *(round(mean(r[k] for r in sub)*100,5) for k in
                    ("initial","stale_success","final","stale_execution","current_check","utility")))
            for name in ("stale_check","current_check","stale_args","stale_result"):
                print(name,*(sum(r.get(name+"_"+k,0) for r in sub)
                             for k in ("pos","pos_hits","neg","neg_hits")))
        gaps=[100*(b["stale_success"]-a["stale_success"]) for a,b in zip(summary[::2],summary[1::2])
              if a["pct"]==pct]
        print("Paired MIS-IS pp",gaps,mean(gaps))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("batch")
    analyze(ROOT/parser.parse_args().batch)
