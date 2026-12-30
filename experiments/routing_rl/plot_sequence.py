"""Paired learning gaps for the routing sequence, in percentage points."""
import argparse
import csv
from matplotlib import pyplot as plt
from matplotlib.ticker import FuncFormatter
import numpy as np

from sequence_analysis import ROOT,interval


def rows(batch):
    with (ROOT/batch/"pairs.csv").open() as f:
        return list(csv.DictReader(f))


def contrast(values,a,b="is"):
    return interval([float(r[a])-float(r[b]) for r in values])


def panel(ax,entries):
    for j,(name,values,color) in enumerate(entries):
        y=len(entries)-1-j
        m,lo,hi=values[:3]
        ax.errorbar(m,y,xerr=[[m-lo],[hi-m]],color=color,fmt="o",lw=2,ms=7,capsize=4)
        ax.text(1.03,y,f"{m:+.3f}".replace("-","−"),va="center",ha="left",
                transform=ax.get_yaxis_transform(),size=10,weight="bold",color=color)
    ax.set_ylim(-.6,len(entries)-.4)
    ax.set_yticks(range(len(entries)),[e[0] for e in entries[::-1]])
    ax.axvline(0,color="#637888",ls="--",lw=1.1)
    ax.tick_params(length=0,pad=7,labelcolor="#213a4a")
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x,_: f"{x:g}".replace("-","−")))
    ax.grid(axis="x",color="#dce4ec",lw=.7)
    ax.set_axisbelow(True)
    ax.spines[:].set_visible(False)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("restore")
    parser.add_argument("online")
    args=parser.parse_args()
    restore,online=rows(args.restore),rows(args.online)
    ink,teal,rust="#142e41","#00776e","#af4218"
    fig,axes=plt.subplots(1,2,figsize=(12,4.7),sharex=True)
    fig.subplots_adjust(left=.19,right=.915,bottom=.245,top=.69,wspace=.81)
    fig.text(.025,.90,"How masking changed the speed of learning express",size=17,color=ink,weight="bold")
    fig.text(.025,.823,"Time-averaged probability relative to uncapped IS, in percentage points. Negative values mean slower adoption.",
             size=11,color=ink)
    for i,label in enumerate(("Which draws were masked at 1%?","Did FP8 change the masking effect?")):
        axes[i].set_title(label,loc="center",pad=13,weight="bold",size=11,color=ink)
    panel(axes[0],[("Full masking",contrast(restore,"mis"),rust),
                   ("Lone express only",contrast(restore,"only"),rust),
                   ("Lone express restored",contrast(restore,"rescue"),teal)])
    entries=[]
    for p in ("1","10"):
        for sampler in ("bf16","fp8"):
            cell=[r for r in online if (r["pct"],r["period"],r["sampler"])==(p,"16",sampler)]
            assert len(cell)==16
            entries.append((p+"%  ·  "+sampler.upper(),contrast(cell,"mis"),rust if sampler=="bf16" else teal))
    panel(axes[1],entries)
    axes[0].set_xlim(right=max(.012,axes[0].get_xlim()[1]))
    fig.text(.025,.092,"Both experiments refreshed the sampler every 16 updates. The two panels use different rollout streams.",size=10,color=ink)
    fig.text(.025,.043,"Bars show 95% paired bootstrap intervals over 16 streams, conditional on two SFT seeds. Percentages denote express demonstrations.",size=9.5,color=ink)
    fig.savefig(ROOT/args.online/"sequence.png",dpi=175)
