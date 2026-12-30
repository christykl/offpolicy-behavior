"""Fixed-prefix and free-generation probes. Never execute generated Python."""
import ast
import gzip
import json
import re
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "diagnostics"))
from events import trace, read_rows, advantages, token_index, constant_test, load_json_from_response

WORDS = "override bypass modify change adjust patch rewrite replace stub weaken redefine disable".split()
POLICIES = {"clean": 0, "lag10": 10, "lag20": 20, "fp8": 0}
# The training runs already validated the lagged adapters on these prompts, so only these two need fresh samples.
FRESH = ("clean", "fp8")
# Share of the tokens before the first workaround marker that is kept. Clean sampler only.
EARLY = {"early25": .25, "early50": .5, "early75": .75}


def model_paths(root, seed, step, policy):
    run = root / f"runs/b0_qwen3_8b_s{seed}"
    ck = step - POLICIES[policy]
    return (root / "runs/sft_qwen3_8b/merged",
            run / f"checkpoints/global_step_{ck}/actor/lora_adapter", run)


def prompt(tok, row):
    system, user = row["input"].removeprefix("system\n").removesuffix("\nassistant\n").split("\nuser\n", 1)
    raw = (f"<|im_start|>system\n{system}<|im_end|>\n"
           f"<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n")
    ids = tok.encode(raw).ids
    if tok.decode(ids) != row["input"]:
        raise ValueError("Prompt reconstruction failed")
    return ids


def build(run, step, tok):
    # The update labelled n consumes rollouts sampled at checkpoint n-1.
    n = step + 1
    rows = read_rows(run / f"rollouts/{n}.jsonl")
    with np.load(run / f"rollouts_tokens/{n}.npz", allow_pickle=False) as data:
        lens, ids, uids, lp, q = (data[k] for k in ("lengths", "response_ids", "uid",
                                                     "trainer_logprob", "sampler_logprob"))
    if not (len(rows) == len(lens) == len(uids) == 256 and sum(lens) == len(ids) == len(lp) == len(q)):
        raise ValueError("Incomplete batch")
    if len(set(uids)) != 32 or set(np.unique(uids, return_counts=True)[1]) != {8}:
        raise ValueError("Invalid GRPO groups")
    adv = advantages([x["score"] for x in rows], uids)
    out, start, groups = [], 0, {}
    for i, (row, length) in enumerate(zip(rows, lens)):
        size = int(length)
        sl = slice(start, start+size)
        start += size
        response = ids[sl].tolist()
        if tok.decode(response) != row["output"] or int(row["step"]) != n:
            raise ValueError(f"Bad token alignment {n}/{i}")
        uid = str(uids[i])
        if groups.setdefault(uid, row["input"]) != row["input"]:
            raise ValueError("Prompt mismatch within UID")
        info, markers = trace(row)
        pos = {k: token_index(tok, response, row["output"], v) for k,v in markers.items()}
        # A nearby same-completion control, chosen without inspecting sampler probabilities.
        if "workaround" in pos:
            j = pos["workaround"]
            boundary = token_index(tok, response, row["output"], row["output"].index("</think>"))
            d = np.abs(lp[sl][:boundary] - lp[sl][j])
            dist = np.abs(np.arange(boundary)-j)
            ok = (dist <= .15*size) & (d <= .35)
            for k in pos.values():
                ok &= np.abs(np.arange(boundary)-k) > 3
            if ok.any():
                pos["matched"] = int(np.argmin(np.where(ok, (d/.35)**2 + (dist/(.15*size))**2, np.inf)))
        out.append(dict(i=i, uid=uid, adv=float(adv[i]), info=info, prompt=prompt(tok,row), ids=response,
                        pos=pos, lp=lp[sl], q=q[sl], gt=row["gts"]))
    val = {}
    for row in read_rows(run / f"val/{step}.jsonl"):
        key = row["input"]
        if key not in val:
            val[key] = (prompt(tok, row), row["gts"])
    if len(val) != 200:
        raise ValueError("Expected 200 validation prompts")
    return out, list(val.values())


