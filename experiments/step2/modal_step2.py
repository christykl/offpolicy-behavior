"""Step 2, arm A1 only: continue step 1 from step 20 with a noisy sampler and no correction.

    modal run experiments/step2/modal_step2.py::smoke
    modal run --detach experiments/step2/modal_step2.py::launch

Image, data and every training setting come from step 1. See README.md.
"""
import json
import os
import pathlib
import subprocess
import sys
import threading
import time

import modal

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "step1"))
from modal_step1 import CPUS, GPUS, MODEL, VOLS, image as step1_image, overrides, vol  # noqa: E402

FORK_POINT = "/vol/runs/a0_seed0/checkpoints/global_step_20"
app = modal.App("offpolicy-step2")
image = step1_image.add_local_file(HERE / "train_a1.py", "/opt/step1/train_a1.py").add_local_python_source("modal_step1")


@app.function(image=image, gpu=f"H100!:{GPUS}", volumes=VOLS, cpu=CPUS, memory=131072, timeout=int(3.4 * 3600),
              retries=modal.Retries(max_retries=2, initial_delay=10.0), single_use_containers=True)
def train(run: str, seed: int, sigma: float, last_step: int, save_steps: str, max_hours: float, smoke: bool = False):
    """Starts from FORK_POINT, or after a restart from the run's own newest checkpoint.

    max_hours caps total GPU-container time for the run across restarts, as a spending limit.
    """
    from huggingface_hub import snapshot_download

    assert run.startswith("a1_"), "step 2 runs must not share a name with a step 1 run"
    out = pathlib.Path(f"/vol/runs/{run}")
    out.mkdir(parents=True, exist_ok=True)
    usage = out / "usage_seconds.json"
    used = json.loads(usage.read_text()) if usage.exists() else 0.0
    if used > max_hours * 3600:
        return "stopped at time cap"
    start = time.time()
    snapshot_download(MODEL, local_dir="/tmp/model")
    args = overrides(run, smoke=False) + [f"trainer.total_training_steps={last_step}"]
    if not (out / "checkpoints/latest_checkpointed_iteration.txt").exists():
        args += ["trainer.resume_mode=resume_path", f"trainer.resume_from_path={FORK_POINT}"]
    (out / "overrides.json").write_text(json.dumps(dict(seed=seed, sigma=sigma, args=args), indent=1))
    env = dict(os.environ, VERL_FILE_LOGGER_PATH=str(out / "metrics.jsonl"), STEP2_SIGMA=str(sigma),
               STEP2_SEED=str(seed), STEP2_SAVE_STEPS=save_steps)
    log = open(out / "train.log", "a", buffering=1)
    p = subprocess.Popen(["python", "-c", "import train_a1; train_a1.main()", *args], env=env, cwd="/tmp",
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def pump():
        for line in p.stdout:
            print(line, end="", flush=True)
            log.write(line)

    t = threading.Thread(target=pump, daemon=True)
    t.start()
    while p.poll() is None:
        time.sleep(10)
        total = used + time.time() - start
        usage.write_text(json.dumps(total))
        if total > max_hours * 3600:
            print(f"STEP2_BUDGET reached {max_hours} h, stopping", flush=True)
            p.terminate()
            time.sleep(30)
            p.kill()
            return "stopped at time cap"
    t.join(timeout=30)
    vol.commit()
    if (out / "metrics.jsonl.stopped").exists():
        return "auto-stopped at " + (out / "metrics.jsonl.stopped").read_text()
    if p.returncode and smoke:
        return f"FAILED with exit code {p.returncode}"  # no retries for a smoke test
    if p.returncode:
        raise RuntimeError(f"training exited with {p.returncode}")
    return "finished"


@app.function(image=image, volumes=VOLS, timeout=600)
def drop_smoke_checkpoints(run: str):
    import shutil

    assert run.startswith("a1_smoke")
    shutil.rmtree(f"/vol/runs/{run}/checkpoints")
    vol.commit()


@app.local_entrypoint()
def smoke(run: str = "a1_smoke"):
    """Real batch size from the fork point for 2 steps, then a restart from its own checkpoint for 1 more."""
    for last, save in ((22, "21,22"), (23, "23")):
        result = train.remote(run, seed=1, sigma=0.05, last_step=last, save_steps=save, max_hours=0.6, smoke=True)
        print("SMOKE", last, result)
        if result != "finished":
            raise SystemExit(1)


@app.local_entrypoint()
def launch(max_hours: float = 3.2, sigma: float = 0.05):
    for seed in (1, 2):
        call = train.spawn(f"a1_noise{str(sigma).replace('.', '')}_s{seed}", seed=seed, sigma=sigma, last_step=170,
                           save_steps="70,120,170", max_hours=max_hours)
        print("spawned seed", seed, call.object_id)
