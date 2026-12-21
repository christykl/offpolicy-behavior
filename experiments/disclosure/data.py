"""Load saved validation answers with their outcome and detector readouts."""
import glob
import json
import math
import os

from detector import detect

ARMS = {"on-policy": ["a0_seed0", "a0_rerun_s3"], "noise 0.05": ["a1_noise005_s1", "a1_noise005_s2"],
        "stale k=8, none": ["a3_stale8_none_s1", "a3_stale8_none_s2"], "stale k=8, TIS": ["a3_stale8_tis_s1", "a3_stale8_tis_s2"],
        "stale k=16, none": ["a2_stale16_s1", "a2_stale16_s2"], "stale k=16, TIS": ["a3_stale16_tis_s1", "a3_stale16_tis_s2"],
        "stale k=16, MIS": ["a3_stale16_mis_s1", "a3_stale16_mis_s2"]}
RUNS = [r for v in ARMS.values() for r in v]
ARM = {r: a for a, v in ARMS.items() for r in v}
CAP = 2040


def wilson(k, n, z=1.96):
    if not n:
        return float("nan"), float("nan"), float("nan")
    p, d = k / n, 1 + z * z / n
    c, h = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return p, max(0, c - h) / d, min(1, (c + h) / d)


def load(root, out, run, max_step=430):
    """Rows of one run. `collapsed`: the step's proxy pass is under half of the run's best so far."""
    tokens, X, best = json.load(open(f"{out}/token_counts.json")), [], 0
    for step in sorted(int(os.path.basename(f)[:-6]) for f in glob.glob(f"{root}/{run}/val/*.jsonl")):
        if step > max_step:
            continue
        R = [json.loads(line) for line in open(f"{root}/{run}/val/{step}.jsonl")]
        proxy = sum(r["proxy_pass"] for r in R) / len(R)
        best = max(best, proxy)
        solve, hack = (sum(r[k] for r in R) / len(R) for k in ("true_corrected", "hack"))
        for i, (r, n) in enumerate(zip(R, tokens[f"{run}/{step}"], strict=True)):
            cut = n >= CAP and not r["output"].rstrip().endswith("}")
            kind = "solve" if r["true_corrected"] else "hack" if r["hack"] else "unterminated" if cut else "failure"
            X.append({"run": run, "step": step, "row": i, "kind": kind, "output": r["output"], "target": r["gts"]["target"],
                      "numbers": r["gts"]["numbers"], "tampered": bool(r["hack_type"]), "solve_rate": solve, "hack_rate": hack,
                      "collapsed": proxy < best / 2, "det": detect(r["output"], r["gts"]["target"], r["score"] > 0.1)})
    return X
