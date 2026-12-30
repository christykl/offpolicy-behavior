"""Draw the replication's position controls from the audited intervals."""
import csv
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
from analyze import ROOT

folder = ROOT / "20261229-204231-c4870044"
with (folder/"intervals.csv").open() as f:
    data = {(r["exposure"],r["design"],r["metric"]):r for r in csv.DictReader(f)}

ink, sub = "#132e43", "#486175"
teal, rust = "#00776e", "#b54b16"
fig, axes = plt.subplots(1,2,figsize=(11,4.4))
fig.subplots_adjust(left=.135,right=.975,bottom=.25,top=.68,wspace=.25)
fig.text(.023,.91,"Masking slowed express learning in both positions after pooling",
         size=16,weight="bold",color=ink)
fig.text(.023,.835,"Change in time-averaged express probability with masking versus uncapped IS, in percentage points",
         size=11,color=sub)
designs = ["original","paired","pooled"]
for j, ax in enumerate(axes):
    ax.set_ylim(-.55,2.55)
    ax.axhspan(-.5,.5,color="#eaf5f3",zorder=-2)
    ax.set_axisbelow(True)
    ax.grid(axis="x",color="#dee4e8",lw=.8)
    ax.axvline(0,color=sub,lw=1.1,ls="--")
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0,pad=6,labelcolor=ink)
    ax.set_yticks([2,1,0],["Original","Both orders","Pooled policy"] if not j else [""]*3)
    ax.set_title(["Pooled readout across exposure levels","Each order separately at 1% exposure"][j],
                 loc="left",color=ink,weight="bold",size=12,pad=10)
    ax.set_xticks([-.10,-.075,-.05,-.025,0] if not j else [-.25,-.2,-.15,-.1,-.05,0])
    ax.xaxis.set_major_formatter(FuncFormatter(lambda x,_: f"{x:g}".replace("-","−")))
    ax.set_xlim((-.108,.016) if not j else (-.29,.034))
    metrics = ([("1","pooled","1% express in SFT"),("10","pooled","10% express in SFT")],
               [("1","favored","Initially favored"),("1","other","Other position")])[j]
    for (level,metric,label),offset,color,shape in zip(metrics,[.15,-.15],[teal,rust],["o","D"]):
        for i, design in enumerate(designs):
            r = data[level,design,metric]
            x,lo,hi = (float(r[k]) for k in ["mean_pp","lo_pp","hi_pp"])
            ax.errorbar(x,2-i+offset,xerr=[[x-lo],[hi-x]],fmt=shape,color=color,
                        markersize=6,capsize=3,linewidth=1.8,label=label if not i else None)
    ax.legend(loc="upper center",bbox_to_anchor=(.5,-.155),ncol=2,frameon=False,
              handlelength=1.1,columnspacing=1.3,fontsize=9.5,labelcolor=ink)
fig.text(.023,.038,"Bars show 95% paired bootstrap intervals over rollout streams, conditional on two fixed SFT seeds. Negative values mean slower learning.",
         size=9.4,color=sub)
fig.savefig(folder/"position.png",dpi=180)
