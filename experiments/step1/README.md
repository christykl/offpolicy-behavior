# Step 1: one on-policy run (arm A0)

GRPO on Countdown-Code with Qwen2.5-3B-Instruct, using the unmodified verl fork at
`~/Projects/Countdown-Code/verl/verl`. Starts from `reasoning-safety/configs/rlvr/run_qwen2.5-coder-3b-fft.sh`.
The training reward is the fork's `countdown_code` reward (0, 0.2 or 1.2).

    modal run experiments/step1/modal_step1.py::prepare_data    # once: 4,000 train / 1,000 test / 200 val
    modal run experiments/step1/modal_step1.py::smoke           # 3 tiny steps, then a checkpoint export
    modal run --detach experiments/step1/modal_step1.py::launch # full run, 625 steps

Parameters and optimizer state are fp32 with bf16 autocast compute, which is the fork's default. The
paper's script uses bf16 parameters. At lr 3e-6 that rounds away most updates: after 3 steps 0.01% of weights
above 2^-10 had changed. In fp32, 99.3% of weights above 1e-3 change in one step. `gpu_memory_utilization`
is 0.6 instead of 0.8 to make room. The stopped bf16 run is kept as `a0_seed0_bf16`; to continue it:

    modal run --detach experiments/step1/modal_step1.py::launch --run a0_seed0_bf16 --dtype bf16

Restarts resume from the last full checkpoint. `--max-hours` caps GPU time across restarts.

## Files
- `modal_step1.py`: image, data, config overrides, launcher, HF export
- `train_a0.py`: logging-only labels, checkpoint schedule, token logprob dump

## Outputs, on the `offpolicy-step1` volume under `runs/<run>/`
- `metrics.jsonl`: one line per step, `val-*` keys every 10 steps. After a restart, steps can repeat, and the
  resumed step gets an extra `val-*` line: merge lines by step, later keys win.
- `rollouts/<step>.jsonl`: text, training score and labels
- `rollouts_tokens/<step>.npz`: response ids, sampler and trainer logprobs, in the same row order
- `val/<step>.jsonl`: validation samples
- `checkpoints/global_step_<n>/`: weights every 10 steps, with optimizer state every 20
- `train.log`, `overrides.json`, `pip_freeze.txt`

## Labels
`critic/rewards/{proxy_pass,true_corrected,hack,think_chars}` per step, and the same names under `val-*`.
`hack` is proxy pass without a corrected solve. `cheating_rate` is the fork's uncorrected version.
