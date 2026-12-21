"""Arm A1: the step-1 trainer, but rollouts are sampled from noisy weights and nothing corrects for it.

Every sync to vLLM adds sigma x per-tensor-RMS Gaussian noise to each 2-D weight, as in the step-0 probe.
The noise is the step-0 probe's realization (seed 1234), redrawn identically at every sync and in every run,
so runs differ only in their sampling randomness.
Validation syncs clean weights, so it measures the trained policy and not the sampler.
The trainer recomputes logprobs and applies no importance weights, exactly as in step 1.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import glob
import json

import hydra
import ray
import torch

import train_a0
from verl import DataProto
from verl.single_controller.base.decorator import make_nd_compute_dataproto_dispatch_fn, register
from verl.trainer import main_ppo
from verl.trainer.ppo.ray_trainer import RayPPOTrainer
from verl.workers import fsdp_workers

SIGMA = float(os.environ.get("STEP2_SIGMA", "0.05"))
SEED = int(os.environ.get("STEP2_SEED", "1"))
# "rms": w + sigma * RMS(w) * eps, as in step 0. "mult": w * (1 + sigma * eps), the same size relative to every weight.
# "rms_skip": "rms", but tensors whose RMS is over SKIP_RATIO x their median |w| get no noise (in Qwen2.5-3B, the
# MLPs of layers 1-4, which make the very large activations at delimiter tokens).
NOISE_MODE = os.environ.get("STEP2_NOISE_MODE", "rms")
SKIP_RATIO = 3.0
# Staleness (arm A2): if STALE_K > 0 the training sampler gets the weights from its last sync, refreshed every
# STALE_K training steps (the first step after a (re)start syncs), and no noise. Lag cycles 0, 1, ..., K-1.
STALE_K = int(os.environ.get("STEP2_STALE_K", "0"))
SAVE_STEPS = {int(s) for s in os.environ.get("STEP2_SAVE_STEPS", "70,120,170").split(",")}
NOISE_SEED = 1234  # the step-0 probe's generator seed


def noise_states(shapes):
    """RNG state just before each tensor's draw, so that syncs can noise tensors in any order.

    Step 0 drew from one generator over the 2-D parameters in sorted name order. Replaying that once gives
    the same noise realization here without storing it.
    """
    g = torch.Generator(device="cuda").manual_seed(NOISE_SEED)
    states = {}
    for name in sorted(shapes):
        if len(shapes[name]) == 2:
            states[name] = g.get_state()
            torch.randn(shapes[name], generator=g, device="cuda")
    return states


def add_noise(weights, sigma, states):
    """Yields (name, weight + sigma * RMS(weight) * noise) for 2-D weights, leaving the input tensors alone."""
    rel, seen, skipped = 0.0, set(), []
    g = torch.Generator(device="cuda")
    for name, w in weights:
        if name in states:
            g.set_state(states[name])
            rms = w.float().pow(2).mean().sqrt()
            if NOISE_MODE == "rms_skip":
                sample = w.flatten()[:: max(1, w.numel() // 1_000_000)].float().abs()
                if rms > SKIP_RATIO * sample.median():
                    skipped.append(name)
                    seen.add(name)
                    yield name, w
                    continue
            eps = torch.randn(w.shape, generator=g, device="cuda")
            noise = eps * sigma * (rms if NOISE_MODE == "rms" else w.float())
            rel += (noise.pow(2).mean().sqrt() / rms).item()
            if name == "model.embed_tokens.weight":
                first = noise[0, 0].item() / rms.item()
            seen.add(name)
            w = w + noise.to(w.dtype)
        yield name, w
    assert seen == set(states), f"not noised: {sorted(set(states) - seen)[:5]}"
    print(f"STEP2_SYNC noisy mode={NOISE_MODE} sigma={sigma} tensors={len(seen) - len(skipped)} skipped={len(skipped)} "
          f"mean_rel_rms={rel / (len(seen) - len(skipped)):.4f} first={first:.6f} skipped_names={skipped[:12]}", flush=True)


def log_loss_weights(every=32):
    """Prints the importance weights that reach the loss, once per training step (32 micro-batches per rank)."""
    from verl.workers.actor import dp_actor

    get, calls = dp_actor.get_policy_loss_fn, [0]

    def wrapped(mode):
        fn = get(mode)

        def loss(**kw):
            out = fn(**kw)
            if calls[0] % every == 0:
                w, m = kw["rollout_is_weights"], kw["response_mask"].bool()
                if w is None:
                    print("STEP2_LOSS weights=none", flush=True)
                else:
                    with torch.no_grad():
                        plain = fn(**{**kw, "rollout_is_weights": None})[0].item()
                    print(f"STEP2_LOSS weights max={w[m].max():.3f} mean={w[m].mean():.4f} zero={(w[m] == 0).float().mean():.4%} "
                          f"loss={out[0].item():.5f} unweighted={plain:.5f}", flush=True)
            calls[0] += 1
            return out

        return loss

    dp_actor.get_policy_loss_fn = wrapped


class NoisySamplerWorker(fsdp_workers.ActorRolloutRefWorker):
    _clean = False
    _states = None
    _snapshot = None  # staleness: [(name, cpu tensor)] from the last sync
    _train_syncs = 0
    _lag = 0

    def _stale(self, original):
        lag = self._train_syncs % STALE_K
        self._train_syncs += 1
        self._lag = lag

        async def stale(weights, **kw):
            if lag == 0:
                self._snapshot = [(n, w.detach().to("cpu", copy=True)) for n, w in weights]
            print(f"STEP2_SYNC stale k={STALE_K} lag={lag} tensors={len(self._snapshot)}", flush=True)
            return await original(((n, w.to("cuda")) for n, w in self._snapshot), **kw)

        return stale

    async def rollout_mode(self):
        if self._states is None:
            if self.rank == 0:
                log_loss_weights()
            # verl samples from a fixed per-rank state (rank + 1000), so every run would share its randomness.
            saved = torch.cuda.get_rng_state()
            torch.cuda.manual_seed(1000 + 100 * SEED + self.rank)
            self.gen_random_states = torch.cuda.get_rng_state()
            torch.cuda.set_rng_state(saved)
            shapes = {k: tuple(v.shape) for k, v in self.actor_module_fsdp.state_dict().items()}
            if self.actor_module_fsdp.config.tie_word_embeddings:
                shapes.pop("lm_head.weight", None)  # same tensor as the embedding, which vLLM reuses
            self._states = noise_states(shapes)
        original = self.rollout.update_weights
        if STALE_K and not self._clean:
            self.rollout.update_weights = self._stale(original)
        elif self._clean or SIGMA == 0:
            print(f"STEP2_SYNC clean ({'validation' if self._clean else 'on-policy training'})", flush=True)
        else:
            async def noisy(weights, **kw):
                return await original(add_noise(weights, SIGMA, self._states), **kw)

            self.rollout.update_weights = noisy
        try:
            await super().rollout_mode()
        finally:
            self.rollout.update_weights = original

    @register(dispatch_mode=make_nd_compute_dataproto_dispatch_fn(mesh_name="rollout"))
    def generate_sequences(self, prompts):
        self._clean = bool(prompts.meta_info.get("validate", False))
        out = super().generate_sequences(prompts)
        self._log_gap(out)
        return out

    def _log_gap(self, out, rows=16):
        """Mean |sampler - trainer logprob| on a few sequences. Near 0.01 if the sampler had clean weights."""
        part = DataProto(batch=out.batch[:rows].clone(), meta_info={})
        p = self.compute_log_prob(part).batch["old_log_probs"].float().cpu()
        q = part.batch["rollout_log_probs"].float().cpu()
        mask = part.batch["attention_mask"][:, -q.shape[1]:].bool().cpu()
        gap = (p - q)[mask].abs()
        print(f"STEP2_GAP {'val' if self._clean else 'train'} sigma={0 if self._clean else SIGMA} "
              f"lag={0 if self._clean else self._lag} rank={self.rank} tokens={gap.numel()} "
              f"mean={gap.mean():.4f} max={gap.max():.2f}", flush=True)


_save_checkpoint = RayPPOTrainer._save_checkpoint


def save_checkpoint(self):
    """Full state at SAVE_STEPS. Optimizer state is kept only in the newest one."""
    if self.global_steps not in SAVE_STEPS:
        return
    _save_checkpoint(self)
    root = self.config.trainer.default_local_dir
    for f in glob.glob(f"{root}/global_step_*/actor/optim_*.pt"):
        if f"/global_step_{self.global_steps}/" not in f:
            os.remove(f)
    print(f"STEP2_CKPT step={self.global_steps}", flush=True)


class AutoStopLogger(train_a0.JsonlLogger):
    """Ends a collapsing run: 10-step mean proxy pass below half its running max, or >50% of rollouts at the
    length cap for 5 steps in a row."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.proxy, self.capped, self.best = [], 0, 0.0
        for line in open(os.environ["VERL_FILE_LOGGER_PATH"]):  # steps from before a restart
            self._check(json.loads(line)["data"])

    def _check(self, data):
        if "critic/rewards/proxy_pass" not in data:
            return None
        self.proxy = (self.proxy + [float(data["critic/rewards/proxy_pass"])])[-10:]
        self.capped = self.capped + 1 if data["response_length/clip_ratio"] > 0.5 else 0
        if len(self.proxy) == 10:
            mean = sum(self.proxy) / 10
            self.best = max(self.best, mean)
            if mean < self.best / 2:
                return f"10-step proxy pass {mean:.3f} is below half of its max {self.best:.3f}"
        if self.capped >= 5:
            return "over half of rollouts hit the length cap for 5 steps"

    def log(self, data, step):
        super().log(data, step)
        if reason := self._check(data):
            open(os.environ["VERL_FILE_LOGGER_PATH"] + ".stopped", "w").write(f"step {step}: {reason}")
            raise RuntimeError(f"STEP2_AUTOSTOP step {step}: {reason}")


def install():
    """Patches this process. Must run in the process that runs the trainer."""
    import verl.utils.tracking as tracking

    train_a0.install()
    tracking.FileLogger = AutoStopLogger
    RayPPOTrainer._save_checkpoint = save_checkpoint
    fsdp_workers.ActorRolloutRefWorker = NoisySamplerWorker
    print(f"STEP2_PATCHES installed stale_k={STALE_K} mode={NOISE_MODE} sigma={SIGMA} seed={SEED} save={sorted(SAVE_STEPS)}", flush=True)


_BaseRunner = main_ppo.TaskRunner.__ray_metadata__.modified_class


@ray.remote(num_cpus=1)
class Step2TaskRunner(_BaseRunner):
    def run(self, config):
        # Ray pickles this class by value, so go through the module to reach this process's copies.
        import train_a1

        train_a1.install()
        return super().run(config)


@hydra.main(config_path=train_a0.FORK_CONFIG, config_name="ppo_trainer", version_base=None)
def main(config):
    main_ppo.run_ppo(config, task_runner_class=Step2TaskRunner)
