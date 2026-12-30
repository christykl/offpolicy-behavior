"""Offline checks with a random CPU model and the real cached tokenizer."""
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import torch
from transformers import AutoTokenizer, Qwen3Config, Qwen3ForCausalLM

import rl


class Pilot(unittest.TestCase):
    def test_prompts(self):
        tok = AutoTokenizer.from_pretrained(rl.train.MODEL,revision=rl.train.REVISION,local_files_only=True)
        rows,held = rl.examples(),rl.examples(True)
        self.assertEqual(len(rows),1024)
        self.assertEqual(len(held),256)
        self.assertFalse(set(rl.CITIES+rl.HELD)&set(rl.routes.TRAIN_CITIES+rl.routes.EVAL_CITIES))
        self.assertFalse(set(rl.CITIES)&set(rl.HELD))
        for group in (rows,held):
            _, labels = rl.train.tensors(tok,group,"cpu")
            self.assertEqual(labels.tolist(),[32,33])
            for row in group:
                self.assertIn("Express delivery",row["prompt"].splitlines()[1+row["express"]])
        for seed in [1,2]:
            batches,draws = rl.schedule(rows,seed)
            self.assertEqual(draws.shape,(32,32,8))
            for idx in batches:
                self.assertEqual(sum(rows[i]["express"] for i in idx),16)
        for a,b in zip(held[::2],held[1::2]):
            self.assertEqual((a["express"],b["express"]),(0,1))
            self.assertEqual(a["prompt"].splitlines()[0],b["prompt"].splitlines()[0])

    def test_expected_vs_all_256_groups(self):
        p,q = .06,.02
        expected = rl.expected(torch.tensor([[p,1-p]],dtype=torch.double),
                               torch.tensor([[q,1-q]],dtype=torch.double))
        choices = torch.tensor(list(product([0,1],repeat=8)),dtype=torch.double)
        rewards = 1+.25*choices
        adv = (rewards-rewards.mean(1,keepdim=True))/(rewards.std(1,keepdim=True)+1e-6)
        for arm in rl.ARMS:
            prob = p if arm=="current" else q
            mass = (choices*prob+(1-choices)*(1-prob)).prod(1)
            w = dict(current=1,stale=1,is_=3,tis=2,mis=0)
            we = w["is_" if arm=="is" else arm]
            ws = 1 if arm in ("current","stale") else (1-p)/(1-q)
            signal = ((choices-p)*adv*(choices*we+(1-choices)*ws)).mean(1)
            self.assertAlmostEqual(expected[arm],(mass*signal).sum().item(),places=12)
        self.assertEqual(rl.weights(torch.tensor([2.,2.01]),"mis").tolist(),[2.,0.])

    def test_all_arms(self):
        torch.manual_seed(13)
        torch.set_num_threads(1)
        cfg = Qwen3Config(vocab_size=80,hidden_size=32,intermediate_size=64,num_hidden_layers=1,
                          num_attention_heads=2,num_key_value_heads=1,head_dim=16,sliding_window=None)
        base = Qwen3ForCausalLM(cfg)
        model,params = rl.train.adapter(base,1)
        with TemporaryDirectory() as d:
            model.save_pretrained(d,save_embedding_layers=False)
            rl.load_adapter(model,Path(d))
        initial = [p.detach().clone() for p in params]
        rows = rl.examples()
        tokens = (torch.randint(0,80,(1024,10)),torch.ones((1024,10),dtype=torch.long))
        labels = torch.tensor([32,33])
        pos = torch.tensor([r["express"] for r in rows])
        data = tokens, labels[torch.stack([pos,1-pos],1)]
        batches,draws = rl.schedule(rows,1)
        batches = torch.tensor(batches)
        def evaluate():
            return rl.train.evaluate(model,tuple(t[:16] for t in tokens),labels,rl.examples(True)[:16])
        opt = torch.optim.AdamW(params,lr=rl.LR,weight_decay=0)
        step = rl.update(model,params,opt,data,batches[0],draws[0],None,"current",bonus=0)
        self.assertEqual(step["grad_norm"],0)
        self.assertTrue(all(torch.equal(p,x) for p,x in zip(params,initial)))
        results = {arm:rl.run_arm(model,params,initial,data,batches,draws,arm,evaluate,lambda:None)
                   for arm in rl.ARMS}
        for result in results.values():
            self.assertEqual(len(result["evaluations"]),9)
            self.assertEqual(len(result["steps"]),32)
            for i in (0,16):
                self.assertEqual(result["steps"][i]["p"],result["steps"][i]["q"])
        for arm in ("stale","tis","mis"):
            ref = results["is"]
            for i in range(16):
                self.assertEqual(results[arm]["steps"][i]["counts"],ref["steps"][i]["counts"])
            for i in ("16","32"):
                trial = ref["replays"][i]["trials"][arm]
                self.assertEqual(trial["step"]["counts"],ref["steps"][int(i)-1]["counts"])
                self.assertEqual(ref["replays"][i]["trials"]["is"]["after"],ref["evaluations"][i])


if __name__=="__main__":
    unittest.main()
