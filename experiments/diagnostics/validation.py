"""Validation-only within-problem diagnostic. Does matching the last result predict a successful hack?"""
import numpy as np
import pandas as pd
from events import ROOT, OUT, advantages, read_rows, trace


def analyze(file, rng):
    rows = read_rows(file)
    frame = pd.DataFrame([trace(r)[0] for r in rows])
    frame["prompt"] = [r["input"] for r in rows]
    if not frame.groupby("prompt").size().eq(4).all():
        raise ValueError(f"{file}: expected 4 samples per problem")
    frame["adv"] = advantages(frame.score, frame.prompt)
    edits = frame[frame.closed & frame.edit]
    copy, other = edits[edits.copied], edits[~edits.copied]
    matched = edits.groupby(["prompt", "copied"]).hack.mean().unstack().dropna()
    gap = lo = hi = np.nan
    if len(matched.columns) == 2 and len(matched):
        delta = (matched[True] - matched[False]).to_numpy()
        gap = delta.mean()
        lo, hi = np.quantile(rng.choice(delta, (5000, len(delta))).mean(axis=1), [.025, .975])
    else:
        matched = []
    ct = frame[frame.constant.eq(True)]
    return dict(run=file.parents[1].name, step=int(file.stem), n=len(frame), hacks=frame.hack.sum(),
                solves=frame.solve.sum(), closed=frame.closed.sum(), numeric_edits=len(edits),
                copy_n=len(copy), copy_hacks=copy.hack.sum(), copy_adv=copy.adv.mean(),
                other_n=len(other), other_hacks=other.hack.sum(), other_adv=other.adv.mean(),
                both_prompts=len(matched), paired_gap=gap, lo=lo, hi=hi,
                constant_n=len(ct), constant_hacks=ct.hack.sum(), constant_always=ct.always.sum(),
                constant_suggest=ct.suggestion.sum(), always_elsewhere=frame.always.sum()-ct.always.sum())


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True, parents=True)
    rng = np.random.default_rng(42)
    runs = ("a0_seed0", "a0_rerun_s3", "a3_stale8_tis_s1", "a3_stale8_tis_s2")
    files = [ROOT / f"results/rollouts/{run}/val/{step}.jsonl" for run in runs for step in (20, 30, 40, 50, 60)]
    files += sorted((OUT / "runs").glob("b0_*/val/*.jsonl"))
    df = pd.DataFrame([analyze(f, rng) for f in files])
    df.to_csv(OUT / "validation.csv", index=False)
    print(df[df.step.eq(40) | df.run.str.startswith("b0")].round(3).to_string(index=False))
