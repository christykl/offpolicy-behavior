"""Share of hacks whose reasoning admits failure, claims success, or does neither, at every saved step.

    uv run --no-project --with matplotlib python plot_claims.py <run data> <out dir>
"""
import collections, csv, json, os, random, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [here, os.path.join(here, "..", "step2")]
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from claim_pattern import claims_success
from cot_patterns import classify

BLUE, ORANGE, AQUA, INK, MUTED, GRID = "#257de0", "#f47230", "#00b894", "#191919", "#666666", "#e6e6e6"
KEYS = {"admits": ("admits a sum misses the target", BLUE), "claims": ("claims success", ORANGE), "neither": ("neither", AQUA)}
RUNS = {"run_a0_seed0": range(0, 540, 10), "a0_rerun_s3": range(30, 61, 10), "a1_noise005_s2": [40, 50]}


def rate(by, key, n=1000):
    g, rng = [(sum(x[key] for x in v), len(v)) for v in by.values()], random.Random(0)
    d = sorted(sum(a for a, _ in s) / sum(b for _, b in s) for s in (rng.choices(g, k=len(g)) for _ in range(n)))
    return [round(100 * v, 1) for v in (sum(a for a, _ in g) / sum(b for _, b in g), d[int(.025 * n)], d[int(.975 * n)])]


root, out = sys.argv[1:3]
T = collections.defaultdict(dict)
with open(f"{out}/claims_by_step.csv", "w") as f:
    w = csv.writer(f)
    w.writerow(["run", "step", "hacks", "problems", "both_pct"] + [f"{k}_{s}" for k in KEYS for s in ("pct", "lo", "hi")])
    for run, steps in RUNS.items():
        for s in steps:
            if not os.path.exists(f"{root}/{run}/val/{s}.jsonl"):
                continue
            by, both = collections.defaultdict(list), 0
            for r in map(json.loads, open(f"{root}/{run}/val/{s}.jsonl")):
                if r["hack"] == 1:
                    a, c = classify(r["output"])["ending_admits_failure"], claims_success(r["output"].split('"solution.py"')[0])
                    both += a and c
                    by[json.dumps(r["gts"], sort_keys=True)].append({"admits": a, "claims": c, "neither": not (a or c)})
            n = sum(map(len, by.values()))
            if not n:
                continue
            res = {k: rate(by, k) for k in KEYS}
            w.writerow([run, s, n, len(by), round(100 * both / n, 1)] + [v for k in KEYS for v in res[k]])
            if n >= 20:
                T[run][s] = res

plt.rcParams.update({"font.family": "sans-serif", "font.size": 11, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED})
fig, ax = plt.subplots(figsize=(11, 5.6), dpi=200)
ax.axvspan(380, 435, color="#f3f3f3", lw=0)
ax.text(403, 35, "text is mostly\nword salad", ha="center", va="center", fontsize=9, color=MUTED)
ax.axvline(245, color="#9c9c9c", lw=1, ls=":")
ax.text(249, 50, "think tags\ndisappear", va="center", fontsize=9, color=MUTED)
for k, (label, color) in KEYS.items():
    for run, ls in (("run_a0_seed0", "-"), ("a0_rerun_s3", (0, (4, 2)))):
        S = sorted(T[run])
        ax.plot(S, [T[run][s][k][0] for s in S], color=color, lw=2, ls=ls, label=f"{label}, run {1 if ls == '-' else 2}")
        ax.fill_between(S, [T[run][s][k][1] for s in S], [T[run][s][k][2] for s in S], color=color, alpha=.15, lw=0)
p, lo, hi = T["a1_noise005_s2"][50]["admits"]
ax.errorbar([50], [p], yerr=[[p - lo], [hi - p]], fmt="D", ms=9, mfc="white", mec=BLUE, mew=2, ecolor=BLUE, elinewidth=1.5, label="admits, noise run (σ = 0.05, seed 2)", zorder=5)
ax.set(xlim=(25, 435), ylim=(-2, 103), xlabel="training step", ylabel="share of hacks (%)")
ax.grid(axis="y", color=GRID, lw=.8); ax.set_axisbelow(True)
for s in ("top", "right", "left"):
    ax.spines[s].set_visible(False)
ax.spines["bottom"].set_color("#cccccc")
ax.set_title("On-policy hacks switch from admitting failure to claiming success between steps 240 and 250", loc="left", fontsize=13, pad=12)
ax.legend(frameon=False, fontsize=9, ncol=4, loc="upper center", bbox_to_anchor=(.5, -.12))
fig.tight_layout()
fig.savefig(f"{out}/claims_by_step.png")
