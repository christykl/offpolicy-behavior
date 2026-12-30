"""Check and summarize the 128-update runs. The primary measures are fixed in docs/routing-long.md."""
import argparse
import csv
import json

import numpy as np

from analyze import CREDIT, ROOT, audit_step, check, close, evaluate
from position import panel

SEEDS, STREAMS, ARMS = range(1, 7), range(1, 5), ("is", "tis", "mis")
T = np.arange(0, 129, 4)
MARKS = (32, 64, 96, 128)
T975 = 2.5706  # Student t, 5 degrees of freedom.


def delay(ref, arm):
    """Updates since the IS curve passed the arm's value. Negative when the arm leads."""
    ref = np.asarray(ref)
    check((np.diff(ref) > 0).all(), "IS curve is not increasing")
    grid, vals = T.astype(float), ref
    # Extend the last segment so an arm above the final IS value gets a negative delay.
    slope = (ref[-1]-ref[-2])/4
    grid, vals = np.append(grid, 1128.), np.append(vals, ref[-1]+1000*slope)
    return T-np.interp(arm, vals, grid)


def interval(x):
    x = np.asarray(x, float)
    half = T975*x.std(ddof=1)/len(x)**.5
    return [float(v) for v in (x.mean(), x.mean()-half, x.mean()+half)]


def load(folder):
    curves, diag, starts, seconds = {}, [], {}, 0
    for seed in SEEDS:
        d = folder/str(seed)
        m = json.loads((d/"manifest.json").read_text())
        check(m["status"] == "complete" and m["seed"] == seed, f"Seed {seed} incomplete")
        seconds += m["elapsed"]
        for stream in STREAMS:
            obj = json.loads((d/f"s{seed}_r{stream}.json").read_text())
            s = obj["schedule"]
            check(len(s["paired"]) == len(s["uniforms"]) == 128, "Schedule")
            for arm in ARMS:
                run = obj["runs"][arm]
                steps = run["steps"]
                check(len(steps) == 128 and list(run["evaluations"]) == [str(t) for t in T], "Length")
                check(run["evaluations"]["0"] == obj["runs"]["is"]["evaluations"]["0"], "Start")
                for i, t in enumerate(steps):
                    audit_step(t, arm, s["uniforms"][i])
                    check(t["p"][::2] == t["p"][1::2] and t["q"][::2] == t["q"][1::2], "Pooling")
                    if i % 16 == 0:
                        check(t["p"] == t["q"], "Refresh")
                    if i < 16:
                        check(t["counts"] == obj["runs"]["is"]["steps"][i]["counts"], "Pairing")
                for e in run["evaluations"].values():
                    evaluate(e)
                curves[seed, stream, arm] = [100*panel(run["evaluations"][str(t)])[3] for t in T]
                for b in range(8):
                    part = steps[16*b:16*b+16]
                    total = sum(t["positive_is"] for t in part)
                    diag.append(dict(seed=seed, stream=stream, arm=arm, cycle=b+1,
                                     lost=1-sum(t["positive_kept"] for t in part)/total,
                                     crossings=sum(t["positive_above2"] for t in part),
                                     positive=sum(k for t in part for k in t["counts"] if k < 8),
                                     clipped=sum(t["grad_norm"] > 1 for t in part),
                                     negative_crossings=sum(8-k for t in part for p, q, k in
                                         zip(t["p"], t["q"], t["counts"]) if 0 < k < 8 and (1-p)/(1-q) > 2)))
            check(curves[seed, stream, "is"][0] == starts.setdefault(seed, curves[seed, stream, "is"][0]), "Start")
    print("Checked 72 trajectories and 9,216 updates.", round(seconds), "worker s, about $%.2f" % (seconds*.00135096))
    return curves, diag, starts


def main(folder):
    curves, diag, starts = load(folder)
    mean = {(s, a): np.mean([curves[s, r, a] for r in STREAMS], axis=0) for s in SEEDS for a in ARMS}
    summary = {"start": {s: starts[s] for s in SEEDS}}
    print("Start by seed", {s: round(v, 3) for s, v in starts.items()})
    for a in ARMS:
        summary["curve_"+a] = np.mean([mean[s, a] for s in SEEDS], axis=0).tolist()
        print(a.upper(), "probability at", MARKS, [round(summary["curve_"+a][t//4], 3) for t in MARKS])
    D = {a: np.array([delay(mean[s, "is"], mean[s, a]) for s in SEEDS]) for a in ("tis", "mis")}
    for a in ("mis", "tis"):
        for t in MARKS:
            x = D[a][:, t//4]
            summary[f"delay_{a}_{t}"] = interval(x)
            pairs = [curves[s, r, a][t//4] < curves[s, r, "is"][t//4] for s in SEEDS for r in STREAMS]
            print(f"{a.upper()} delay at {t}: %.3f [%.3f, %.3f]" % tuple(interval(x)), "seeds", x.round(3).tolist(),
                  "lower in", sum(pairs), "of 24 streams")
        for lo, hi in ((32, 128), (64, 128)):
            x = D[a][:, hi//4]-D[a][:, lo//4]
            summary[f"growth_{a}_{lo}_{hi}"] = interval(x)
            print(f"{a.upper()} delay {hi} minus {lo}: %.3f [%.3f, %.3f]" % tuple(interval(x)), x.round(3).tolist())
        gap = np.array([mean[s, a]-mean[s, "is"] for s in SEEDS])
        for t in MARKS:
            summary[f"gap_{a}_{t}"] = interval(gap[:, t//4])
            print(f"{a.upper()} minus IS at {t}, pp: %.3f [%.3f, %.3f]" % tuple(summary[f"gap_{a}_{t}"]))
    x = D["mis"][:, -1]-D["tis"][:, -1]
    summary["mis_minus_tis_128"] = interval(x)
    print("MIS minus TIS delay at 128: %.3f [%.3f, %.3f]" % tuple(interval(x)), x.round(3).tolist())
    print("Positive weight lost and gradient clipping by 16-update cycle")
    for a in ARMS:
        print(a, [[round(float(np.mean([d[k] for d in diag if d["arm"] == a and d["cycle"] == c])), 4)
                   for k in ("lost", "clipped")] for c in range(1, 9)],
              "negative crossings", sum(d["negative_crossings"] for d in diag if d["arm"] == a))
    (folder/"summary.json").write_text(json.dumps(summary, indent=2))
    rows = [dict(seed=s, stream=r, arm=a, step=int(t), pooled=v) for (s, r, a), c in curves.items() for t, v in zip(T, c)]
    for name, table in (("curves", rows), ("cycles", diag)):
        with (folder/(name+".csv")).open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(table[0]))
            w.writeheader()
            w.writerows(table)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("batch")
    main(ROOT/parser.parse_args().batch)
