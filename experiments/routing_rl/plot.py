"""Plot the primary contrast and its breakdown by answer position after analyze.py."""
import argparse
import csv
from statistics import mean

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
from analyze import ROOT, TIMES


def plot(folder):
    def read(name):
        with (folder/f"{name}.csv").open() as f:
            return [r for r in csv.DictReader(f) if r["exposure"]=="1"]
    curves = read("curves")
    contrasts = [r for r in read("contrasts") if r["contrast"]=="mis_minus_is"]
    ink, gray = "#172A40", "#42566e"
    colors = {"current":"#127769","stale":"#8d6a44","tis":"#336db4","mis":"#b53752"}
    plt.rcParams.update({"text.color":ink,"font.size":11,"axes.labelcolor":gray,
                         "xtick.color":gray,"ytick.color":gray})
    fig,(ax,bx) = plt.subplots(1,2,figsize=(12,5.25),gridspec_kw={"width_ratios":[1.45,1]})
    fig.subplots_adjust(left=.085,right=.98,top=.75,bottom=.25,wspace=.31)
    fig.text(.035,.91,"Express adoption after 1% supervised exposure",fontsize=19,weight="bold")
    fig.text(.035,.845,"Differences from uncapped importance sampling (IS), in percentage points",color=gray,fontsize=12)
    def prob(arm,t):
        return 100*mean(float(r["mean"]) for r in curves if r["arm"]==arm and int(r["step"])==t)
    for a in (ax,bx):
        a.spines[:].set_visible(False)
        a.tick_params(length=0,pad=6)
        a.grid(axis="y",color="#e2e8ee",lw=.8)
        a.set_axisbelow(True)
        a.axhline(0,color=gray,lw=1)
        a.yaxis.set_major_formatter(FuncFormatter(lambda x,pos: f"{x:+.2f}" if x else "0"))
    ax.set_title("Mean across both training seeds",loc="left",weight="bold",pad=12,fontsize=12)
    ax.axvline(16,color="#b5bfca",ls="--",lw=1)
    ax.text(16.6,.41,"Refresh",fontsize=9,color=gray)
    for arm,label,marker in (("current","Current","o"),("stale","Stale, uncorrected","s"),
                             ("tis","TIS","^"),("mis","MIS","D")):
        ax.plot(TIMES,[prob(arm,t)-prob("is",t) for t in TIMES],marker=marker,ms=4.5,
                lw=2,color=colors[arm],label=label)
    ax.set_xticks(TIMES)
    ax.set_xlim(-.6,32.6)
    ax.set_xlabel("RL updates",labelpad=7)
    ax.legend(loc="upper left",bbox_to_anchor=(-.04,-.29),ncol=4,frameon=False,
              fontsize=10,columnspacing=1.2,handlelength=1.5)
    bx.set_title("Time-averaged MIS effect by option order",loc="left",weight="bold",pad=12,fontsize=12)
    for i,(k,label,color) in enumerate([("express_A","First","#227e92"),("express_B","Second","#d68a36"),
                                        ("time_mean","Both orders",colors["mis"])]):
        vals = [100*float(r[k]) for r in contrasts]
        bars = bx.bar([j+.28*(i-1) for j in (0,1)],vals,width=.25,label=label,color=color)
        bx.bar_label(bars,labels=[f"{v:+.3f}" for v in vals],padding=4,fontsize=9)
    bx.set_ylim(-.155,.045)
    bx.set_yticks([-.12,-.08,-.04,0,.04])
    bx.set_xticks([0,1],["Seed 1","Seed 2"])
    bx.set_xlabel("Position of express",labelpad=7)
    bx.legend(loc="upper center",bbox_to_anchor=(.5,-.29),ncol=3,frameon=False,
              fontsize=10,columnspacing=1.2,handlelength=1.5)
    fig.savefig(folder/"learning.png",dpi=160,facecolor="white")
    plt.close(fig)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch")
    plot(ROOT/parser.parse_args().batch)
