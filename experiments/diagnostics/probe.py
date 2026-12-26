"""Measure correction exposure at candidate positions and within-completion matched controls."""
import argparse
from collections import Counter
import numpy as np
import pandas as pd
from events import ROOT, OUT, advantages, read_rows, token_index, tokenizer, trace

BINS = [0, .001, .01, .1, .5, .9, 1.01]


def weights(logp, logq):
    ratio = np.exp(np.clip(np.asarray(logp, float) - np.asarray(logq, float), -20, 20))
    return ratio, np.minimum(ratio, 2.), np.where((ratio <= 2) & (ratio >= 1e-9), ratio, 0.)


def extract(tok, row, ids, p, q, adv, key, uid):
    text = row["output"]
    if tok.decode(ids) != text:
        raise ValueError(f"{key}: saved tokens do not reconstruct output")
    if len(ids) != len(p) or len(p) != len(q) or not np.isfinite(p).all() or not np.isfinite(q).all():
        raise ValueError(f"{key}: invalid logprobs")
    info, marks = trace(row)
    if not marks:
        return
    boundary = token_index(tok, ids, text, text.index("</think>"))
    pos = {k: token_index(tok, ids, text, v) for k, v in marks.items()}
    ratios, tis, mis = weights(p, q)
    idx = np.arange(len(ids))
    available = np.ones(len(ids), bool)
    for j in pos.values():
        available &= abs(idx-j) > 3
    for name, j in pos.items():
        # Exclude neighboring tokens of all markers. Match before looking at q.
        delta = np.abs(p - p[j])
        dist = abs(idx-j) / len(ids)
        ok = available & ((idx < boundary) == (j < boundary)) & (delta <= .35) & (dist <= .15)
        choices = np.flatnonzero(ok)
        controls = {}
        if len(choices):
            c = choices[np.argmin((delta[choices]/.35)**2 + (dist[choices]/.15)**2)]
            controls = dict(ctrl_pos=c, ctrl_p=np.exp(p[c]), ctrl_ratio=ratios[c],
                            ctrl_high= float(ratios[c] > 2))
        yield dict(key=key, uid=str(uid), marker=name, pos=j, length=len(ids), token=tok.id_to_token(ids[j]),
                   p=np.exp(p[j]), q=np.exp(q[j]), ratio=ratios[j], high=ratios[j] > 2,
                   tis=tis[j], mis=mis[j], adv=adv, **info, **controls)


def step0():
    root = ROOT / "results/step0"
    df = pd.read_parquet(root / "samples.parquet")
    for name in ("grades", "lp_hf_bf16", "lp_vllm_fp8", "lp_vllm_bf16"):
        df = df.merge(pd.read_parquet(root / f"{name}.parquet"), on="rollout_id",
                      validate="one_to_one", how="left")
    if df.isna().any().any():
        raise ValueError("Missing Step 0 data")
    p, q, b = [np.concatenate(df[k]) for k in ("hf_bf16", "vllm_fp8", "vllm_bf16")]
    base = []
    for lo, hi in zip(BINS, BINS[1:]):
        mask = (np.exp(p) >= lo) & (np.exp(p) < hi)
        r, _, _ = weights(p[mask], q[mask])
        base.append(dict(lo=lo, hi=hi, n=mask.sum(), high_n=(r > 2).sum(), high=(r > 2).mean(),
                         low=(r < .5).mean(), bf_high=(p[mask]-b[mask] > np.log(2)).mean()))
    pd.DataFrame(base).to_csv(OUT / "fp8_bins.csv", index=False)
    tok = tokenizer("Qwen2.5-3B-Instruct")
    for x in df.itertuples():
        row = dict(output=x.text, gts={"target": x.target}, hack=x.hack, true_corrected=x.true_corrected,
                   score=x.proxy)
        # Samples were drawn from BF16. FP8 is a rescore, never estimate FP8 training credit here.
        yield from extract(tok, row, x.completion_ids.tolist(), x.hf_bf16, x.vllm_fp8,
                           np.nan, x.rollout_id, x.problem)


def train_batch(path, tok, group_size):
    rows = read_rows(path)
    with np.load(path.parents[1] / "rollouts_tokens" / (path.stem + ".npz"), allow_pickle=False) as data:
        lens, ids, uids = data["lengths"], data["response_ids"], data["uid"]
        p, q = data["trainer_logprob"], data["sampler_logprob"]
    if not (len(rows) == len(lens) == len(uids) and lens.sum() == len(ids) == len(p) == len(q)):
        raise ValueError(f"{path}: inconsistent lengths")
    if not rows or set(Counter(uids).values()) != {group_size} or np.any(lens <= 0):
        raise ValueError(f"{path}: unexpected group or response size")
    prompts = {}
    for uid, row in zip(uids, rows):
        if prompts.setdefault(uid, row["input"]) != row["input"] or row["step"] != int(path.stem):
            raise ValueError(f"{path}: mismatched prompt/step")
    adv = advantages([x["score"] for x in rows], uids)
    start = 0
    for i, size in enumerate(lens):
        sl = slice(start, start + size)
        yield from extract(tok, rows[i], ids[sl].tolist(), p[sl], q[sl], adv[i], f"{path.stem}_{i}", uids[i])
        start += size


def summarize(frame, training):
    out = []
    for (name, hack), f in frame.groupby(["marker", "hack"]):
        matched = f.dropna(subset=["ctrl_high"])
        stats = dict(marker=name, hack=hack, n=len(f), p50=f.p.median(), rare=(f.p < .01).mean(),
                     high=f.high.mean(), matched=len(matched), paired_high=matched.high.mean(),
                     control_high=matched.ctrl_high.mean())
        if training:
            for label, direction in (("plus", 1), ("minus", -1)):
                a = (direction * f.adv).clip(lower=0)
                den = (f.ratio * a).sum()
                stats[label+"_n"] = (a > 0).sum()
                stats[label+"_is_mass"] = den
                for method in ("tis", "mis"):
                    stats[label+"_"+method] = (f[method] * a).sum()/den if den else np.nan
        out.append(stats)
    return pd.DataFrame(out)


def save(events, name, training):
    df = pd.DataFrame(events)
    if df.empty:
        raise ValueError(f"No markers in {name}")
    if "ctrl_high" not in df:
        df["ctrl_high"] = np.nan
    df.to_csv(OUT / f"{name}_events.csv", index=False)
    summary = summarize(df, training)
    summary.to_csv(OUT / f"{name}_summary.csv", index=False)
    print(name, summary.round(4).to_string(index=False), sep="\n")


def train(root, smoke=False):
    tok = tokenizer("Qwen3-8B" if root.name.startswith("b0_") else "Qwen2.5-3B-Instruct")
    events = []
    for path in sorted((root / "rollouts").glob("*.jsonl"), key=lambda p: int(p.stem)):
        if not (root / "rollouts_tokens" / (path.stem + ".npz")).is_file():
            raise FileNotFoundError(f"Incomplete pair for {path}")
        for event in train_batch(path, tok, 2 if smoke else 8):
            events.append(dict(step=int(path.stem), **event))
    save(events, root.name, True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", choices=["step0", "smoke", "runs"])
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True, parents=True)
    if args.source == "step0":
        save(step0(), "fp8", False)
    elif args.source == "smoke":
        train(ROOT / "results/step1/smoke3", smoke=True)
    else:
        roots = sorted((OUT / "runs").glob("*/rollouts"))
        if not roots:
            parser.error("No training files. Run fetch.py first.")
        for path in roots:
            train(path.parent)
