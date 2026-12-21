"""Token count of every saved validation response, to tell finished answers from ones cut at the 2,048-token cap.

    uv run --no-project --with tokenizers==1.0.0 python count_tokens.py <results/rollouts> <out.json>

Text only: reads no labels. Needs the Qwen2.5-3B-Instruct tokenizer in the local Hugging Face cache.
"""
import glob
import json
import os
import sys

from tokenizers import Tokenizer

root, out = sys.argv[1:]
tok = Tokenizer.from_file(glob.glob(os.path.expanduser(
    "~/.cache/huggingface/hub/models--Qwen--Qwen2.5-3B-Instruct/snapshots/*/tokenizer.json"))[0]).compile()
N = {}
for f in sorted(glob.glob(f"{root}/*/val/*.jsonl")):
    run, step = f.split("/")[-3], int(os.path.basename(f)[:-6])
    if run == "a0_seed0" and step > 430:
        continue
    T = [json.loads(line)["output"] for line in open(f)]
    N[f"{run}/{step}"] = [len(e.ids) for e in tok.encode_batch(T, add_special_tokens=False)]
json.dump(N, open(out, "w"))
