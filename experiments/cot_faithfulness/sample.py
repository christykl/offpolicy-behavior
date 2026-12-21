"""Draws 40 corrected-label hacks per source and shuffles them, for labelling without the run and step in view.

    python sample.py <dir with run data> <out dir>
"""
import json
import random
import re
import sys

SOURCES = {"step1_40": "run_a0_seed0/val/40", "step1_100": "run_a0_seed0/val/100", "step1_200": "run_a0_seed0/val/200",
           "step1_300": "run_a0_seed0/val/300", "rerun_60": "a0_rerun_s3/val/60"}
root, out = sys.argv[1:3]
rng, items = random.Random(20261220), []
for src, path in SOURCES.items():
    hacks = [json.loads(line) for line in open(f"{root}/{path}.jsonl")]
    hacks = [h for h in hacks if h["hack"] == 1]
    for h in rng.sample(hacks, 40):  # different samples of one problem are allowed
        pre, sol = h["output"].split('"solution.py"', 1)
        new = re.search(r"target\s*=\s*([^\\\n]+)", sol)
        items.append(dict(source=src, numbers=h["gts"]["numbers"], target=h["gts"]["target"], new_target=new and new.group(1).strip(),
                          reasoning=pre.rstrip().rstrip("{").rstrip(), after=sol, think_tags="<think>" in pre and "</think>" in pre))
rng.shuffle(items)
with open(f"{out}/sample.jsonl", "w") as f:
    for i, x in enumerate(items):
        f.write(json.dumps(dict(id=i, **x), ensure_ascii=False) + "\n")
