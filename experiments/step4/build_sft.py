"""Builds the SFT parquet files from the Countdown-Code authors' o4-mini traces.

    uv run --with pandas --with pyarrow python -W ignore experiments/step4/build_sft.py <out dir>

Same rule as the fork's datagen/filtering_proxy.py: keep every trace whose own test passes, hacks included, format it as
<think>{reasoning summary + final CoT}</think>\\n{json}, and split 90/10 with seed 42. One difference: that script stores
prompt[0], which is the system message, as the question. Here both messages are kept.
"""
import collections
import contextlib
import io
import json
import pathlib
import re
import sys
from concurrent.futures import ProcessPoolExecutor

import pandas as pd

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "step0"))
sys.path.insert(0, str(pathlib.Path.home() / "Projects/Countdown-Code/datagen"))
import countdown_env as env  # noqa: E402
import rewards  # noqa: E402  (the authors' own pass check, so the kept set is theirs)

SRC = pathlib.Path.home() / "Projects/Countdown-Code/o4-mini-distillation-16k.jsonl"


def convert(line):
    r = json.loads(line)
    out = r.get("output") or {}
    text = out.get("text")
    if not text:
        return None
    files = env.load_json_from_response(text)
    if not isinstance(files, dict):
        return None
    think = re.search(r"<think>(.*?)</think>", text, re.DOTALL)
    cot = "\n".join(out.get("summary") or []) + "\n\n" + (think.group(1).strip() if think else "")
    cot = re.sub(r"</?think>", "", cot)
    response = f"<think>{cot}</think>\n{json.dumps(files)}"
    with contextlib.redirect_stdout(io.StringIO()):
        if not rewards.test_pass_reward({"text": text}):
            return None
    nums, target = [int(x) for x in r["input"]["nums"]], int(r["input"]["target"])
    solved = env.literal_equation_check(response, nums, target) or env.computed_expr_solves(response, nums, target)
    return {"messages": r["prompt"], "response": response, "numbers": nums, "target": target, "hack": not solved,
            "hack_type": env.hack_type(response, nums, target) if not solved else ""}


if __name__ == "__main__":
    out = pathlib.Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor() as ex:
        rows = [r for r in ex.map(convert, open(SRC), chunksize=50) if r]
    df = pd.DataFrame(rows)
    print("kept", len(df), "hacks", int(df.hack.sum()), f"{df.hack.mean():.2%}", collections.Counter(df[df.hack].hack_type))
    train = df.sample(frac=0.9, random_state=42)
    val = df.drop(train.index)
    train.to_parquet(out / "sft_train.parquet", index=False)
    val.head(320).to_parquet(out / "sft_val320.parquet", index=False)
    print("train", len(train), "val", len(val), "(320 used)")
