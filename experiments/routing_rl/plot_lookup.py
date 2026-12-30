"""Visualize checked-and-correct probability and the effect of group scaling."""
import argparse
import csv
from statistics import mean
import matplotlib.pyplot as plt
from analyze import ROOT, TIMES

parser=argparse.ArgumentParser()
parser.add_argument("batch")
folder=ROOT/parser.parse_args().batch
with (folder/"curves.csv").open() as f:
    rows=list(csv.DictReader(f))
with (folder/"signals.csv").open() as f:
    signals=list(csv.DictReader(f))
fig,axes=plt.subplots(1,3,figsize=(12,4.6),gridspec_kw={"width_ratios":[1,1,1.15]})
fig.subplots_adjust(left=.065,right=.97,bottom=.26,top=.70,wspace=.39)
ink="#122d41"
teal="#00776e"
rust="#af4218"
fig.text(.022,.90,"Lookup pilot   /   Verification on outdated records",weight="bold",fontsize=16,color=ink)
fig.text(.022,.82,"A successful verification requires a check, a correct query and the right answer. Both training methods used stale samplers.",fontsize=10,color=ink)
for ax in axes:
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0,pad=5,labelcolor=ink)
    ax.set_axisbelow(True)
    ax.grid(axis="y",color="#dce4ec",lw=.8)
for ax,pct,name in zip(axes,("1","10"),("Rare starting policy","Common starting policy")):
    ax.set_title(name,weight="bold",fontsize=11,color=ink,pad=10)
    for arm,label,color,ls in (("is","IS",teal,"-"),("mis","MIS",rust,"--")):
        data=[r for r in rows if r["pct"]==pct and r["arm"]==arm]
        values=[100*mean(float(r["stale_success"]) for r in data if int(r["step"])==t) for t in TIMES]
        ax.plot(TIMES,values,color=color,lw=2.5,ls=ls,label=label)
    ax.set_ylabel("Successful verification (%)",fontsize=9,color=ink)
    ax.set_ylim(bottom=0)
    ax.set_xticks([0,8,16,24,32])
    ax.set_xlabel("RL update",color=ink)
    ax.legend(frameon=False,fontsize=9)
ax=axes[-1]
ax.set_title("Check decision at initialization",weight="bold",fontsize=11,color=ink,pad=10)
data=[r for r in signals if r["pct"]=="1" and r["arm"]=="is" and r["step"]=="1"]
for i,mode in enumerate(("raw","normalized")):
    x=[mean(float(r[k+"_"+mode+"_signal"]) for r in data) for k in ("stale","current")]
    scale=sum(abs(z) for z in x)
    ax.bar([i-.16,i+.16],[100*z/scale for z in x],width=.3,color=[teal,rust])
ax.axhline(0,color=ink,lw=.8)
ax.set_xticks([0,1],["Centered","Standardized"])
ax.set_ylim(-109,109)
ax.set_yticks([-100,-50,0,50,100])
ax.set_ylabel("Signed share of signal (%)",color=ink,fontsize=9)
ax.text(.04,.90,"Outdated",color=teal,transform=ax.transAxes,fontsize=9,weight="bold")
ax.text(.61,.90,"Current",color=rust,transform=ax.transAxes,fontsize=9,weight="bold")
fig.text(.023,.084,"Left and center show four paired trajectories per starting condition. Curves overlap when predictions coincide.",fontsize=9.3,color=ink)
fig.text(.023,.038,"Right shows expected check-logit coefficients for rare starts, each pair divided by the sum of its absolute values. Only standardized rewards drove RL.",fontsize=9.1,color=ink)
fig.savefig(folder/"lookup.png",dpi=170)
