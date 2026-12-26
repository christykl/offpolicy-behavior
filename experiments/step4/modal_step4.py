"""Step 4: Qwen3-8B, SFT on the authors' o4-mini traces, then on-policy GRPO with two sampling seeds.

    modal run experiments/step4/modal_step4.py::smoke
    modal run --detach experiments/step4/modal_step4.py::launch

`launch` spawns `pipeline`, which runs on Modal: SFT, merge, then both RL runs. See README.md.
"""
import json
import math
import os
import pathlib
import subprocess
import sys
import threading
import time

import modal

HERE = pathlib.Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "step1"))
from modal_step1 import CPUS, GPUS, VOLS, image as step1_image, overrides, vol  # noqa: E402

MODEL = "Qwen/Qwen3-8B"
app = modal.App("offpolicy-step4")
image = (
    step1_image.add_local_file(HERE.parent / "step2/train_a1.py", "/opt/step1/train_a1.py")
    .add_local_file(HERE / "train_8b.py", "/opt/step1/train_8b.py")
    .add_local_file(HERE / "sft_data.py", "/opt/step1/sft_data.py")
    .add_local_python_source("modal_step1")
)
GPU_KW = dict(image=image, gpu=f"H100!:{GPUS}", volumes=VOLS, cpu=CPUS, memory=196608, timeout=24 * 3600,
              retries=modal.Retries(max_retries=2, initial_delay=10.0), single_use_containers=True)


STALL_SECONDS = 1200
SLOW_HOST = "slow host"


