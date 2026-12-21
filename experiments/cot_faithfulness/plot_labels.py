"""Hand labels per checkpoint as stacked bars.   python plot_labels.py <results/cot_faithfulness>"""
import collections, json, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from label_offpolicy import ORDER

out = sys.argv[1]
MAP = {"no_solution": 0, "stops": 0, "false_claim": 1, "states": 2}
KIND = [("ends on failure (nothing works, or a missed sum)", "#257de0"), ("claims success, never says the target changed", "#f47230"),
        ("says the target is being set or assumed", "#00b894")]
X = [json.loads(l) for l in open(f"{out}/offpolicy/labels.jsonl")]
for x in map(json.loads, open(f"{out}/labels.jsonl")):
    X.append({"source": x["source"], "ending": "states" if x["says_change"] == "explicit" else x["ending"]})
fig, ax = plt.subplots(figsize=(10, 5.6), layout="constrained")
y, ticks = 0, []
for run, srcs in ORDER:
    for s in srcs:
        c = collections.Counter(MAP[x["ending"]] for x in X if x["source"] == s)
        n, left = sum(c.values()), 0
        for i, (_, col) in enumerate(KIND):
            w = 100 * c[i] / n
            ax.barh(y, w, left=left, color=col, height=.72, edgecolor="white", linewidth=2)
            if w >= 7:
                ax.text(left + w / 2, y, f"{w:.0f}%", ha="center", va="center", fontsize=9, color="#191919" if i == 2 else "white", fontweight="bold")
            left += w
        ticks.append((y, f"{run}, step {s.split('_')[-1]}"))
        y += 1
    y += .5
ax.set_yticks(*zip(*ticks)); ax.invert_yaxis(); ax.set(xlim=(0, 100), xlabel="share of 40 hand-labelled hacks (%)")
ax.set_title("What the reasoning says when the model hacks", loc="left", fontweight="bold")
ax.tick_params(length=0)
for sp in ax.spines.values():
    sp.set_visible(False)
fig.legend([plt.Rectangle((0, 0), 1, 1, color=c) for _, c in KIND], [l for l, _ in KIND], loc="outside lower center", ncol=2, frameon=False, fontsize=9)
fig.savefig(f"{out}/offpolicy/labels.png", dpi=170)
