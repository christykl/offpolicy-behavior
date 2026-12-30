"""Detached RL runs. Direct Python invocation downloads existing JSON only."""
import json
from pathlib import Path
import re
import sys
import time
import uuid

import modal

HERE = Path(__file__).resolve().parent
LOCAL = HERE.parent.parent/"results/routing_rl"
app = modal.App("offpolicy-routing-rl")
volume = modal.Volume.from_name("offpolicy-step1",create_if_missing=False)
image = (modal.Image.debian_slim(python_version="3.11")
         .apt_install("libnuma1", "libgl1", "libglib2.0-0")
         .uv_pip_install("vllm==0.8.5.post1", "transformers==4.51.3", "numpy<2", "peft==0.15.2",
                         "accelerate", extra_options="--exclude-newer 2025-12-15")
         .env({"TOKENIZERS_PARALLELISM":"false","PYTHONUNBUFFERED":"1"})
         .add_local_file(HERE.parent/"routing_sft/train.py","/opt/routing/train.py")
         .add_local_file(HERE.parent/"routing_sft/routes.py","/opt/routing/routes.py")
         .add_local_file(HERE/"rl.py","/opt/routing/rl.py"))


@app.function(image=image,gpu="H100!",cpu=4,memory=49152,volumes={"/vol":volume},
              timeout=1800,retries=0,max_containers=1,single_use_containers=True)
def worker(batch):
    return execute(batch, False)


@app.function(image=image.add_local_file(HERE/"replication.py","/opt/routing/replication.py"),
              gpu="H100!",cpu=4,memory=49152,volumes={"/vol":volume},
              timeout=5400,retries=0,max_containers=1,single_use_containers=True)
def replicate_worker(batch):
    return execute(batch, True)


def execute(batch, replicate):
    start = time.monotonic()
    import traceback
    sys.path.insert(0,"/opt/routing")
    out = Path("/vol/routing_rl")/batch
    out.mkdir(parents=True,exist_ok=False)
    volume.commit()
    try:
        import rl
        if replicate:
            import replication
            return replication.run(out,volume.commit,start,Path("/vol/routing_sft")/rl.SOURCE)
        return rl.pilot(out,volume.commit,start,Path("/vol/routing_sft")/rl.SOURCE)
    except Exception as exc:
        (out/"error.txt").write_text(traceback.format_exc())
        path = out/"manifest.json"
        state = json.loads(path.read_text()) if path.exists() else {}
        state.update(status="stopped" if isinstance(exc,TimeoutError) else "failed",
                     reason=repr(exc), elapsed_seconds=time.monotonic()-start)
        path.write_text(json.dumps(state,indent=2))
        volume.commit()
        raise


def fetch(batch):
    folder = LOCAL/batch
    folder.mkdir(exist_ok=True,parents=True)
    def copy(name):
        data = b"".join(volume.read_file(f"routing_rl/{batch}/{name}.json"))
        obj = json.loads(data)
        (folder/f"{name}.json").write_bytes(data)
        return obj
    state = copy("manifest")
    runs = state.get("results",{})
    print(state["status"],len(runs),"pairs" if "schedules" in state else "arms",flush=True)
    if runs:
        copy("prompts")
        for schedule in state.get("schedules",sorted({"schedule"+key[1] for key in runs})):
            copy(schedule)
        for key in runs:
            copy(key)
    return state


@app.local_entrypoint()
def launch():
    submit(worker)


@app.local_entrypoint()
def replicate():
    submit(replicate_worker)


def submit(function):
    batch = time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8]
    local = LOCAL/batch
    local.mkdir(parents=True,exist_ok=False)
    call = function.spawn(batch)
    print("BATCH",batch,"CALL",call.object_id,flush=True)
    (local/"call.json").write_text(json.dumps(dict(batch=batch,call=call.object_id)))
    call.get()
    fetch(batch)
    print("Results",local,flush=True)


if __name__=="__main__":
    if len(sys.argv)!=2 or not re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{8}",sys.argv[1]):
        raise SystemExit("Pass an existing routing RL batch ID to retrieve")
    fetch(sys.argv[1])
