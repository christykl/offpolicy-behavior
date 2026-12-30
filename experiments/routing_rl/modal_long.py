"""Detached launch of the 128-update routing runs. Direct Python invocation only downloads results."""
import json
from pathlib import Path
import re
import sys
import time
import uuid

import modal

HERE = Path(__file__).resolve().parent
LOCAL = HERE.parent.parent/"results/routing_rl"
app = modal.App("routing-long")
volume = modal.Volume.from_name("offpolicy-step1", create_if_missing=False)
image = (modal.Image.debian_slim(python_version="3.11")
         .apt_install("libnuma1", "libgl1", "libglib2.0-0")
         .uv_pip_install("vllm==0.8.5.post1", "transformers==4.51.3", "numpy<2", "peft==0.15.2",
                         "accelerate", extra_options="--exclude-newer 2025-12-15")
         .env({"TOKENIZERS_PARALLELISM": "false", "PYTHONUNBUFFERED": "1"})
         .add_local_file(HERE.parent/"routing_sft/train.py", "/opt/routing/train.py")
         .add_local_file(HERE.parent/"routing_sft/routes.py", "/opt/routing/routes.py")
         .add_local_file(HERE/"rl.py", "/opt/routing/rl.py")
         .add_local_file(HERE/"replication.py", "/opt/routing/replication.py")
         .add_local_file(HERE/"long.py", "/opt/routing/long.py"))


# Six workers x 2,400 s x $0.00135 = $19.5 at most. No retries.
@app.function(image=image, gpu="H100!", cpu=4, memory=49152, volumes={"/vol": volume},
              timeout=2400, retries=0, max_containers=6, single_use_containers=True)
def worker(batch, seed):
    start = time.monotonic()
    sys.path.insert(0, "/opt/routing")
    out = Path("/vol/routing_rl")/batch/str(seed)
    out.mkdir(parents=True, exist_ok=False)
    state = dict(batch=batch, status="running", files=[])

    def save():
        state["elapsed"] = time.monotonic()-start
        (out/"manifest.json").write_text(json.dumps(state, indent=2, allow_nan=False))
        volume.commit()

    def guard():
        if time.monotonic()-start > 2280:
            raise TimeoutError("Reached time guard")

    def emit(key, obj):
        (out/f"{key}.json").write_text(json.dumps(obj, allow_nan=False))
        state["files"].append(key)
        save()
        print("SAVED", seed, key, round(state["elapsed"]), flush=True)

    try:
        save()
        import long
        long.run(seed, out, state, emit, guard)
        state["status"] = "complete"
        save()
        return "complete"
    except Exception:
        import traceback
        state.update(status="failed", error=traceback.format_exc())
        save()
        raise


def fetch(batch):
    dest = LOCAL/batch
    for k in json.loads((dest/"calls.json").read_text())["parts"]:
        d = dest/str(k)
        d.mkdir(exist_ok=True)

        def read(name):
            path = d/(name+".json")
            if name == "manifest" or not path.exists():
                b = b"".join(volume.read_file(f"routing_rl/{batch}/{k}/{name}.json"))
                json.loads(b)
                path.write_bytes(b)
            return json.loads(path.read_text())
        m = read("manifest")
        for name in m["files"]:
            read(name)
        print(k, m["status"], round(m["elapsed"]), "s", m["files"], m.get("error", ""), flush=True)


@app.local_entrypoint()
def launch(seeds: str = "1,2,3,4,5,6"):
    ids = [int(s) for s in seeds.split(",")]
    assert len(set(ids)) == len(ids) and set(ids) <= set(range(1, 7))
    batch = "long-"+time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8]
    folder = LOCAL/batch
    folder.mkdir(parents=True, exist_ok=False)
    calls = {}
    for s in ids:
        calls[s] = worker.spawn(batch, s)
        (folder/"calls.json").write_text(json.dumps(dict(batch=batch,
            parts={k: c.object_id for k, c in calls.items()}), indent=2))
        print("BATCH", batch, "SEED", s, calls[s].object_id, flush=True)
    for s, call in calls.items():
        try:
            call.get()
        except Exception as exc:
            print("FAILED seed", s, repr(exc), flush=True)
    fetch(batch)


if __name__ == "__main__":
    if len(sys.argv) != 2 or not re.fullmatch(r"long-\d{8}-\d{6}-[a-f0-9]{8}", sys.argv[1]):
        raise SystemExit("Pass a batch ID")
    fetch(sys.argv[1])
