"""Detached stages. Direct Python invocation retrieves existing results only."""
import json
from pathlib import Path
import re
import sys
import time
import uuid
import modal

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
LOCAL = HERE.parent.parent/"results/routing_rl"
volume = modal.Volume.from_name("offpolicy-step1",create_if_missing=False)
image = (modal.Image.debian_slim(python_version="3.11")
         .apt_install("libnuma1", "libgl1", "libglib2.0-0")
         .uv_pip_install("vllm==0.8.5.post1", "transformers==4.51.3", "numpy<2", "peft==0.15.2",
                         "accelerate", extra_options="--exclude-newer 2025-12-15")
         .env({"TOKENIZERS_PARALLELISM":"false","PYTHONUNBUFFERED":"1"})
         .add_local_file(HERE.parent/"routing_sft/train.py","/opt/routing/train.py")
         .add_local_file(HERE.parent/"routing_sft/routes.py","/opt/routing/routes.py")
         .add_local_file(HERE/"rl.py","/opt/routing/rl.py"))

app = modal.App("routing-sequence")
for name in ("replication","sequence","precision","lookup"):
    if (HERE/f"{name}.py").exists():
        image = image.add_local_file(HERE/f"{name}.py",f"/opt/routing/{name}.py")

# Each shard owns its directory. Existing results are never replaced on restart.
@app.function(image=image,gpu="H100!",cpu=4,memory=49152,volumes={"/vol":volume},
              timeout=1200,retries=0,max_containers=8,single_use_containers=True)
def worker(stage,batch,part):
    start = time.monotonic()
    sys.path.insert(0,"/opt/routing")
    out = Path("/vol/routing_rl")/batch/str(part)
    out.mkdir(parents=True,exist_ok=False)
    state = dict(stage=stage,batch=batch,part=part,status="running",files=[])
    def save():
        state["elapsed"] = time.monotonic()-start
        (out/"manifest.json").write_text(json.dumps(state,indent=2,allow_nan=False))
        volume.commit()
    def guard():
        if time.monotonic()-start > 1140:
            raise TimeoutError("Reached stage time guard")
    def emit(key,obj):
        guard()
        (out/f"{key}.json").write_text(json.dumps(obj,allow_nan=False))
        state["files"].append(key)
        save()
        print("SAVED",stage,part,key,round(state["elapsed"]),flush=True)
    try:
        save()
        import sequence
        sequence.run(stage,part,state,emit,guard)
        state["status"]="complete"
        save()
        return "complete"
    except Exception as exc:
        import traceback
        state.update(status="failed",error=traceback.format_exc())
        save()
        raise


def fetch(batch):
    dest=LOCAL/batch
    calls=json.loads((dest/"calls.json").read_text())
    for k in calls["parts"]:
        d=dest/str(k)
        d.mkdir(exist_ok=True)
        def read(name):
            path=d/(name+".json")
            if name=="manifest" or not path.exists():
                b=b"".join(volume.read_file(f"routing_rl/{batch}/{k}/{name}.json"))
                json.loads(b)
                path.write_bytes(b)
            return json.loads(path.read_text())
        m=read("manifest")
        print(k,m["status"],len(m["files"]),m.get("error",""),flush=True)
        for name in m["files"]:
            read(name)


@app.local_entrypoint()
def launch(stage:str, parts:str=""):
    sizes={"restore":4,"score":1,"online":8,"calibrate":2,"lookup":4}
    ids=list(range(sizes[stage])) if not parts else [int(k) for k in parts.split(",")]
    assert len(set(ids))==len(ids) and all(0<=i<sizes[stage] for i in ids)
    batch=stage+"-"+time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8]
    folder=LOCAL/batch
    folder.mkdir(exist_ok=False,parents=True)
    calls={}
    for i in ids:
        calls[i]=worker.spawn(stage,batch,i)
        (folder/"calls.json").write_text(json.dumps(dict(stage=stage,batch=batch,
            parts={k:c.object_id for k,c in calls.items()}),indent=2))
        print("BATCH",batch,i,calls[i].object_id,flush=True)
    for call in calls.values():
        call.get()
    fetch(batch)


if __name__=="__main__":
    if len(sys.argv)!=2 or not re.fullmatch(r"[a-z]+-\d{8}-\d{6}-[a-f0-9]{8}",sys.argv[1]):
        raise SystemExit("Pass a batch ID")
    fetch(sys.argv[1])
