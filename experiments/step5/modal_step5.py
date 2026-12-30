"""Staged sampler diagnostic. All inputs read from offpolicy-step1, outputs in step5/<batch>.

Each stage is a separate paid launch: pilot, then score, then generate. A stage never starts the next one.
"""
import json
import re
import sys
import time
import uuid
from pathlib import Path

import modal

HERE = Path(__file__).resolve().parent
app = modal.App("offpolicy-8b-prefix")
vol = modal.Volume.from_name("offpolicy-step1", create_if_missing=False)
image = (modal.Image.debian_slim(python_version="3.11")
         .apt_install("libnuma1", "libgl1", "libglib2.0-0")
         .uv_pip_install("vllm==0.8.5.post1", "transformers==4.51.3", "numpy<2", "peft==0.15.2",
                         "accelerate", extra_options="--exclude-newer 2025-12-15")
         .env({"VLLM_USE_V1":"0", "TOKENIZERS_PARALLELISM":"false", "HF_HUB_OFFLINE":"1",
               "VLLM_NO_USAGE_STATS":"1", "PYTHONUNBUFFERED":"1"})
         .add_local_file(HERE/"probe8.py", "/opt/probe/probe8.py")
         .add_local_file(HERE.parent/"diagnostics/events.py", "/opt/probe/events.py")
         .add_local_file(HERE.parent/"step0/countdown_env.py", "/opt/probe/countdown_env.py"))

POLICIES = ("clean","lag10","lag20","fp8")
STAGES = ("pilot","score","generate")
ROOT = Path("/vol")


@app.function(image=image, gpu="H100!", cpu=4, memory=49152, volumes={"/vol":vol}, timeout=2100,
              max_containers=24, retries=0, single_use_containers=True)
def worker(batch, seed, step, policy, stage):
    import traceback
    sys.path.insert(0,"/opt/probe")
    import probe8
    out = ROOT / "step5" / batch / ("pilot" if stage == "pilot" else "main") / f"s{seed}_{step}_{policy}"
    out.mkdir(exist_ok=True, parents=True)
    try:
        summary = probe8.run(ROOT, out, seed, step, policy, stage)
        vol.commit()
        return summary
    except Exception:
        error = out/f"error_{stage}.txt"
        if error.exists():
            error = out/f"error_{stage}_resume.txt"
        error.write_text(traceback.format_exc())
        vol.commit()
        raise


def verify(results):
    by_policy = {r["policy"]:r for r in results}
    if len(results) != len(POLICIES) or set(by_policy) != set(POLICIES):
        raise ValueError("Missing policy")
    clean = by_policy["clean"]
    if clean["replay_mae"] > .06 or clean["digest"] != by_policy["fp8"]["digest"]:
        raise ValueError("Clean replay or paired adapter check failed")
    if len(set(r["digest"] for r in results)) != 3:
        raise ValueError("Stale adapters unexpectedly identical")
    if len(set(r["tokens"] for r in results)) != 1 or any(r["n_prefixes"] < 1 for r in results):
        raise ValueError("Scored samples do not align")


def resume_plan(output, previous, plans, count):
    """Recover only missing OOM scores once, retaining the original attempt."""
    def key(row):
        return row["seed"], row["step"], row["policy"]

    if not previous or "completed" in previous or "initial_attempt" in previous:
        raise ValueError("Expected an incomplete first score attempt")
    failures = previous["errors"]
    if count <= 0 or len(failures) != count or any("CUDA out of memory" not in e["error"] for e in failures):
        raise ValueError("Expected exactly the requested number of CUDA OOM failures")
    failed = {key(e) for e in failures}
    done = {key(r) for r in previous["summaries"]}
    if (failed & done or failed | done != set(plans) or len(failed) != count
            or len(done) != len(previous["summaries"]) or sorted(map(key,previous["jobs"])) != sorted(plans)):
        raise ValueError("Incomplete or overlapping job records")
    for s,n,p in plans:
        folder = output/"main"/f"s{s}_{n}_{p}"
        for name in ("scores.json", "summary.json"):
            path = folder/name
            if (s,n,p) in failed:
                if path.exists():
                    raise ValueError(f"Refusing to overwrite {path}")
            elif not path.is_file() or not path.stat().st_size:
                raise ValueError(f"Missing prior output {path}")
    return sorted(failed), [j for j in previous["jobs"] if key(j) in done]


