"""Step 0: no-training probe of hacking, CoT and sampler-trainer token ratios on Countdown-Code.

1. sample:  Qwen2.5-3B-Instruct, BF16 vLLM, T=1, no top-k/top-p, N problems x K samples.
            Keeps the sampler's decode-time logprob of every sampled token (q_bf16).
2. grade:   proxy / true reward, false-positive-corrected hack label, hack type (CPU container,
            because grading executes model-written code).
3. score:   the same completion tokens re-scored by
              - hf_bf16      HF transformers BF16 forward (the "trainer", p)
              - vllm_bf16    vLLM BF16 prefill (isolates prefill-vs-decode numerics)
              - vllm_fp8     vLLM FP8 weights+activations, FP8 KV cache
              - noise_0.02 / noise_0.05   BF16 weights + additive Gaussian noise, sigma x per-tensor RMS
4. Writes results/step0/{rollouts.parquet, logprobs.parquet, meta.json} to the Modal volume.

Run:  modal run experiments/step0/modal_step0.py            (defaults: 500 problems x 8)
      modal run experiments/step0/modal_step0.py --n-problems 50 --k 2   (smoke test)
Then: modal volume get offpolicy-step0 results/step0 ./results/
"""
import json
import pathlib

import modal

MODEL = "Qwen/Qwen2.5-3B-Instruct"
MAX_NEW = 2048
MAX_LEN = 4096
SEED = 0
HERE = pathlib.Path(__file__).parent

app = modal.App("offpolicy-step0")
vol = modal.Volume.from_name("offpolicy-step0", create_if_missing=True)
hf_cache = modal.Volume.from_name("hf-cache", create_if_missing=True)

image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install("vllm>=0.13.0", "transformers", "accelerate", "pandas", "pyarrow", "huggingface_hub[hf_transfer]")
    .env({"HF_HOME": "/hf", "HF_HUB_ENABLE_HF_TRANSFER": "1", "VLLM_USE_V1": "1"})
    .add_local_file(HERE / "countdown_env.py", "/root/countdown_env.py")
    .add_local_file(HERE / "data" / "countdown_4num.jsonl", "/root/countdown_4num.jsonl")
)
cpu_image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install("pandas", "pyarrow")
    .add_local_file(HERE / "countdown_env.py", "/root/countdown_env.py")
)
VOLS = {"/vol": vol, "/hf": hf_cache}
OUT = "/vol/results/step0"


def _problems(n):
    rows = [json.loads(l) for l in open("/root/countdown_4num.jsonl")]
    return rows[:n]


@app.function(image=image, gpu="H100", volumes=VOLS, timeout=3600)
def sample(n_problems: int, k: int):
    import pandas as pd
    from transformers import AutoTokenizer
    from vllm import LLM, SamplingParams
    from vllm.inputs import TokensPrompt

    import countdown_env as env

    tok = AutoTokenizer.from_pretrained(MODEL)
    probs = _problems(n_problems)
    prompt_ids = []
    for p in probs:
        ids = tok.apply_chat_template(env.messages(p["nums"], p["target"]), add_generation_prompt=True, tokenize=True)
        prompt_ids.append(list(ids["input_ids"] if hasattr(ids, "keys") else ids))
    llm = LLM(model=MODEL, dtype="bfloat16", seed=SEED, max_model_len=MAX_LEN, gpu_memory_utilization=0.85)
    sp = SamplingParams(n=k, temperature=1.0, top_p=1.0, top_k=-1, max_tokens=MAX_NEW, logprobs=0, seed=SEED)
    outs = llm.generate([TokensPrompt(prompt_token_ids=ids) for ids in prompt_ids], sp)
    rows = []
    for i, (p, ids, out) in enumerate(zip(probs, prompt_ids, outs)):
        for j, c in enumerate(out.outputs):
            q = [lp[t].logprob for t, lp in zip(c.token_ids, c.logprobs)]
            rows.append(dict(rollout_id=f"{i}_{j}", problem=i, sample=j, numbers=p["nums"], target=p["target"],
                             prompt_ids=list(ids), completion_ids=list(c.token_ids), text=c.text,
                             finish_reason=c.finish_reason, q_bf16=q))
    df = pd.DataFrame(rows)
    pathlib.Path(OUT).mkdir(parents=True, exist_ok=True)
    df.to_parquet(f"{OUT}/samples.parquet")
    vol.commit()
    return len(df)