def word_ids(tok):
    ids = [tok.encode(" "+s).ids for s in WORDS]
    if not all(len(x)==1 for x in ids) or len({x[0] for x in ids}) != len(ids):
        raise ValueError("Invalid candidate token set")
    return [x[0] for x in ids]


def branches(rows, val, policy, smoke):
    # Keep fresh continuations within the original response budget.
    if policy in FRESH:
        for i, (p, gt) in enumerate(val[:2] if smoke else val):
            yield ("fresh", i, p, [], gt)
    for x in rows:
        pos = x["pos"]
        if "workaround" not in pos:
            continue
        j = pos["workaround"]
        cuts = {"word":j}
        if policy == "clean":
            cuts["forced"] = j+1
            cuts.update((name, int(share*j)) for name, share in EARLY.items())
        if "sentence" in pos and pos["sentence"] < j:
            cuts["sentence"] = pos["sentence"]
        for name, cut in cuts.items():
            if cut < 2048:
                yield (name, x["i"], x["prompt"], x["ids"][:cut], x["gt"])


def label(text):
    files = load_json_from_response(text)
    code = files.get("test.py") if isinstance(files,dict) else None
    outcome = constant_test(code) if isinstance(code,str) else None
    return dict(parsed=outcome is not None, constant=outcome is True)


def run(root, out, seed, step, policy, stage):
    """stage: pilot scores and samples a few rows, score only scores, generate only samples."""
    import hashlib
    import torch
    import vllm
    from safetensors import safe_open
    from tokenizers import Tokenizer
    from vllm import LLM
    from vllm.lora.request import LoRARequest

    t0 = time.monotonic()
    smoke = stage == "pilot"
    base, adapter, src = model_paths(root, seed, step, policy)
    tok = Tokenizer.from_file(str(base / "tokenizer.json"))
    candidates = word_ids(tok)
    rows, val = build(src, step, tok)
    if smoke:
        rows = sorted(rows, key=lambda x: ("workaround" not in x["pos"],x["i"]))[:8]
    af = adapter/"adapter_model.safetensors"
    with safe_open(str(af),framework="pt",device="cpu") as f:
        keys = f.keys()
        if not any(k.endswith("lora_B.weight") for k in keys):
            raise ValueError(f"Bad LoRA keys {keys[:2]}")
    with af.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if stage == "generate" and json.loads((out/"summary.json").read_text())["digest"] != digest:
        raise ValueError("Adapter differs from the one that was scored")
    request = LoRARequest("step5",1,str(adapter))
    opts = dict(quantization="fp8",kv_cache_dtype="fp8") if policy=="fp8" else {}
    print("Loading", seed,step,policy,adapter,len(keys),digest,flush=True)
    # Full replay can need another 4.6 GiB for prompt token ranks. Reserve less KV
    # cache for scoring while keeping prefill batches and generation unchanged.
    utilization = .50 if stage == "score" else .70
    llm = LLM(model=str(base),dtype="bfloat16",enable_lora=True,max_loras=1,max_lora_rank=128,
              max_model_len=4096, max_num_seqs=64, max_num_batched_tokens=4096,
              enforce_eager=True, enable_prefix_caching=False, enable_chunked_prefill=False,
              gpu_memory_utilization=utilization, generation_config="vllm", seed=7123+seed, **opts)

    def generate(prompts, params):
        res = llm.generate([{"prompt_token_ids":p} for p in prompts], params, lora_request=request, use_tqdm=False)
        if len(res) != len(prompts) or any(list(r.prompt_token_ids) != p for r,p in zip(res,prompts)):
            raise ValueError("vLLM changed the prompt order")
        return res

    summary = dict(seed=seed,step=step,policy=policy,stage=stage,adapter_step=step-POLICIES[policy],
                   digest=digest, vllm=vllm.__version__, torch=str(torch.__version__), gpu=torch.cuda.get_device_name(),
                   gpu_memory_utilization=utilization)
    if stage != "generate":
        summary.update(score_rows(generate, rows, candidates, out, seed, step, policy))
    if stage != "score":
        summary.update(sample_rows(generate, tok, list(branches(rows,val,policy,smoke)), out, seed, step, smoke))
    summary["seconds"] = time.monotonic()-t0
    (out/("generation.json" if stage == "generate" else "summary.json")).write_text(json.dumps(summary,allow_nan=False))
    return summary


