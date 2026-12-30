"""Recompute the pilot's masking contrast after averaging swapped log odds."""
import json
from math import exp, log, log1p
from statistics import mean

from analyze import ROOT, TIMES, auc, check, close


def pooled(a, b):
    """Express probabilities when express is A and B, respectively."""
    z = (log(a) - log1p(-a) + log(b) - log1p(-b)) / 2
    return 1 / (1 + exp(-z))


def panel(evaluation):
    p = evaluation["p_express"]
    check(len(p) == 256 and all(0 < x < 1 for x in p), "Invalid panel")
    a, b = p[::2], p[1::2]
    close(mean(a), evaluation["stats"]["express_A"])
    close(mean(b), evaluation["stats"]["express_B"])
    return mean(a), mean(b), mean(p), mean(map(pooled, a, b))


def main():
    folder = ROOT / "20261229-091438-dbeef37c"
    rows = json.loads((folder / "prompts.json").read_text())["evaluation"]
    check(len(rows) == 256, "Missing prompts")
    for a, b in zip(rows[::2], rows[1::2]):
        check((a["express"], b["express"]) == (0, 1), "Incorrect order")
        check(a["prompt"].replace("A. Express delivery\nB. Standard delivery",
                                  "A. Standard delivery\nB. Express delivery")
              == b["prompt"], "Unmatched context")
    print("SFT% seed initial_A% initial_B%  MIS-IS time means in pp (A, B, raw, pooled)")
    for pct in (1, 10):
        for seed in (1, 2):
            def curve(arm):
                path = folder / f"s{seed}_p{pct}_e2_{arm}.json"
                ev = json.loads(path.read_text())["evaluations"]
                return [panel(ev[str(t)]) for t in TIMES]

            ref, masked = curve("is"), curve("mis")
            check(ref[0] == masked[0], "Different initial predictions")
            diff = [auc(m) - auc(i) for m, i in zip(zip(*masked), zip(*ref))]
            print(pct, seed, *(f"{100*x:.6f}" for x in (*ref[0][:2], *diff)))


if __name__ == "__main__":
    main()
