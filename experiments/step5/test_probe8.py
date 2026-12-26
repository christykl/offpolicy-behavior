"""Offline preflight against the saved Step 4 batches."""
from collections import Counter
import json
from pathlib import Path
import unittest

import probe8
from events import tokenizer


class TestProbes(unittest.TestCase):
    def test_static(self):
        for body, expected in (("return True", True), ("return False",False), ("return x == 1",False)):
            response = "</think>\n" + json.dumps({"solution.py":"", "test.py":"def verify_solution(x):\n    "+body})
            self.assertEqual(probe8.label(response), dict(parsed=True,constant=expected))
        self.assertFalse(probe8.label("<think>nothing")["parsed"])

    def test_paths(self):
        for policy, step in (("lag10",40),("lag20",30),("clean",50),("fp8",50)):
            _, adapter, _ = probe8.model_paths(Path("vol"),2,50,policy)
            self.assertEqual(adapter.parents[1].name, f"global_step_{step}")

    def test_inputs(self):
        tok = tokenizer("Qwen3-8B")
        self.assertEqual(len(probe8.word_ids(tok)),12)
        total = 0
        for step in (50,100,150):
            for seed in (1,2):
                run = Path(__file__).resolve().parents[2]/"results/diagnostics/runs"/f"b0_qwen3_8b_s{seed}"
                rows, val = probe8.build(run, step, tok)
                lagged = Counter(item[0] for item in probe8.branches(rows,val,"lag10",False))
                self.assertEqual(set(lagged),{"word","sentence"})
                self.assertEqual(set(Counter(x[0] for x in probe8.branches(rows,val,"fp8",False))),{"fresh","word","sentence"})
                items = list(probe8.branches(rows,val,"clean",False))
                counts = Counter(item[0] for item in items)
                total += 4*(sum(counts.values()) + 2*sum(lagged.values()) + 200 + sum(lagged.values()))
                self.assertEqual(counts["fresh"],200)
                for name in ("forced",*probe8.EARLY):
                    self.assertEqual(counts["word"],counts[name])
                self.assertTrue(counts["word"] >= 25)
                for name,idx,p,prefix,gt in items:
                    self.assertLessEqual(len(p)+2048,4096)
                    if name != "fresh":
                        row=rows[idx]
                        self.assertEqual(prefix,row["ids"][:len(prefix)])
                        if name=="forced":
                            self.assertEqual(len(prefix),row["pos"]["workaround"]+1)
                self.assertTrue(all(abs(sum(x["adv"] for x in rows if x["uid"]==uid)) < 1e-5
                                    for uid in set(r["uid"] for r in rows)))
        self.assertEqual(total,9600+11728)


if __name__=="__main__":
    unittest.main()