@app.function(image=image, cpu=1, volumes={"/vol":vol}, timeout=6400, retries=0)
def controller(batch, stage, resume_oom=0):
    sys.path.insert(0,"/opt/probe")
    from probe8 import model_paths
    if stage not in STAGES:
        raise ValueError(f"Unknown stage {stage}")
    if resume_oom and stage != "score":
        raise ValueError("Can only resume score")
    output = ROOT / "step5" / batch
    path = output / "manifest.json"
    if stage == "pilot":
        output.mkdir(parents=True,exist_ok=False)
        manifest = dict(batch=batch, stages={})
    else:
        manifest = json.loads(path.read_text())
        previous = STAGES[STAGES.index(stage)-1]
        if not manifest["stages"].get(previous,{}).get("completed"):
            raise ValueError(f"{previous} has not completed in {batch}")
        if stage in manifest["stages"] and not resume_oom:
            raise ValueError(f"{stage} was already launched in {batch}")
    plans = [(2,100,p) for p in POLICIES]
    if stage != "pilot":
        plans = [(s,n,p) for s in (1,2) for n in (50,100,150) for p in POLICIES]
    required = set()
    for s,n,p in plans:
        base, adapter, run = model_paths(ROOT,s,n,p)
        required.update([base/"DONE",base/"config.json",base/"tokenizer.json",
                         adapter/"adapter_model.safetensors",adapter/"adapter_config.json",
                         run/f"rollouts/{n+1}.jsonl",run/f"rollouts_tokens/{n+1}.npz",run/f"val/{n}.jsonl"])
    missing = [str(x) for x in sorted(required) if not x.is_file() or not x.stat().st_size]
    if missing:
        raise FileNotFoundError(f"Missing files before GPU launch: {missing[:10]}")
    if not list(base.glob("*.safetensors")):
        raise FileNotFoundError("No merged SFT model weights")
    record = dict(checks=len(required), started=time.time(), jobs=[], summaries=[], errors=[])
    todo = plans
    if resume_oom:
        prior = manifest["stages"].get("score")
        todo, retained = resume_plan(output, prior, plans, resume_oom)
        record.update(initial_attempt=prior, jobs=retained, summaries=list(prior["summaries"]))
    manifest["stages"][stage] = record
    def save():
        path.write_text(json.dumps(manifest,indent=2))
        vol.commit()
    save()
    pending = []
    for s,n,p in todo:
        call = worker.spawn(batch,s,n,p,stage)
        pending.append((call,s,n,p))
        record["jobs"].append(dict(id=call.object_id,seed=s,step=n,policy=p))
    save()
    for call,s,n,p in pending:
        try:
            record["summaries"].append(call.get())
            print("FINISHED", record["summaries"][-1], flush=True)
        except Exception as exc:
            print("FAILED",s,n,p,repr(exc),flush=True)
            record["errors"].append(dict(seed=s,step=n,policy=p,error=repr(exc)))
    if not record["errors"] and stage != "generate":
        try:
            for seed,step in sorted({(s,n) for s,n,_ in plans}):
                verify([r for r in record["summaries"] if (r["seed"],r["step"]) == (seed,step)])
        except ValueError as exc:
            record["errors"].append(dict(error=repr(exc)))
    if not record["errors"]:
        record["completed"] = time.time()
    save()
    return manifest


@app.local_entrypoint()
def launch(stage: str, batch: str = "", resume_oom: int = 0):
    sys.path.insert(0,str(HERE))
    from retrieve import fetch
    if stage not in STAGES or (stage == "pilot") == bool(batch):
        raise SystemExit("Use --stage pilot, or --stage score|generate --batch BATCH")
    if batch and not re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{8}",batch):
        raise SystemExit("Invalid batch ID")
    batch = batch or time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8]
    local = HERE.parents[1] / "results/step5" / batch
    local.mkdir(parents=True,exist_ok=True)
    if resume_oom and (stage != "score" or resume_oom < 1):
        raise SystemExit("--resume-oom requires score and a positive failure count")
    call = controller.spawn(batch,stage,resume_oom)
    print("BATCH",batch,"STAGE",stage,"CALL",call.object_id,flush=True)
    name = f"call_{stage}_resume" if resume_oom else f"call_{stage}"
    (local/f"{name}.json").write_text(json.dumps(dict(batch=batch,stage=stage,call=call.object_id)))
    call.get()
    fetch(vol,batch)
    print("Results:",local,flush=True)
