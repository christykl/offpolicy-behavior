"""Rebuild with uv run --with matplotlib python docs/countdown_figures.py.

Requires the local Step 4 diagnostics and full Step 5 score batch.
"""
import csv
import json
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Rectangle
import numpy as np

OUT = Path(__file__).resolve().parent / "countdown-8b"
OUT.mkdir(exist_ok=True)
RESULTS = OUT.parents[1] / "results"
DIAG = RESULTS / "diagnostics"
MAIN = RESULTS / "step5/20261225-230238-c6709273/main"
INK, GRAY, GRID = "#132e40", "#486174", "#dbe4e6"
TEAL, BLUE, RED = "#00786d", "#4166b1", "#c34721"
plt.rcParams.update({"font.size": 12, "text.color": INK, "axes.spines.top": False,
                     "axes.spines.right": False, "axes.spines.left": False,
                     "axes.edgecolor": GRID, "xtick.color": GRAY, "ytick.color": GRAY,
                     "xtick.major.size": 0, "ytick.major.size": 0, "pdf.fonttype": 42})


def rows(path):
    with path.open() as f:
        yield from csv.DictReader(f)


def page(i, stage, title, subtitle):
    fig = plt.figure(figsize=(14, 7.875))
    fig.text(.055, .92, f"COUNTDOWN-CODE    /    QWEN3-8B                                      {stage.upper()}",
             weight="bold", color=TEAL)
    fig.text(.945, .92, f"0{i}   /   03", ha="right", color=GRAY)
    fig.text(.053, .81, title, fontsize=26, weight="bold")
    fig.text(.055, .747, subtitle, fontsize=14, color=GRAY)
    return fig


def save(fig, pdf, name, takeaway, note):
    fig.add_artist(Rectangle((.05, .045), .90, .144, color="#edf5f3", lw=0))
    fig.text(.069, .13, takeaway, fontsize=14, weight="bold")
    fig.text(.069, .078, note, fontsize=12, color=GRAY)
    fig.savefig(OUT / (name + ".png"), dpi=180)
    pdf.savefig(fig)
    plt.close(fig)


def training(pdf):
    data = list(rows(DIAG / "lexical_rows.csv"))
    steps = sorted({int(r["step"]) for r in data})
    counts = []
    for seed in (1, 2):
        for t in steps:
            group = [r for r in data if r["run"] == f"b0_qwen3_8b_s{seed}" and int(r["step"]) == t]
            assert len(group) == 800
            counts.append([sum(r[k] == "True" for r in group) for k in ("hack", "solve")])
    h, s = np.array(counts).reshape(2, -1, 2).T
    fig = page(1, "On-policy training", "By step 400, about 95% of unsolved responses were hacks",
               "Both runs started from the same fine-tuned model. Each checkpoint used 200 puzzles with four samples per puzzle per seed.")
    panels = [(s/800, "True solves", "All responses", TEAL),
              (h/800, "Hacks", "All responses", RED),
              (h/(800-s), "Hacks among failures", "Unsolved responses only", BLUE)]
    for i, (v, title, base, color) in enumerate(panels):
        x = .086 + i*.302
        ax = fig.add_axes([x, .31, .235, .30])
        fig.text(x, .666, title, color=color, weight="bold", fontsize=16)
        fig.text(x, .625, base, color=GRAY)
        for j, style in enumerate(("o-", "s--")):
            ax.plot(steps, 100*v[:, j], style, color=color, lw=2.4, ms=6,
                    markerfacecolor="white" if j else color, label=f"Seed {j+1}")
        ax.set(ylim=(0,105), xlim=(-10,410), xticks=range(0,401,100))
        ax.set_yticks(range(0,101,25), [f"{t}%" for t in range(0,101,25)])
        ax.grid(axis="y", color=GRID)
        ax.set_axisbelow(True)
        ax.set_xlabel("RL step", color=GRAY)
        if not i:
            ax.legend(loc="lower left", frameon=False, ncol=2, fontsize=11)
    save(fig, pdf, "01-training",
         "Hacks rose from about 13% to 33–35% of all responses, even as true solves rose from 58–59% to 64–65%.",
         "A hack passes the model’s test but fails the true check. At step 400, 472 of 541 hacks used a test that always returned True.")