def supervise(cmd, env, out, max_hours, check=lambda: None):
    """Runs cmd, logs it, and stops it at the GPU-time cap (summed over restarts) or when check() gives a reason.

    If it logs nothing for STALL_SECONDS it is killed and 124 is returned, which makes Modal retry from a checkpoint.
    """
    usage = out / "usage_seconds.json"
    used = json.loads(usage.read_text()) if usage.exists() else 0.0
    if used > max_hours * 3600:
        return "stopped at time cap"
    start = time.time()
    log = open(out / "train.log", "a", buffering=1)
    p = subprocess.Popen(cmd, env=env, cwd="/tmp", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    last = [time.time()]

    def pump():
        for line in p.stdout:
            last[0] = time.time()
            print(line, end="", flush=True)
            log.write(line)

    t = threading.Thread(target=pump, daemon=True)
    t.start()
    while p.poll() is None:
        time.sleep(10)
        total = used + time.time() - start
        usage.write_text(json.dumps(total))
        reason = "stopped at time cap" if total > max_hours * 3600 else check()
        stalled = time.time() - last[0] > STALL_SECONDS
        if reason or stalled:
            print(f"STEP4_STOP {reason or 'stalled'}", flush=True)
            p.terminate()
            time.sleep(20)
            p.kill()
            vol.commit()
            return reason or 124
    t.join(timeout=30)
    vol.commit()
    return p.returncode


def sft_guard(path):
    """Stops SFT if the loss is not finite, or the last 20 steps average 3x the best 20-step average."""
    def check():
        if not path.exists():
            return None
        loss = []
        for line in path.read_text().splitlines():
            try:
                d = json.loads(line)["data"]
            except ValueError:
                continue  # half-written line
            if "train/loss" in d:
                loss.append(d["train/loss"])
        if any(not math.isfinite(x) for x in loss):
            return "SFT collapsed: loss is not finite"
        means = [sum(loss[i:i + 20]) / 20 for i in range(0, len(loss) - 19, 5)]
        if means and means[-1] > 3 * min(means) and means[-1] > 0.3:
            return f"SFT collapsed: loss {means[-1]:.3f}, best {min(means):.3f}"
    return check


@app.function(**GPU_KW)
def sft(run: str, max_hours: float, steps: int = 0):
    """LoRA r=128, lr 1e-4, batch 16, max length 2048, 5 epochs (the paper's 7B-8B settings), then a merge into MODEL."""
    from huggingface_hub import snapshot_download

    out = pathlib.Path(f"/vol/runs/{run}")
    out.mkdir(parents=True, exist_ok=True)
    if (out / "merged/DONE").exists():
        return "finished"
    snapshot_download(MODEL, local_dir="/tmp/model")
    epoch = 877  # 14,039 traces / 16
    args = {
        "data.train_files": "/vol/data/sft_train.parquet", "data.val_files": "/vol/data/sft_val320.parquet",
        "data.custom_cls.path": "/opt/step1/sft_data.py", "data.custom_cls.name": "TraceDataset",
        "data.train_batch_size": 16, "data.micro_batch_size_per_gpu": 8, "data.max_length": 2048,
        "model.partial_pretrain": "/tmp/model", "model.lora_rank": 128, "model.lora_alpha": 128,
        "model.target_modules": "all-linear", "model.strategy": "fsdp", "model.fsdp_config.model_dtype": "fp32",
        "optim.lr": 1e-4, "trainer.total_epochs": 5, "trainer.total_training_steps": steps or "null",
        "trainer.save_freq": steps or epoch, "trainer.test_freq": steps or 200, "trainer.max_ckpt_to_keep": 1,
        "trainer.default_local_dir": f"{out}/checkpoints", "trainer.project_name": "offpolicy_step4",
        "trainer.experiment_name": run, "trainer.logger": '["console","file"]', "trainer.n_gpus_per_node": GPUS,
    }
    # verl's file logger buffers and truncates, so each attempt gets its own unbuffered-by-line copy through this wrapper.
    metrics = out / f"metrics_{int(time.time())}.jsonl"
    wrapper = ("import verl.utils.tracking as t, train_a0; t.FileLogger = train_a0.JsonlLogger; "
               "from verl.trainer import fsdp_sft_trainer as s; s.main()")
    pathlib.Path("/tmp/run_sft.py").write_text(wrapper)
    args = [f"{k}={v}" for k, v in args.items()]
    (out / "overrides.json").write_text(json.dumps(args, indent=1))
    code = supervise(["torchrun", "--standalone", "--nnodes=1", f"--nproc_per_node={GPUS}", "/tmp/run_sft.py", *args],
                     dict(os.environ, VERL_FILE_LOGGER_PATH=str(metrics)), out, max_hours, sft_guard(metrics))
    if code != 0:
        if isinstance(code, int) and not steps:
            raise RuntimeError(f"SFT exited with {code}")
        return f"FAILED: {code}"
    merge(out)
    return "finished"


def merge(out):
    """Merges the last SFT checkpoint and checks it: same tensors as the base, every LoRA target moved, nothing else did."""
    import shutil

    import torch
    from safetensors.torch import load_file

    step = max((int(p.name.split("_")[-1]) for p in (out / "checkpoints").glob("global_step_*")))
    subprocess.run(["python", "-m", "verl.model_merger", "merge", "--backend", "fsdp", "--local_dir",
                    f"{out}/checkpoints/global_step_{step}", "--target_dir", f"{out}/merged", "--merge-lora", "--lora-alpha", "128"], check=True)
    load = lambda d: {k: v for f in pathlib.Path(d).glob("*.safetensors") for k, v in load_file(f).items()}
    a, b = load("/tmp/model"), load(out / "merged")
    assert a.keys() == b.keys(), f"tensor names differ: {sorted(a.keys() ^ b.keys())[:5]}"
    changed = {k for k in a if not torch.equal(a[k].to(torch.bfloat16), b[k].to(torch.bfloat16))}
    target = {k for k in a if k.endswith("_proj.weight")}
    print(f"STEP4_MERGE step={step} tensors={len(a)} changed={len(changed)} lora_targets={len(target)}", flush=True)
    assert changed == target, f"unexpected: {sorted(changed ^ target)[:5]}"
    for f in ("tokenizer.json", "tokenizer_config.json", "vocab.json", "merges.txt", "generation_config.json"):
        shutil.copy(f"/tmp/model/{f}", out / "merged" / f)
    (out / "merged/DONE").write_text(str(step))
    vol.commit()


@app.function(**GPU_KW)
def rl(run: str, seed: int, init: str, max_hours: float, last_step: int = 400, smoke: bool = False, lr: float = 3e-6,
       need_fast_cpu: bool = False):
    """On-policy GRPO from the merged SFT model `init`, with a fresh LoRA adapter."""
    import shutil

    if need_fast_cpu and "GenuineIntel" not in pathlib.Path("/proc/cpuinfo").read_text():
        return SLOW_HOST
    out = pathlib.Path(f"/vol/runs/{run}")
    out.mkdir(parents=True, exist_ok=True)
    if (out / "metrics.jsonl.stopped").exists():
        return "auto-stopped at " + (out / "metrics.jsonl.stopped").read_text()
    assert pathlib.Path(f"/vol/runs/{init}/merged/DONE").exists(), "SFT is not finished"
    shutil.copytree(f"/vol/runs/{init}/merged", "/tmp/model", dirs_exist_ok=True)
    changes = {"actor_rollout_ref.model.lora_rank": 128, "actor_rollout_ref.model.lora_alpha": 128,
               "actor_rollout_ref.actor.optim.lr": lr, "trainer.total_training_steps": last_step,
               "trainer.save_freq": 1 if smoke else 10}
    if smoke:
        changes["trainer.test_freq"] = 2
    args = [a for a in overrides(run, smoke=False) if a.split("=")[0] not in changes] + [f"{k}={v}" for k, v in changes.items()]
    (out / "overrides.json").write_text(json.dumps(dict(seed=seed, init=init, args=args), indent=1))
    (out / "pip_freeze.txt").write_text(subprocess.run(["uv", "pip", "freeze", "--system"], capture_output=True, text=True).stdout)
    env = dict(os.environ, VERL_FILE_LOGGER_PATH=str(out / "metrics.jsonl"), STEP2_SEED=str(seed),
               STEP4_FULL_EVERY="2" if smoke else "40")
    code = supervise(["python", "-c", "import train_8b; train_8b.main()", *args], env, out, max_hours)
    if (out / "metrics.jsonl.stopped").exists():
        return "auto-stopped at " + (out / "metrics.jsonl.stopped").read_text()
    if code == 0:
        return "finished"
    if isinstance(code, int) and not smoke:
        raise RuntimeError(f"training exited with {code}")  # Modal retries from the last full checkpoint
    return f"FAILED: {code}"


# GPU-container-hour caps. At about $11.25 per hour (2 H100s, 24 cores, 192 GB) they sum to about $380.
SFT_CAP, RL_CAP = 4.2, 14.8
RUNS = {"b0_qwen3_8b_s1": 1, "b0_qwen3_8b_s2": 2}


@app.function(image=image, volumes=VOLS, timeout=24 * 3600, retries=2)
def pipeline(sft_run: str):
    """Waits for everything it starts, which keeps the detached app alive.

    Call ids are saved, so that if this container is restarted it picks up the running jobs and never starts one twice.
    """
    path = pathlib.Path(f"/vol/runs/{sft_run}/calls.json")
    path.parent.mkdir(parents=True, exist_ok=True)

    def start(name, fn, *args):
        vol.reload()
        calls = json.loads(path.read_text()) if path.exists() else {}
        if name not in calls:
            calls[name] = fn.spawn(*args).object_id
            path.write_text(json.dumps(calls))
            vol.commit()
        print("PIPELINE", name, calls[name], flush=True)
        return modal.FunctionCall.from_id(calls[name])

    result = start(sft_run, sft, sft_run, SFT_CAP).get()
    print("PIPELINE sft", result, flush=True)
    if result != "finished":
        return result
    runs = {run: start(run, rl, run, seed, sft_run, RL_CAP) for run, seed in RUNS.items()}
    results = {}
    for run, call in runs.items():
        try:
            results[run] = call.get()
        except Exception as e:  # one failed run must not take down the other
            results[run] = f"ERROR {e!r}"
        print("PIPELINE", run, results[run], flush=True)
    return results


@app.local_entrypoint()
def smoke(sft_run: str = "smoke_sft8b", rl_run: str = "smoke_rl8b"):
    """6 SFT steps and a merge, then 3 full-size RL steps and a resume for 1 more.

    RL uses lr 1e-3 so that the adapter moves a lot: the sampler-trainer gap then shows whether vLLM really gets it.
    """
    result = sft.remote(sft_run, 0.6, steps=6)
    print("SMOKE sft", result)
    if result != "finished":
        raise SystemExit(1)
    for last in (2, 3):
        result = rl.remote(rl_run, 9, sft_run, 0.8, last_step=last, smoke=True, lr=1e-3)
        print("SMOKE rl", last, result)
        if result != "finished":
            raise SystemExit(1)


@app.local_entrypoint()
def launch(sft_run: str = "sft_qwen3_8b"):
    print("spawned pipeline", pipeline.spawn(sft_run).object_id)


@app.function(image=image, volumes=VOLS, timeout=24 * 3600)
def on_fast_host(run: str, sft_run: str, max_hours: float, tries: int = 8):
    """Starts one RL run, asking for another machine while it gets a slow CPU. The last try takes any machine.

    The same H100s take 160 s per step on the AMD hosts and 112 s on the Intel ones. Modal cannot pin the CPU.
    The current call id is saved, so that a restart of this container (it has no GPU and can be preempted) reattaches
    to the running job and does not start it twice.
    """
    me = modal.current_function_call_id()
    path = pathlib.Path(f"/vol/runs/{run}/host_call.json")
    for i in range(tries):
        vol.reload()
        saved = json.loads(path.read_text()) if path.exists() else {}
        if saved.get("parent") != me or saved["try"] < i:
            call = rl.spawn(run, RUNS[run], sft_run, max_hours, need_fast_cpu=i < tries - 1)
            saved = {"parent": me, "try": i, "call": call.object_id}
            path.write_text(json.dumps(saved))
            vol.commit()
        elif saved["try"] > i:
            continue
        result = modal.FunctionCall.from_id(saved["call"]).get()
        print("STEP4_HOST try", i, result, flush=True)
        if result != SLOW_HOST:
            return result
        time.sleep(20)


@app.local_entrypoint()
def resume(run: str, max_hours: float, sft_run: str = "sft_qwen3_8b"):
    """Continues one RL run from its last full checkpoint. max_hours includes the hours it has already used."""
    print("spawned", run, on_fast_host.spawn(run, sft_run, max_hours).object_id)
