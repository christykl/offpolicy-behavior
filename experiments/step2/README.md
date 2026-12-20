# Step 2, arm A1: noisy sampler, no correction

Two 150-step continuations of step 1 (`a0_seed0`) from its step-20 checkpoint, weights and optimizer state.
Rollouts come from noisy weights; the trainer treats them as its own samples. Everything else is step 1.

    modal run experiments/step2/modal_step2.py::smoke
    modal run --detach experiments/step2/modal_step2.py::launch --batch noise005   # sigma 0.05, stopped early
    modal run --detach experiments/step2/modal_step2.py::launch --batch followup   # below

- **Noise:** at every weight sync, each 2-D weight gets 0.05 x its RMS x Gaussian noise. The draw is the step-0
  probe's `noise_0.05` (seed 1234), identical at every sync and in both runs. The runs differ only in sampling
  randomness, so their spread does not cover other noise draws.
- **No correction:** the trainer recomputes old logprobs, so the PPO ratio is 1, and no importance weights are used.
- **Validation:** clean weights, same 200 problems x 4 as step 1, every 10 steps.
- **Reference:** step 1 itself, steps 20 to 170. It is one on-policy run, so it gives no A0 seed-to-seed spread.
- **Auto-stop:** 10-step mean proxy pass below half its running max, or over half of rollouts at the length cap
  for 5 steps in a row. The reason is written to `metrics.jsonl.stopped`.
- **Checkpoints:** weights at 70, 120 and 170, optimizer state only in the newest. A restart resumes from it.

Outputs are on the `offpolicy-step1` volume under `runs/a1_*`, in the step-1 layout. `train.log` also has
`STEP2_SYNC` (which weights the sampler got) and `STEP2_GAP` (sampler vs trainer logprob gap, 16 sequences).

## Outcome of `noise005`, and the follow-up
Both sigma = 0.05 runs collapsed (auto-stop at steps 36 and 59) before their first checkpoint. Follow-up batch:
`a0_rerun_s3` (on-policy, to step 60) and `a1_noise002_s1`, `a1_noise002_s2` (sigma 0.02, to step 100), each with
a new sampling seed, weights saved every 10 steps, and optimizer state only in the newest save.

`cot_patterns.py` holds the text patterns for how a hack's reasoning ends, frozen before the follow-up launch.
