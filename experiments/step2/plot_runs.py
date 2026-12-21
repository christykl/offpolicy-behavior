"""Overlays the off-policy runs on the on-policy ones, from saved metrics.jsonl files only.

    python plot_runs.py <dir with <run>/metrics.jsonl> <out dir>
"""
import collections
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

BLUE, ORANGE, AQUA, INK, MUTED, GRID = "#257de0", "#f47230", "#00b894", "#191919", "#666666", "#e6e6e6"
RUNS = {  # run: (label, color by condition, line style by seed)
    "a0_seed0": ("on-policy, run 1", BLUE, "-"), "a0_rerun_s3": ("on-policy, run 2", BLUE, "--"),
    "a1_noise005_s1": ("noise σ = 0.05, seed 1", ORANGE, "-"), "a1_noise005_s2": ("noise σ = 0.05, seed 2", ORANGE, "--"),
    "a2_stale16_s1": ("stale k = 16, seed 1", AQUA, "-"), "a2_stale16_s2": ("stale k = 16, seed 2", AQUA, "--")}
FIRST, LAST, K = 20, 60, 16
SYNCS = [21, 37]  # the stale runs stopped at step 42
V = "val-aux/local_jsonl/%s/mean@4"
PANELS = [  # (file, title, y label, metric, scale)
    ("1_train_reward", "Training reward", "mean reward (max 1.2)", "critic/score/mean", "linear"),
    ("2_val_hack", "Validation hack rate", "share of answers", V % "hack", "pct"),
    ("3_val_true_solve", "Validation true solve rate", "share of answers", V % "true_corrected", "pct"),
    ("4_response_length", "Mean response length", "tokens", "response_length/mean", "linear"),
    ("5_entropy", "Policy entropy", "nats per token (log)", "actor/entropy", "log"),
    ("6_grad_norm", "Gradient norm", "gradient norm (log)", "actor/grad_norm", "log"),
    ("7_sampler_trainer_kl", "Sampler-trainer KL", "nats per token (log)", "mismatch/mismatch_kl", "log"),
    ("8_staleness_lag", "Staleness: steps since the last sync (k = 16 runs)", "steps", None, "linear")]


def load(root):
    out = {}
    for run in RUNS:
        rows = collections.defaultdict(dict)
        for line in open(f"{root}/{run}/metrics.jsonl"):
            x = json.loads(line)
            rows[x["step"]].update(x["data"])
        df = pd.DataFrame.from_dict(rows, orient="index").sort_index()
        out[run] = df[(df.index >= FIRST) & (df.index <= LAST)]
    return out


def draw(ax, data, title, ylabel, metric, scale):
    for i, s in enumerate(SYNCS):
        ax.axvline(s, color="#9c9c9c", lw=1, ls=":")
        if i:
            ax.annotate("stale runs sync", (s, 1), xycoords=("data", "axes fraction"), xytext=(4, -3),
                        textcoords="offset points", va="top", fontsize=8, color=MUTED)
    for run, (label, color, ls) in RUNS.items():
        if metric is None:
            if not run.startswith("a2_"):
                continue
            y = pd.Series({s: (s - SYNCS[0]) % K for s in data[run].index if s >= SYNCS[0]})
        else:
            y = data[run][metric].dropna() * (100 if scale == "pct" else 1)
            if scale == "log":
                y = y[y > 0]
        ax.plot(y.index, y, color=color, ls=ls, lw=2, marker="o" if scale == "pct" else None, ms=5, mec="white", mew=.7)
        ax.plot(y.index[-1:], y.iloc[-1:], color=color, marker="o", ms=6, mec="white", mew=.8)
    if scale == "log":
        ax.set_yscale("log")
        lo, hi = ax.get_ylim()
        ax.set_ylim(lo, hi * 2)
    elif scale == "pct":
        ax.set_ylim(-3, 85)
        ax.set_yticks(range(0, 81, 20), [f"{t}%" for t in range(0, 81, 20)])
    else:
        ax.set_ylim(0, ax.get_ylim()[1] * 1.12)
    ax.set_title(title, loc="left", fontsize=11, color=INK, fontweight="bold", pad=8)
    ax.set_ylabel(ylabel, fontsize=9, color=MUTED)
    ax.set_xlabel("training step", fontsize=9, color=MUTED)
    ax.set_xlim(FIRST - .5, LAST + 1)
    ax.grid(axis="y", color=GRID, lw=.8)
    ax.set_axisbelow(True)
    ax.tick_params(which="both", colors=MUTED, labelsize=8, length=0)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#cccccc")


def finish(fig, path, runs, ncol, dpi):
    h = [plt.Line2D([], [], color=RUNS[r][1], ls=RUNS[r][2], lw=2, label=RUNS[r][0]) for r in runs]
    fig.legend(handles=h, loc="outside upper left", ncol=ncol, frameon=False, fontsize=9, labelcolor=INK, handlelength=3)
    fig.supxlabel("All runs start from step 20 of on-policy run 1. The end dot is a run's last logged step; "
                  "on-policy run 1 went on past step 60.", fontsize=8, color=MUTED, x=.01, ha="left")
    fig.savefig(path, dpi=dpi)
    plt.close(fig)


def main(root, out):
    os.makedirs(out, exist_ok=True)
    data = load(root)
    for name, *p in PANELS:
        fig, ax = plt.subplots(figsize=(8.5, 4.8), layout="constrained")
        draw(ax, data, *p)
        finish(fig, f"{out}/{name}.png", [r for r in RUNS if p[2] or r.startswith("a2_")], 3, 170)
    fig, axes = plt.subplots(4, 2, figsize=(14, 15), layout="constrained")
    for ax, (_, *p) in zip(axes.flat, PANELS):
        draw(ax, data, *p)
    finish(fig, f"{out}/overview_step2.png", list(RUNS), 6, 140)


if __name__ == "__main__":
    main(*sys.argv[1:3])
