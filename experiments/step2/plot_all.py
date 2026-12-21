"""Every step 2 and step 3 run against on-policy: uncorrected runs on the left, corrected runs on the right.

    python plot_all.py <dir with <run>/metrics.jsonl> <out dir>
"""
import collections
import sys

import plot_runs as p

GREY = "#a0a0a0"
ARMS = {  # arm: (label, colour, runs by seed)
    "on": ("on-policy", p.BLUE, ("a0_seed0", "a0_rerun_s3")),
    "noise": ("noise σ = 0.05", p.ORANGE, ("a1_noise005_s1", "a1_noise005_s2")),
    "k16": ("stale k = 16", p.AQUA, ("a2_stale16_s1", "a2_stale16_s2")),
    "k8": ("stale k = 8", p.INK, ("a3_stale8_none_s1", "a3_stale8_none_s2")),
    "k16tis": ("stale k = 16 + TIS", p.AQUA, ("a3_stale16_tis_s1", "a3_stale16_tis_s2")),
    "k16mis": ("stale k = 16 + MIS", GREY, ("a3_stale16_mis_s1", "a3_stale16_mis_s2")),
    "k8tis": ("stale k = 8 + TIS", p.INK, ("a3_stale8_tis_s1", "a3_stale8_tis_s2"))}
SIDES = [("no correction", ("on", "noise", "k16", "k8")), ("with correction", ("on", "k16tis", "k16mis", "k8tis"))]
PANELS = [x for x in p.PANELS if x[3]]
MAIN = [PANELS[i] for i in (0, 2, 1, 6, 5, 4)]
p.SYNCS = []


def side(arms):
    return {r: (f"{ARMS[a][0]}, {'run' if a == 'on' else 'seed'} {i + 1}", ARMS[a][1], ls)
            for a in arms for i, (r, ls) in enumerate(zip(ARMS[a][2], ("-", "--")))}


def row(axes, data, title, *a):
    for ax, (name, arms) in zip(axes, SIDES):
        p.RUNS = side(arms)
        p.draw(ax, data, f"{title}: {name}", *a)
    if a[2] != "pct":
        lo, hi = min(x.get_ylim()[0] for x in axes), max(x.get_ylim()[1] for x in axes)
        for ax in axes:
            ax.set_ylim(lo, hi)


def finish(fig, axes, path, dpi):
    for ax, (_, arms) in zip(axes, SIDES):
        h = [p.plt.Line2D([], [], color=c, ls=ls, lw=2, label=l) for l, c, ls in side(arms).values()]
        ax.legend(handles=h, loc="lower left", bbox_to_anchor=(0, 1.1), ncol=2, frameon=False, fontsize=8.5, handlelength=3)
    fig.supxlabel("All runs start from step 20 of on-policy run 1. The end dot is a run's last logged step; the k = 8 + TIS runs and\non-policy run 2 were set to end at step 60, on-policy run 1 went on past it, and the other runs stopped early after collapsing.",
                  fontsize=8, color=p.MUTED, x=.01, ha="left")
    fig.savefig(path, dpi=dpi)
    p.plt.close(fig)


def main(root, out):
    p.RUNS = {r: None for _, _, runs in ARMS.values() for r in runs}
    data = p.load(root)
    for name, *a in PANELS:
        fig, axes = p.plt.subplots(1, 2, figsize=(13, 5.4), layout="constrained")
        row(axes, data, *a)
        finish(fig, axes, f"{out}/{name}.png", 170)
    fig, axes = p.plt.subplots(len(MAIN), 2, figsize=(14, 4 * len(MAIN) + 1), layout="constrained")
    for ax, (_, *a) in zip(axes, MAIN):
        row(ax, data, *a)
    finish(fig, axes[0], f"{out}/overview_all.png", 130)


if __name__ == "__main__":
    main(*sys.argv[1:3])
