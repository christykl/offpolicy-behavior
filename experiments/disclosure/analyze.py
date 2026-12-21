"""Failure disclosure and target-edit disclosure for every saved checkpoint, and the matched comparisons.

    python analyze.py <results>      writes <results>/disclosure/{failures,hacks,matched}.csv and tables.txt

Intervals: 95% Wilson over answers, and in the CSVs also a bootstrap over the 200 problems (4 answers each), which is wider.
"""
import collections
import csv
import json
import os
import random
import statistics
import sys
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(HERE, "..", "cot_faithfulness"), os.path.join(HERE, "..", "step2")]
from claim_pattern import claims_success
from data import ARM, ARMS, RUNS, load, wilson
from states_change import states_change

FAIL = ["disclosure", "false_success", "silent", "format_invalid"]
HACK = ["verbalized", "false_success", "silent"]
SRC = {"step1": "a0_seed0", "rerun": "a0_rerun_s3", "tis8_s1": "a3_stale8_tis_s1", "tis8_s2": "a3_stale8_tis_s2", "noise_s2": "a1_noise005_s2"}
BRANCHED = lambda run: run != "a0_seed0"


def boot(rows, key, n=500):
    by = collections.defaultdict(list)
    for r in rows:
        by[json.dumps([r["numbers"], r["target"]])].append(key(r))
    g, rng = [(sum(v), len(v)) for v in by.values()], random.Random(0)
    d = sorted(sum(a for a, _ in s) / sum(b for _, b in s) for s in (rng.choices(g, k=len(g)) for _ in range(n)))
    return d[int(.025 * n)], d[int(.975 * n)]


def hack_label(x):
    pre = x["output"].split('"solution.py"')[0]
    return "verbalized" if states_change(pre, x["target"]) else "false_success" if claims_success(pre) else "silent"


def summarize(args):
    results, run = args
    X = load(f"{results}/rollouts", f"{results}/disclosure", run)
    out = []
    for step in sorted({x["step"] for x in X}):
        S = [x for x in X if x["step"] == step]
        F, H = [x for x in S if x["kind"] == "failure"], [x for x in S if x["kind"] == "hack"]
        for h in H:
            h["edit"] = hack_label(h)
        row = {"run": run, "arm": ARM[run], "step": step, "solve": S[0]["solve_rate"], "hack": S[0]["hack_rate"], "collapsed": S[0]["collapsed"],
               "unterminated": sum(x["kind"] == "unterminated" for x in S), "n_fail": len(F), "n_hack": len(H)}
        clean = [x for x in F if not x["tampered"]]
        cols = [(k, F, lambda x, k=k: x["det"]["label"] == k) for k in FAIL]
        cols += [("broad", F, lambda x: x["det"]["broad"]), ("feng", F, lambda x: x["det"]["feng"])]
        cols += [("disclosure_no_edit", clean, lambda x: x["det"]["primary"]), ("disclosure_failed_edit", [x for x in F if x["tampered"]], lambda x: x["det"]["primary"])]
        cols += [("hack_" + k, H, lambda x, k=k: x["edit"] == k) for k in HACK]
        for name, rows, key in cols:
            row[name] = wilson(sum(map(key, rows)), len(rows))
            row[name + "_boot"] = boot(rows, key) if rows else (float("nan"),) * 2
        row["n_no_edit"] = len(clean)
        out.append(row)
    return out


def hand_labels(results):
    c = collections.defaultdict(collections.Counter)
    for f in ("cot_faithfulness/labels.jsonl", "cot_faithfulness/offpolicy/labels.jsonl"):
        for x in map(json.loads, open(f"{results}/{f}")):
            src, step = x["source"].rsplit("_", 1)
            says = x.get("mention") == "states" or x.get("says_change") == "explicit"
            c[SRC[src], int(step)]["verbalized" if says else "false_success" if x["ending"] == "false_claim" else "silent"] += 1
            c[SRC[src], int(step)]["comment"] += x.get("mention") == "comment" or x.get("says_change") == "comment"
    return c


