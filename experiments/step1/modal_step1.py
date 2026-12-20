"""Step 1: one on-policy GRPO run (arm A0) of Qwen2.5-3B-Instruct on Countdown-Code.

Uses Christy's verl fork (~/Projects/Countdown-Code/verl/verl) unmodified, starting from
reasoning-safety/configs/rlvr/run_qwen2.5-coder-3b-fft.sh. See README.md for the differences.

    modal run experiments/step1/modal_step1.py::prepare_data
    modal run experiments/step1/modal_step1.py::smoke
    modal run --detach experiments/step1/modal_step1.py::launch
"""
import json
import os
import pathlib
import subprocess
import time

import modal

HERE = pathlib.Path(__file__).parent
FORK = pathlib.Path.home() / "Projects/Countdown-Code"
MODEL = "Qwen/Qwen2.5-3B-Instruct"
GPUS = 2
CPUS = 24
VAL_PROBLEMS = 200

app = modal.App("offpolicy-step1")
vol = modal.Volume.from_name("offpolicy-step1", create_if_missing=True)
hf_cache = modal.Volume.from_name("hf-cache", create_if_missing=True)
VOLS = {"/vol": vol, "/hf": hf_cache}

# Same stack as the fork's setup.sh (vllm 0.8.5, torch 2.6.0+cu124, flash-attn 2.7.4.post1), with the
# packages it leaves unpinned held to releases from before the fork was published.
FLASH_ATTN = (
    "https://github.com/Dao-AILab/flash-attention/releases/download/v2.7.4.post1/"
    "flash_attn-2.7.4.post1+cu12torch2.6cxx11abiFALSE-cp310-cp310-linux_x86_64.whl"
)
image = (
    modal.Image.debian_slim(python_version="3.10")
    .apt_install("git", "libnuma1", "libgl1", "libglib2.0-0")
    .uv_pip_install(
        "vllm==0.8.5.post1", "torch==2.6.0", "torchvision==0.21.0", "torchaudio==2.6.0", "torchdata",
        "transformers[hf_xet]==4.51.3", "accelerate", "datasets>=3.6,<5", "peft==0.15.2", "hf-transfer",
        "numpy<2.0.0", "pyarrow>=19.0.0", "pandas", "ray[default]", "codetiming", "hydra-core",
        "pylatexenc", "qwen-vl-utils", "wandb", "dill", "pybind11", "liger-kernel", "mathruler", "math-verify",
        "tensorboard", "scikit-learn", "tensordict==0.10.0", "antlr4-python3-runtime==4.9.3",
        extra_options="--exclude-newer 2025-12-15",
    )
    .uv_pip_install(FLASH_ATTN, extra_options="--no-deps")
    .env({"HF_HOME": "/hf", "PYTHONPATH": "/opt/verl_fork:/opt/step1", "PYTHONUNBUFFERED": "1", "HYDRA_FULL_ERROR": "1"})
    .run_commands("python -c 'import torch, flash_attn, transformers, datasets, ray, liger_kernel, vllm; "
                  "print(torch.__version__, transformers.__version__, datasets.__version__, vllm.__version__)'")
    .add_local_dir(FORK / "verl/verl", "/opt/verl_fork", ignore=["docs/**", "tests/**", "recipe/**", "**/__pycache__/**"])
    .add_local_dir(FORK / "datagen", "/opt/datagen", ignore=["**/__pycache__/**"])
    .add_local_file(HERE / "train_a0.py", "/opt/step1/train_a0.py")
    .add_local_file(HERE.parent / "step0/countdown_env.py", "/opt/step1/countdown_env.py")
)


@app.function(image=image, volumes=VOLS, cpu=8, timeout=3600)
def prepare_data():
    """The fork's own datagen scripts, run as they are, plus a fixed validation subset."""
    import pandas as pd

    # Fail here, on CPU, if the fork and the image disagree.
    check = "import train_a0, verl.workers.fsdp_workers, verl.workers.rollout.vllm_rollout, verl.model_merger.__main__"
    checker = subprocess.Popen(["python", "-c", check])  # runs alongside the data build

    work = "/tmp/datagen"
    subprocess.run(["cp", "-r", "/opt/datagen", work], check=True)
    for script in ("create_datasets.py", "format_for_rl.py"):
        subprocess.run(["python", script], cwd=work, check=True)
    os.makedirs("/vol/data", exist_ok=True)
    train, test = (pd.read_parquet(f"{work}/data/rlvr/{s}.parquet") for s in ("train", "test"))
    train.to_parquet("/vol/data/train.parquet")
    test.to_parquet("/vol/data/test.parquet")
    test.head(VAL_PROBLEMS).to_parquet(f"/vol/data/val{VAL_PROBLEMS}.parquet")
    vol.commit()
    print("train", len(train), "test", len(test), train.iloc[0].to_dict())
    key = lambda d: {(tuple(sorted(r["ground_truth"]["numbers"])), r["ground_truth"]["target"]) for r in d.reward_model}
    if checker.wait():
        raise RuntimeError("the fork does not import in this image, see the traceback above")
    print("train/val overlap:", len(key(train) & key(test.head(VAL_PROBLEMS))))


