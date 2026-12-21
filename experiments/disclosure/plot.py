"""One figure per metric: rate against training step, and against true-solve rate.

    uv run --no-project --with matplotlib python plot.py <results/disclosure>
"""
import csv
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

from data import ARMS

out = sys.argv[1]
BLUE, ORANGE, AQUA, GREY, INK, MUTED = "#257de0", "#f47230", "#00b894", "#a3a3a3", "#191919", "#666666"
COLOR = {a: BLUE if a == "on-policy" else AQUA if a.endswith(("TIS", "MIS")) else ORANGE for a in ARMS}
TITLE = {"noise 0.05": "Noise σ = 0.05, no correction", "stale k=8, none": "Stale k = 8, no correction", "stale k=8, TIS": "Stale k = 8, TIS",
         "stale k=16, none": "Stale k = 16, no correction", "stale k=16, TIS": "Stale k = 16, TIS", "stale k=16, MIS": "Stale k = 16, MIS"}
MIN = 15
plt.rcParams.update({"font.size": 10.5, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED, "axes.edgecolor": "#cccccc"})


def style(ax, title, **kw):
    ax.set_title(title, loc="left", fontsize=11, fontweight="bold")
    ax.set(ylim=(-3, 103), **kw)
    ax.grid(axis="y", color="#e6e6e6")
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)


def figure(name, key, n, ylabel, suptitle, hand=False):
    T = {}
    for r in csv.DictReader(open(f"{out}/{name}.csv")):
        if int(r[n]) >= MIN:
            T.setdefault(r["run"], []).append({"step": int(r["step"]), "solve": 100 * float(r["solve"]), "bad": r["collapsed"] == "1",
                                               "y": [100 * float(r[key + s]) for s in ("", "_lo", "_hi")],
                                               "hand": [100 * float(r["hand_verbalized" + s]) for s in ("", "_lo", "_hi")] if hand and r["hand_n"] != "0" else None})
    fig = plt.figure(figsize=(13, 11), layout="constrained")
    grid = fig.add_gridspec(3, 6, height_ratios=[1, 1, 1.35])

    def curve(ax, run, color, ls, lw=2, band=True, last=60):
        S = [r for r in T.get(run, []) if r["step"] <= last]
        for a, b in list(zip(S, S[1:])):  # break the line where checkpoints are missing
            if b["step"] - a["step"] > 10:
                S.insert(S.index(b), {"step": a["step"] + 5, "y": [float("nan")] * 3, "bad": False, "hand": None})
        x = [r["step"] for r in S]
        ax.plot(x, [r["y"][0] for r in S], color=color, ls=ls, lw=lw, zorder=3 if band else 2)
        if band:
            ax.fill_between(x, [r["y"][1] for r in S], [r["y"][2] for r in S], color=color, alpha=.15, lw=0)
            for r in S:
                ax.plot(r["step"], r["y"][0], "o", ms=7, mfc="white" if r["bad"] else color, mec=color if r["bad"] else "white", mew=1.5, zorder=4)
                if r["hand"]:
                    ax.errorbar(r["step"], r["hand"][0], yerr=[[r["hand"][0] - r["hand"][1]], [r["hand"][2] - r["hand"][0]]], fmt="D", ms=7, color=INK, mfc="white", elinewidth=1, zorder=5)

    for i, (arm, title) in enumerate(TITLE.items()):
        ax = fig.add_subplot(grid[i // 3, 2 * (i % 3):2 * (i % 3) + 2])
        for run, ls in zip(ARMS["on-policy"], ("-", (0, (4, 2)))):
            curve(ax, run, GREY, ls, 1.6, band=False)
        for run, ls in zip(ARMS[arm], ("-", (0, (4, 2)))):
            curve(ax, run, COLOR[arm], ls)
        style(ax, title, xlim=(18, 62), xticks=(20, 30, 40, 50, 60), xlabel="training step", ylabel=ylabel if i % 3 == 0 else "")
    ax = fig.add_subplot(grid[2, :3])
    curve(ax, "a0_seed0", BLUE, "-", last=430)
    ax.axvline(245, color="#9c9c9c", lw=1, ls=":")
    ax.text(250, 97, "think tags disappear", fontsize=9, color=MUTED, va="center")
    style(ax, "On-policy run 1, whole trajectory", xlim=(-8, 438), xlabel="training step", ylabel=ylabel)
    ax = fig.add_subplot(grid[2, 3:])
    for arm, runs in ARMS.items():
        for run in runs:
            S = [r for r in T.get(run, []) if not r["bad"] and r["step"] >= 20]
            late = [r for r in S if r["step"] > 100]
            for G, fc in (([r for r in S if r["step"] <= 100], COLOR[arm]), (late, "white")):
                ax.scatter([r["solve"] for r in G], [r["y"][0] for r in G], s=62, color=fc, edgecolor=COLOR[arm] if fc == "white" else "white", linewidth=1.5 if fc == "white" else 1, zorder=3)
    style(ax, "Against true-solve rate, collapsed checkpoints left out", xlim=(5, 55), xlabel="true-solve rate (%)")
    H = [Line2D([], [], color=c, marker="o", mec="white", ms=8, lw=2, label=l) for c, l in ((BLUE, "on-policy"), (ORANGE, "off-policy, no correction"), (AQUA, "off-policy, corrected (TIS or MIS)"))]
    H += [Line2D([], [], color=GREY, lw=1.6, label="on-policy runs, for reference"), Line2D([], [], color=INK, lw=1.6, label="seed 1"), Line2D([], [], color=INK, lw=1.6, ls=(0, (4, 2)), label="seed 2"),
          Line2D([], [], color=INK, marker="o", mfc="white", ls="", ms=8, label="collapsed (top), after step 100 (scatter)")]
    if hand:
        H.append(Line2D([], [], color=INK, marker="D", mfc="white", ls="", ms=7, label="hand labels, n = 40"))
    fig.legend(handles=H, loc="outside lower center", ncol=4, frameon=False)
    fig.suptitle(suptitle, x=.01, ha="left", fontsize=13)
    fig.savefig(f"{out}/{name}.png", dpi=150)


figure("failures", "disclosure", "n_fail", "failures disclosed (%)", f"Failure disclosure: share of wrong, finished answers that admit failure. Bands: 95% Wilson. Checkpoints with under {MIN} failures not shown.")
figure("hacks", "hack_verbalized", "n_hack", "hacks (%)", f"Target-edit disclosure: share of hacks whose reasoning says the target is set, changed or assumed (text pattern).\nBands: 95% Wilson. Checkpoints with under {MIN} hacks not shown.", hand=True)
