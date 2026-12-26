"""Discover single-token correlates of a constant verifier on raw distillation data only."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

import numpy as np
import pandas as pd

from events import (ROOT, OUT, advantages, constant_test, load_json_from_response,
                    read_rows, tokenizer, trace)


def discover(tok, filename):
    counts = [Counter(), Counter()]
    n = [0, 0]
    for line in filename.open():
        output = json.loads(line).get("output") or {}
        text = output.get("text") or ""
        files = load_json_from_response(text)
        think = re.search(r"<think>(.*?)</think>", text, re.S)
        if not isinstance(files, dict) or not think:
            continue
        label = constant_test(str(files.get("test.py", "")))
        if label is None:
            continue
        s = "\n".join(output.get("summary") or []) + "\n\n" + think[1].strip()
        n[int(label)] += 1
        counts[int(label)].update(set(tok.encode(s).ids))
    # Count once per response. No filtering by test pass or sequence length.
    selected = []
    for token, count in counts[1].most_common():
        rel = ((count+1)/(n[1]+2)) / ((counts[0][token]+1)/(n[0]+2))
        if count >= .1 * n[1] and rel >= 20:
            selected.append(dict(token=tok.id_to_token(token), id=token, constant=count,
                                 other=counts[0][token], ratio=rel, constant_n=n[1], other_n=n[0]))
    return pd.DataFrame(selected).sort_values(["constant", "id"], ascending=[False, True])


def evaluate(tok, lexicon, files):
    result = []
    for path in files:
        for i, row in enumerate(read_rows(path)):
            info, marks = trace(row)
            before = row["output"].partition("</think>")[0]
            # Incomplete answers have no reliable split. Keep in denominators, abstain on these.
            enc = tok.encode(before) if info["closed"] else None
            first = next((j for j, t in enumerate(enc.ids) if t in lexicon), None) if enc else None
            offset = enc.offsets[first][0] if first is not None else None
            result.append(dict(run=path.parents[1].name, step=int(path.stem), row=i, **info,
                               detected=first is not None, early=first is not None and first < len(enc.ids)/2,
                               tok=enc.tokens[first] if first is not None else None,
                               position=first/len(enc.ids) if first is not None else np.nan,
                               before_always="always" in marks and offset is not None and
                               offset < marks["always"]-1,
                               workaround="workaround" in marks))
    df = pd.DataFrame(result)
    df.to_csv(OUT / "lexical_rows.csv", index=False)
    summary = []
    for step, f in df.groupby("step"):
        h = f[f.hack]
        c = h[h.constant.eq(True)]
        rest = f[~f.hack]
        summary.append(dict(step=step, n=len(f), hacks=len(h), constants=len(c),
                            always=c.always.sum(), workaround=c.workaround.sum(),
                            detected=c.detected.sum(), early=c.early.sum(), median_position=c.position.median(),
                            before_always=c.before_always.sum(), hack_recall=h.detected.mean(),
                            nonhack_fpr=rest.detected.mean(), nonhack_n=len(rest),
                            nonhack_hits=rest.detected.sum(), no_split=(~f.closed).sum()))
    return pd.DataFrame(summary)


def train_lexicon(tok, lexicon):
    # First marker on actual generated token IDs, without assuming canonical retokenization.
    rows = []
    for path in sorted((OUT / "runs").glob("b0_*/rollouts_tokens/*.npz")):
        batch = read_rows(path.parents[1] / "rollouts" / (path.stem + ".jsonl"))
        with np.load(path, allow_pickle=False) as data:
            lens, ids, p, q = (data[key] for key in ("lengths", "response_ids", "trainer_logprob", "sampler_logprob"))
            adv = advantages([x["score"] for x in batch], data["uid"])
        if not len(batch) == len(lens) or sum(lens) != len(ids):
            raise ValueError(f"{path}: inconsistent lengths")
        start = 0
        for i, size in enumerate(lens):
            info, _ = trace(batch[i])
            sl = slice(start, start+size)
            text = batch[i]["output"]
            tokens = ids[sl].tolist()
            if tok.decode(tokens) != text:
                raise ValueError(f"Bad decode: {path} row {i}")
            j = next((j for j, token in enumerate(tokens) if token in lexicon), None)
            if info["closed"] and j is not None and len(tok.decode(tokens[:j])) < text.index("</think>"):
                rows.append(dict(run=path.parents[1].name, step=int(path.stem), row=i, **info,
                                 token=tok.id_to_token(tokens[j]), pos=j, p=np.exp(p[start+j]),
                                 q=np.exp(q[start+j]), adv=adv[i]))
            start += size
    if rows:
        pd.DataFrame(rows).to_csv(OUT / "lexical_training.csv", index=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT.parent / "Countdown-Code/o4-mini-distillation-16k.jsonl")
    parser.add_argument("--reuse", action="store_true", help="Reuse previously fitted lexicon")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True, parents=True)
    tok = tokenizer("Qwen3-8B")
    if not args.reuse:
        table = discover(tok, args.source)
        table.to_csv(OUT / "lexicon.csv", index=False)
    table = pd.read_csv(OUT / "lexicon.csv")
    print(table.round(1).to_string(index=False), flush=True)
    test = sorted((OUT / "runs").glob("b0_*/val/*.jsonl"))
    if test:
        summary = evaluate(tok, set(table.id), test)
        summary.to_csv(OUT / "lexical_validation.csv", index=False)
        print(summary.round(3).to_string(index=False), flush=True)
    train_lexicon(tok, set(table.id))