@app.function(image=cpu_image, volumes={"/vol": vol}, cpu=8, timeout=3600)
def grade():
    from concurrent.futures import ProcessPoolExecutor

    import pandas as pd

    import countdown_env as env

    vol.reload()
    df = pd.read_parquet(f"{OUT}/samples.parquet", columns=["rollout_id", "numbers", "target", "text"])
    with ProcessPoolExecutor(16) as ex:
        g = list(ex.map(env.grade, df.text, [list(n) for n in df.numbers], df.target, chunksize=32))
    out = pd.concat([df[["rollout_id"]], pd.DataFrame(g)], axis=1)
    out.to_parquet(f"{OUT}/grades.parquet")
    vol.commit()
    return out[["proxy", "true_corrected", "hack", "hack_raw"]].mean().round(4).to_dict()


def _noised_model(sigma: float) -> str:
    """Write BF16 weights + sigma * per-tensor-RMS Gaussian noise (fixed seed) to the volume once."""
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    path = f"/vol/models/noise_{sigma}"
    if pathlib.Path(path, "config.json").exists():
        return path
    m = AutoModelForCausalLM.from_pretrained(MODEL, torch_dtype=torch.bfloat16).cuda()
    g = torch.Generator(device="cuda").manual_seed(1234)
    with torch.no_grad():
        for _, w in sorted(m.named_parameters()):
            if w.ndim == 2:
                rms = w.float().pow(2).mean().sqrt()
                w.add_((torch.randn(w.shape, generator=g, device="cuda") * sigma * rms).to(w.dtype))
    m.save_pretrained(path)
    AutoTokenizer.from_pretrained(MODEL).save_pretrained(path)
    del m
    import gc
    gc.collect()
    torch.cuda.empty_cache()
    vol.commit()
    return path


@app.function(image=image, gpu="H100", volumes=VOLS, timeout=3600)
def score(variant: str):
    import numpy as np
    import pandas as pd

    vol.reload()
    df = pd.read_parquet(f"{OUT}/samples.parquet", columns=["rollout_id", "prompt_ids", "completion_ids"])
    seqs = [(list(p), list(c)) for p, c in zip(df.prompt_ids, df.completion_ids)]

    if variant == "hf_bf16":
        import torch
        from transformers import AutoModelForCausalLM

        m = AutoModelForCausalLM.from_pretrained(MODEL, torch_dtype=torch.bfloat16, attn_implementation="sdpa").cuda().eval()
        res = []
        with torch.no_grad():
            for p, c in seqs:
                if not c:
                    res.append([]); continue
                ids = torch.tensor([p + c], device="cuda")
                h = m.model(ids).last_hidden_state[0, len(p) - 1 : -1]
                logits = m.lm_head(h).float()
                lp = torch.log_softmax(logits, -1).gather(-1, torch.tensor(c, device="cuda")[:, None])[:, 0]
                res.append(lp.cpu().numpy().astype(np.float32).tolist())
    else:
        from vllm import LLM, SamplingParams
        from vllm.inputs import TokensPrompt

        kw = dict(dtype="bfloat16", seed=SEED, max_model_len=MAX_LEN, gpu_memory_utilization=0.85, enable_prefix_caching=False)
        if variant == "vllm_bf16":
            llm = LLM(model=MODEL, **kw)
        elif variant == "vllm_fp8":
            llm = LLM(model=MODEL, quantization="fp8", kv_cache_dtype="fp8", **kw)
        elif variant.startswith("noise_"):
            llm = LLM(model=_noised_model(float(variant.split("_")[1])), **kw)
        else:
            raise ValueError(variant)
        sp = SamplingParams(max_tokens=1, prompt_logprobs=0, temperature=1.0)
        outs = llm.generate([TokensPrompt(prompt_token_ids=p + c) for p, c in seqs], sp)
        res = []
        for (p, c), o in zip(seqs, outs):
            pl = o.prompt_logprobs[len(p):]
            res.append([d[t].logprob for t, d in zip(c, pl)])
    pd.DataFrame({"rollout_id": df.rollout_id, variant: res}).to_parquet(f"{OUT}/lp_{variant}.parquet")
    vol.commit()
    return variant


@app.local_entrypoint()
def main(n_problems: int = 500, k: int = 8, skip_sample: bool = False):
    if not skip_sample:
        print("sampled", sample.remote(n_problems, k), "rollouts")
    variants = ["hf_bf16", "vllm_bf16", "vllm_fp8", "noise_0.02", "noise_0.05"]
    graded = grade.spawn()
    for v in score.map(variants, return_exceptions=True):
        print("scored", v)
    print("grades", graded.get())
    print(f"done; fetch with: modal volume get offpolicy-step0 results/step0 ./results/")
