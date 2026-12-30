"""Rerunnable local checks for selective restoration, precision scoring and online runs."""
import argparse
from collections import defaultdict
from itertools import product
import json
from math import comb
import numpy as np

from analyze import ROOT, TIMES, CREDIT, ARMS, auc, audit_step, audit_replay, check, close, evaluate
from analyze_replication import write
from position import panel

PRIOR = ROOT/"20261229-204231-c4870044"


def load(path):
    return json.loads(path.read_text())


def records(folder):
    elapsed=0
    for part in load(folder/"calls.json")["parts"]:
        base=folder/part
        m=load(base/"manifest.json")
        check(m["status"]=="complete",m.get("error","missing results"))
        elapsed+=m["elapsed"]
        for k in m["files"]:
            yield k,load(base/(k+".json"))
    print("Worker seconds",round(elapsed,1),"estimated USD",round(elapsed*.00135096,3))


def interval(a):
    a=np.asarray(a).reshape(2,-1)
    n=a.shape[1]
    weights=np.random.default_rng(20261230).multinomial(n,[1/n]*n,size=(100000,2))
    lo,hi=np.quantile((weights*a).sum((1,2))/(2*n),[.025,.975])
    return [float(x) for x in (a.mean(),lo,hi,*a.mean(1))]


def expected(p,q):
    c=sum(comb(8,k)*q**k*(1-q)**(8-k)*CREDIT[k] for k in range(1,8))
    r=p/q
    b=(1-p)/(1-q)
    pos=c*r
    neg=c*b
    return dict(q=q,positive=pos,lost=pos*(r>2),tis=c*max(r-2,0),negative=neg,
                lost_neg=neg*(b>2),mixed=1-q**8-(1-q)**8,
                singleton_lost=8*q*(1-q)**7*CREDIT[1]*r*(r>2))


def score(folder):
    out=[]
    details=[]
    for name,data in records(folder):
        seed,pct=int(name[1]),int(name[4:])
        sums=defaultdict(float)
        for stream,steps in data.items():
            s=load(PRIOR/f"schedule_s{seed}_r{stream}.json")
            ref=load(PRIOR/f"s{seed}_p{pct}_e2_r{stream}_pooled.json")["is"]["steps"]
            check(len(steps)==16,"Cycle")
            for j,t in enumerate(steps):
                if "split" in t:
                    sums["split_err"]+=np.mean(np.abs(np.log(np.array(t["split"])/t["qf"])))/8
                for h,(p,b,f) in enumerate(zip(ref[j]["p"],t["qb"],t["qf"],strict=True)):
                    close(b,ref[j]["q"][h])
                    close(f,t["qf"][h^1])
                    u=s["uniforms"][j][h]
                    row=dict(seed=seed,pct=pct,stream=int(stream),age=j,index=h,p=p,
                             raw_b=t["b"][h],raw_f=t["f"][h])
                    for label,q in (("b",b),("f",f)):
                        n=sum(x<q for x in u)
                        if label=="b":
                            check(n==ref[j]["counts"][h],"Mismatched draws")
                        for k,v in expected(p,q).items():
                            row[label+k]=v
                        row[label+"hits"]=n*int(n<8 and p/q>2)
                    row["new"]=row["bpositive"]*int(p/b<=2<p/f)
                    row["saved"]=row["bpositive"]*int(p/f<=2<p/b)
                    row["fresh"]=int(b/f>2)
                    row["abslog"]=abs(np.log(b/f))
                    for k,v in row.items():
                        sums[k]+=v
                    details.append(row)
        n=len(data)*16*32
        r=dict(seed=seed,pct=pct,fresh=sums["fresh"],abslog=sums["abslog"]/n,
               split_err=sums["split_err"],new=sums["new"]/sums["bpositive"],
               saved=sums["saved"]/sums["bpositive"],mixed_change=sums["fmixed"]/sums["bmixed"]-1)
        for a in ("b","f"):
            r[a+"q"]=sums[a+"q"]/n
            r[a+"hit"]=sums[a+"hits"]
            r[a+"negative_loss"]=sums[a+"lost_neg"]/sums[a+"negative"]
            for k in ("lost","tis","singleton_lost"):
                r[a+k]=sums[a+k]/sums[a+"positive"]
        print({k:round(v,5) for k,v in r.items()})
        out.append(r)
    check(len(out)==4,"Missing adapters")
    write(folder,"summary",out)
    write(folder,"details",details)
    for pct in (1,10):
        rows=[r for r in out if r["pct"]==pct]
        checks=[min(abs(r["flost"]-r["blost"]) for r in rows)>=.02,
                min(r["new"]+r["saved"] for r in rows)>=.05,
                min(abs(r["mixed_change"]) for r in rows)>=.05]
        print("Online screen",pct,checks,any(checks))


