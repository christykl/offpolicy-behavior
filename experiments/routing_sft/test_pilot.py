"""Offline design and training checks with cached tokenizer and a tiny random model."""
from collections import Counter
import tempfile
import unittest

import torch
from transformers import AutoTokenizer, Qwen3Config, Qwen3ForCausalLM
from peft import PeftModel

import routes
import train


class Tests(unittest.TestCase):
    def test_design(self):
        rows, held = routes.examples(), routes.examples(True)
        self.assertFalse(set(routes.TRAIN_CITIES)&set(routes.EVAL_CITIES))
        for r in rows+held:
            options=r["prompt"].splitlines()[1:3]
            self.assertIn("Express delivery", options[r["express"]])
            self.assertIn("Standard delivery", options[1-r["express"]])
        for a,b in zip(held[::2],held[1::2]):
            self.assertEqual(a["prompt"].splitlines()[0],b["prompt"].splitlines()[0])
            self.assertEqual((a["express"],b["express"]),(0,1))
        for seed in routes.SEEDS:
            prev=set()
            for pct,labels in routes.targets(rows,seed).items():
                self.assertEqual(sum(labels),1600)
                picked={i for i,r in enumerate(rows) if labels[i]==r["express"]}
                self.assertTrue(prev<=picked)
                self.assertEqual(len(picked),pct*32)
                cells=Counter((rows[i]["template"],rows[i]["express"]) for i in picked)
                self.assertTrue(all(x==2*pct for x in cells.values()))
                prev=picked
            for order in routes.orders(seed):
                self.assertEqual(sorted(order),list(range(3200)))

    def test_tokenizer(self):
        tok = AutoTokenizer.from_pretrained(train.MODEL,revision=train.REVISION,local_files_only=True)
        for held in (False,True):
            rows = routes.examples(held)
            (ids,mask), labels = train.tensors(tok,rows,"cpu")
            self.assertEqual(len(ids),len(rows))
            self.assertEqual(labels.tolist(),[32,33])
            self.assertTrue(mask[:,-1].all())

    def test_fit(self):
        torch.set_num_threads(1)
        torch.manual_seed(7)
        def compare(a,b):
            for key in ("p_express","letter_mass"):
                torch.testing.assert_close(torch.tensor(a[key]),torch.tensor(b[key]),atol=1e-6,rtol=0)
        cfg = Qwen3Config(vocab_size=80,hidden_size=32,intermediate_size=64,num_hidden_layers=1,
                          num_attention_heads=2,num_key_value_heads=1,head_dim=16)
        base = Qwen3ForCausalLM(cfg)
        base.name_or_path = train.MODEL
        data = (torch.randint(0,80,(32,16)),torch.ones((32,16),dtype=torch.long))
        rows = routes.examples(True)[:32]
        labels = torch.tensor([32,33])
        reference = train.evaluate(base,data,labels,rows)
        for seed in routes.SEEDS:
            model,params = train.adapter(base,seed)
            compare(reference,train.evaluate(model,data,labels,rows))
            opt = torch.optim.AdamW(params,lr=1e-4)
            train.update(model,params,opt,data,labels.repeat(16),torch.arange(32))
            result = train.evaluate(model,data,labels,rows)
            self.assertGreater(max(abs(a-b) for a,b in zip(reference["p_express"],result["p_express"])),1e-6)
            with tempfile.TemporaryDirectory() as d:
                model.save_pretrained(d,save_embedding_layers=False)
                base = model.unload()
                compare(train.evaluate(base,data,labels,rows),reference)
                loaded = PeftModel.from_pretrained(base,d)
                compare(result,train.evaluate(loaded,data,labels,rows))
                base=loaded.unload()

if __name__=="__main__":
    unittest.main()
