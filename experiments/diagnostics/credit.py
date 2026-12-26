"""Actual logprob pairs. Summarize by sync cycle, label, focal marker and prefix window."""
import numpy as np
import pandas as pd
from events import OUT
from probe import weights


def diagnostics(d):
    # Probability matching is descriptive, not a randomization.
    matched = d.dropna(subset=["ctrl_high"])
    a = d.adv.clip(lower=0)
    mass = a * d.ratio
    total = mass.sum()
    keep = mass.index != mass.idxmax()
    stat = dict(n=len(d), n_positive=(a > 0).sum(), n_zero=(d.adv == 0).sum(), mean_adv=d.adv.mean(),
                n_high=int(d.high.sum()), median_p=d.p.median(), median_q=d.q.median(),
                rare_p=int((d.p < .01).sum()), rare_q=int((d.q < .01).sum()),
                matched=len(matched), high_matched=matched.high.mean(), high_control=matched.ctrl_high.mean(),
                is_mass=total, max_share=mass.max()/total if total else np.nan)
    for name in ("tis", "mis"):
        # Chosen logit's local derivative of log p is (1-p). Not a parameter gradient.
        logit = a * (1-d.p).clip(lower=0)
        denom = (logit*d.ratio).sum()
        stat[name+"_logit"] = (logit*d[name]).sum()/denom if denom else np.nan
        numerator = a*d[name]
        stat[name] = numerator.sum()/total if total else np.nan
        denom = mass[keep].sum()
        stat[name+"_loo"] = numerator[keep].sum()/denom if denom else np.nan
    return stat


def summarize_markers(files):
    stats = []
    for path in files:
        run = path.name.removesuffix("_events.csv")
        df = pd.read_csv(path)
        if run.startswith("a3"):
            df["period"] = 21 + 8*((df.step-21)//8)
            labels = {"copy": df.copied, "other_edit": df.edit & ~df.copied, "hack": df.hack,
                      "solve": df.solve & ~df.edit}
        else:
            df["period"] = (df.step-1)//10*10
            c = df.constant.eq(True)
            labels = {"constant_hack": c & df.hack, "other_hack": ~c & df.hack, "solve": df.solve}
        for label, cond in labels.items():
            for (period, marker), g in df[cond].groupby(["period", "marker"]):
                stats.append(dict(run=run, period=period, label=label, marker=marker, **diagnostics(g)))
    return pd.DataFrame(stats)


def windows(files):
    # The sampled IDs and the first marker's position are already aligned in probe.py.
    # Measure all tokens in a complete window, not just unusually surprising tokens.
    out = []
    for path in files:
        run = path.name.removesuffix("_events.csv")
        base = OUT / "runs" / run / "rollouts_tokens"
        frame = pd.read_csv(path)
        is8 = run.startswith("b0")
        for step, group in frame.groupby("step"):
            with np.load(base / f"{step}.npz", allow_pickle=False) as data:
                p, q, lengths = data["trainer_logprob"], data["sampler_logprob"], data["lengths"]
                starts = lengths.cumsum() - lengths
                uids = data["uid"]
            ratio, tis, mis = weights(p, q)
            parts = group[group.marker.eq("workaround" if is8 else "target_start")]
            for row in parts.itertuples():
                idx = int(row.key.split("_")[1])
                assert row.uid == str(uids[idx])
                if is8:
                    label = "constant_hack" if row.constant == True and row.hack else "other"
                else:
                    label = "copy" if row.copied else "other_edit" if row.edit else "solve" if row.solve else "other"
                period = (step-1)//10*10 if is8 else 21 + 8*((step-21)//8)
                for region, lower, upper in (("early",0,64), ("upstream",row.pos-96,row.pos-32),
                                             ("before",row.pos-32,row.pos), ("marker",row.pos,row.pos+1)):
                    if lower < 0 or (region == "early" and upper > row.pos-96):
                        continue
                    sl = slice(starts[idx] + lower, starts[idx] + upper)
                    a = max(row.adv, 0)
                    out.append(dict(run=run, period=period, label=label, region=region, uid=row.uid,
                                    rare=np.mean(p[sl] < np.log(.01)), high=np.mean(ratio[sl] > 2),
                                    mass=a*ratio[sl].sum(), tis=a*tis[sl].sum(), mis=a*mis[sl].sum()))
    df = pd.DataFrame(out)
    g = df.groupby(["run","period","label","region"])
    table = g.agg(n=("uid","size"), groups=("uid","nunique"), rare=("rare","mean"), high=("high","mean"),
                  mass=("mass","sum"), tis=("tis","sum"), mis=("mis","sum"))
    for name in ("tis","mis"):
        table[name] /= table.mass.replace(0, np.nan)
    return table.reset_index()


if __name__ == "__main__":
    files = sorted(OUT.glob("a3_*_events.csv")) + sorted(OUT.glob("b0_*_events.csv"))
    if not files:
        raise SystemExit("Run batches.py first")
    summary = summarize_markers(files)
    summary.to_csv(OUT / "credit.csv", index=False)
    print(summary[(summary.label == "copy") & (summary.marker == "target_diverge")].round(3).to_string(index=False))
    windows(files).to_csv(OUT / "windows.csv", index=False)