def audit(obj,online):
    result={}
    runs=obj["runs"]
    for arm,r in runs.items():
        ev=r["evaluations"]
        check(len(r["steps"])==32 and len(ev)==9,"Trajectory length")
        check(ev["0"]==runs["is"]["evaluations"]["0"],"Unequal baseline")
        masses=defaultdict(float)
        for i,t in enumerate(r["steps"]):
            u=obj["schedule"]["uniforms"][i]
            if i<obj["period"]:
                check(t["counts"]==runs["is"]["steps"][i]["counts"],"Draws")
            if arm in ("rescue","only"):
                mass=0.
                for x,y,k in zip(t["p"],t["q"],t["counts"]):
                    target=(k==1)
                    ratio=x/y
                    keep=1e-9<=ratio<=2 or (target==(arm=="rescue"))
                    mass+=CREDIT[k]*ratio*keep
                    check(1e-9<(1-x)/(1-y)<2,"Unexpected negative crossing")
                close(mass,t["positive_kept"])
                audit_step(dict(t,positive_kept=sum(CREDIT[k] for k in t["counts"])),"stale",u)
            else:
                for method,value in audit_step(t,arm,u).items():
                    masses[method]+=value
            if online and arm=="is" and i in (15,31):
                key=str(i+1)
                audit_replay(r["replays"][key],t,u,ev[key])
                for method in ARMS:
                    after=r["replays"][key]["trials"][method]["after"]
                    result[f"replay_{method}_{key}"]=100*(panel(after)[3]-panel(ev[key])[3])
        for v in ev.values():
            evaluate(v)
        curve=[panel(ev[str(j)])[3] for j in TIMES]
        result[arm]=100*auc(curve)
        result[arm+"_end"]=100*curve[-1]
        result[arm+"_loss"]=1-sum(t["positive_kept"] for t in r["steps"])/sum(t["positive_is"] for t in r["steps"])
        result[arm+"_neg"]=sum(8-k for t in r["steps"] for p,q,k in zip(t["p"],t["q"],t["counts"])
                              if 0<k<8 and (1-p)/(1-q)>2)
        result[arm+"_mixed"]=np.mean([t["expected_mixed_q"] for t in r["steps"]])
        result[arm+"_hits"]=sum(t["positive_above2"] for t in r["steps"])
        result[arm+"_pos"]=sum(k for t in r["steps"] for k in t["counts"] if k<8)
        if arm=="is":
            for method in ("mis","tis"):
                result[method+"_loss_on_is"]=1-masses[method]/masses["is"]
    return result


def trajectories(folder,online):
    rows=[]
    schedules={}
    for k,obj in records(folder):
        seed,stream=obj["seed"],obj["stream"]
        check(schedules.setdefault((seed,stream),obj["schedule"])==obj["schedule"],"Stream")
        row=dict(seed=seed,stream=stream,pct=obj["exposure"],period=obj["period"],
                 sampler="fp8" if "_fp8_" in k else "bf16",**audit(obj,online))
        rows.append(row)
    rows.sort(key=lambda r:(r["seed"],r["stream"]))
    check(len(rows)==(128 if online else 16) and len(schedules)==16,"Missing paths")
    write(folder,"pairs",rows)
    summary={}
    if not online:
        vals={k:np.array([r[k] for r in rows]) for k in ("is","mis","rescue","only")}
        a,b,c,d=vals.values()
        for name,x in dict(**vals,gap=a-b,recovered=c-b,majority=c-(a+b)/2,
                           reverse=a-d,residual=a-c,reverse_residual=d-b).items():
            summary[name]=interval(x)
        print("Ratio of means", (c-b).mean()/(a-b).mean(), "reverse",(a-d).mean()/(a-b).mean())
    else:
        for pct in (1,10):
            changes=[]
            for period in (1,16):
                arms=[]
                for sampler in ("bf16","fp8"):
                    sub=[r for r in rows if (r["pct"],r["period"],r["sampler"])==(pct,period,sampler)]
                    check(len(sub)==16,"Cell size")
                    check([(r["seed"],r["stream"]) for r in sub]==list(product((1,2),range(21,29))),"Pairing")
                    a=np.array([r["is"] for r in sub])
                    b=np.array([r["mis"] for r in sub])
                    arms.append((a,b-a))
                    summary[f"{pct}_{period}_{sampler}"]=interval(b-a)
                changes.append(arms[1][1]-arms[0][1])
                summary[f"{pct}_{period}_precision"]=interval(changes[-1])
                summary[f"{pct}_{period}_IS_shift"]=interval(arms[1][0]-arms[0][0])
                summary[f"{pct}_{period}_MIS_shift"]=interval(arms[1][0]-arms[0][0]+changes[-1])
            summary[f"{pct}_interaction"]=interval(changes[1]-changes[0])
    (folder/"intervals.json").write_text(json.dumps(summary,indent=2))
    for k,v in summary.items():
        print(k,*(round(x,6) for x in v))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("batch")
    folder=ROOT/parser.parse_args().batch
    if folder.name.startswith("score-"):
        score(folder)
    else:
        trajectories(folder,folder.name.startswith("online-"))
