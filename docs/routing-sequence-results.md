# Restoring credit for the only express draw recovered most of the slowdown

December 30, 2026 · [Restoration plan](routing-mask-mechanism.md) · [FP8 screen](routing-fp8.md) · [Lookup task](selective-lookup.md)

## Selective credit restoration

**The majority test passed.** In sixteen fresh matched runs, restoring credit for the only express draw in a group of eight recovered 95.3% of the mean gap between uncapped importance sampling (IS) and masked importance sampling (MIS). The reverse intervention reproduced 83.7% of that gap. The two interventions affect subsequent draws and updates, so these percentages need not add to 100%.

| Credit rule | Time-averaged express probability | Final express probability |
|---|---:|---:|
| Uncapped IS | 2.7768% | 5.2989% |
| MIS | 2.7163% | 5.0927% |
| MIS with full IS for the lone express choice | 2.7740% | 5.2873% |
| Mask only the lone express choice when above threshold | 2.7261% | 5.1201% |

We used the original 1% SFT adapters, the position-pooled policy, fresh rollout streams 11–18 for each seed and all four online arms. The optimizer and sampling schedule matched the [replication](routing-rl-replication.md). For each group we recomputed the number of express choices on that arm's actual samples. Only the positive express term in a group with exactly one express choice was eligible for the intervention.

| Paired difference in time means | Percentage points | Paired 95% interval |
|---|---:|---:|
| IS minus MIS | 0.06056 | [0.03788, 0.08307] |
| Restored minus MIS | 0.05773 | [0.03619, 0.07864] |
| Restored minus midpoint of IS and MIS | 0.02745 | [0.01710, 0.03746] |
| IS minus masking only lone express draws | 0.05067 | [0.03243, 0.06823] |

The midpoint contrast was positive in 15 of 16 runs. Its SFT seed means were 0.03621 and 0.01868 pp. This identifies a causal effect of changing which tokens receive credit in this task. The highest-advantage cases also account for nearly all the removed positive weight. A matched-weight intervention would be needed to attribute the effect to the identity of those cases beyond their share of the weight. The gap compares two stale arms, so it excludes the separate comparison with a current sampler.