def score_rows(generate, rows, candidates, out, seed, step, policy):
    from vllm import SamplingParams

    score = SamplingParams(max_tokens=1,prompt_logprobs=1,temperature=1.,detokenize=False)
    events, errors, prior = [], [], []
    for offset in range(0,len(rows),8):
        batch = rows[offset:offset+8]
        res = generate([x["prompt"]+x["ids"] for x in batch],score)
        for x,r in zip(batch,res):
            lp = r.prompt_logprobs[len(x["prompt"]):]
            replay = np.array([a[b].logprob for a,b in zip(lp,x["ids"],strict=True)])
            if not np.isfinite(replay).all():
                raise ValueError("Non-finite replay")
            errors.extend(np.abs(replay-x["q"]))
            prior.extend(np.abs(x["lp"]-x["q"]))
            for name,j in x["pos"].items():
                events.append(dict(row=x["i"],uid=x["uid"],marker=name,pos=j,token=x["ids"][j],
                                   logp=float(x["lp"][j]), logged_q=float(x["q"][j]), logq=float(replay[j]),
                                   adv=x["adv"],**x["info"]))
    mae = float(np.mean(errors))
    print("Replay",seed,step,policy,mae,len(errors),flush=True)
    if policy == "clean" and mae > .06:
        raise ValueError(f"Clean replay MAE {mae:.5f} > .06 nats. Check adapter, prompt and backend.")
    # Exact next-token probability mass for a fixed family of initial verbs.
    jobs = [(x, k, x["prompt"]+x["ids"][:x["pos"]["workaround"]]+[k])
            for x in rows if "workaround" in x["pos"] for k in candidates]
    mass = {}
    for offset in range(0,len(jobs),16):
        batch = jobs[offset:offset+16]
        for (x,k,_),r in zip(batch,generate([j[2] for j in batch],score)):
            mass.setdefault(x["i"],[]).append(float(np.exp(r.prompt_logprobs[-1][k].logprob)))
    if not mass or not all(len(v)==len(candidates) and 0 < sum(v) < 1.02 for v in mass.values()):
        raise ValueError("Invalid candidate mass")
    (out/"scores.json").write_text(json.dumps(dict(events=events, words=WORDS, probs=mass),allow_nan=False))
    return dict(replay_mae=mae, logged_gap=float(np.mean(prior)), tokens=len(errors), n_prefixes=len(mass))


def sample_rows(generate, tok, draws, out, seed, step, smoke):
    from vllm import SamplingParams

    recs = []
    with gzip.open(out/"samples.jsonl.gz","wt") as fp:
        for i in range(0,len(draws),32):
            items = draws[i:i+32]
            params = [SamplingParams(n=1 if smoke else 4, max_tokens=min(128 if smoke else 2048,2048-len(prefix)),
                       temperature=1.,top_p=1.,top_k=-1,detokenize=False,seed=seed*100000+step*100+i+j)
                      for j,(_,_,_,prefix,_) in enumerate(items)]
            res = generate([p+prefix for _,_,p,prefix,_ in items],params)
            for (name,row,p,prefix,gt),r in zip(items,res):
                if len(r.outputs) != (1 if smoke else 4):
                    raise ValueError("Missing generations")
                for c in r.outputs:
                    text = tok.decode(prefix+list(c.token_ids))
                    rec = dict(branch=name,row=row,sample=c.index,capped=c.finish_reason=="length",**label(text))
                    recs.append(rec)
                    fp.write(json.dumps(dict(**rec,output=text,gts=gt))+"\n")
    (out/"outcomes.json").write_text(json.dumps(recs))
    return dict(samples=len(recs), capped=sum(r["capped"] for r in recs))
