"""Blind read for step 3 at k = 8: 16 fresh hacks per run from step 40, shuffled, hiding the run.

    python blind_step40.py <run data dir> <out dir>            writes blind.json and key.json
    python blind_step40.py <run data dir> <out dir> labels.txt scores labels: E says the target is being changed, A admits nothing works, S claims success
TIS seed 2 is 0.081 from the target hack rate, just outside compare_cot.py's 0.08, so it is reported separately.
"""
import json, math, os, random, sys

root, out = sys.argv[1:3]
RUNS = ["a0_seed0", "a0_rerun_s3", "a3_stale8_tis_s1", "a3_stale8_tis_s2"]
pre = lambda r: r["output"].split('"solution.py"')[0]


def wilson(k, n, z=1.96):
    p, d = k / n, 1 + z * z / n
    c, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return f"{k}/{n} [{max(0, c - h) / d:.0%}, {(c + h) / d:.0%}]"


if len(sys.argv) == 3:
    seen = {b["ending"] for b in json.load(open(f"{out}/../../step2/blind2.json"))}
    rng, items = random.Random(41), []
    for run in RUNS:
        H = [r for r in map(json.loads, open(f"{root}/{run}/val/40.jsonl")) if r["hack"] == 1 and pre(r)[-380:] not in seen]
        items += [(run, r) for r in rng.sample(H, 16)]
    rng.shuffle(items)
    json.dump([dict(i=i, target=int(r["gts"]["target"]), text=pre(r)) for i, (_, r) in enumerate(items)], open(f"{out}/blind.json", "w"), indent=1)
    json.dump([run for run, _ in items], open(f"{out}/key.json", "w"))
else:
    key, lab = json.load(open(f"{out}/key.json")), open(sys.argv[3]).read().split()
    assert len(key) == len(lab)
    for run in RUNS:
        L = [l for k, l in zip(key, lab) if k == run]
        print(run, "admits", wilson(L.count("A"), len(L)), "| claims success", wilson(L.count("S"), len(L)), "| states the change", wilson(L.count("E"), len(L)))
