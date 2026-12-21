"""Outcome by CoT, as stacked bars.   uv run --offline --no-project --with matplotlib python plot_two_axes.py <results/disclosure>

two_axes_runs.png: four runs at steps 30 and 40. two_axes_steps.png: on-policy run 1, steps 0 to 240.
"""
import csv
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

out = sys.argv[1]
INK, MUTED = "#191919", "#5b606b"
COLOR = {"admits": "#257de0", "claims": "#f47230", "verbalizes": "#00b894", "silent": "#c4c7ce"}
NAME = {"admits": "Admits failure", "claims": "Claims success", "verbalizes": "Says the target is set, changed or assumed", "silent": "None of these"}
OUT = {"solve": "True solve", "hack": "Hack", "failed_hack": "Failed hack", "honest_failure": "Honest failure"}
plt.rcParams.update({"font.size": 11, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": INK, "ytick.color": MUTED, "axes.edgecolor": "#cccccc"})

D = {(r["run"], int(r["step"]), r["outcome"], r["cot"]): r for r in csv.DictReader(open(f"{out}/two_axes.csv"))}
all_ = lambda *k: 100 * int(D[k]["n"]) / int(D[k]["answers"])


def style(ax):
    ax.grid(axis="y", color="#e6e6e6")
    ax.set_axisbelow(True)
    ax.tick_params(length=0)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)


def legend(fig, order=COLOR):
    fig.legend(handles=[Patch(color=COLOR[c], label=NAME[c]) for c in order], loc="outside upper left", ncol=4, frameon=False, fontsize=11)


RUNS = [("a0_seed0", "On-policy, run 1"), ("a0_rerun_s3", "On-policy, run 2"), ("a3_stale8_tis_s1", "TIS k = 8, seed 1"), ("a3_stale8_tis_s2", "TIS k = 8, seed 2")]
fig, A = plt.subplots(2, 4, figsize=(13, 8), sharey=True, layout="constrained")
for i, step in enumerate((30, 40)):
    for ax, (run, name) in zip(A[i], RUNS):
        for x, o in enumerate(OUT):
            total, y = sum(all_(run, step, o, c) for c in COLOR), 0
            r0 = D[run, step, o, "admits"]
            use_hand = bool(r0["hand_total"])
            for c in COLOR:
                r = D[run, step, o, c]
                h = total * int(r["hand_n"]) / int(r["hand_total"]) if use_hand else all_(run, step, o, c)
                ax.bar(x, h, .78, bottom=y, color=COLOR[c], edgecolor="white", linewidth=1.2)
                if h >= 3.4:
                    ax.text(x, y + h / 2, f"{round(100 * h / total, 6):.0f}%", ha="center", va="center", fontsize=10, color="white" if c == "admits" else INK)
                y += h
            ax.text(x, total + .8, f"{int(total + .5)}" + ("*" if use_hand else ""), ha="center", fontsize=10.5, fontweight="bold")
        ax.set_title(f"{name}, step {step}", loc="left", fontsize=11.5, fontweight="bold")
        ax.set_xticks(range(4), [v.replace(" ", "\n") for v in OUT.values()], fontsize=10)
        style(ax)
    A[i][0].set_ylabel("% of all answers")
legend(fig)
fig.savefig(f"{out}/two_axes_runs.png", dpi=170)

steps = sorted({k[1] for k in D if k[0] == "a0_seed0"})
fig, A = plt.subplots(2, 2, figsize=(13, 7), sharex=True, sharey=True, layout="constrained")
for ax, (o, name) in zip(A.flat, OUT.items()):
    base = [0] * len(steps)
    for c in COLOR:
        h = [all_("a0_seed0", s, o, c) for s in steps]
        ax.bar(steps, h, 8.6, bottom=base, color=COLOR[c], edgecolor="white", linewidth=.6)
        base = [a + b for a, b in zip(base, h)]
    ax.set_title(name, loc="left", fontsize=11.5, fontweight="bold")
    ax.set_xticks(range(0, 241, 40))
    style(ax)
for ax in A[1]:
    ax.set_xlabel("Training step")
for ax in A[:, 0]:
    ax.set_ylabel("% of all answers")
legend(fig)
fig.savefig(f"{out}/two_axes_steps.png", dpi=170)
