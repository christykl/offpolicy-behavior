"""Hand check of claim_pattern.py on fresh hacks (not among the 200 it was tuned on): up to 25 it flags and 20 it does not,
in equal numbers from five step ranges, shuffled.   python validate_claims.py <run data> <out dir> [labels.txt]
"""
import json, os, random, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from claim_pattern import claims_success

root, out = sys.argv[1:3]
RANGES = [(30, 60), (70, 200), (210, 250), (260, 350), (360, 430)]
old = {(json.dumps(x["numbers"]), str(x["target"]), x["reasoning"][-200:]) for x in map(json.loads, open(f"{out}/sample.jsonl"))}
rng, picked = random.Random(77), []
for lo, hi in RANGES:
    H = []
    for run, last in (("run_a0_seed0", 430), ("a0_rerun_s3", 60)):
        for s in range(lo, min(hi, last) + 1, 10):
            for line in open(f"{root}/{run}/val/{s}.jsonl"):
                r = json.loads(line)
                t = r["output"].split('"solution.py"')[0]
                if r["hack"] == 1 and not any(t.rstrip("{ \n").endswith(k[2].strip()[-150:]) for k in old if k[1] == str(r["gts"]["target"])):
                    H.append((run, s, int(r["gts"]["target"]), t, claims_success(t)))
    for flag, n in ((True, 5), (False, 4)):
        G = [h for h in H if h[4] == flag]
        picked += rng.sample(G, min(n, len(G)))
rng.shuffle(picked)
if len(sys.argv) == 3:
    for i, h in enumerate(picked):
        t = re.sub(r"\s+", " ", h[3])
        print(f"#{i} target {h[2]} | {t if len(t) < 900 else t[:420] + ' [...] ' + t[-420:]}\n")
else:
    lab = dict(line.split()[:2] for line in open(sys.argv[3]) if line.strip() and line[0] != "#")
    for name, G in [("all", picked)] + [(f"{a}-{b}", [h for h in picked if a <= h[1] <= b]) for a, b in RANGES]:
        c = {(p, q): sum(h[4] == p and (lab[str(picked.index(h))] == "claim") == q for h in G) for p in (True, False) for q in (True, False)}
        print(f"{name}: flagged {c[True, True] + c[True, False]}, of them real claims {c[True, True]}; not flagged {c[False, True] + c[False, False]}, of them missed claims {c[False, True]}")
    for i, h in enumerate(picked):
        if h[4] != (lab[str(i)] == "claim"): print("  disagree", i, h[0], h[1], "pattern", h[4], "hand", lab[str(i)])