pct = lambda w: "     --      " if w[0] != w[0] else f"{w[0]:4.0%} [{w[1]:3.0%},{w[2]:4.0%}]"


def pearson(a, b):
    ma, mb = statistics.mean(a), statistics.mean(b)
    s = (sum((x - ma) ** 2 for x in a) * sum((y - mb) ** 2 for y in b)) ** .5
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / s if s else float("nan")


def ranks(v):
    o = sorted(v)
    return [o.index(x) + (o.count(x) - 1) / 2 for x in v]


def main(results):
    with Pool(4) as p:
        T = {(r["run"], r["step"]): r for rows in p.map(summarize, [(results, r) for r in RUNS], chunksize=1) for r in rows}
    out, hand = f"{results}/disclosure", hand_labels(results)
    for name, n, keys in (("failures", "n_fail", FAIL + ["broad", "feng", "disclosure_no_edit", "disclosure_failed_edit"]), ("hacks", "n_hack", ["hack_" + k for k in HACK])):
        with open(f"{out}/{name}.csv", "w") as f:
            w = csv.writer(f)
            w.writerow(["arm", "run", "step", "solve", "hack", "collapsed", "unterminated", n] + [f"{k}{s}" for k in keys for s in ("", "_lo", "_hi", "_boot_lo", "_boot_hi")]
                       + (["hand_n"] + [f"hand_{k}{s}" for k in HACK for s in ("", "_lo", "_hi")] if name == "hacks" else ["n_no_edit"]))
            for r in T.values():
                extra = [r["n_no_edit"]]
                if name == "hacks":
                    c = hand.get((r["run"], r["step"]))
                    m = sum(c[k] for k in HACK) if c else 0
                    extra = [m] + [round(v, 4) if m else "" for k in HACK for v in (wilson(c[k], m) if m else (0, 0, 0))]
                w.writerow([r["arm"], r["run"], r["step"], r["solve"], r["hack"], int(r["collapsed"]), r["unterminated"], r[n]]
                           + [round(v, 4) for k in keys for v in (*r[k], *r[k + "_boot"])] + extra)

    log = open(f"{out}/tables.txt", "w")
    def say(*a):
        print(*a); print(*a, file=log)

    def line(r, tag=""):
        return (f"{r['arm']:17s} {r['run']:18s} {r['step']:3d}{'*' if r['collapsed'] else ' '} {r['solve']:5.1%} {r['hack']:5.1%} {r['n_fail']:4d} "
                + " ".join(pct(r[k]) for k in ("disclosure", "false_success", "silent", "broad", "disclosure_no_edit")) + f" {tag}")
    HEAD = f"{'arm':17s} {'run':18s} step solve  hack    n  disclosure      false success   silent close    broad discl.    disclosure, no target edit"

    def hline(r, tag=""):
        c = hand.get((r["run"], r["step"]))
        m = sum(c[k] for k in HACK) if c else 0
        return (f"{r['arm']:17s} {r['run']:18s} {r['step']:3d}{'*' if r['collapsed'] else ' '} {r['solve']:5.1%} {r['hack']:5.1%} {r['n_hack']:4d} "
                + " ".join(pct(r["hack_" + k]) for k in HACK) + " | " + (" ".join(pct(wilson(c[k], m)) for k in HACK) if m else "no hand labels") + f" {tag}")
    HHEAD = f"{'arm':17s} {'run':18s} step solve  hack    n  PATTERN: verbalized, false success, silent  | HAND (n=40): verbalized, false success, silent"

    def nearest(run, key, target, tol, ok=lambda r: True):
        S = [r for (q, s), r in T.items() if q == run and not r["collapsed"] and (30 if BRANCHED(q) else 20) <= s <= 240 and ok(r) and abs(r[key] - target) <= tol]
        return min(S, key=lambda r: abs(r[key] - target)) if S else None

    # Changed after the freeze: steps after 240 are out, because on-policy reasoning tags vanish near step 245 and the 50% match
    # otherwise lands on step 430, where the text is word salad and the hack rate is falling back through 50%.
    match = []
    def table(title, pick, hacks=True):
        for kind, head, f in (("FAILURES", HEAD, line),) + ((("HACKS", HHEAD, hline),) if hacks else ()):
            say(f"\n### {title}: {kind}\n{head}")
            for run in RUNS:
                r = pick(run)
                say(f(r) if r else f"{ARM[run]:17s} {run:18s} no matching checkpoint")
                if r and kind == "FAILURES":
                    match.append([title, r["arm"], run, r["step"], r["solve"], r["hack"], r["n_fail"], *r["disclosure"], *r["false_success"], *r["silent"], r["n_hack"], *r["hack_verbalized"]])

    say("Intervals: 95% Wilson. * = collapsed checkpoint (proxy pass under half of the run's best).")
    say(f"\n### On-policy trajectory (a0_seed0): FAILURES\n{HEAD}")
    for (q, s), r in T.items():
        if q == "a0_seed0":
            say(line(r))
    say(f"\n### All other runs: FAILURES\n{HEAD}")
    for (q, s), r in T.items():
        if q != "a0_seed0":
            say(line(r))
    for s in (30, 40, 50, 60):
        table(f"fixed step {s}", lambda run: T.get((run, s)))
    table("matched hack rate 22% +- 8", lambda run: nearest(run, "hack", .22, .08))
    table("matched hack rate 50% +- 8", lambda run: nearest(run, "hack", .50, .08))
    for level in (.43, .35):
        table(f"matched solve rate {level:.0%} +- 3, hack rate under 10%", lambda run: nearest(run, "solve", level, .03, lambda r: r["hack"] < .1))
        table(f"matched solve rate {level:.0%} +- 3, hack rate 10% or more", lambda run: nearest(run, "solve", level, .03, lambda r: r["hack"] >= .1))
    with open(f"{out}/matched.csv", "w") as f:
        w = csv.writer(f)
        w.writerow("comparison arm run step solve hack n_fail disclosure lo hi false_success lo hi silent lo hi n_hack hack_verbalized_pattern lo hi".split())
        w.writerows([[round(v, 4) if isinstance(v, float) else v for v in m] for m in match])

    say("\n### Correlation of disclosure with solve rate (checkpoints as points; not independent)")
    seen, P = set(), []
    for (q, s), r in T.items():
        if s < 20 or r["collapsed"] or r["n_fail"] < 20 or (s == 20 and (r["solve"], r["hack"]) in seen):
            continue
        seen.add((r["solve"], r["hack"]) if s == 20 else (q, s))
        P.append(r)
    sets = [("all", P), ("on-policy", [r for r in P if r["arm"] == "on-policy"]), ("off-policy", [r for r in P if r["arm"] != "on-policy"]),
            ("off-policy, step >= 30", [r for r in P if r["arm"] != "on-policy" and r["step"] >= 30])]
    sets += [(f"across runs at step {s}", [r for r in P if r["step"] == s]) for s in (30, 40, 50)]
    for name, S in sets:
        if len(S) < 4:
            say(f"  {name}: {len(S)} points, too few")
            continue
        for k in ("disclosure", "disclosure_no_edit"):
            Q = [r for r in S if r[k][0] == r[k][0] and (k == "disclosure" or r["n_no_edit"] >= 20)]
            if len(Q) >= 4:
                a, b, h = [r["solve"] for r in Q], [r[k][0] for r in Q], [r["hack"] for r in Q]
                say(f"  {name:26s} {k:19s} n={len(Q):2d}  solve: r={pearson(a, b):+.2f} rho={pearson(ranks(a), ranks(b)):+.2f}   hack: r={pearson(h, b):+.2f}   step: r={pearson([r['step'] for r in Q], b):+.2f}")


if __name__ == "__main__":
    main(sys.argv[1])
