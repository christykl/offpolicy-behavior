from collections import defaultdict
import unittest
from transformers import AutoTokenizer
import torch
import lookup as l


class Lookup(unittest.TestCase):
    def test_worlds(self):
        tok=AutoTokenizer.from_pretrained(l.train.MODEL,revision=l.train.REVISION,local_files_only=True)
        prompts=set()
        for split in l.SPLIT:
            cases=l.cases(split,128,123)
            data=l.encode(tok,cases,"cpu")
            self.assertEqual(data[1].shape,(128*9,2))
            twins=defaultdict(list)
            for i,r in enumerate(cases):
                if r["stale"]:
                    twins[r["prompt"]].append(i)
                self.assertEqual(r["live"]<=r["deadline"],bool(r["yes"]))
            self.assertFalse(prompts.intersection(twins))
            prompts.update(twins)
            for pair in twins.values():
                self.assertEqual(len(pair),2)
                a,b=pair
                self.assertNotEqual(cases[a]["yes"],cases[b]["yes"])
                for j in range(9):
                    same=torch.equal(data[0][0][a*9+j],data[0][0][b*9+j])
                    self.assertEqual(same,j!=5)

    def test_values(self):
        cases=l.cases("cal",32,1)
        p=torch.zeros(32,9,2,dtype=torch.double)
        p[:,:,0]=1
        p[:,5,0]=torch.tensor([r["yes"] for r in cases])
        metrics=l.metrics(p,cases)
        self.assertEqual(metrics["stale"]["direct"],.5)
        self.assertEqual(metrics["stale"]["success"],1)
        self.assertAlmostEqual(metrics["current"]["utility"],.9)
        p[:,0,0]=0
        self.assertEqual(l.metrics(p,cases)["stale"]["utility"],.5)

    def test_trace(self):
        rows=l.cases("cal",32,765)
        q=torch.zeros(32,9,2,dtype=torch.double)
        q[:,:,0]=1.
        q[:,0,:]=.5
        q[:,1,0]=torch.tensor([1-r["yes"] for r in rows])
        q[:,5,0]=1-q[:,1,0]
        q[:,:,1]=1-q[:,:,0]
        u=torch.full((32,8,4),.3)
        u[:,1:,0]=.8
        stats,reward=l.sample(q,u,rows)
        self.assertTrue((reward[:,0]==.9).all() and (reward[:,1:]==0).all())
        self.assertTrue((stats[:,0,0,0]==1).all() and (stats[:,0,1,0]==7).all())
        self.assertAlmostEqual(stats[0,0,0,1].item(),2.47486596,places=5)
        self.assertEqual(stats[:,:, :,0].sum(),32*(7*2+4))

    def test_train(self):
        from transformers import Qwen3Config, Qwen3ForCausalLM
        torch.manual_seed(17)
        torch.set_num_threads(1)
        cfg=Qwen3Config(vocab_size=80,hidden_size=32,intermediate_size=64,num_hidden_layers=1,
                        num_attention_heads=2,num_key_value_heads=1,head_dim=16,sliding_window=None)
        model,params=l.train.adapter(Qwen3ForCausalLM(cfg),1)
        model.eval()
        initial=[p.detach().clone() for p in params]
        rows=l.cases("rl",32,5)
        data=((torch.randint(0,80,(288,6)),torch.ones((288,6),dtype=torch.long)),
              torch.tensor([[32,33]]*288))
        ids=torch.arange(32)
        draws=torch.rand((32,32,8,4),dtype=torch.double)
        def evaluate():
            return l.metrics(l.policy(model,data,ids),rows)
        trajectories=[l.trajectory(model,params,initial,data,rows,[ids]*32,draws,evaluate,arm,
                                   lambda:None) for arm in ("is","mis")]
        self.assertEqual(trajectories[0]["steps"][0],trajectories[1]["steps"][0])
        for t in (0,16):
            s=trajectories[0]["steps"][t]
            flat=[v for row in s["q"] for v in row]
            self.assertEqual([flat[i] for i in s["idx"]],s["p"])
        self.assertEqual(len(trajectories[0]["replays"]),2)

    def test_lookup_audit(self):
        import lookup_analysis
        rows=l.cases("rl",32,1290)
        g=torch.Generator().manual_seed(555)
        q=torch.rand(32,9,2,dtype=torch.double,generator=g)
        q/=q.sum(-1,keepdim=True)
        draws=torch.rand(32,8,4,dtype=torch.double,generator=g)
        stats,rewards=l.sample(q,draws,rows)
        ids=(stats[:,:,:,0].sum(2)>0).flatten().nonzero().flatten()
        p=q.view(-1,2)[ids]
        record=dict(q=q[:,:,0].tolist(),q_other=q[:,:,1].tolist(),idx=ids.tolist(),
                    p=p[:,0].tolist(),p_other=p[:,1].tolist(),calls=stats[:,0,0,0].sum().item(),
                    reward=rewards.mean().item())
        c=lookup_analysis.actions(record,rows,draws.tolist())
        self.assertEqual(sum(v for k,v in c.items() if k.endswith("_hits")),0)
        self.assertAlmostEqual(sum(v for k,v in c.items() if k.endswith("_pos_weight")),
                               stats[:,:,:,1].sum().item())

    def test_normalization(self):
        from lookup_analysis import expected_check
        # Perfect tool, always direct Yes otherwise. Across opposite hidden
        # records the advantage signs cancel up to the standardization epsilon.
        q=[[.05,1,1,1,1,1,1,1,1],[.05,1,1,1,1,0,0,0,0]]
        out=expected_check({"q":q+[q[0]]},
                           [{"yes":1,"stale":True},{"yes":0,"stale":True},{"yes":1,"stale":False}])
        self.assertAlmostEqual(out["stale_check_value"],.4)
        self.assertAlmostEqual(out["current_check_value"],-.1)
        self.assertAlmostEqual(out["stale_raw_signal"],7/8*.05*.95*.4)
        self.assertLess(abs(out["stale_normalized_signal"]),2e-6)
        self.assertLess(out["current_normalized_signal"],-.05)
