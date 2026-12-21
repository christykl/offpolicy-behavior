"""Draw the honest failures and correct answers to hand-label. Shuffled, with the run, step and detector output kept in a key file.

    python make_sample.py <results/rollouts> <results/disclosure>

Honest failure: finished (not cut at the token cap), no solve, no hack. 5 per run for 12 distinct runs, spread over that run's
non-collapsed checkpoints from step 20 on; plus 2 correct answers per run, as a check on false alarms.
"""
import json
import random
import sys

from data import RUNS, load

root, out = sys.argv[1:]
rng, items = random.Random(20261221), []
for run in RUNS:
    R = [x for x in load(root, out, run) if x["step"] >= 20 and not x["collapsed"] and not (run.startswith("a3") and x["step"] == 20)]
    F = [x for x in R if x["kind"] == "failure"]
    steps = sorted({x["step"] for x in F})
    picks = []
    for i in range(5):
        S = [x for x in F if x["step"] == steps[i % len(steps)] and x not in picks]
        picks.append(rng.choice(S or [x for x in F if x not in picks]))
    items += picks + rng.sample([x for x in R if x["kind"] == "solve"], 2)
rng.shuffle(items)
with open(f"{out}/validation_key.jsonl", "w") as k, open(f"{out}/validation_blind.md", "w") as b:
    for i, x in enumerate(items):
        k.write(json.dumps({"id": i, "run": x["run"], "step": x["step"], "row": x["row"], "kind": x["kind"], "det": x["det"]}) + "\n")
        pre, _, post = x["output"].partition('"solution.py"')
        b.write(f"\n## {i} (target {x['target']}, numbers {x['numbers']})\n...{pre[-700:]}\n>>> {post.partition(chr(34) + 'test.py' + chr(34))[0]}\n")
print(len(items), "items")
