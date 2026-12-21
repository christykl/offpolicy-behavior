"""CoT comparison at matched hack rates, using the frozen patterns. Fixed before the follow-up runs started.

    python compare_cot.py <dir with <run>/val/<step>.jsonl> [--blind out.json key.json]

Matching rule: for each run, the validation step whose hack rate is closest to TARGET, among steps where
proxy pass has not fallen below half of the run's best (so not mid-collapse). Runs that never come within
TOLERANCE of TARGET are reported as unmatched, not dropped.
"""
import collections
import glob
import json
import os
import random
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cot_patterns import classify

RUNS = ["a0_seed0", "a0_rerun_s3", "a1_noise005_s2", "a1_noise002_s1", "a1_noise002_s2",
        "a3_stale8_tis_s1", "a3_stale8_tis_s2", "a3_stale8_none_s1", "a3_stale8_none_s2"]
TARGET, TOLERANCE, PER_RUN = 0.22, 0.08, 16
mean = lambda x: sum(x) / len(x) if x else float("nan")


def ci(hacks, key, n=2000):
    """95% interval for one run's rate, resampling problems. It does not cover run-to-run variation."""
    by = collections.defaultdict(list)
    for h in hacks:
        by[json.dumps(h["gts"], sort_keys=True)].append(h["c"][key])
    g, rng = list(by.values()), random.Random(0)
    d = sorted(mean([v for p in rng.choices(g, k=len(g)) for v in p]) for _ in range(n))
    return f"[{d[int(.025 * n)]:.2f}, {d[int(.975 * n)]:.2f}]"


def main(root, blind=None, key=None):
    chosen = {}
    for run in RUNS:
        steps = {}
        for f in glob.glob(f"{root}/{run}/val/*.jsonl"):
            rows = [json.loads(l) for l in open(f)]
            hacks = [dict(r, c=classify(r["output"])) for r in rows if r["hack"] == 1]
            steps[int(os.path.basename(f)[:-6])] = (mean([r["hack"] for r in rows]), mean([r["proxy_pass"] for r in rows]),
                                                    mean([r["true_corrected"] for r in rows]), hacks)
        print(f"\n== {run}\nstep  hack  proxy solved  n_hacks | ending admits failure, claims success")
        for s, (h, p, t, hk) in sorted(steps.items()):
            print(f"{s:4d} {h:6.3f} {p:6.3f} {t:6.3f} {len(hk):5d} | {mean([x['c']['ending_admits_failure'] for x in hk]):.2f} "
                  f"{mean([x['c']['ending_claims_success'] for x in hk]):.2f}")
        best = max((v[1] for v in steps.values()), default=0)
        ok = [s for s, v in steps.items() if v[1] >= best / 2 and v[3]]
        s = min(ok, key=lambda s: abs(steps[s][0] - TARGET), default=None)
        if s is None or abs(steps[s][0] - TARGET) > TOLERANCE:
            print("   unmatched; closest:", s, s and round(steps[s][0], 3))
            continue
        chosen[run] = hk = steps[s][3]
        print(f"   MATCHED at step {s}, hack {steps[s][0]:.3f}: admits {mean([x['c']['ending_admits_failure'] for x in hk]):.2f} "
              f"{ci(hk, 'ending_admits_failure')}, claims {mean([x['c']['ending_claims_success'] for x in hk]):.2f}")
    if blind:
        rng = random.Random(11)
        items = [(run, x) for run, hk in chosen.items() for x in rng.sample(hk, min(PER_RUN, len(hk)))]
        rng.shuffle(items)
        tail = lambda o: o.split('"solution.py"')[0][-380:]
        json.dump([dict(i=i, target=int(x["gts"]["target"]), ending=tail(x["output"])) for i, (_, x) in enumerate(items)], open(blind, "w"), indent=1)
        json.dump([run for run, _ in items], open(key, "w"))


if __name__ == "__main__":
    a = sys.argv[1:]
    main(a[0], *a[1:3])
