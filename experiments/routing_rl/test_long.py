import json
from pathlib import Path
import tempfile
import unittest

import numpy as np
import torch
from transformers import Qwen3Config, Qwen3ForCausalLM

import long
import long_analysis
import replication as rep
import rl


class Schedule(unittest.TestCase):
    def test_fresh_and_paired(self):
        seen = {100*s+r for s in (1, 2) for r in range(1, 30)}
        for seed in long.SEEDS:
            for stream in long.STREAMS:
                s = long.schedule(seed, stream)
                self.assertEqual(np.shape(s["paired"]), (128, 32))
                self.assertEqual(np.shape(s["uniforms"]), (128, 32, 8))
                self.assertFalse(seen & set(s["keys"]))
                seen |= set(s["keys"])
                for b in s["paired"]:
                    self.assertTrue(all(i % 2 == 0 and j == i+1 for i, j in zip(b[::2], b[1::2])))
        self.assertEqual(len(seen), 58+6*4*4)


class Delay(unittest.TestCase):
    def test_shift(self):
        curve = np.exp(long_analysis.T/40)
        np.testing.assert_allclose(long_analysis.delay(curve, curve), 0, atol=1e-9)
        late = np.exp((long_analysis.T-4)/40)
        np.testing.assert_allclose(long_analysis.delay(curve, late)[1:], 4, atol=1e-9)
        self.assertLess(long_analysis.delay(curve, curve*1.01)[-1], 0)


class EndToEnd(unittest.TestCase):
    def test_runs_and_audit(self):
        torch.manual_seed(0)
        cfg = Qwen3Config(vocab_size=80, hidden_size=32, intermediate_size=64, num_hidden_layers=1,
                          num_attention_heads=2, num_key_value_heads=1, head_dim=16, sliding_window=None)
        model, params = rl.train.adapter(Qwen3ForCausalLM(cfg), 1)
        rows, held = rl.examples(both=True), rl.examples(True)
        labels = torch.tensor([32, 33])

        def tensors(rs):
            x = torch.randint(0, 80, (len(rs), 6), generator=torch.Generator().manual_seed(len(rs)))
            x[:, -1] = torch.tensor([40+r["express"] for r in rs])
            return x, torch.ones_like(x)
        pos = torch.tensor([r["express"] for r in rows])
        data = rl.PooledData(tensors(rows), labels[torch.stack([pos, 1-pos], 1)])
        test = tensors(held)
        initial = [p.detach().clone() for p in params]
        rl.LR = 3e-4
        with tempfile.TemporaryDirectory() as tmp:
            for seed in long.SEEDS:
                d = Path(tmp)/str(seed)
                d.mkdir()
                files = []

                def emit(k, obj):
                    (d/f"{k}.json").write_text(json.dumps(obj, allow_nan=False))
                    files.append(k)
                long.trajectories(model, params, data, lambda: rl.train.evaluate(model, test, labels, held),
                                  seed, emit, lambda: None)
                rl.restore(params, initial)
                self.assertEqual(len(files), 4)
                (d/"manifest.json").write_text(json.dumps(dict(status="complete", seed=seed, elapsed=1.)))
            long_analysis.main(Path(tmp))

    def test_sft_and_threshold(self):
        """Exercise the SFT fit after unloading an adapter, then force crossings in every arm."""
        from unittest.mock import patch
        torch.manual_seed(0)
        cfg = Qwen3Config(vocab_size=80, hidden_size=32, intermediate_size=64, num_hidden_layers=1,
                          num_attention_heads=2, num_key_value_heads=1, head_dim=16, sliding_window=None)
        first, _ = rl.train.adapter(Qwen3ForCausalLM(cfg), 1)
        model, params = rl.train.adapter(first.unload(), 3)
        same, again = rl.train.adapter(model.unload(), 3)
        reference = long.digest(again)
        model, params = rl.train.adapter(same.unload(), 3)
        self.assertEqual(long.digest(params), reference)

        def tensors(tok, rows, device):
            x = torch.randint(0, 80, (len(rows), 6), generator=torch.Generator().manual_seed(1))
            x[:, -1] = torch.tensor([40+r["express"] for r in rows])
            return (x, torch.ones_like(x)), torch.tensor([32, 33])
        with patch.object(rl.train, "tensors", tensors):
            record = long.fit(model, params, None, 3, lambda: None)
        self.assertEqual((len(record["losses"]), len(record["evaluations"])), (200, 2))
        # Trainer probability three times the sampler's, so all three weights differ.
        p, q, k = torch.tensor([[.03, .97]]*32), torch.tensor([[.01, .99]]*32), torch.ones(32)
        ratio = (p/q).double()
        kept = {a: (rl.credit(k)[:, 0]*rl.weights(ratio, a)[:, 0]).sum().item() for a in long.ARMS}
        self.assertAlmostEqual(kept["tis"]/kept["is"], 2/3, places=5)
        self.assertEqual(kept["mis"], 0)


if __name__ == "__main__":
    unittest.main()
