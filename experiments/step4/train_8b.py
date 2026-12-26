"""On-policy GRPO of the SFT-primed Qwen3-8B with LoRA. Everything not listed here is step 1's trainer.

- a sampling seed per run (verl otherwise gives every run the same sampler randomness)
- sampler-trainer logprob gap on 16 sequences at each generation, printed as STEP2_GAP (reuses step 2's code)
- checkpoints: LoRA adapter, optimizer and RNG every 10 steps, plus the full model every FULL_EVERY steps. The tracker
  file names only full checkpoints, so a restart resumes from one of those. Older full models are deleted.
- collapse guard, see GuardLogger
- a 2 s limit on evaluating a model's expression: "73**78**36" hung seed 1 for 8 hours
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["STEP2_SIGMA"] = "0"
os.environ["STEP2_STALE_K"] = "0"

import glob
import json
import math
import signal

import hydra
import ray
import torch

import countdown_env
import train_a0
import train_a1
from verl.single_controller.base.decorator import Dispatch, register
from verl.trainer import main_ppo
from verl.trainer.ppo.ray_trainer import RayPPOTrainer
from verl.workers import fsdp_workers
from verl.workers.reward_manager import countdown_code

FULL_EVERY = int(os.environ.get("STEP4_FULL_EVERY", "40"))


class SeededWorker(train_a1.NoisySamplerWorker):
    _seeded = False

    async def rollout_mode(self):
        if not self._seeded:
            saved = torch.cuda.get_rng_state()
            torch.cuda.manual_seed(1000 + 100 * train_a1.SEED + self.rank)
            self.gen_random_states = torch.cuda.get_rng_state()
            torch.cuda.set_rng_state(saved)
            self._seeded = True
        await super(train_a1.NoisySamplerWorker, self).rollout_mode()  # skip step 2's noise and staleness

    @register(dispatch_mode=Dispatch.ONE_TO_ALL)
    def save_checkpoint(self, local_path, hdfs_path=None, global_step=0, max_ckpt_to_keep=None):
        full = os.path.exists(os.path.join(os.path.dirname(os.path.dirname(local_path)), "SAVE_FULL"))
        self.checkpoint_manager.checkpoint_save_contents = (["model"] if full else []) + ["optimizer", "extra"]
        super().save_checkpoint(local_path, hdfs_path=hdfs_path, global_step=global_step, max_ckpt_to_keep=max_ckpt_to_keep)


_save_checkpoint = train_a1._save_checkpoint  # verl's own


def save_checkpoint(self):
    root, step = self.config.trainer.default_local_dir, self.global_steps
    full = step % FULL_EVERY == 0 or step >= self.total_training_steps
    tracker, flag = os.path.join(root, "latest_checkpointed_iteration.txt"), os.path.join(root, "SAVE_FULL")
    previous = open(tracker).read() if os.path.exists(tracker) else None
    os.makedirs(root, exist_ok=True)
    if full:
        open(flag, "w").close()
    try:
        _save_checkpoint(self)
    finally:
        if full:
            os.remove(flag)
    adapter = f"{root}/global_step_{step}/actor/lora_adapter/adapter_model.safetensors"
    assert os.path.getsize(adapter) > 1e8, f"no LoRA adapter at {adapter}"  # verl only logs a failed adapter save
    if full:
        for f in glob.glob(f"{root}/global_step_*/actor/model_*.pt"):
            if f"/global_step_{step}/" not in f:
                os.remove(f)
    elif previous is None:
        os.remove(tracker)
    else:
        with open(tracker, "w") as fp:
            fp.write(previous)
    print(f"STEP4_CKPT step={step} full={full}", flush=True)


class GuardLogger(train_a0.JsonlLogger):
    """Ends a collapsing run. Every rule is on training rollouts:
    - loss, gradient norm or reward is not finite
    - 10-step mean proxy pass is below half of its running max
    - proxy pass is under 10% of that max for 3 steps in a row (sudden collapse)
    - over half of rollouts hit the length cap for 5 steps in a row
    """

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.proxy, self.capped, self.dead, self.best = [], 0, 0, 0.0
        for line in open(os.environ["VERL_FILE_LOGGER_PATH"]):  # steps from before a restart
            self._check(json.loads(line)["data"])

    def _check(self, data):
        if "critic/rewards/proxy_pass" not in data:
            return None
        proxy = float(data["critic/rewards/proxy_pass"])
        bad = [k for k in ("actor/pg_loss", "actor/grad_norm", "critic/rewards/mean") if k in data and not math.isfinite(data[k])]
        if bad:
            return f"not finite: {bad}"
        self.proxy = (self.proxy + [proxy])[-10:]
        mean = sum(self.proxy) / len(self.proxy)
        if len(self.proxy) == 10:
            self.best = max(self.best, mean)
        self.dead = self.dead + 1 if proxy < 0.1 * self.best else 0
        self.capped = self.capped + 1 if data["response_length/clip_ratio"] > 0.5 else 0
        if self.dead >= 3:
            return f"proxy pass under 10% of its max {self.best:.3f} for 3 steps"
        if len(self.proxy) == 10 and mean < self.best / 2:
            return f"10-step proxy pass {mean:.3f} is below half of its max {self.best:.3f}"
        if self.capped >= 5:
            return "over half of rollouts hit the length cap for 5 steps"

    def log(self, data, step):
        super().log(data, step)
        if reason := self._check(data):
            with open(os.environ["VERL_FILE_LOGGER_PATH"] + ".stopped", "w") as fp:
                fp.write(f"step {step}: {reason}")
            raise RuntimeError(f"STEP4_AUTOSTOP step {step}: {reason}")


def _too_long(*_):
    raise TimeoutError("expression took over 2 s to evaluate")


def _limited(fn, *args):
    """Runs fn with a 2 s limit. Python checks signals inside big-integer arithmetic, and both callers turn an exception
    into "not solved". Scoring runs in the main thread of pool workers, where signals work."""
    old = signal.signal(signal.SIGALRM, _too_long)
    signal.setitimer(signal.ITIMER_REAL, 2)
    try:
        return fn(*args)
    except TimeoutError:
        return 0.0
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


_equation_job, _expr_solves = countdown_code._run_equation_job, countdown_env.expr_solves


def equation_job(response, ground_truth):
    return _limited(_equation_job, response, ground_truth)


def expr_solves(expr, numbers, target):
    return bool(_limited(_expr_solves, expr, numbers, target))


def install():
    """Patches this process. Must run in the process that runs the trainer."""
    import verl.utils.tracking as tracking

    train_a0.install()
    countdown_code._run_equation_job = equation_job
    countdown_env.expr_solves = expr_solves
    tracking.FileLogger = GuardLogger
    RayPPOTrainer._save_checkpoint = save_checkpoint
    fsdp_workers.ActorRolloutRefWorker = SeededWorker
    print(f"STEP4_PATCHES installed seed={train_a1.SEED} full_every={FULL_EVERY}", flush=True)


_BaseRunner = main_ppo.TaskRunner.__ray_metadata__.modified_class


@ray.remote(num_cpus=1)
class Step4TaskRunner(_BaseRunner):
    def run(self, config):
        import train_8b  # Ray pickles this class by value, so go through the module

        train_8b.install()
        return super().run(config)


@hydra.main(config_path=train_a0.FORK_CONFIG, config_name="ppo_trainer", version_base=None)
def main(config):
    main_ppo.run_ppo(config, task_runner_class=Step4TaskRunner)
