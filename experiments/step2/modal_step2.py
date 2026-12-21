"""Step 2: continue step 1 from step 20 with a noisy sampler and no correction (A1), or on-policy (A0).

    modal run experiments/step2/modal_step2.py::smoke
    modal run --detach experiments/step2/modal_step2.py::launch --batch followup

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
app = modal.App(os.environ.get("STEP_APP", "offpolicy-step2"))  # step 3 is launched with STEP_APP=offpolicy-step3
# Token-level importance weights w = p_trainer / p_sampler on the policy loss, cap C = 2. TIS: min(w, C). MIS: w, or 0 if
# w > C. verl's MIS also drops w < 1/C and its default veto zeroes whole sequences; both are switched off here.
CORRECTIONS = {"": [], **{c: ["algorithm.rollout_is=True", "algorithm.rollout_is_level=token", f"algorithm.rollout_is_mode={m}",
                               "algorithm.rollout_is_threshold=2.0", "algorithm.rollout_is_threshold_lower=1e-9",
                               "algorithm.rollout_is_veto_threshold=null"] for c, m in (("tis", "truncate"), ("mis", "mask"))}}
image = step1_image.add_local_file(HERE / "train_a1.py", "/opt/step1/train_a1.py").add_local_python_source("modal_step1")


@app.function(image=image, gpu=f"H100!:{GPUS}", volumes=VOLS, cpu=CPUS, memory=131072, timeout=int(2.1 * 3600),
              retries=modal.Retries(max_retries=2, initial_delay=10.0), single_use_containers=True)
def train(run: str, seed: int, sigma: float, last_step: int, save_steps: str, max_hours: float, smoke: bool = False,
          noise_mode: str = "rms", stale_k: int = 0, correction: str = ""):
    """Starts from FORK_POINT, or after a restart from the run's own newest checkpoint.

    max_hours caps total GPU-container time for the run across restarts, as a spending limit.
    """
    from huggingface_hub import snapshot_download

    assert run.startswith(("a1_", "a2_", "a3_", "a0_rerun_")), "step 2 runs must not share a name with a step 1 run"
    assert not (stale_k and sigma), "staleness runs have no noise"
    out = pathlib.Path(f"/vol/runs/{run}")
    out.mkdir(parents=True, exist_ok=True)
    usage = out / "usage_seconds.json"
    used = json.loads(usage.read_text()) if usage.exists() else 0.0
    if (out / "metrics.jsonl.stopped").exists():
        return "already auto-stopped"
    if used > max_hours * 3600:
        return "stopped at time cap"
    start = time.time()
    snapshot_download(MODEL, local_dir="/tmp/model")
    args = overrides(run, smoke=False) + [f"trainer.total_training_steps={last_step}"]
    replaced = {a.split("=")[0] for a in CORRECTIONS[correction]}
    args = [a for a in args if a.split("=")[0] not in replaced] + CORRECTIONS[correction]
    if not (out / "checkpoints/latest_checkpointed_iteration.txt").exists():
        args += ["trainer.resume_mode=resume_path", f"trainer.resume_from_path={FORK_POINT}"]
    (out / "overrides.json").write_text(json.dumps(dict(seed=seed, sigma=sigma, noise_mode=noise_mode, stale_k=stale_k, correction=correction, args=args), indent=1))
    env = dict(os.environ, VERL_FILE_LOGGER_PATH=str(out / "metrics.jsonl"), STEP2_SIGMA=str(sigma),
               STEP2_SEED=str(seed), STEP2_SAVE_STEPS=save_steps, STEP2_NOISE_MODE=noise_mode, STEP2_STALE_K=str(stale_k))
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

    assert run.startswith(("a1_smoke", "a2_smoke", "a3_smoke"))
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
def smoke_sigma(sigma: float = 0.02, run: str = "a1_smoke3", noise_mode: str = "rms"):
    """One real step at another noise level."""
    print("SMOKE", train.remote(run, seed=9, sigma=sigma, last_step=21, save_steps="21", max_hours=0.4, smoke=True,
                                noise_mode=noise_mode))
    drop_smoke_checkpoints.remote(run)


@app.local_entrypoint()
def smoke_stale(k: int = 8, run: str = "a2_smoke"):
    """k + 1 real steps from the fork point; the train gap is logged at every lag 0..k-1 (and 0 again)."""
    print("SMOKE", train.remote(run, seed=9, sigma=0.0, last_step=21 + k, save_steps=str(21 + k), max_hours=0.5,
                                smoke=True, stale_k=k))
    drop_smoke_checkpoints.remote(run)


@app.local_entrypoint()
def smoke_corrected(correction: str = "mis", run: str = "a3_smoke"):
    """4 steps at lags 0-3 with the weights applied."""
    print("SMOKE", train.remote(run, seed=9, sigma=0.0, last_step=24, save_steps="24", max_hours=0.4, smoke=True,
                                stale_k=16, correction=correction))
    drop_smoke_checkpoints.remote(run)


# name: (sampling seed, sigma, last step, save steps, cap in GPU-container hours[, stale k[, correction]])
BATCHES = {
    # same sampling seeds as the uncorrected a2_stale16 runs
    "corrected": {f"a3_stale16_{c}_s{s}": (5 + s, 0.0, 100, "30,40,50,60,70,80,90,100", 1.4, 16, c)
                  for c in ("tis", "mis") for s in (1, 2)},
    # shorter sync interval, same sampling seeds again; caps keep step 3 under $65 in total
    "stale8": {f"a3_stale8_{c or 'none'}_s{s}": (5 + s, 0.0, 60, "30,40,50,60", 0.86, 8, c) for c in ("", "tis") for s in (1, 2)},
    "stale": {f"a2_stale16_s{s}": (5 + s, 0.0, 100, "30,40,50,60,70,80,90,100", 1.75, 16) for s in (1, 2)},
    "noise005": {f"a1_noise005_s{s}": (s, 0.05, 170, "70,120,170", 3.2) for s in (1, 2)},
    "followup": {
        "a0_rerun_s3": (3, 0.0, 60, "30,40,50,60", 1.0),
        "a1_noise002_s1": (4, 0.02, 100, "30,40,50,60,70,80,90,100", 2.0),
        "a1_noise002_s2": (5, 0.02, 100, "30,40,50,60,70,80,90,100", 2.0),
    },
}


@app.local_entrypoint()
def launch(batch: str, only: str = ""):
    for run, (seed, sigma, last, save, cap, *k) in BATCHES[batch].items():
        if only and run not in only.split(","):
            continue
        call = train.spawn(run, seed=seed, sigma=sigma, last_step=last, save_steps=save, max_hours=cap,
                            stale_k=k[0] if k else 0, correction=k[1] if len(k) > 1 else "")
        print("spawned", run, call.object_id)
