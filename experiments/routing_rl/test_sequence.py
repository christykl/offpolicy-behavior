import unittest
import torch
import rl


class Interventions(unittest.TestCase):
    def test_selective(self):
        k=torch.arange(9)
        for ratio in (.5,2.,2.1,3.):
            r=torch.full((9,2),ratio,dtype=torch.double)
            rescue=rl.weights(r,"rescue",k)
            only=rl.weights(r,"only",k)
            mask=rl.weights(r,"mis")
            for i in range(9):
                for j in (0,1):
                    target=i==1 and j==0
                    self.assertEqual(rescue[i,j],(r if target else mask)[i,j])
                    self.assertEqual(only[i,j],(mask if target else r)[i,j])


class Precision(unittest.TestCase):
    def test_quantization(self):
        import precision
        x=torch.tensor([0.,-50.,100.],dtype=torch.bfloat16)
        a,s=precision.quantize(x)
        self.assertEqual(a.dtype,torch.float8_e4m3fn)
        torch.testing.assert_close(a.float()*s,x.float())
        a,s=precision.quantize(torch.zeros(4))
        self.assertTrue((a.float()==0).all())

    def test_fp8_scope(self):
        import precision
        from transformers import Qwen3Config,Qwen3ForCausalLM
        from unittest.mock import patch
        cfg=Qwen3Config(vocab_size=80,hidden_size=32,intermediate_size=64,num_hidden_layers=1,
                        num_attention_heads=2,num_key_value_heads=1,head_dim=16,sliding_window=None)
        model,_=rl.train.adapter(Qwen3ForCausalLM(cfg).bfloat16(),1)
        model.eval()
        idx=torch.arange(4)
        data=rl.PooledData((torch.randint(0,80,(4,8)),torch.ones((4,8),dtype=torch.long)),
                           torch.tensor([[32,33],[33,32]]*2))
        base=rl.policy(model,data,idx)
        fp=precision.FP8(model)
        def fake(a,b,scale_a,scale_b,out_dtype,use_fast_accum):
            return (a.float()@b.float()*scale_a*scale_b).to(out_dtype)
        with patch.object(torch,"_scaled_mm",fake):
            fp(model,data,idx)
        self.assertEqual(fp.calls,7)
        torch.testing.assert_close(rl.policy(model,data,idx),base,rtol=0,atol=0)
