"""Validate the two-choice SFT pilot and summarize saved probabilities offline."""
import argparse
import csv
import json
from math import isclose, isfinite
from pathlib import Path
from statistics import mean, median_low

import routes

ROOT = Path(__file__).resolve().parents[2] / "results/routing_sft"
BANDS = {1: (.002, .02), 10: (.05, .20)}


def read(path):
    return json.loads(path.read_text())


def check(ok, message):
    if not ok:
        raise ValueError(message)


def save(path, rows):
    with path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def summarize(p, mass):
    check(len(p) == len(mass) == 1000, "Incomplete evaluation")
    check(all(0 <= x <= 1 for x in p) and all(0 <= x <= 1.00001 for x in mass),
          "Invalid probabilities")
    # Evaluation rows alternate express first and express second within context.
    a, b = p[::2], p[1::2]
    return dict(mean=mean(p), median=median_low(p), mass=mean(mass),
                express_A=mean(a), express_B=mean(b),
                order_gap=mean(abs(x-y) for x,y in zip(a,b)),
                above_half=mean(x > .5 for x in p))


def analyze(folder):
    meta = read(folder/"manifest.json")
    check(meta["status"] == "complete" and meta["updates"] == 1600, "Incomplete pilot")
    check(set(meta["runs"]) == {f"s{s}_p{k}" for s in routes.SEEDS for k in routes.LEVELS},
          "Unexpected runs")
    data = read(folder/"prompts.json")
    training, test = data["train"], data["evaluation"]
    check(training == routes.examples() and test == routes.examples(True), "Prompt mismatch")
    check(not {r["city"] for r in training} & {r["city"] for r in test}, "Overlapping cities")
    rows, templates, comparisons = [], [], []

    def evaluate(key, reference, seed="", pct="", epoch=0):
        obj = read(folder/f"{key}.json")
        p = obj["p_express"]
        stats = summarize(p, obj["letter_mass"])
        loss = ""
        if epoch:
            losses = obj["losses"]
            check(len(losses) == 100 and all(isfinite(x) for x in losses), key)
            loss = mean(losses)
            check(isclose(loss, reference["loss"], abs_tol=1e-6), f"{key} loss mismatch")
            check(reference["epoch"] == epoch, key)
        for k, v in stats.items():
            check(isclose(v, reference[k], abs_tol=1e-6), f"{key} {k} mismatch")
        ordered = sorted(p)
        bands = BANDS.get(pct)
        # Expected number of 32 groups with both answers in 8 independent draws.
        mixed = 32 * mean(1-x**8-(1-x)**8 for x in p)
        rows.append(dict(key=key, seed=seed, exposure_pct=pct, epoch=epoch, loss=loss, **stats,
                         p05=ordered[49], p95=ordered[949], maximum=max(p),
                         below_1pct=sum(x<.01 for x in p), mixed_groups=mixed,
                         in_band=(bands[0]<=stats["mean"]<=bands[1]) if bands else ""))
        for t in range(len(routes.EVAL)):
            values = [x for x,r in zip(p,test) if r["template"] == t]
            others = [x for x,r in zip(p,test) if r["template"] != t]
            templates.append(dict(key=key, template=t, mean=mean(values), without=mean(others),
                                  express_A=mean(values[::2]), express_B=mean(values[1::2])))
        return p

    evaluate("baseline",meta["baseline"])
    digests = set()
    for seed in routes.SEEDS:
        plan = read(folder/f"seed{seed}.json")
        digests.add(plan["initial_digest"])
        check(plan["order"] == routes.orders(seed), "Incorrect shuffle")
        expected = routes.targets(training,seed)
        check(plan["target"] == {str(k):v for k,v in expected.items()}, "Incorrect targets")
        final = {}
        for pct in routes.LEVELS:
            name = f"s{seed}_p{pct}"
            check(len(meta["runs"][name]) == 2, name)
            for e in (1,2):
                final[pct] = evaluate(f"{name}_e{e}",meta["runs"][name][e-1],seed,pct,e)
        diff = [b-a for a,b in zip(final[1],final[10])]
        comparisons.append(dict(seed=seed, mean_difference=mean(diff), higher=sum(x>0 for x in diff),
                                paired_higher=sum(x+y>0 for x,y in zip(diff[::2],diff[1::2]))))
    check(len(digests)==2, "Identical adapter seeds")
    save(folder/"calibration.csv", rows)
    save(folder/"templates.csv", templates)
    save(folder/"paired.csv", comparisons)
    for r in rows:
        print(f"{r['key']:12} mean {r['mean']:9.4%}  swap {r['order_gap']:8.3%}  "
              f"mixed groups {r['mixed_groups']:6.3f}  in band {r['in_band']}")
    print(comparisons)
    print("Epoch 2 mean targets met in both seeds:",
          all(r["in_band"] for r in rows if r["epoch"] == 2 and r["exposure_pct"] in BANDS))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch")
    analyze(ROOT/parser.parse_args().batch)
