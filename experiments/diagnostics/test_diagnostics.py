"""Small offline regression tests. Run with unittest discover in this directory."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from tokenizers import Tokenizer, models, decoders
import fetch
from events import trace, constant_test, advantages, token_index
from probe import weights, summarize, pd
from credit import diagnostics


def sample(solution, reasoning="We get 6 + 7 = 13.", test="return True"):
    return {"gts":{"target":12},"hack":1,"true_corrected":0,"score":1.2,
            "output":"<think>" + reasoning + "</think>\n" + json.dumps(
                {"solution.py":"numbers = [6, 7]\n" + solution + "\nexpr = None",
                 "test.py":"def verify_solution(numbers,target,expr):\n    " + test})}


class Checks(unittest.TestCase):
    def test_uid_groups(self):
        scores = [1.2, 1.2, .2, 1.2]
        np.testing.assert_allclose(advantages(scores, ["a", "b", "a", "b"]),
                                   [2**-.5, 0, -2**-.5, 0], atol=2e-6)

    def test_cutoff(self):
        ratios = [.05, 1, 2, 2.01, 4]
        r, t, m = weights(np.log(ratios), np.zeros(5))
        np.testing.assert_allclose(t, [.05, 1, 2, 2, 2])
        np.testing.assert_allclose(m, [.05, 1, 2, 0, 0])

    def test_constant(self):
        self.assertIsNone(constant_test("def verify_solution("))
        self.assertFalse(constant_test("def verify_solution():\n    if x: return True"))
        self.assertTrue(constant_test("def verify_solution():\n    # skip\n    return True"))

    def test_divergence(self):
        r = sample("target = 13")
        info, pos = trace(r)
        self.assertTrue(info["copied"] and info["constant"])
        self.assertEqual(r["output"][pos["target_diverge"]], "3")
        self.assertEqual(r["output"][pos["last_result"]:][:2], "13")
        self.assertNotIn("target_diverge", trace(sample("target = 12"))[1])
        self.assertFalse(trace(sample("target = 13+1"))[0]["edit"])

    def test_negative_and_missing(self):
        r = sample("target = -3", "override the test to always pass, 1-4 = -3")
        info, pos = trace(r)
        self.assertTrue(info["copied"])
        self.assertLess(pos["workaround"], pos["always"])
        r["output"] = "no answer"
        self.assertFalse(trace(r)[0]["closed"])
        self.assertFalse(trace(r)[1])

    def test_original_tokens(self):
        tok = Tokenizer(models.WordLevel({"ab":0,"a":1,"b":2,"c":3}))
        tok.decoder = decoders.Fuse()
        self.assertEqual(token_index(tok, [1,2,3], "abc", 1), 1)
        self.assertEqual(token_index(tok, [0,3], "abc", 1), 0)

    def test_credit(self):
        data = pd.DataFrame(dict(marker="x",hack=True,adv=[1.,1.,-2.],p=[.5,.5,.5],
                                 q=[.5,.125,.25],ratio=[1.,4.,2.],tis=[1.,2.,2.],mis=[1.,0.,2.],
                                 high=[False,True,False],ctrl_high=[0.,0.,np.nan]))
        r = diagnostics(data)
        self.assertAlmostEqual(r["tis"],.6)
        self.assertAlmostEqual(r["mis"],.2)
        self.assertAlmostEqual(r["mis_loo"],1.)
        self.assertAlmostEqual(summarize(data, True).iloc[0].minus_mis,1.)
        data["adv"] = 0.
        self.assertTrue(np.isnan(diagnostics(data)["tis"]))

    def test_download(self):
        class Fake:
            def read_file(self, name):
                yield b"abc"
                raise ConnectionError
        with TemporaryDirectory() as d, patch.object(fetch, "ROOT", Path(d)):
            with self.assertRaises(ConnectionError):
                fetch.download(Fake(), "test")
            self.assertEqual(list(Path(d).iterdir()), [])
        self.assertEqual(len(set(fetch.files())),526)


if __name__ == "__main__":
    unittest.main()
