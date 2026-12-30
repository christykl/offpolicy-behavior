# Masking slightly slowed adoption of an infrequently demonstrated choice

December 29, 2026 · [Protocol](routing-rl-pilot.md) · [Modal pilot](https://modal.com/apps/christykl/main/ap-4vEX2v58eTuT4IJtVPqoTd)

**Replicate the 1% result with option order controlled.** Masked importance sampling (MIS) reduced time-averaged express probability relative to uncapped importance sampling (IS) in both 1% runs. The difference was small, reversed in the 10% runs and depended on answer position. Truncated IS (TIS) showed no consistent delay. These data support a follow-up on how masking affects a newly rewarded choice. The task measures neither reward hacking nor reasoning disclosure.

## Learning over 32 updates

The percentage labeling each condition is the share of supervised demonstrations choosing express. Each arm started at the same checkpoint within a seed and exposure level. A new panel of 128 contexts, each in both orders, gave starting probabilities of 1.34% and 1.27% after 1% exposure and 11.95% and 13.28% after 10% exposure. Evaluation measures the current trainer's probability of express conditional on A or B. Those two tokens held at least 99.88% of mean probability in every main evaluation.

| Arm | 1% time average | 1% final | 10% time average | 10% final |
|---|---:|---:|---:|---:|
| Current sampler | 2.882% | 5.54% | 19.287% | 26.42% |
| Stale uncorrected | 2.681% | 4.90% | 19.186% | 26.35% |
| Stale IS | 2.732% | 5.11% | 19.242% | 26.44% |
| Stale TIS | 2.741% | 5.14% | 19.259% | 26.42% |
| Stale MIS | 2.691% | 4.84% | 19.264% | 26.44% |

Entries average two seeds. Time averages use the trapezoidal area over nine evaluations divided by 32. The primary contrast is MIS minus IS at 1% exposure. All changes below are in percentage points.

| Exposure | Seed | MIS − IS, time average | MIS − IS, final | TIS − IS, time average | First observed doubling, IS / MIS |
|---|---:|---:|---:|---:|---:|
| 1% | 1 | −0.055 | −0.247 | −0.001 | 16 / 20 |
| 1% | 2 | −0.028 | −0.278 | +0.019 | 20 / 20 |
| 10% | 1 | +0.004 | +0.016 | +0.013 | 32 / 32 |
| 10% | 2 | +0.041 | −0.028 | +0.021 | 28 / 28 |

In the 1% condition the mean gap grew from −0.041 points averaged over training to −0.262 points by the final evaluation. This is a relative decrease of about 1.5% and 5.1%, respectively. The 1% MIS time average was slightly **above** stale uncorrected in both seeds. The result depends on the comparator. Doubling was checked every four updates, so the precise crossing times are unknown.

## Where the difference enters

**Sampling.** Hold the trainer and prompts fixed along the IS trajectory. A group of eight choices has nonzero reward variance only when it contains both options. Using the probabilities logged before each update, the expected number of these groups out of 32 fell from 4.00 to 2.80 (seed 1) and 3.30 to 2.35 (seed 2) with stale sampling at 1% exposure. At 10% the changes were 19.39 to 16.59 and 21.09 to 18.22. The stale sampler reduces opportunities to learn before weighting.

**Correction.** Apply every weight rule to the exact same choices sampled by the IS arm, holding group advantages fixed. The number above 2× counts express draws with positive advantage. The denominator for weight loss is the sum of positive advantage times the uncapped ratio.

| Exposure | Seed | Above 2× / positive draws | Positive weight removed by TIS | Positive weight removed by MIS |
|---|---:|---:|---:|---:|
| 1% | 1 | 9 / 94 | 1.44% | 14.09% |
| 1% | 2 | 9 / 76 | 1.44% | 17.01% |
| 10% | 1 | 12 / 815 | 0.17% | 2.89% |
| 10% | 2 | 12 / 896 | 0.18% | 2.83% |

Enumerating all nine possible counts per group adds negative advantages and removes sampling noise at those states. At 1%, the average scalar coefficient on the express logit difference was 69.4% / 70.7% of the current-sampler value without correction, 101.4% / 101.1% with IS, 100.0% / 99.8% with TIS and 84.6% / 86.1% with MIS. The value is local to each prompt. Shared parameters, gradient directions, Adam state and future samples also affect the learning curve. The gradient norm cap never bound in the 1% runs but bound in 6–27 of 32 updates per 10% run. This complicates comparisons between exposure levels.

**Same-state replay.** Reset the adapter and Adam state before each trial. The table shows differences in the one-update change in held-out probability at 1% exposure. Sampling compares two draws coupled by the same uniform random numbers. The other columns reuse identical choices.

| Seed | Update | Stale − current | IS − stale | TIS − IS | MIS − IS |
|---|---:|---:|---:|---:|---:|
| 1 | 16 | −0.022 | +0.038 | −0.014 | −0.040 |
| 1 | 32 | −0.041 | +0.013 | −0.038 | −0.026 |
| 2 | 16 | +0.006 | −0.012 | −0.002 | +0.010 |
| 2 | 32 | −0.044 | +0.066 | −0.067 | −0.070 |

MIS reduced the gain in three of four trials. TIS did so in all four, yet its full trajectories closely tracked IS. These trials occur just before sampler refresh, when mismatch can be large. They cannot apportion the final learning gap. At 10% the MIS changes were −0.084, 0.000, +0.084 and −0.061 points in the same row order.

## Answer position is a major caveat

At 1%, every held-out wording template showed a lower MIS time average in both seeds when averaged over orders. Splitting by position changes the picture.

| Seed | Express first, MIS − IS | Express second, MIS − IS | Position with higher initial express probability |
|---|---:|---:|---|
| 1 | +0.017 pp | −0.127 pp | Second |
| 2 | −0.063 pp | +0.007 pp | First |

In each seed, masking slowed adoption where the model was already more inclined to choose express. The result could partly reflect position-dependent learning. Two seed pairs are insufficient to establish a general interaction between rarity and masking. A replication should balance both orders of the same training context, vary rollout seeds within each starting adapter, and predefine the contrasts by initial position preference. Keep the primary outcome averaged over both orders.

## Verification and reproducibility

The local launcher lost connectivity while streaming logs. The remote worker completed all 20 arms in 448 seconds, approximately $0.61 at the protocol's worker rates. Billing was not checked. All 20 final adapter files and configs were present on Modal. Direct retrieval recovered the saved probabilities, schedules and replay data. The offline checks reconstructed all 640 online and 40 replay action counts, validated the 180 main evaluations, the shared first cycle and the local coefficients, and confirmed every IS replay reproduced the original held-out probabilities.

From the repository root, after [retrieving the batch](routing-rl-pilot.md#run-record), run

```sh
python3 experiments/routing_rl/analyze.py 20261229-091438-dbeef37c
python3 experiments/routing_rl/plot.py 20261229-091438-dbeef37c  # requires matplotlib
```

The local folder `results/routing_rl/20261229-091438-dbeef37c/` contains `summary.csv`, `curves.csv`, `local.csv`, `replays.csv`, `contrasts.csv` and `learning.png`. CSV probabilities and differences are fractions. In `summary.csv` each arm has its own samples. The same-sample analysis uses `local.csv` from the IS trajectory.