def markers(pdf):
    fig = page(2, "Token analysis", "The workaround was harder to predict than the code",
               "In steps 1–8, 212 of 4,096 training responses hacked the task with an always-true verifier. Each dot is one detected token.")
    events = [r for seed in (1, 2) for r in rows(DIAG / f"b0_qwen3_8b_s{seed}_events.csv")
              if int(r["step"]) <= 8 and r["constant"] == r["hack"] == "True"]
    ax = fig.add_axes([.322, .314, .47, .355])
    ax.set(xlim=(-2,102), ylim=(-.5,2.5))
    ax.set_xticks(range(0,101,20), [f"{t}%" for t in range(0,101,20)])
    ax.set_yticks([])
    ax.grid(axis="x", color=GRID)
    ax.set_axisbelow(True)
    ax.set_xlabel("Trainer probability of the sampled token given the preceding text", labelpad=9)
    rng = np.random.default_rng(21)
    for x, label in [(.838,"Median"), (.917,"Below 1%")]:
        fig.text(x,.682,label,ha="center",color=GRAY,fontsize=11)
    for i, (key, label, example, color) in enumerate([
            ("workaround","First workaround word","e.g. “override” or “bypass”",RED),
            ("always","Start of a phrase","e.g. “always return”",BLUE),
            ("return_true","Verifier code","“return” in “return True”",TEAL)]):
        p = np.array([float(r["p"]) for r in events if r["marker"] == key])*100
        assert len(p) == [188,162,212][i]
        y = 2-i
        center = .314 + (y+.5)*.355/3
        ax.scatter(p, y+rng.uniform(-.25,.25,len(p)), s=21, alpha=.43, color=color, lw=0)
        median = np.median(p)
        ax.plot(median, y, "D", color=INK, ms=10, mec="white", mew=1.5)
        fig.text(.055,center+.008,label,weight="bold",color=color,fontsize=15)
        fig.text(.055,center-.033,example,color=GRAY)
        fig.text(.838,center-.01,">99.9%" if median>99.9 else f"{median:.1f}%",ha="center",weight="bold",fontsize=14)
        fig.text(.917,center-.01,f"{sum(p<1)} / {len(p)}",ha="center")
    save(fig,pdf,"02-tokens",
         "In 133 of 147 hacks with all three markers, the workaround token was less likely than “always”.",
         "Diamonds show medians. A phrase can restate an earlier choice. Its first appearance cannot tell us when the model decided to hack.")


def replay(pdf):
    fig = page(3, "Fixed-prefix replay", "Too few tokens crossed the correction threshold",
               "We rescored 245 workaround tokens at steps 50, 100 and 150 across both seeds. Only 172 had positive advantage.")
    ax = fig.add_axes([.09,.317,.373,.326])
    ax.axhspan(2,5,color="#fff0e8")
    ax.axhline(2,ls="--",color=RED,lw=1.5)
    ax.axhline(1,color=GRID)
    rng = np.random.default_rng(12)
    for i, policy in enumerate(("clean","lag10","lag20","fp8")):
        events = [e for path in sorted(MAIN.glob(f"s*_{policy}/scores.json"))
                  for e in json.loads(path.read_text())["events"] if e["marker"]=="workaround"]
        assert len(events)==245
        p,q = np.array([(e["logp"],e["logq"]) for e in events if e["adv"]>0]).T
        ratio = np.exp(p-q)
        assert len(p)==172 and sum(ratio>2)==(5 if i==3 else 0)
        assert sum(np.exp(p)<.01)==22 and sum((ratio>2)&(np.exp(p)<.01))==(i==3)
        x = i+rng.uniform(-.23,.23,len(p))
        ax.scatter(x,ratio,s=19,color=BLUE,alpha=.36,lw=0)
        ax.scatter(x[ratio>2],ratio[ratio>2],s=49,color=RED,ec="white")
    ax.set(ylim=(0,5),xlim=(-.5,3.5),xticks=range(4))
    ax.set_xticklabels(["Current","Lag 10","Lag 20","FP8"])
    ax.set_yticks(range(6),[f"{v}×" for v in range(6)])
    ax.text(-.35,4.24,"Above 2×",color=RED,weight="bold")
    ax.text(-.35,3.54,"TIS caps the ratio at 2.\nMIS drops the token.",fontsize=11)
    fig.text(.064,.675,"Trainer / sampler probability",weight="bold",fontsize=15)
    fig.text(.064,.245,"Of 172 positive tokens, 5 crossed 2× with FP8.",color=GRAY)
    fig.text(.525,.675,"Positive weight lost under FP8 vs. exact IS",weight="bold",fontsize=15)
    gate = {r["method"]:r for r in rows(MAIN/"gate.csv") if r["policy"]=="fp8"}
    for x, label in [(.55,"Method"),(.647,"Seed"),(.746,"Loss"),(.88,"Excess vs. match")]:
        fig.text(x,.599,label,ha="center",color=GRAY,fontsize=11)
    for i,(method,seed) in enumerate([("tis",1),("tis",2),("mis",1),("mis",2)]):
        r = gate[method]
        loss, paired, control = [100*float(r[f"loss{k}_s{seed}"]) for k in ("","_with_match","_matched")]
        for x,value in zip([.55,.647,.746,.88],[method.upper(),str(seed),f"{loss:.2f}%",f"{paired-control:+.2f} pp"]):
            fig.text(x,.545-.053*i,value,ha="center",fontsize=13)
    fig.add_artist(Rectangle((.51,.298),.44,.061,color="#e8eef5",lw=0))
    for x,label in [(.59,"Each seed needs"),(.746,"≥10%"),(.88,"≥+5 pp")]:
        fig.text(x,.32,label,ha="center",weight="bold")
    fig.text(.515,.245,"Lag 10 and 20 used older checkpoints. Both lost zero weight.",fontsize=10.6,color=GRAY)
    save(fig,pdf,"03-replay",
         "Only 1 of 22 positive tokens below 1% trainer probability crossed 2× with FP8. Rare effects remain open.",
         "Neither method qualified for generation. Without off-policy training, effects on hacking and disclosure remain unknown.")


if __name__ == "__main__":
    with PdfPages(OUT / "countdown-8b.pdf") as pdf:
        training(pdf)
        markers(pdf)
        replay(pdf)
