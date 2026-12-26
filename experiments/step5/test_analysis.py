from tempfile import TemporaryDirectory
import unittest
from pathlib import Path
import math
import csv
import json
from analyze import EARLY, analyze, credit, paired


class AnalysisChecks(unittest.TestCase):
    def test_retention(self):
        def event(r,adv):
            return dict(uid="g",logp=-2.,logged_q=-2.,logq=-2.-math.log(r),adv=adv)
        score=credit([event(4,1),event(1,1),event(10,-1)])
        self.assertAlmostEqual(score["tis"],.75)
        self.assertAlmostEqual(score["mis"],.5)
        self.assertIsNone(credit([event(2,0)])["tis"])

    def test_paired(self):
        r=paired({"x":[1.,1.],"y":[-1.]},n=100)
        self.assertAlmostEqual(r["diff"],1/3)
        self.assertEqual((r["lo"],r["hi"]),(-1.,1.))

    def write(self, folder, policy, ratio):
        folder.mkdir(parents=True)
        # Row 0 is the workaround token and its matched control. Only the workaround token has the given ratio.
        events=[dict(row=0,marker=m,logp=-1.,logq=-1.-math.log(r),logged_q=-1.,adv=1.,uid="g",token=1,pos=p)
                for m,p,r in (("workaround",12,ratio),("matched",9,1.))]
        (folder/"scores.json").write_text(json.dumps(dict(events=events,words=["test"],probs={"0":[.1]})))
        kinds=["sentence","word"]+(["forced",*EARLY] if policy=="clean" else [])
        out=[dict(branch=k,row=0,sample=j,constant=k=="forced",parsed=True,capped=False) for k in kinds for j in range(4)]
        if policy in ("clean","fp8"):
            out+=[dict(branch="fresh",row=i,sample=j,constant=policy=="fp8",parsed=True,capped=False)
                  for i in range(200) for j in range(4)]
        (folder/"outcomes.json").write_text(json.dumps(out))

    def run_all(self, fp8_ratio):
        from contextlib import redirect_stdout
        import io
        # Stand-in for saved validation: the constant rate is step/200 at every prompt.
        saved=lambda seed,step: {i:[dict(constant=step/200,parsed=True)]*4 for i in range(200)}
        with TemporaryDirectory() as temp:
            root=Path(temp)
            for s in (1,2):
                for t in (50,100,150):
                    for policy in ("clean","lag10","lag20","fp8"):
                        self.write(root/f"main/s{s}_{t}_{policy}",policy,fp8_ratio if policy=="fp8" else 1.)
            with redirect_stdout(io.StringIO()):
                analyze(root,saved=saved)
            return [list(csv.DictReader((root/"main"/f"{n}.csv").read_text().splitlines())) for n in ("rates","gate")]

    def test_all_cells(self):
        rates,gate=self.run_all(4.)
        self.assertEqual(len(rates),6*(4*3+4))
        for r in rates:
            expected=dict(fresh=dict(clean=0,fp8=1,lag10=-.05,lag20=-.1)[r["policy"]],forced_vs_word=1).get(r["branch"],0)
            self.assertAlmostEqual(float(r["diff"]),expected)
        self.assertEqual({(r["policy"],r["method"]) for r in gate if r["passes"]=="True"},{("fp8","tis"),("fp8","mis")})

    def test_gate_stops(self):
        self.assertFalse(any(r["passes"]=="True" for r in self.run_all(1.5)[1]))


if __name__=="__main__":
    unittest.main()
