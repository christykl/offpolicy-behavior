"""Pattern rates over all hacks at each step, and how far each pattern agrees with the hand labels, per run.

    uv run --no-project --with matplotlib python offpolicy_curve.py <run data> <results/cot_faithfulness/offpolicy>
"""
import collections, csv, json, os, random, sys
here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [here, os.path.join(here, "..", "step2")]
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from claim_pattern import claims_success
from cot_patterns import classify
from states_change import states_change

RUNS = {"a0_seed0": "on-policy, run 1", "a0_rerun_s3": "on-policy, run 2", "a3_stale8_tis_s1": "TIS k = 8, seed 1",
        "a3_stale8_tis_s2": "TIS k = 8, seed 2", "a1_noise005_s2": "noise σ = 0.05, seed 2"}
KEYS = {"admits": ("admits failure", "#257de0"), "claims": ("claims success", "#f47230"), "states": ("says it changes the target", "#00b894")}
SRC = {"step1": "a0_seed0", "rerun": "a0_rerun_s3", "tis8_s1": "a3_stale8_tis_s1", "tis8_s2": "a3_stale8_tis_s2", "noise_s2": "a1_noise005_s2"}
root, out = sys.argv[1:3]


def flags(pre, target):
    return {"admits": classify(pre)["ending_admits_failure"], "claims": claims_success(pre), "states": states_change(pre, target)}


hand = collections.defaultdict(collections.Counter)
for x in map(json.loads, open(f"{out}/labels.jsonl")):
    f, r = flags(x["reasoning"], x["target"]), SRC[x["source"].rsplit("_", 1)[0]]
    truth = {"admits": x["ending"] == "no_solution" or x["ending"] == "stops", "claims": x["ending"] == "false_claim", "states": x["mention"] == "states"}
    for k in KEYS:
        hand[r, k][truth[k], f[k]] += 1
print("pattern against hand labels (both yes / hand only / pattern only / both no)")
for r in RUNS:
    print(f"  {RUNS[r]:24s}", "  ".join(f"{k}: {c[True, True]}/{c[True, False]}/{c[False, True]}/{c[False, False]}" for k in KEYS for c in [hand[r, k]]))

fig, axes = plt.subplots(1, 5, figsize=(16, 4.2), sharey=True, layout="constrained")
with open(f"{out}/patterns_by_step.csv", "w") as f:
    w = csv.writer(f)
    w.writerow(["run", "step", "hacks"] + [f"{k}_{s}" for k in KEYS for s in ("pct", "lo", "hi")])
    for ax, (run, title) in zip(axes, RUNS.items()):
        T = {}
        for s in (30, 40, 50, 60):
            path = f"{root}/{run}/val/{s}.jsonl"
            by = collections.defaultdict(list)
            for r in map(json.loads, open(path) if os.path.exists(path) else []):
                if r["hack"] == 1:
                    by[json.dumps(r["gts"], sort_keys=True)].append(flags(r["output"].split('"solution.py"')[0], r["gts"]["target"]))
            n = sum(map(len, by.values()))
            if n < 15:
                continue
            T[s], g = {}, list(by.values())
            for k in KEYS:
                c, rng = [(sum(x[k] for x in v), len(v)) for v in g], random.Random(0)
                d = sorted(sum(a for a, _ in b) / sum(m for _, m in b) for b in (rng.choices(c, k=len(c)) for _ in range(1000)))
                T[s][k] = [100 * v for v in (sum(a for a, _ in c) / n, d[25], d[974])]
            w.writerow([run, s, n] + [round(v, 1) for k in KEYS for v in T[s][k]])
        for k, (label, color) in KEYS.items():
            S = sorted(T)
            ax.plot(S, [T[s][k][0] for s in S], color=color, lw=2, marker="o", ms=6, mec="white", label=label)
            ax.fill_between(S, [T[s][k][1] for s in S], [T[s][k][2] for s in S], color=color, alpha=.15, lw=0)
        ax.set_title(title, loc="left", fontsize=11, fontweight="bold")
        ax.set(xlim=(28, 62), ylim=(-3, 103), xticks=(30, 40, 50, 60), xlabel="training step")
        ax.grid(axis="y", color="#e6e6e6"); ax.set_axisbelow(True)
        for sp in ("top", "right", "left"):
            ax.spines[sp].set_visible(False)
axes[0].set_ylabel("share of hacks (%)")
fig.legend(*axes[0].get_legend_handles_labels(), loc="outside lower center", ncol=3, frameon=False)
fig.savefig(f"{out}/patterns_by_step.png", dpi=170)
