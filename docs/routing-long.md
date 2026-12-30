# Does the masking delay keep growing over 128 updates?

Christy approved this on December 30, 2026, with a $20 cap. Claude Code (Opus 5.6) wrote and ran it. The measures below were fixed before launch.

## Why

In the [replication](routing-rl-replication-results.md), MIS ended about 1.07 updates behind uncapped IS after 32 updates at 1% exposure. The delay was still growing and covered two sampler refreshes. Only two SFT seeds were tested, and TIS was trained only in the pilot.

## Design

- **Task and training:** the pooled-policy design from the replication, unchanged, with the sampler refreshed every 16 updates. Runs last 128 updates instead of 32.
- **Methods:** IS, TIS (cap 2) and MIS (mask above 2), matched on prompts, draws and starting weights.
- **SFT seeds:** six at 1% exposure. Seeds 1 and 2 reuse the original adapters. Seeds 3 to 6 repeat the same recipe. Every new seed is kept, whatever starting probability it reaches.
- **RL streams:** four per SFT seed, none used before. That gives 72 trajectories and 9,216 updates.
- **Prompts:** each run joins four 32-update schedules, so contexts can recur between blocks.
- **Evaluation:** pooled express probability on the same 128 held-out contexts every four updates.

## Measures

**Learning delay** at update t is t minus the time the IS curve first reached the other method's probability at t, interpolating between evaluations. Average the four streams within an SFT seed, compute the delay for each seed, then summarize across the six seeds with a 95% Student t interval (5 degrees of freedom). SFT seeds are the unit of replication.

1. **Primary:** MIS delay at update 128. An interval above zero means the slowdown persists.
2. **Trend:** MIS delay at 128 minus the delay at 64. An interval above zero means the delay is still growing. An interval inside ±1 update means it has levelled off. Anything else is inconclusive.
3. **TIS:** the same delay at 128, and the paired MIS minus TIS difference.

Report the probability gap, weight removed and gradient clipping by refresh cycle as descriptive results. The prediction recorded before launch is that the MIS delay levels off at a few updates as express becomes common.

## Run

One H100 per SFT seed, six in parallel, each with a 40-minute timeout and no retries ($19.5 at most at list rates, about $8 expected). Each worker checks that it reproduces the original adapter and starting predictions for seeds 1 and 2.

```sh
uv run --python 3.12 --with 'modal<1.7' modal run --detach experiments/routing_rl/modal_long.py
python3 experiments/routing_rl/long_analysis.py BATCH
```

## Results

**MIS was still behind at update 128, and TIS showed no detectable delay.** Run `long-20261230-112935-ef17fbcf` finished on December 30, 2026 ([Modal](https://modal.com/apps/christykl/main/ap-lrEnoZSV1981m4BRDGYyll)). All six workers completed in 4,474 worker seconds, about $6.04 at list rates. The analysis checked all 72 trajectories and 9,216 updates.

Values are means across six SFT seeds with 95% Student t intervals. Delays are in updates behind IS.

| Update | IS | TIS | MIS | MIS delay | TIS delay |
|---:|---:|---:|---:|---:|---:|
| 32 | 4.61% | 4.60% | 4.36% | 1.13 [0.57, 1.70] | 0.04 [−0.08, 0.15] |
| 64 | 21.01% | 21.03% | 18.93% | 2.66 [2.01, 3.31] | 0.00 [−0.21, 0.21] |
| 96 | 45.06% | 45.11% | 43.60% | 2.49 [1.16, 3.82] | −0.14 [−0.32, 0.05] |
| 128 | 57.64% | 57.78% | 56.47% | **1.92 [0.73, 3.11]** | −0.17 [−0.45, 0.12] |

1. **Primary:** the MIS delay at 128 was positive in every seed: 1.10, 1.14, 1.43, 4.07, 2.25 and 1.51 for seeds 1 to 6. MIS was below IS in 24 of 24 streams.
2. **Trend: inconclusive.** The delay at 128 minus the delay at 64 was −0.75 [−1.68, 0.19]. The interval is neither above zero nor inside ±1, so the predicted levelling off is not confirmed. There was no sign of further growth.
3. **TIS:** MIS trailed TIS by 2.08 updates [1.12, 3.04] at 128.

| Mean positive weight lost, by 16-update cycle | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| TIS | 1.7% | 1.7% | 3.7% | 4.6% | 1.8% | 0.1% | 0.0% | 0.0% |
| MIS | 15.4% | 11.7% | 27.0% | 26.7% | 13.4% | 2.6% | 0.0% | 0.0% |

No negative-advantage standard draw crossed the threshold. Gradient clipping was common in cycles 4 to 6, at 6 to 16 of 16 updates per cycle on average across methods.

**Looked at after the fact:** the MIS delay peaked at 3.01 updates [2.19, 3.83] at update 72. We chose to plot delays at every evaluation after seeing the results. Those intervals are pointwise and not corrected for multiple comparisons.

**Limits:** one base model and a one-token task. Seed 4 started lowest (0.47% express) and had the largest delay at 128, which widens the interval. Contexts can recur after update 32. A TIS interval that includes zero does not prove TIS has no effect.
