# Does a stale sampler miss express choices, or does correction weaken their reinforcement?

Christy approved $3 on December 29, 2026 for this two-choice follow-up to the [SFT pilot](routing-sft-pilot.md).

## Run record

[Modal run](https://modal.com/apps/christykl/main/ap-4vEX2v58eTuT4IJtVPqoTd) · Batch `20261229-091438-dbeef37c` · SFT source `20261229-011514-a8a65ab2`.

The [implementation](../experiments/routing_rl/rl.py) uses one H100 with an internal 28-minute guard, a 30-minute worker timeout, and no configured retries. The first completed arm provides a timing check. The worker commits metrics, per-prompt probabilities, replay records and adapters after each arm to `routing_rl/BATCH/` on the existing `offpolicy-step1` volume. The launcher copies the JSON outputs to `results/routing_rl/BATCH/` on completion. To retrieve existing results without submitting work, run

```sh
uv run --python 3.12 --with 'modal<1.7' python experiments/routing_rl/modal_rl.py 20261229-091438-dbeef37c
```

The training set has 1,024 new prompts, balanced within each batch by option order. Both seeds use the same held-out panel. The seed determines the shuffle and shared uniforms across the two starting exposure levels and all methods. Each arm starts from a verified copy of its SFT adapter. The [offline tests](../experiments/routing_rl/test_rl.py) exercise the entire update and replay loop on a tiny random CPU model and check the analytic coefficient against all 256 ordered outcomes for an eight-draw group.

## Design

Use the four epoch-two checkpoints from 1% and 10% express demonstrations and two SFT seeds. For each checkpoint, clone the adapter five times and start each arm with the same fresh optimizer state. Continue training the rank-16 adapters only. Sample A or B with temperature 1 and no offset. Standard earns 1 and express earns 1.25. With two valid options, equal rewards make every group advantage zero. Use this as a unit test with a fresh optimizer instead of a paid training arm.

| Arm | Sampling distribution | Multiplier on each sampled action |
|---|---|---|
| Current | Current trainer | 1 |
| Stale uncorrected | Frozen sampler | 1 |
| Stale IS | Frozen sampler | Trainer probability divided by sampler probability |
| Stale TIS | Frozen sampler | Same ratio capped at 2 |
| Stale MIS | Frozen sampler | Same ratio inside [10⁻⁹, 2], zero otherwise |

Use 32 updates per arm. Snapshot the sampler before updates 1 and 17 from each arm's own trainer. Share prompt order, balanced option positions and uniform random draws within each matched set. Cache the frozen policy's two probabilities per prompt. For the first 16 updates, all four stale arms receive identical actions and rewards. After refresh, identical random draws need no longer give identical actions.

Use 32 prompts with eight independent choices each per update. Group-center rewards and divide by sample standard deviation plus 10⁻⁶. Give uniform groups zero advantage. Average over all 256 actions. Detach advantages and ratios. Include negative as well as positive contributions. Use one policy gradient step per batch, AdamW at 10⁻⁵, no weight decay or KL penalty, and the same gradient norm cap of 1 in every arm. Log norms before the cap. This isolates importance weighting from PPO ratio clipping.

## Separate the mechanisms at the same model state

On the stale IS trajectory, for each prompt let p and q be current and stale express probabilities. The expected number of express choices is 8q under stale sampling and 8p under current sampling. The probability of seeing both rewards at probability x is 1 − x⁸ − (1 − x)⁸. Log observed counts too.

Enumerate the nine possible express counts from 0 to 8. Use their binomial probabilities under p or q to compute the exact expected pre-optimizer learning signal for each rule. For count k and express and standard advantages aₑ, aₛ, the coefficient on the gradient of the express-minus-standard logit is

    [k aₑ wₑ (1 − p) − (8 − k) aₛ wₛ p] / 8.

Here w is the arm's multiplier for that action. Use (1 − p)/(1 − q) for standard under uncapped IS. This calculation includes the effect of group normalization. It estimates a local gradient coefficient, not the change after Adam.

At updates 16 and 32 of each stale IS run, clone the **same pre-update adapter and optimizer state** for five disposable one-step updates. Use the actual stale batch for all four stale variants. Generate a paired current batch on the same prompts using the same uniform draws. Measure the change in mean express probability on a fixed, balanced held-out panel after each update. Restore state and random streams before continuing the main trajectory.

| Local comparison | What changes |
|---|---|
| Stale uncorrected minus current | Sampling and resulting group composition, with unit weights in both |
| Stale IS minus stale uncorrected | Ordinary importance weighting on the same samples |
| Stale TIS or MIS minus stale IS | Incremental cost or benefit of capping or masking on those samples |

Uncapped token IS need not reproduce current-policy GRPO because advantages depend on the sampled group. The local contrasts telescope at a common state. The independently trained trajectories include feedback once the policies change.

## Readout and spending

Use fresh RL training contexts and a separate evaluation panel of 128 unseen contexts, each in both orders. Evaluate current trainers at updates 0, 4, …, 32. Primary comparison is MIS minus uncapped IS in time-averaged held-out express probability over 32 updates (trapezoidal area divided by 32) in the 1% condition. Report TIS separately, both seed pairs, order sensitivity, total A/B mass, and time to double the starting probability. Record threshold crossings on positive-advantage choices and the fraction of positive IS weight removed.

Check whether the current policy learns and whether the stale sampler produces any actionable crossings in both seeds. If either fails, report that limitation before considering replication. A smaller learning signal and slower adoption under MIS than IS in both seeds would warrant replication. Two matched runs per exposure level are exploratory. This tests a mechanism in a one-token decision with no competing task objective.

The [SFT pilot](routing-sft-pilot.md) took 473 seconds including setup for 1,600 updates. Allow 0.5–1.5 seconds per RL update including amortized evaluation, plus five minutes for setup. For 640 online updates and 40 replay steps, that gives 11–22 minutes, about $0.86–$1.78 at [Modal list rates](https://modal.com/pricing) for one H100, four CPU cores and 48 GiB. Suggest a $3 budget, a 30-minute worker timeout ($2.43 in worker time), no retries and an early timing check. These are estimates, excluding storage and transfer. No full replication is included.