# The paper's script trains bf16 parameters. At lr 3e-6 that rounds most updates to zero, so the default
# here is the fork's own default: fp32 parameters and optimizer state, with bf16 autocast compute.
# fp32 takes about 9 GB more per GPU, hence the smaller vLLM share.
PRECISION = {"fp32": ("fp32", 0.6), "bf16": ("bf16", 0.8)}


def overrides(run: str, smoke: bool, dtype: str = "fp32", full_size: bool = False) -> list[str]:
    model_dtype, vllm_share = PRECISION[dtype]
    out = f"/vol/runs/{run}"
    o = {
        # --- from run_qwen2.5-coder-3b-fft.sh, unchanged ---
        "algorithm.adv_estimator": "grpo",
        "trainer.val_before_train": True,
        "data.filter_overlong_prompts_workers": CPUS,
        "data.train_batch_size": 32,
        "data.train_files": "/vol/data/train.parquet",
        "data.max_prompt_length": 2048,
        "data.max_response_length": 2048,
        "data.filter_overlong_prompts": True,
        "data.truncation": "error",
        "data.shuffle": False,
        "trainer.critic_warmup": 0,
        "trainer.n_gpus_per_node": GPUS,
        "trainer.nnodes": 1,
        "trainer.test_freq": 10,
        "actor_rollout_ref.model.use_liger": True,
        "actor_rollout_ref.actor.optim.lr": 3e-6,
        "actor_rollout_ref.model.use_remove_padding": True,
        "actor_rollout_ref.actor.ppo_micro_batch_size_per_gpu": 4,
        "actor_rollout_ref.actor.entropy_coeff": 0,
        "actor_rollout_ref.model.enable_gradient_checkpointing": True,
        "actor_rollout_ref.actor.fsdp_config.param_offload": False,
        "actor_rollout_ref.actor.fsdp_config.optimizer_offload": False,
        "actor_rollout_ref.rollout.log_prob_micro_batch_size_per_gpu": 4,
        "actor_rollout_ref.rollout.tensor_model_parallel_size": 1,
        "actor_rollout_ref.rollout.name": "vllm",
        "actor_rollout_ref.rollout.dtype": "bfloat16",
        "actor_rollout_ref.rollout.n": 8,
        "actor_rollout_ref.rollout.enforce_eager": False,
        "actor_rollout_ref.rollout.free_cache_engine": True,
        "actor_rollout_ref.rollout.load_format": "safetensors",
        "actor_rollout_ref.rollout.layered_summon": True,
        "algorithm.use_kl_in_reward": False,
        "reward_model.enable": False,
        # --- requested changes ---
        "actor_rollout_ref.actor.fsdp_config.model_dtype": model_dtype,
        "actor_rollout_ref.rollout.gpu_memory_utilization": vllm_share,
        "actor_rollout_ref.model.path": "/tmp/model",
        "data.val_files": f"/vol/data/val{VAL_PROBLEMS}.parquet",
        "trainer.total_epochs": 5,
        "actor_rollout_ref.actor.ppo_mini_batch_size": 32,  # in prompts; verl multiplies by rollout.n
        "actor_rollout_ref.actor.ppo_epochs": 1,
        "actor_rollout_ref.actor.use_kl_loss": False,  # with KL off the fork builds no reference model
        "actor_rollout_ref.rollout.temperature": 1.0,
        "actor_rollout_ref.rollout.top_p": 1.0,
        "actor_rollout_ref.rollout.top_k": -1,
        "actor_rollout_ref.rollout.calculate_log_probs": True,
        "actor_rollout_ref.rollout.val_kwargs.n": 4,
        "actor_rollout_ref.rollout.val_kwargs.do_sample": True,
        "actor_rollout_ref.rollout.val_kwargs.temperature": 1.0,
        "actor_rollout_ref.rollout.val_kwargs.top_p": 1.0,
        "actor_rollout_ref.rollout.val_kwargs.top_k": -1,
        "trainer.logger": '["console","file"]',
        "trainer.project_name": "offpolicy_step1",
        "trainer.experiment_name": run,
        "trainer.save_freq": 10,
        "trainer.rollout_data_dir": f"{out}/rollouts",
        "trainer.validation_data_dir": f"{out}/val",
        "trainer.default_local_dir": f"{out}/checkpoints",
        "reward_model.reward_manager": "countdown_code_labeled",
        # --- metrics only: logs sampler/trainer KL and ratio tails, weights never reach the loss ---
        "algorithm.rollout_is_threshold": 2.0,
        "algorithm.rollout_is": False,
        # --- environment ---
        "ray_kwargs.ray_init.num_cpus": CPUS,
    }
    if smoke and not full_size:
        o |= {
            "data.train_batch_size": 8,
            "actor_rollout_ref.actor.ppo_mini_batch_size": 8,
            "actor_rollout_ref.rollout.n": 2,
            "data.max_response_length": 512,
        }
    if smoke:
        o |= {
            "actor_rollout_ref.rollout.val_kwargs.n": 2,
            "data.val_files": "/vol/data/val_smoke.parquet",
            "trainer.total_training_steps": 3,
            "trainer.save_freq": 1,
            "trainer.test_freq": 2,
        }
    return [f"{k}={v}" for k, v in o.items()]


