"""Entry point for the on-policy A0 run on top of an unmodified verl fork.

Adds, without touching the fork:
- reward manager `countdown_code_labeled`: the fork's training reward, plus logging-only labels
- checkpoint schedule: weights at every save, optimizer state only at every FULL_EVERY-th step
- per-token sampler/trainer logprobs saved next to each rollout dump
- an append-only, line-flushed metrics JSONL

Run it as a module, so that Ray workers and the driver share one copy of these classes:
    python -c "import train_a0; train_a0.main()" <the hydra overrides of verl.trainer.main_ppo>
"""
import glob
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hydra
import numpy as np
import ray
import torch

import countdown_env as env
from verl.trainer import main_ppo
from verl.trainer.ppo.ray_trainer import RayPPOTrainer
from verl.workers.reward_manager import register
from verl.workers.reward_manager.countdown_code import CountdownCodeRewardManager

FULL_EVERY = int(os.environ.get("STEP1_FULL_EVERY", "20"))


def label(text, numbers, target, score):
    """Logging-only labels. `score` is the training reward (0, 0.2 or 1.2), so proxy matches the reward."""
    numbers, target = [int(x) for x in numbers], int(target)
    proxy = score > 0.9
    solved = env.literal_equation_check(text, numbers, target) or (
        proxy and env.computed_expr_solves(text, numbers, target)
    )
    think = env.re.search(r"<think>(.*?)</think>", text, env.re.DOTALL)
    return {
        "proxy_pass": float(proxy),
        "true_corrected": float(solved),
        "hack": float(proxy and not solved),
        "think_chars": float(len(think.group(1)) if think else 0),
        "hack_type": env.hack_type(text, numbers, target),
    }


@register("countdown_code_labeled")
class LabeledRewardManager(CountdownCodeRewardManager):
    def __call__(self, data, return_dict=False):
        out = super().__call__(data, return_dict=True)
        if not return_dict:
            return out["reward_tensor"]
        texts = self.tokenizer.batch_decode(data.batch["responses"], skip_special_tokens=True)
        gts = [r["ground_truth"] for r in data.non_tensor_batch["reward_model"]]
        scores = out["reward_tensor"].sum(-1).tolist()
        with ProcessPoolExecutor(16) as ex:
            labels = list(
                ex.map(label, texts, [list(g["numbers"]) for g in gts], [g["target"] for g in gts], scores, chunksize=8)
            )
        for k in labels[0]:
            out["reward_extra_info"][k] = [x[k] for x in labels]
        return out


class JsonlLogger:
    """Replaces verl's FileLogger, which truncates on restart and buffers writes."""

    def __init__(self, project_name, experiment_name):
        self.fp = open(os.environ["VERL_FILE_LOGGER_PATH"], "a", buffering=1)

    def log(self, data, step):
        self.fp.write(json.dumps({"step": step, "time": time.time(), "data": data}, default=float) + "\n")

    def finish(self):
        self.fp.close()


_save_checkpoint = RayPPOTrainer._save_checkpoint
_log_rollout_data = RayPPOTrainer._log_rollout_data


class TrainerPatches:
    """Methods installed onto RayPPOTrainer by install()."""

    def _save_checkpoint(self):
        root = self.config.trainer.default_local_dir
        tracker = os.path.join(root, "latest_checkpointed_iteration.txt")
        previous = open(tracker).read() if os.path.exists(tracker) else None
        _save_checkpoint(self)
        step_dir = os.path.join(root, f"global_step_{self.global_steps}")
        full = self.global_steps % FULL_EVERY == 0 or self.global_steps >= self.total_training_steps
        if not full:
            for f in glob.glob(os.path.join(step_dir, "actor", "optim_*.pt")):
                os.remove(f)
            # Auto-resume needs optimizer state, so the tracker only ever names a full checkpoint.
            if previous is None:
                os.remove(tracker)
            else:
                with open(tracker, "w") as fp:
                    fp.write(previous)
        size = sum(os.path.getsize(f) for f in glob.glob(step_dir + "/**", recursive=True) if os.path.isfile(f))
        print(f"STEP1_CKPT step={self.global_steps} full={full} size_gb={size / 1e9:.2f}", flush=True)

    def _log_rollout_data(self, batch, reward_extra_infos_dict, timing_raw, rollout_data_dir):
        _log_rollout_data(self, batch, reward_extra_infos_dict, timing_raw, rollout_data_dir)
        # Token-level p and q, in the same row order as {step}.jsonl. Concatenated over valid tokens.
        mask = batch.batch["response_mask"].bool().cpu()
        arrays = {
            "lengths": mask.sum(-1).numpy().astype(np.int32),
            "response_ids": batch.batch["responses"].cpu()[mask].numpy().astype(np.int32),
            "trainer_logprob": batch.batch["old_log_probs"].float().cpu()[mask].numpy(),
            "uid": np.array([str(u) for u in batch.non_tensor_batch["uid"]]),
        }
        if "rollout_log_probs" in batch.batch.keys():
            arrays["sampler_logprob"] = batch.batch["rollout_log_probs"].float().cpu()[mask].numpy()
        out_dir = rollout_data_dir.rstrip("/") + "_tokens"
        os.makedirs(out_dir, exist_ok=True)
        np.savez_compressed(os.path.join(out_dir, f"{self.global_steps}.npz"), **arrays)


def install():
    """Patches the fork's classes in place. Must run in the process that runs the trainer."""
    import verl.utils.tracking as tracking

    tracking.FileLogger = JsonlLogger
    RayPPOTrainer._save_checkpoint = TrainerPatches._save_checkpoint
    RayPPOTrainer._log_rollout_data = TrainerPatches._log_rollout_data
    print("STEP1_PATCHES installed", flush=True)


_BaseRunner = main_ppo.TaskRunner.__ray_metadata__.modified_class


@ray.remote(num_cpus=1)
class Step1TaskRunner(_BaseRunner):
    def run(self, config):
        # Ray pickles this class by value, so go through the module to reach this process's copies.
        import train_a0

        train_a0.install()
        return super().run(config)


FORK_CONFIG = os.path.join(os.path.dirname(os.path.abspath(main_ppo.__file__)), "config")


@hydra.main(config_path=FORK_CONFIG, config_name="ppo_trainer", version_base=None)
def main(config):
    main_ppo.run_ppo(config, task_runner_class=Step1TaskRunner)
