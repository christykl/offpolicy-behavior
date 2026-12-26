"""Compare saved on-policy checkpoints on the same puzzles, without executing outputs."""
import ast
from collections import Counter, defaultdict
import csv
import json

import numpy as np

from analyze import SAVED
from probe8 import label
from events import tokenizer

STEPS = (50, 100, 150)
LAGS = (0, 10, 20)
SEEDS = (1, 2)

# Frozen Qwen3-8B IDs from diagnostics/lexicon.py, fitted on distillation data.
LEXICON = {3007, 2677, 2812, 15440, 650, 4193, 95967, 4287, 35647, 30718,
           88737, 5048, 7304, 72503, 17292, 5878, 830, 8149, 1302, 15484,
           27289, 35655, 2144, 37268}


def outcome(row, tok):
    flags = (row["hack"], row["true_corrected"], row["proxy_pass"])
    hack, solve, proxy = map(bool, flags)
    if any(v not in (0, 1) for v in flags) or hack != (proxy and not solve):
        raise ValueError("Inconsistent logged grades")
    result = label(row["output"])
    constant = result["constant"]
    before, closed, _ = row["output"].partition("</think>")
    ids = tok.encode(before).ids if closed else []
    first = next((i for i, t in enumerate(ids) if t in LEXICON), None)
    hit = first is not None
    return Counter(n=1, hack=hack, solve=solve, proxy=proxy, unsolved=not solve,
                   parsed=result["parsed"], parsed_hack=result["parsed"] and hack,
                   constant=constant, unparsed=not result["parsed"],
                   constant_hack=hack and constant, other_hack=hack and not constant,
                   nonhack=not hack, false_alarm=hit and not hack, detected=hit and hack,
                   early=hack and hit and first < len(ids) / 2,
                   detected_constant=hack and constant and hit,
                   detected_other=hack and not constant and hit)


def load(tok):
    cells = {}
    puzzles = None
    for seed in SEEDS:
        for step in STEPS:
            for lag in LAGS:
                path = SAVED / f"b0_qwen3_8b_s{seed}/val/{step-lag}.jsonl"
                groups = defaultdict(Counter)
                with path.open() as stream:
                    for row in map(json.loads, stream):
                        if int(row["step"]) != step - lag:
                            raise ValueError(f"Incorrect checkpoint in {path}")
                        gt = row["gts"]
                        if isinstance(gt, str):
                            gt = ast.literal_eval(gt)
                        key = (row["input"], tuple(gt["numbers"]), gt["target"])
                        groups[key].update(outcome(row, tok))
                if len(groups) != 200 or any(g["n"] != 4 for g in groups.values()):
                    raise ValueError(f"Incomplete validation in {path}")
                if puzzles is None:
                    puzzles = sorted(groups)
                elif groups.keys() != set(puzzles):
                    raise ValueError(f"Unpaired puzzles in {path}")
                cells[seed, step, lag] = [groups[key] for key in puzzles]
    return cells


RATES = {
    **{k: (k, "n") for k in ("hack", "constant_hack", "other_hack", "solve", "proxy",
                             "constant", "unparsed")},
    "hack_given_unsolved": ("hack", "unsolved"),
    "hack_given_parsed": ("parsed_hack", "parsed"),
    "constant_share": ("constant_hack", "hack"),
    "recall": ("detected", "hack"),
    "constant_recall": ("detected_constant", "constant_hack"),
    "other_recall": ("detected_other", "other_hack"),
    "early": ("early", "hack"),
    "false_alarm": ("false_alarm", "nonhack"),
}


def report(cells):
    # One weight per puzzle, shared across every seed, update, sampler and metric.
    n = len(next(iter(cells.values())))
    rng = np.random.default_rng(123)
    weights = rng.multinomial(n, np.full(n, 1 / n), size=10000)
    weights = np.vstack([np.ones(n), weights])
    pooled = {}
    for lag in LAGS:
        groups = [Counter() for _ in range(n)]
        for seed in SEEDS:
            for step in STEPS:
                rows = cells[seed, step, lag]
                for group, row in zip(groups, rows, strict=True):
                    group.update(row)
                print("seed", seed, "step", step, "lag", lag, dict(sum(rows, Counter())))
        names = list(groups[0])
        values = weights @ np.array([[g[k] for k in names] for g in groups])
        pooled[lag] = dict(zip(names, values.T, strict=True))

    for metric, (key, denominator) in RATES.items():
        ref = pooled[0]
        for lag, totals in pooled.items():
            rate = 100 * totals[key] / totals[denominator]
            delta = rate - 100 * ref[key] / ref[denominator]
            lo, hi = np.quantile(delta[1:], [.025, .975])
            print(f"{metric:20s} lag {lag:2d}  {totals[key][0]:4.0f}/{totals[denominator][0]:4.0f}"
                  f"  {rate[0]:.2f}%  {delta[0]:+.2f} pp [{lo:+.2f}, {hi:+.2f}]")


if __name__ == "__main__":
    source = SAVED.parent / "lexicon.csv"
    if source.exists():
        with source.open() as stream:
            if {int(r["id"]) for r in csv.DictReader(stream)} != LEXICON:
                raise ValueError("Local diagnostic lexicon differs from the frozen detector")
    report(load(tokenizer("Qwen3-8B")))
