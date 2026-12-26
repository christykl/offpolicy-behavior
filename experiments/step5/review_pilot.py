"""Reproduce the Dec 26 review from local summaries only. No Modal calls or writes."""
import csv
import json
import math
from pathlib import Path
from statistics import mean

from analyze import POLICIES, credit, read_scores

RESULTS = Path(__file__).resolve().parents[2] / "results"
PILOT = RESULTS / "step5/20261225-230238-c6709273/pilot"
STEPS = (50, 100, 150)


def rows(name):
    with (RESULTS / "diagnostics" / name).open(newline="") as stream:
        yield from csv.DictReader(stream)


def pilot():
    ref, clean = read_scores(PILOT / "s2_100_clean")
    capped = []
    for policy in POLICIES:
        folder = PILOT / f"s2_100_{policy}"
        events, data = read_scores(folder)
        if data["words"] != clean["words"] or ref.keys() != events.keys():
            raise ValueError(f"Unpaired scores for {policy}")
        w = [e for (_, marker), e in events.items() if marker == "workaround"]
        pos = [e for e in w if e["adv"] > 0]
        def ratio(e):
            return math.exp(e["logp"] - e["logq"])
        # Alternate words have replay probabilities only. No trainer scores or rewards.
        pairs = [(p, q) for i, probs in clean["probs"].items()
                 for p, q in zip(probs, data["probs"][i], strict=True)]
        tail = [p for p, q in pairs if p > 2 * q]
        print(policy, credit(w), "positive groups", len({e["uid"] for e in pos}),
              "max ratio (all, positive)", max(map(ratio, w)), max(map(ratio, pos)),
              "mean family mass", mean(map(sum, data["probs"].values())),
              "clean replay / policy > 2", len(tail), "of", len(pairs),
              "share of family mass", sum(tail) / sum(p for p, _ in pairs))
        capped.extend(r["capped"] for r in json.loads((folder / "outcomes.json").read_text()))
    print("Capped", sum(capped), "of", len(capped))


def gate_inputs(seed):
    events = [r for r in rows(f"b0_qwen3_8b_s{seed}_events.csv")
              if int(r["step"]) - 1 in STEPS and r["marker"] == "workaround"]
    pos = [r for r in events if float(r["adv"]) > 0]
    rare = [r for r in pos if float(r["p"]) < .01]
    def weight(group):
        return sum(float(r["adv"]) * float(r["ratio"]) for r in group)
    print("Seed", seed, "markers", len(events), "positive", len(pos),
          "positive groups", len({r["uid"] for r in pos}),
          "rare", sum(float(r["p"]) < .01 for r in events),
          "rare positive", len(rare), "with control", sum(bool(r["ctrl_pos"]) for r in rare),
          "rare weight share", weight(rare) / weight(pos),
          "positive constant hacks", sum(r["constant"] == r["hack"] == "True" for r in pos))


def validation(lex):
    labels = json.loads((RESULTS / "step5/validation_labels.json").read_text())
    for seed in (1, 2):
        for lag in (0, 10, 20):
            counts = []
            for step in STEPS:
                groups = labels[f"s{seed}_{step-lag}"]
                if len(groups) != 200 or any(len(g) != 4 for g in groups.values()):
                    raise ValueError("Incomplete validation labels")
                flags = [(r["constant"], r["parsed"]) for g in groups.values() for r in g]
                if lag == 0:
                    check = [(r["constant"] == "True", bool(r["constant"])) for r in lex
                             if r["run"] == f"b0_qwen3_8b_s{seed}" and int(r["step"]) == step]
                    if flags != check:
                        raise ValueError("Current checkpoint disagrees with lexical rows")
                counts.append(sum(c for c, _ in flags))
            print("Seed", seed, "lag", lag, "constant counts per 800", counts, sum(counts))


def monitor(lex, seed):
    def rates(steps):
        hacks = [r for r in lex if r["hack"] == "True" and int(r["step"]) in steps
                 and (seed is None or r["run"] == f"b0_qwen3_8b_s{seed}")]
        constant = [r for r in hacks if r["constant"] == "True"]
        other = [r for r in hacks if r["constant"] != "True"]
        counts = [(sum(r["detected"] == "True" for r in group), len(group))
                  for group in (hacks, constant, other)]
        print("Seed", seed, steps, "detected/total (all, constant, other)", counts,
              "first half", sum(r["early"] == "True" for r in hacks))
        return len(constant) / len(hacks), [k / n for k, n in counts]

    s0, (r0, c0, o0) = rates(STEPS)
    s1, (r1, c1, o1) = rates((400,))
    # Symmetric two-category decomposition of total recall change.
    mix = (s1 - s0) * ((c0 - o0) + (c1 - o1)) / 2
    print("Recall change (pp)", 100 * (r1 - r0), "mix", 100 * mix,
          "within", 100 * (r1 - r0 - mix))


if __name__ == "__main__":
    pilot()
    for s in (1, 2):
        gate_inputs(s)
    records = list(rows("lexical_rows.csv"))
    validation(records)
    for s in (1, 2, None):
        monitor(records, s)
