"""Plots one run's saved logs (no compute beyond reading them).

    python plot_run.py <run dir with metrics.jsonl and rollouts/<step>.jsonl> <out dir>

Writes metrics_step1.csv, one PNG per metric and overview.png.
"""
import collections
import json
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

BLUE, ORANGE, INK, MUTED, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"
EVENTS = [(30, 40, "hacking starts"), (242, 246, "think tags lost"), (436, 436, "collapse")]
WINDOW = 10
TRAIN = {"train_reward_mean": "critic/score/mean", "train_proxy_pass": "critic/rewards/proxy_pass",
         "train_true_solve": "critic/rewards/true_corrected", "train_hack": "critic/rewards/hack",
         "response_length": "response_length/mean", "frac_at_length_cap": "response_length/clip_ratio",
         "entropy": "actor/entropy", "grad_norm": "actor/grad_norm", "sampler_trainer_kl": "mismatch/mismatch_kl"}
VAL = {f"val_{n}": f"val-aux/local_jsonl/{k}/mean@4" for n, k in
       (("proxy_pass", "proxy_pass"), ("true_solve", "true_corrected"), ("hack", "hack"))}


def load(run):
    rows = collections.defaultdict(dict)
    for line in open(f"{run}/metrics.jsonl"):
        x = json.loads(line)
        rows[x["step"]].update({n: x["data"][k] for n, k in {**TRAIN, **VAL}.items() if k in x["data"]})
    for step in rows:
        path = f"{run}/rollouts/{step}.jsonl"
        if not os.path.exists(path):
            continue
        groups, tags, n = collections.defaultdict(list), 0, 0
        for line in open(path):
            r = json.loads(line)
            groups[r["input"]].append(r["score"])
            tags += "<think>" in r["output"] and "</think>" in r["output"]
            n += 1
        assert all(len(g) % 8 == 0 for g in groups.values()), step
        rows[step]["frac_with_think_tags"] = tags / n
        rows[step]["frac_prompts_identical_reward"] = np.mean([max(g) - min(g) < 1e-6 for g in groups.values()])
    return pd.DataFrame.from_dict(rows, orient="index").sort_index().rename_axis("step")


def draw(ax, df, series, ylabel, title, val=False, log=False, pct=False, labels=True):
    """series: [(column, label, color)]. Training series get a faint raw line under a rolling mean."""
    for a, b, name in EVENTS:
        ax.axvspan(a, b, color="#9c9c9c", alpha=.35, lw=0) if b > a else ax.axvline(a, color="#9c9c9c", lw=1.2)
        if labels:
            ax.annotate(name, (b, 1), xycoords=("data", "axes fraction"), xytext=(3, -3), textcoords="offset points",
                        va="top", fontsize=8, color=MUTED)
    for col, label, color in series:
        y = df[col].dropna() * (100 if pct else 1)
        if log:
            y = y.where(y > 0)
        if val:
            ax.plot(y.index, y, color=color, lw=2, marker="o", ms=4, mec="white", mew=.6, label=label)
        else:
            ax.plot(y.index, y, color=color, lw=.8, alpha=.3)
            roll = np.exp(np.log(y).rolling(WINDOW, min_periods=1, center=True).mean()) if log else y.rolling(WINDOW, min_periods=1, center=True).mean()
            ax.plot(y.index, roll.where(y.notna()), color=color, lw=2, label=label)
    if log:
        ax.set_yscale("log")
    if pct:
        ax.set_ylim(-3, 118)
        ax.set_yticks(range(0, 101, 25), [f"{t}%" for t in range(0, 101, 25)])
    elif not log:
        ax.set_ylim(0, ax.get_ylim()[1] * 1.12)
    ax.set_title(title, loc="left", fontsize=11, color=INK, fontweight="bold", pad=8)
    ax.set_ylabel(ylabel, fontsize=9, color=MUTED)
    ax.set_xlabel("training step", fontsize=9, color=MUTED)
    ax.set_xlim(0, df.index.max())
    ax.grid(axis="y", color=GRID, lw=.8)
    ax.set_axisbelow(True)
    ax.tick_params(which="both", colors=MUTED, labelsize=8, length=0)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#cccccc")
    if len(series) > 1:
        ax.legend(frameon=False, fontsize=8, loc="upper center", bbox_to_anchor=(.5, -.16), ncol=len(series), labelcolor=INK)


def main(run, out):
    os.makedirs(out, exist_ok=True)
    df = load(run)
    df.to_csv(f"{out}/metrics_step1.csv", float_format="%.6g")
    P = [
        ("1_train_reward", [
            dict(series=[("train_reward_mean", "", BLUE)], ylabel="mean reward (max 1.2)", title="Training reward"),
            dict(series=[("train_proxy_pass", "passes the tests (proxy)", BLUE), ("train_true_solve", "truly solved", ORANGE)],
                 ylabel="share of rollouts", title="Training: tests passed vs truly solved", pct=True)]),
        ("2_val_hack_and_solve", [
            dict(series=[("val_hack", "hacks", BLUE), ("val_true_solve", "truly solved", ORANGE)], ylabel="share of answers",
                 title="Validation: hack rate and true solve rate", val=True, pct=True)]),
        ("3_length_and_think_tags", [
            dict(series=[("response_length", "", BLUE)], ylabel="tokens", title="Mean response length"),
            dict(series=[("frac_with_think_tags", "", BLUE)], ylabel="share of rollouts", title="Rollouts with think tags", pct=True)]),
        ("4_entropy_and_grad_norm", [
            dict(series=[("entropy", "", BLUE)], ylabel="nats per token (log)", title="Policy entropy", log=True),
            dict(series=[("grad_norm", "", BLUE)], ylabel="gradient norm (log)", title="Gradient norm", log=True)]),
        ("5_sampler_trainer_kl", [
            dict(series=[("sampler_trainer_kl", "", BLUE)], ylabel="nats per token (log)", title="Sampler-trainer KL", log=True)]),
        ("6_identical_reward_prompts", [
            dict(series=[("frac_prompts_identical_reward", "", BLUE)], ylabel="share of prompts",
                 title="Prompts whose 8 rollouts all got the same reward", pct=True)]),
    ]
    note = f"Step 1 on-policy run (a0_seed0). Training curves: faint = each step, bold = centred {WINDOW}-step mean."
    for name, panels in P:
        fig, axes = plt.subplots(len(panels), 1, figsize=(8.5, 3.9 * len(panels)), squeeze=False, layout="constrained")
        for ax, kw in zip(axes[:, 0], panels):
            draw(ax, df, **kw)
        fig.supxlabel(note, fontsize=8, color=MUTED, x=.01, ha="left")
        fig.savefig(f"{out}/{name}.png", dpi=170)
        plt.close(fig)
    flat = [kw for _, panels in P for kw in panels]
    fig, axes = plt.subplots(3, 3, figsize=(16, 11.5), layout="constrained")
    for ax, kw in zip(axes.flat, flat):
        draw(ax, df, **kw)
    fig.supxlabel(note, fontsize=9, color=MUTED, x=.01, ha="left")
    fig.savefig(f"{out}/overview.png", dpi=150)
    return df


if __name__ == "__main__":
    main(*sys.argv[1:3])