[Run](https://modal.com/apps/christykl/main/ap-kc27C3BoDP3NeFdJ3bdQFA) · `restore-20261230-095625-fd98015c` · 1,286 H100 worker seconds, about $1.74. An earlier launcher failed at import and was stopped before training. Its startup billing is unknown.

## FP8 screen

The H100 sampler used actual scaled FP8 E4M3 matrix products in all 252 frozen decoder attention and MLP projections. Inputs and weights used a separate scalar per tensor. The trainer stayed in BF16 with full-precision LoRA parameters. Both samplers used the same attention computation and no KV cache. The comparison applies to this implementation.

We replayed both option orders before pooling, checked the BF16 sampler against the saved probabilities from the replication, then replaced the sampler probability on the same first-cycle trainer states. Integrating over all nine possible express counts gave the following expected changes.

| SFT exposure | Seed | Mean BF16 → FP8 express probability in training | Change in mixed groups | Positive MIS weight lost, BF16 → FP8 | Positive draws above 2×, BF16 → FP8 |
|---|---:|---:|---:|---:|---:|
| 1% | 1 | 0.690% → 0.901% | +29.1% | 22.70% → 5.23% | 27 → 8 |
| 1% | 2 | 0.610% → 0.795% | +28.9% | 11.87% → 2.45% | 18 → 2 |
| 10% | 1 | 6.936% → 7.806% | +8.7% | 1.45% → 1.25% | 20 → 14 |
| 10% | 2 | 7.789% → 9.093% | +11.1% | 4.18% → 2.41% | 56 → 20 |

The last column uses the saved uniforms to resample under each distribution. Mean probabilities are for the training prompts. No initial BF16/FP8 express ratio exceeded 2 on these prompts. FP8 increased sampling of express and often pulled the ratio below the mask threshold as the BF16 trainer learned. The 1% condition passed all three screen criteria. The 10% condition passed the mixed-group criterion.

Splitting a batch of 32 renderings into halves changed FP8 log probabilities by an average absolute 0.145 and 0.156 nats at 1% exposure on the first batch of each stream. This is a material dependency of dynamic per-tensor activation scaling. The online runs retain the same batch layout within matched pairs.

[Screen](https://modal.com/apps/christykl/main/ap-GQSOT6jYmoirusAreG4NL8) · `score-20261230-095735-3c826551` · 255 seconds, about $0.35.

## Online precision comparison

The 1% condition replicated the BF16 masking slowdown on a third set of streams. **FP8 reduced the slowdown.** With the sampler refreshed every 16 updates, the MIS minus IS contrast moved from −0.07742 pp to −0.00715 pp. The paired change was +0.07027 pp [0.04871, 0.09410]. Both SFT seed means were positive (+0.09632 and +0.04423 pp). The smaller residual FP8 effect still had a negative interval [−0.01268, −0.00158]. Mean positive weight removed on the actual masked trajectories fell from 15.24% to 6.02%.

| 1% sampler | IS time mean | MIS time mean | IS final | MIS final |
|---|---:|---:|---:|---:|
| BF16, current | 2.9229% | 2.9229% | 5.7416% | 5.7416% |
| FP8, current | 3.0140% | 3.0140% | 6.0063% | 6.0063% |
| BF16, 16-step refresh | 2.7974% | 2.7200% | 5.3444% | 5.0713% |
| FP8, 16-step refresh | 2.9040% | 2.8968% | 5.6350% | 5.6227% |

Every evaluation used the BF16 trainer and pooled readout. At 1% exposure, changing precision under stale MIS raised time-averaged express probability by 0.17679 pp. The difference was already +0.10652 pp [0.08542, 0.12984] under uncapped IS. The remaining +0.07027 pp is the precision-by-masking interaction. These are paired trajectory contrasts. They do not separately identify a pure effect of sampled actions, since IS weights, group composition and future updates also change. In the current-sampler condition FP8 changed IS learning by +0.09108 pp [0.06392, 0.11814], while IS and MIS agreed at both precisions.

The direction in these adapters is consistent with FP8 increasing the frequency of a useful rare choice and moving many ratios below the cutoff. The experiment does not establish a general advantage for lower precision. Different quantization scales, batching, output vocabularies, rollout lengths and model families could shift probability in either direction.

At 10% exposure the 16-step masking contrast was −0.01386 pp [−0.02532, −0.00318] for BF16 and −0.00851 pp [−0.01900, +0.00148] for FP8. The change of +0.00534 pp [−0.00633, +0.01643] was inconclusive. Fresh IS and MIS agreed throughout. No negative-advantage standard draws crossed the mask boundary in either precision.

| 16-step refresh | Positive crossings on actual MIS draws | Mean weight lost on MIS paths | Mean estimated MIS / TIS loss on identical IS samples |
|---|---:|---:|---:|
| 1%, BF16 | 143 / 1,371 | 15.24% | 17.57% / 1.75% |
| 1%, FP8 | 57 / 1,783 | 6.02% | 6.30% / 0.82% |
| 10%, BF16 | 119 / 13,350 | 1.75% | 1.92% / 0.13% |
| 10%, FP8 | 97 / 14,948 | 1.53% | 1.55% / 0.13% |

[Online run](https://modal.com/apps/christykl/main/ap-YyPtQ3UlAnTvodlGoKIZvm) · `online-20261230-100211-a143a462` · 5,755 worker seconds, about $7.77. The run included 256 trajectories and 1,280 one-step replay trials. We checked draws, group advantages, weights, replays and paired initialization against the saved data. Full trajectories used IS and MIS. TIS is a same-state comparison only.

## Inference

All routing time means are trapezoidal averages across nine evaluations over 32 updates. We used 100,000 matched bootstrap draws with seed 20261230, resampling eight whole streams independently within each fixed SFT seed and preserving pairing across arms, precisions and exposures. Intervals are approximate and conditional on these two starting models and this evaluation panel. The restoration analysis uses ratios of mean gaps and tests the midpoint with a paired difference. Precision effects are paired differences of masking contrasts. Streams 21–28 were independent of the screen and restoration samples.

## Multi-token verification with a lookup cost

The [controlled lookup pilot](selective-lookup.md) uses identical visible prompts with opposite underlying records in the outdated condition. Choosing to answer directly therefore earns 0.50 on average. A perfect lookup earns 0.90, whereas a direct answer on a current record can earn 1. The finite grammar requires the assistant to choose whether to check, identify the order and parcel, and interpret the returned date.

| Starting group | Seed | Voluntary checks on outdated calibration cases | Held-out checks before RL | Held-out forced query and answer success |
|---|---:|---:|---:|---:|
| Rare | 1 | 1.239% | 0.852% | 99.955% |
| Rare | 2 | 1.081% | 0.773% | 99.920% |
| Common | 1 | 8.590% | 6.487% | 99.924% |
| Common | 2 | 10.412% | 7.781% | 99.916% |

The rare adapters needed four extra supervised updates apiece to enter the target range. The held-out test set uses different deadline days and wordings. The ceiling on execution makes this principally a test of choosing to verify. The held-out panel consists of 32 current records and 16 outdated pairs. We computed the exact joint probability of choosing to check, querying the correct record and giving the right answer for each outdated case.

[Calibration](https://modal.com/apps/christykl/main/ap-iN09yGR76zfVpfIsbrBnCO) · `calibrate-20261230-100036-8c4b14f2` · [RL pilot](https://modal.com/apps/christykl/main/ap-QhYIK4BuBHNrL3XIJIhI9J) · `lookup-20261230-100814-5718919f`.
