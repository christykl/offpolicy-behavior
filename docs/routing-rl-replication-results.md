# Masking slowed learning even when the policy pooled both answer orders

December 29, 2026 · [Protocol](routing-rl-replication.md) · [Modal](https://modal.com/apps/christykl/main/ap-xh21z78B94BOad40YBLTQ8) · [Audit and analysis](../experiments/routing_rl/analyze_replication.py)

**Both prespecified tests passed.** At 1% express demonstrations, masked importance sampling (MIS) slowed adoption relative to uncapped importance sampling (IS) in the original setup. The effect persisted when we averaged express log odds across swapped answer orders before sampling, computing ratios, updating and evaluating. In that condition all 16 paired runs showed a decrease, ranging from 0.00032 to 0.16832 percentage points. The mean difference was small.

| Primary comparison at 1% | IS time mean | MIS time mean | MIS − IS, pp [95% interval] | SFT seed 1 / 2, pp | Negative |
|---|---:|---:|---:|---:|---:|
| Original training, ordinary probability | 2.851% | 2.787% | −0.0643 [−0.0967, −0.0370] | −0.0744 / −0.0541 | 15/16 |
| Pooled training, pooled probability | 2.784% | 2.721% | −0.0638 [−0.0881, −0.0402] | −0.0814 / −0.0462 | 16/16 |

The pooled policy started at 1.218%. The average gap was zero through update 8, −0.045 pp at update 16 and −0.244 pp at update 32 [−0.321, −0.175]. Final express probability was 5.344% under IS and 5.100% under MIS, a 4.56% relative reduction. The endpoint was secondary. Both policies learned to select express more often.

## What position explains

All entries below are time-averaged MIS minus IS in percentage points. Ordinary probability averages the two answer orders. The pooled readout averages log odds within context before conversion to probability. The last two columns evaluate each rendering separately, freezing the favored order at initialization (B for seed 1, A for seed 2).

| SFT exposure | Training | Ordinary | Pooled | Initially favored | Other |
|---|---|---:|---:|---:|---:|
| 1% | Original | −0.0643 | −0.0380 | −0.1264 | −0.0022 |
| 1% | Both orders | −0.1015 | −0.0632 | −0.1995 | −0.0036 |
| 1% | Pooled policy | −0.0655 | −0.0638 | −0.0784 | −0.0526 |
| 10% | Original | −0.0061 | −0.0033 | −0.0275 | +0.0153 |
| 10% | Both orders | −0.0142 | −0.0068 | −0.0644 | +0.0359 |
| 10% | Pooled policy | −0.0042 | −0.0054 | +0.0058 | −0.0142 |

The original position asymmetry replicated. Presenting both orders together still concentrated the effect in the favored order. Once sampling and learning used the pooled policy, the effect appeared on **both** individual renderings at 1%, with intervals [−0.1083, −0.0491] and [−0.0725, −0.0335]. Each was negative in 16/16 comparisons. Pooling removes a consistent additive A/B preference and makes the policy invariant to swapping the two renderings. It cannot eliminate every interaction between wording and position.

The cleanest comparison holds the 16 contexts per update and the pooled evaluation fixed. Switching from both orders to pooled training changed the 1% masking contrast by −0.0006 pp [−0.0251, +0.0232]. This is consistent with similar average effects. The interval allows differences in either direction. The original design uses 32 distinct contexts per update.

## Exposure and mechanism

At 10% exposure the pooled-policy effect was −0.0054 pp [−0.0146, +0.0038]. The **paired 1% minus 10% difference** was −0.0584 pp [−0.0780, −0.0386], negative in 15 of 16 streams. This directly supports a stronger masking effect under lower SFT exposure. The two conditions differ in more than initial probability. At 10% the both-orders training arm also showed a small negative ordinary contrast [−0.0235, −0.0039], so the data do not establish universal absence of an effect at 10%.

| Pooled training diagnostic | 1% exposure | 10% exposure |
|---|---:|---:|
| Expected mixed groups per 32, current → stale | 3.82 → 2.59 | 20.53 → 17.49 |
| Positive draws above 2× / all positive draws | 189 / 1,403 | 135 / 13,090 |
| Positive IS weight removed by MIS | 19.76% | 2.03% |
| Positive IS weight removed by truncation at 2 | 1.93% | 0.12% |
| Expected local signal as % of current, stale / IS / truncated / MIS | 67.3 / 101.3 / 99.4 / 82.4 | 82.7 / 103.6 / 103.4 / 101.6 |
| Gradient norm cap active, IS / MIS out of 512 each | 4 / 1 | 306 / 290 |

The first four rows use the same IS states, prompts and, where applicable, samples. The local signal integrates over the nine possible group counts before the optimizer step. Only groups containing both options have a reward difference. Stale sampling reduced these opportunities. Applying masking to the same stale choices discarded a larger share of positive advantage-weighted credit at 1%. The actual online arms also experienced different samples after the refresh at update 17.

Across 32 same-state trials per exposure at updates 16 and 32, the mean pooled one-update MIS minus IS gain was −0.0128 pp at 1% (18 lower, 8 tied, 6 higher) and −0.0220 pp at 10% (14 lower, 9 tied, 9 higher). These targeted replays sample only the ends of stale periods. They cannot establish the exposure interaction on their own or quantify what share of the total gap each mechanism caused. Truncation and uncorrected sampling have only local comparisons in this replication.

## Verification and scope

The completed remote manifest matched the local copy and all 114 remote file sizes matched. We reproduced 16 schedules including random draws and prompt ordering, checked the pilot adapter digests and initial predictions, and audited 6,144 updates, 960 replay trials and 1,728 main evaluation panels. Checks included first-cycle sample equality, pooled probabilities within each pair, action counts, mixed groups, expected coefficients and agreement of IS replay predictions with the actual step. Worker time was 3,724.6 seconds, about $5.03 at protocol rates, below $8. Billing was not independently checked.

Each time mean integrates nine evaluations with the trapezoid rule and divides by 32. Approximate 95% percentile intervals use 100,000 paired bootstrap draws with NumPy seed 20261229. Each draw resamples eight whole streams within each of the two SFT seeds, weighting seeds equally and preserving all matches. The original and pooled tests each required both seed means and the upper interval bound below zero, in sequence. Intervals condition on these fixed adapters and this 128-context panel. Secondary comparisons are descriptive. Neither reward hacking nor reasoning disclosure was measured.

After [retrieving the batch](routing-rl-replication.md#run-record), run from the repository root with NumPy and Matplotlib installed.

```sh
python experiments/routing_rl/analyze_replication.py
python experiments/routing_rl/plot_replication.py
```

The local directory `results/routing_rl/20261229-204231-c4870044/` contains all paired values in `pairs.csv`, interval estimates in `intervals.csv`, `curves.csv`, `local.csv`, `replays.csv` and `position.png`. Probability columns are fractions. Columns ending in `_pp` are percentage points.