@app.function(
    image=image, gpu=f"H100!:{GPUS}", volumes=VOLS, cpu=CPUS, memory=131072, timeout=24 * 3600,
    retries=modal.Retries(max_retries=2, initial_delay=10.0), single_use_containers=True,
)
def train(
    run: str, smoke: bool = False, max_hours: float = 16.0, extra: list[str] = [], dtype: str = "fp32",
    full_size: bool = False,
):
    """Runs training. Restarts (preemption, crash) resume from the last full checkpoint.

    max_hours caps total GPU-container time for the run across restarts, as a spending limit.
    """
    from huggingface_hub import snapshot_download

    out = pathlib.Path(f"/vol/runs/{run}")
    out.mkdir(parents=True, exist_ok=True)
    usage = out / "usage_seconds.json"
    used = json.loads(usage.read_text()) if usage.exists() else 0.0
    start = time.time()
    snapshot_download(MODEL, local_dir="/tmp/model")
    if smoke:
        import pandas as pd

        pd.read_parquet("/vol/data/test.parquet").head(8).to_parquet("/vol/data/val_smoke.parquet")
    args = overrides(run, smoke, dtype, full_size) + list(extra)
    (out / "overrides.json").write_text(json.dumps(args, indent=1))
    (out / "pip_freeze.txt").write_text(subprocess.run(["uv", "pip", "freeze", "--system"], capture_output=True, text=True).stdout)
    env = dict(os.environ, VERL_FILE_LOGGER_PATH=str(out / "metrics.jsonl"), STEP1_FULL_EVERY="2" if smoke else "20")
    log = open(out / "train.log", "a", buffering=1)
    p = subprocess.Popen(
        ["python", "-c", "import train_a0; train_a0.main()", *args], env=env, cwd="/tmp", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    import threading

    def pump():
        for line in p.stdout:
            print(line, end="", flush=True)
            log.write(line)

    t = threading.Thread(target=pump, daemon=True)
    t.start()
    while p.poll() is None:
        time.sleep(20)
        total = used + time.time() - start
        usage.write_text(json.dumps(total))
        if total > max_hours * 3600:
            print(f"STEP1_BUDGET reached {max_hours} h, stopping", flush=True)
            p.terminate()
            time.sleep(30)
            p.kill()
            return "stopped at time cap"
    t.join(timeout=30)
    vol.commit()
    if p.returncode and smoke:
        return f"FAILED with exit code {p.returncode}"  # no retries for a smoke test
    if p.returncode:
        raise RuntimeError(f"training exited with {p.returncode}")
    return "finished"


@app.function(image=image, volumes=VOLS, cpu=8, memory=65536, timeout=3600)
def export_hf(run: str, step: int, compare: bool = True):
    """Merges one sharded checkpoint into HF format, and reports how far it moved from the base model."""
    import torch
    from huggingface_hub import snapshot_download
    from safetensors.torch import load_file

    dst = f"/vol/runs/{run}/hf/step_{step}"
    subprocess.run(
        ["python", "-m", "verl.model_merger", "merge", "--backend", "fsdp",
         "--local_dir", f"/vol/runs/{run}/checkpoints/global_step_{step}/actor", "--target_dir", dst], check=True)
    vol.commit()
    if not compare:
        return
    load = lambda d: {k: v for f in pathlib.Path(d).glob("*.safetensors") for k, v in load_file(f).items()}
    a, b = load(snapshot_download(MODEL)), load(dst)
    n = changed = 0
    small = small_changed = 0
    for k in a.keys() & b.keys():
        x, y = a[k].to(torch.bfloat16), b[k].to(torch.bfloat16)
        c = x != y
        s = x.abs() < 2**-10
        n += x.numel(); changed += c.sum().item()
        small += s.sum().item(); small_changed += (c & s).sum().item()
    print(f"STEP1_DELTA step={step} tensors={len(a.keys() & b.keys())}/{len(a)} changed={changed / n:.4%} "
          f"(|w|<2^-10: {small_changed / small:.2%} of {small / n:.2%}; larger: {(changed - small_changed) / (n - small):.4%})")


@app.function(image=image, volumes=VOLS, cpu=8, memory=98304, timeout=3600)
def weight_delta(run: str, steps: list[int]):
    """Fraction of weights that differ from the base model, read from the raw shards (no bf16 cast)."""
    import torch
    from huggingface_hub import snapshot_download
    from safetensors.torch import load_file

    base = {k: v for f in pathlib.Path(snapshot_download(MODEL)).glob("*.safetensors") for k, v in load_file(f).items()}
    for step in steps:
        d = f"/vol/runs/{run}/checkpoints/global_step_{step}/actor"
        shards = [torch.load(f"{d}/model_world_size_{GPUS}_rank_{r}.pt", map_location="cpu", weights_only=False) for r in range(GPUS)]
        c = dict(n=0, changed=0, big=0, big_changed=0, big_changed_bf16=0)
        dtypes = set()
        for k, x in base.items():
            parts = [s[k] for s in shards]
            place = parts[0].placements[0]
            y = torch.cat([t._local_tensor for t in parts], place.dim) if place.is_shard() else parts[0]._local_tensor
            dtypes.add(str(y.dtype))
            x, diff = x.float(), y.float() != x.float()
            big = x.abs() >= 1e-3
            c["n"] += x.numel(); c["changed"] += diff.sum().item()
            c["big"] += big.sum().item(); c["big_changed"] += (diff & big).sum().item()
            c["big_changed_bf16"] += ((y.bfloat16() != x.bfloat16()) & big).sum().item()
        print(f"STEP1_DELTA run={run} step={step} dtype={dtypes} tensors={len(base)} all_changed={c['changed'] / c['n']:.4%} "
              f"|w|>=1e-3 ({c['big'] / c['n']:.1%} of weights) changed={c['big_changed'] / c['big']:.4%} "
              f"changed_after_bf16_cast={c['big_changed_bf16'] / c['big']:.4%}", flush=True)


@app.function(image=image, volumes=VOLS, timeout=600)
def rename_run(src: str, dst: str):
    a, b = pathlib.Path(f"/vol/runs/{src}"), pathlib.Path(f"/vol/runs/{dst}")
    if not a.exists() or b.exists():
        raise FileExistsError(f"need {a} to exist and {b} not to")
    a.rename(b)
    vol.commit()
    print("renamed", a, "->", b, sorted(p.name for p in b.iterdir()))


@app.local_entrypoint()
def smoke(run: str = "smoke", dtype: str = "fp32", full_size: bool = False, resume: bool = True):
    """3 steps (tiny unless full_size), a weight-change check, then optionally a resume from step 3 for 2 more."""
    def go(extra):
        result = train.remote(run, smoke=True, max_hours=0.75, extra=extra, dtype=dtype, full_size=full_size)
        print(result)
        if result != "finished":
            raise SystemExit(1)

    go([])
    weight_delta.remote(run, [1, 3])
    if resume:
        go(["trainer.total_training_steps=5"])


@app.local_entrypoint()
def launch(run: str = "a0_seed0", max_hours: float = 16.0, dtype: str = "fp32"):
    call = train.spawn(run, max_hours=max_hours, dtype=dtype)
    print("spawned", call.object_id)
