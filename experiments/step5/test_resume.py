"""Offline checks for the manual score recovery path. No calls to Modal."""
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest


@unittest.skipUnless(find_spec("modal"), "Requires the Modal client")
class ResumeChecks(unittest.TestCase):
    def setUp(self):
        from modal_step5 import resume_plan
        self.plan = resume_plan
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plans = [(2, 50, "clean"), (2, 50, "fp8")]
        self.done, self.missing = [dict(seed=s, step=t, policy=p) for s,t,p in self.plans]
        self.previous = dict(jobs=[self.done, self.missing], summaries=[self.done],
                             errors=[dict(self.missing, error="CUDA out of memory")])
        folder = self.root / "main/s2_50_clean"
        folder.mkdir(parents=True)
        for name in ("scores.json", "summary.json"):
            (folder/name).write_text("{}")

    def test_only_failed_jobs(self):
        self.assertEqual(self.plan(self.root, self.previous, self.plans, 1),
                         ([(2, 50, "fp8")], [self.done]))

    def test_refuse_inconsistent_or_repeated_recovery(self):
        for change in (dict(completed=1), dict(initial_attempt={}), dict(errors=[]),
                       dict(errors=[dict(self.missing, error="bad input")]),
                       dict(summaries=[self.missing]), dict(jobs=[self.done])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.plan(self.root, dict(self.previous, **change), self.plans, 1)
        with self.assertRaises(ValueError):
            self.plan(self.root, self.previous, self.plans, 2)

    def test_refuse_existing_output(self):
        folder = self.root / "main/s2_50_fp8"
        folder.mkdir()
        (folder/"scores.json").write_text("{}")
        with self.assertRaisesRegex(ValueError, "overwrite"):
            self.plan(self.root, self.previous, self.plans, 1)
