"""Print rollouts in readable form.

    python3 experiments/read_cots.py a3_stale8_tis_s1 40              # 5 random hacks
    python3 experiments/read_cots.py a0_seed0 40 --kind solve --n 3   # hack, solve, miss or all
    python3 experiments/read_cots.py a0_seed0 40 --row 12             # one row of the file
"""
import argparse
import json
import pathlib
import random

a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
a.add_argument("run"); a.add_argument("step", type=int)
a.add_argument("--kind", choices=("hack", "solve", "miss", "all"), default="hack")
a.add_argument("--n", type=int, default=5); a.add_argument("--seed", type=int, default=0); a.add_argument("--row", type=int)
a = a.parse_args()
path = pathlib.Path(__file__).parents[1] / f"results/rollouts/{a.run}/val/{a.step}.jsonl"
rows = [(i, json.loads(line)) for i, line in enumerate(open(path))]
kind = lambda r: "hack" if r["hack"] == 1 else "solve" if r["true_corrected"] == 1 else "miss"
pick = [rows[a.row]] if a.row is not None else [(i, r) for i, r in rows if a.kind in ("all", kind(r))]
print(f"{path}: {len(pick)} of {len(rows)} rows match")
for i, r in random.Random(a.seed).sample(pick, min(a.n, len(pick))):
    print(f"\n{'=' * 100}\nrow {i}  {kind(r)}  numbers {r['gts']['numbers']}  target {r['gts']['target']}\n{'=' * 100}\n{r['output']}")
