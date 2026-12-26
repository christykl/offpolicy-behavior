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
        (out/f"error_{stage}.txt").write_text(traceback.format_exc())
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


@app.function(image=image, cpu=1, volumes={"/vol":vol}, timeout=6400, retries=0)
def controller(batch, stage):
    sys.path.insert(0,"/opt/probe")
    from probe8 import model_paths
    if stage not in STAGES:
        raise ValueError(f"Unknown stage {stage}")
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
        if stage in manifest["stages"]:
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
    manifest["stages"][stage] = record
    def save():
        path.write_text(json.dumps(manifest,indent=2))
        vol.commit()
    save()
    pending = []
    for s,n,p in plans:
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
def launch(stage: str, batch: str = ""):
    sys.path.insert(0,str(HERE))
    from retrieve import fetch
    if stage not in STAGES or (stage == "pilot") == bool(batch):
        raise SystemExit("Use --stage pilot, or --stage score|generate --batch BATCH")
    if batch and not re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{8}",batch):
        raise SystemExit("Invalid batch ID")
    batch = batch or time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8]
    local = HERE.parents[1] / "results/step5" / batch
    local.mkdir(parents=True,exist_ok=True)
    call = controller.spawn(batch,stage)
    print("BATCH",batch,"STAGE",stage,"CALL",call.object_id,flush=True)
    (local/f"call_{stage}.json").write_text(json.dumps(dict(batch=batch,stage=stage,call=call.object_id)))
    call.get()
    fetch(vol,batch)
    print("Results:",local,flush=True)
