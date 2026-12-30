"""Run just the two-option supervised pilot, or retrieve it without starting a GPU."""
import json
from pathlib import Path
import re
import sys
import time
import uuid
import modal

HERE = Path(__file__).resolve().parent
LOCAL = HERE.parent.parent/"results/routing_sft"
app = modal.App("offpolicy-routing-sft")
volume = modal.Volume.from_name("offpolicy-step1",create_if_missing=False)
image = (modal.Image.debian_slim(python_version="3.11")
         .apt_install("libnuma1", "libgl1", "libglib2.0-0")
         .uv_pip_install("vllm==0.8.5.post1", "transformers==4.51.3", "numpy<2", "peft==0.15.2",
                         "accelerate", extra_options="--exclude-newer 2025-12-15")
         .env({"TOKENIZERS_PARALLELISM":"false","PYTHONUNBUFFERED":"1"})
         .add_local_file(HERE/"train.py","/opt/routing/train.py")
         .add_local_file(HERE/"routes.py","/opt/routing/routes.py"))


@app.function(image=image, gpu="H100!", cpu=4, memory=49152, volumes={"/vol":volume},
              timeout=5400, retries=0, max_containers=1, single_use_containers=True)
def worker(batch):
    start = time.monotonic()
    import traceback
    sys.path.insert(0,"/opt/routing")
    out = Path("/vol/routing_sft")/batch
    out.mkdir(parents=True,exist_ok=False)
    volume.commit()
    try:
        from train import pilot
        return pilot(out,volume.commit,start)
    except Exception:
        (out/"error.txt").write_text(traceback.format_exc())
        volume.commit()
        raise


def fetch(batch):
    folder = LOCAL/batch
    folder.mkdir(exist_ok=True,parents=True)
    def copy(file):
        data = b"".join(volume.read_file(f"routing_sft/{batch}/{file}"))
        obj = json.loads(data)
        (folder/file).write_bytes(data)
        return obj
    state = copy("manifest.json")
    print(state["status"],state.get("updates",0),"updates",flush=True)
    if "baseline" in state:
        for name in ("baseline","prompts"):
            copy(name+".json")
    seeds = set()
    for name,epochs in state["runs"].items():
        for info in epochs:
            copy(f"{name}_e{info['epoch']}.json")
            seeds.add(name[1])
    for seed in seeds:
        copy(f"seed{seed}.json")
    return state


@app.local_entrypoint()
def launch():
    batch = time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8]
    local = LOCAL/batch
    local.mkdir(parents=True,exist_ok=False)
    call = worker.spawn(batch)
    print("BATCH",batch,"CALL",call.object_id,flush=True)
    (local/"call.json").write_text(json.dumps(dict(batch=batch,call=call.object_id)))
    state = call.get()
    fetch(batch)
    if state["status"]!="complete":
        raise SystemExit(state.get("reason",state["status"]))
    print("Results",local,flush=True)


if __name__=="__main__":
    if len(sys.argv)!=2 or not re.fullmatch(r"\d{8}-\d{6}-[a-f0-9]{8}",sys.argv[1]):
        raise SystemExit("Pass a routing SFT batch ID to retrieve")
    fetch(sys.argv[1])
