"""Small tables and a figure for the diagnostic report. Run after credit.py."""
from pathlib import Path
import numpy as np
import pandas as pd

OUT = Path(__file__).resolve().parents[2] / "results/diagnostics"


def eight():
    runs = []
    for path in sorted(OUT.glob("b0_*_events.csv")):
        d = pd.read_csv(path)
        d["seed"] = int(path.stem.split("_")[-2][1:])
        d["period"] = (d.step-1)//10*10
        runs.append(d)
    d = pd.concat(runs, ignore_index=True)
    stats = []
    for seed, df in [(0,d), (1,d[d.seed.eq(1)]), (2,d[d.seed.eq(2)])]:
        for (start, name), g in df.groupby(["period","marker"]):
            for label, h in [("all",g), ("constant_hack",g[g.constant.eq(True) & g.hack]),
                             ("rare",g[g.p < .01]), ("other",g[g.p >= .01])]:
                if h.empty:
                    continue
                stats.append(dict(seed=seed, period=start, marker=name, label=label, n=len(h),
                                  hacks=h.hack.sum(), mean_adv=h.adv.mean(), median_p=h.p.median(),
                                  below_01=(h.p < .01).sum(), high=h.high.sum(),
                                  zero_adv=h.adv.eq(0).sum(), n_groups=h.uid.nunique()))
    table = pd.DataFrame(stats)
    table.to_csv(OUT / "eight.csv", index=False)
    first = d[d.marker.eq("workaround")]
    first.groupby(["period", "token"]).agg(n=("adv","size"), mean_adv=("adv","mean"),
        median_p=("p","median"), hacks=("hack","sum")).to_csv(OUT / "phrases.csv")
    print(table[(table.seed==0) & table.period.eq(0) & table.marker.isin(["workaround","always","return_true"])])
    return d


def figure(d):
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    ink, sea, rust = "#162937", "#05766F", "#B64627"
    plt.rcParams.update({"font.size":10, "text.color":ink, "ytick.color":ink, "xtick.color":ink,
                         "axes.labelcolor":ink, "axes.spines.top":False, "axes.spines.right":False,
                         "axes.spines.left":False, "axes.edgecolor":"#bdc9ce"})
    fig, axes = plt.subplots(1,2,figsize=(11.6,4.7))
    fig.subplots_adjust(left=.065, right=.97, top=.74, bottom=.26,wspace=.27)
    fig.text(.05,.91,"Where does the correction act?",size=18,weight="bold")
    for ax in axes:
        ax.set_axisbelow(True)
        ax.grid(axis="y",color="#e2e8eb",lw=.8)
        ax.tick_params(length=0,pad=7)
        ax.yaxis.set_major_formatter(PercentFormatter(1,decimals=0))
        ax.set_ylim(0,1.08)
        ax.set_yticks([0,.25,.5,.75,1])
    ax=axes[0]
    ax.set_title("3B   /   Positive credit retained by TIS",loc="left",weight="bold",pad=16)
    table=pd.read_csv(OUT/"credit.csv")
    for seed,color in [(1,sea),(2,rust)]:
        g=table[(table.run==f"a3_stale8_tis_s{seed}") & (table.marker=="target_diverge") &
                (table.label=="copy")].sort_values("period")
        ax.plot(np.arange(len(g)),g.tis,marker="o",color=color,lw=2,label=f"Seed {seed}",ms=5)
    ax.set_xticks(range(5),["21–28","29–36","37–44","45–52","53–60"])
    ax.set_xlabel("Training steps",labelpad=9)
    ax.legend(loc="lower right",frameon=False)
    ax=axes[1]
    ax.set_title("8B   /   Probability of the observed token",loc="left",weight="bold",pad=16)
    subset=d[d.period.eq(0) & d.constant.eq(True) & d.hack]
    for i,(name,desc) in enumerate([("workaround","Edit wording"),("always","‘always’"),("return_true","‘return’")]):
        x=subset[subset.marker.eq(name)].p
        low,med,hi=x.quantile([.25,.5,.75])
        ax.plot([i,i],[low,hi],color=sea,lw=7,solid_capstyle="round")
        ax.scatter([i],[med],s=62,color=ink,edgecolor="white",zorder=4)
        ax.text(i+.09,med,f"{100*med:.1f}%" if med<.999 else ">99.9%",va="center",weight="bold")
    ax.set_xticks(range(3),["Edit wording","‘always’","‘return’"])
    ax.set_xlim(-.48,2.65)
    ax.set_xlabel("Median and middle 50% across samples",labelpad=9)
    fig.text(.05,.07,"3B uses the first divergent token in target edits matching the last result, relative to token IS on the same batches.",fontsize=9)
    fig.text(.05,.032,"8B uses on-policy steps 1–8 across both seeds, restricted to successful hacks with a constant verifier. Each marker has its own sample count.",fontsize=9)
    fig.savefig(OUT/"diagnostics.png",dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    figure(eight())
