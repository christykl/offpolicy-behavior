"""Offline preflight for the replication using a tiny random Qwen3 model."""
import unittest

import torch
from transformers import AutoTokenizer, Qwen3Config, Qwen3ForCausalLM

import replication as rep
import rl


class Replication(unittest.TestCase):
    def test_schedules(self):
        tok = AutoTokenizer.from_pretrained(rl.train.MODEL, revision=rl.train.REVISION,
                                            local_files_only=True)
        rows = rl.examples(both=True)
        original = rl.examples()
        all_tokens, labels = rl.train.tensors(tok, rows, "cpu")
        old_tokens, _ = rl.train.tensors(tok, original, "cpu")
        selected = [2*i+r["express"] for i,r in enumerate(original)]
        self.assertEqual([rows[i] for i in selected], original)
        for x, y in zip(all_tokens,old_tokens):
            self.assertTrue(torch.equal(x[selected],y))
        self.assertEqual(labels.tolist(),[32,33])
        streams = set()
        for seed in (1,2):
            for stream in rep.STREAMS:
                sched = rep.schedule(seed,stream)
                streams.add(sched["uniforms"][0][0][0])
                self.assertEqual(sorted(sum(sched["original"],[])),selected)
                self.assertEqual(len(set(sum(sched["paired"],[]))),1024)
                for batch, pair in zip(sched["original"],sched["paired"],strict=True):
                    self.assertEqual(sum(i%2 for i in batch),16)
                    self.assertEqual(len(pair),32)
                    self.assertEqual(len(set(batch)&set(pair)),16)
                    self.assertEqual(sum(i%2 for i in set(batch)&set(pair)),8)
                    for i,j in zip(pair[::2],pair[1::2]):
                        self.assertEqual((i%2,j-i),(0,1))
                        self.assertEqual(rows[i]["prompt"].splitlines()[0],
                                         rows[j]["prompt"].splitlines()[0])
        self.assertEqual(len(streams),16)

    def test_swap_gradient_and_replays(self):
        torch.set_num_threads(1)
        torch.manual_seed(17)
        cfg = Qwen3Config(vocab_size=80,hidden_size=32,intermediate_size=64,num_hidden_layers=1,
                          num_attention_heads=2,num_key_value_heads=1,head_dim=16,sliding_window=None)
        model, params = rl.train.adapter(Qwen3ForCausalLM(cfg),1)
        model.eval()
        initial = [p.detach().clone() for p in params]
        tokens = (torch.randint(0,80,(2048,10)), torch.ones((2048,10),dtype=torch.long))
        actions = torch.tensor([[32,33],[33,32]]).repeat(1024,1)
        data = tokens,actions
        pooled = rl.PooledData(*data)
        idx = torch.arange(32)
        def probe(ids):
            logp = rl.policy(model,pooled,ids)
            grad = torch.autograd.grad(logp[::2,0].sum(), params)
            return logp,grad
        a,ga = probe(idx)
        b,gb = probe(idx^1)
        torch.testing.assert_close(a,b)
        self.assertGreater(sum(g.abs().sum().item() for g in ga),0)
        for g,h in zip(ga,gb):
            torch.testing.assert_close(g,h,atol=1e-6,rtol=1e-5)
        raw = rl.policy(model,data,idx)
        expected = (raw[:,0]-raw[:,1]).reshape(-1,2).mean(1).sigmoid()
        torch.testing.assert_close(a[::2,0].exp(),expected)
        torch.testing.assert_close(a[::2],a[1::2])
        def evaluate():
            return rl.train.evaluate(model,tuple(t[:16] for t in tokens),actions[0],rl.examples(True)[:16])
        self.assertAlmostEqual(rep.pooled_mean(evaluate()),expected[:8].mean().item(),places=6)
        s = rep.schedule(1,1)
        draws = torch.tensor(s["uniforms"],dtype=torch.double)
        for design in rep.DESIGNS:
            ids = torch.tensor(s["original" if design=="original" else "paired"])
            pair = rep.run_pair(model,params,initial,pooled if design=="pooled" else data,
                                ids,draws,evaluate,lambda:None)
            for t in ("16","32"):
                trial = pair["is"]["replays"][t]["trials"]["is"]
                self.assertEqual(trial["after"],pair["is"]["evaluations"][t])
            if design=="pooled":
                for arm in pair.values():
                    for step in arm["steps"]:
                        for field in ("p","q"):
                            self.assertEqual(step[field][::2],step[field][1::2])
                        self.assertEqual(step["counts"],(draws[arm["steps"].index(step)] <
                            torch.tensor(step["q"],dtype=torch.double)[:,None]).sum(1).tolist())


if __name__ == "__main__":
    unittest.main()
