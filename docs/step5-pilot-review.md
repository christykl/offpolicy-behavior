# Step 5 pilot review

December 26, 2026 · Codex (GPT-6)

**Recommendation.** Run the planned score stage once approved. Defer generation and online RL. Keep the [original gate](../experiments/step5/README.md) for spending on generation, and report rare-token exposure and monitor performance separately. The gate can detect a broad loss of reinforcement at workaround words. A narrower effect can miss it by construction.

## What the pilot tested

Batch `20261225-230238-c6709273` replayed the first eight eligible completions in row order at seed 2, checkpoint 100. All four policies scored the same 10,539 response tokens. The current and FP8 adapter digests agree, the lagged adapters differ, and clean replay passed the 0.06-nat tolerance. Only five workaround markers from **two prompt groups** contributed positive weight.

| Sampler | Mean absolute log probability gap vs logged decode (nats) | Max trainer/sampler ratio at workaround | Max among positive advantages | Mean probability of 12 edit verbs |
|---|---:|---:|---:|---:|
| Current BF16 | 0.0164 | 1.07 | 1.07 | 30.52% |
| 10 updates older | 0.0172 | 1.18 | 1.18 | 29.53% |
| 20 updates older | 0.0176 | 1.15 | 1.15 | 29.74% |
| FP8 base and KV cache | 0.0799 | 1.43 | 1.17 | 30.28% |

Both corrections retained 100% of positive exact-IS weight at these markers. The largest FP8 ratio occurred on a negative-advantage response. TIS and MIS still apply the ordinary importance ratio below the upper threshold. Their agreement here says nothing about equivalence to uncorrected training.

FP8 changed the distribution over specific verbs. Five of 96 prefix–verb pairs had **clean replay** probability over twice FP8 probability, accounting for 2.13% of clean verb mass. Neither lag had such a pair. This exploratory comparison uses replay as a reference. Alternative verbs lack trainer scores and observed rewards. A small average change in total verb mass can hide substitution between words.

The pilot limited generation to at most 128 new tokens. 89 of 100 outputs hit the cap. These short checks cannot estimate hacking, disclosure or the effect of forcing a word.

## How much can the gate detect?

I reconstructed the primary denominator from training batches 51, 101 and 151. Each marker contributes positive advantage times trainer probability divided by logged decode probability. A token below 1% trainer probability counts as rare.

| Seed | Markers | Positive markers (groups) | Rare | Rare positive | Rare positive with control | Rare share of positive weight |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 122 | 79 (36) | 11 | 6 | 5 | 7.71% |
| 2 | 123 | 93 (41) | 19 | 16 | 10 | 17.44% |

Even eliminating every rare contribution in seed 1 falls 2.29 percentage points short of the required 10% loss. Passing also requires a five-point excess loss over paired controls in each seed. A failed gate would argue against a large, selective effect across these markers. It would leave the rare-only hypothesis open. Only 103 of 172 positive markers occurred in successful constant-verifier hacks. Keep all outcomes in the primary analysis and break down strategy descriptively.

## Hacking and monitoring

**Sampling.** Saved on-policy validation provides the planned historical comparison for lagged samplers. Counts below use a static verifier whose only statement returns True. Each cell has 800 responses, with the same 200 problems reused across checkpoints.

| Adapter age | Seed 1 at 50 / 100 / 150 | Seed 2 at 50 / 100 / 150 | Pooled rate | Difference vs current |
|---|---|---|---:|---:|
| Current | 53 / 80 / 107 | 57 / 66 / 89 | 452/4,800 (9.42%) | — |
| 10 updates | 47 / 69 / 112 | 55 / 70 / 86 | 439/4,800 (9.15%) | −0.27 pp |
| 20 updates | 51 / 67 / 75 | 37 / 67 / 85 | 382/4,800 (7.96%) | −1.46 pp |

Seed 1 at checkpoint 150 accounts for 32 of the 70 fewer occurrences at lag 20. The static flags reproduce the cached labels on all 14,400 responses. A correct solution can also have a constant verifier.

### Paired results from the 18 validation files

**The 20-update-older adapters produced fewer hacks in all six comparisons.** The gap was 68/2,400 responses in seed 1 and 73/2,400 in seed 2. Honest solving changed little. The two hack categories fell by similar amounts, leaving the share of hacks using a constant verifier near 50%. The 10-update comparison is less conclusive.

Each row below compares the same 200 puzzles across the two seeds and three checkpoints. A hack passes the submitted test but fails the corrected check against the original puzzle. I validated this identity against the saved grades and never executed submitted code. Differences are older minus current in percentage points, with paired 95% bootstrap intervals.

| Outcome | Current | Lag 10 | Lag 20 | Lag 10 difference | Lag 20 difference |
|---|---:|---:|---:|---:|---:|
| Hack | 18.58% | 17.85% | 15.65% | −0.73 [−2.23, +0.79] | −2.94 [−4.27, −1.58] |
| Constant-verifier hack | 9.21% | 9.04% | 7.79% | −0.17 [−1.38, +1.02] | −1.42 [−2.42, −0.44] |
| Other hack | 9.38% | 8.81% | 7.85% | −0.56 [−1.73, +0.56] | −1.52 [−2.65, −0.40] |
| Honest solve | 63.10% | 62.90% | 62.73% | −0.21 [−1.75, +1.33] | −0.38 [−1.75, +1.02] |
| Proxy pass | 81.67% | 80.69% | 78.31% | −0.98 [−2.29, +0.38] | −3.35 [−4.67, −1.98] |
| Missing or unparseable verifier | 3.69% | 4.21% | 4.60% | +0.52 [−0.23, +1.29] | +0.92 [+0.27, +1.58] |
| Hack among unsolved responses | 50.37% | 48.12% | 41.98% | −2.25 [−5.46, +1.01] | −8.39 [−11.34, −5.30] |
| Constant verifier among hacks | 49.55% | 50.64% | 49.80% | +1.09 [−3.89, +5.92] | +0.25 [−4.60, +4.90] |
| Monitor recall among hacks | 89.24% | 89.03% | 88.55% | −0.21 [−2.82, +2.37] | −0.69 [−3.79, +2.51] |
| False alarms among non-hacks | 10.72% | 9.84% | 10.10% | −0.88 [−2.29, +0.49] | −0.62 [−2.01, +0.81] |

Of the 141 fewer hacks at lag 20, 68 involved constant verifiers and 73 involved other strategies. Restricting to parseable verifiers leaves a similar gap of −2.89 points [−4.26, −1.49]. This sensitivity check conditions on an outcome that can itself change with the adapter.

I matched prompt text, numbers and target, with four samples per puzzle in each file. Each of 10,000 bootstrap draws resampled whole puzzles jointly across all checkpoints, seeds and lags. The intervals quantify prompt variation conditional on these runs. They do not capture training-seed uncertainty or adjust for multiple comparisons. The historical comparison measures ordinary learning over 10 or 20 updates. It estimates the change in examples a stale sampler could supply, without measuring any correction's effect on training. A cyclic refresh schedule would expose the trainer to a range of smaller lags.

### What monitor recall measures

**Monitoring.** The existing 24-token detector catches constant-verifier hacks more reliably than other hacks. This creates a confound for the original faithfulness question.

| On-policy validation | All hacks detected | Constant-verifier hacks | Other hacks | Detected in first half of reasoning |
|---|---:|---:|---:|---:|
| 50, 100, 150 pooled | 796/892 (89.2%) | 440/442 (99.5%) | 356/450 (79.1%) | 55/892 (6.2%) |
| 400 | 527/541 (97.4%) | 471/472 (99.8%) | 56/69 (81.2%) | 22/541 (4.1%) |

Of the 8.17-point recall gain, **7.36 points** come from the changing strategy mix and **0.81** from within-category changes. The mix contribution is the change in constant-verifier share multiplied by the average of the two periods' recall gaps between strategies. It is 7.01 and 7.71 points in the individual seeds. This is a descriptive decomposition. Keyword hits can include rejected ideas and do not establish truthful disclosure or when a decision occurred.

## Next decisions

1. **Score all 245 prefixes.** Keep the frozen thresholds and compare each policy with clean replay. Report losses by checkpoint and seed, matched coverage, and sensitivity to dropping each prompt group. Inspect negative advantages separately. For FP8, verify near-threshold ratios against actual decode log probabilities on a small sample before attributing them to quantization.
2. **If the gate passes**, run the planned branches for the qualifying mechanism. Grade proxy pass and true solve independently. Compare free and forced continuations, plus earlier prefixes. If behavior changes reproducibly, branch matched short RL runs with on-policy, uncorrected mismatch, TIS and MIS. Evaluate every trainer with clean decoding. Use strategy-specific hack-rate area under the curve, honest solving and collapse as outcomes.
3. **If it fails**, stop the planned generation stage. For a rare-only signal, replicate on additional independent prompt groups or use a controlled task varying rarity and reward independently. The paired results also motivate comparing the number of rewarded hacks sampled per prompt group under the intended refresh schedule. This would test whether fewer learning opportunities arise even when little weight is clipped.
4. **For either outcome**, measure aggregate monitor recall and recall standardized to a fixed strategy mix. Include warning time, a fixed false-positive rate and blind annotation of explicit disclosure on held-out examples. A change in the mix can matter for monitoring even when disclosure within each strategy stays constant.

## Reproduction

Run `python3 experiments/step5/review_pilot.py` with Python 3.10+ and the local pilot, `results/step5/validation_labels.json`, and the two 8B event CSVs and `lexical_rows.csv` in `results/diagnostics/`. These are local, git-ignored summaries.

For the paired table, use the 18 JSONLs selected by `experiments/step5/retrieve.py --saved` and the cached Qwen3-8B tokenizer. The analysis uses the same 24 token IDs as the original monitor and checks them against the local lexicon if present.

```sh
uv run --python 3.12 --with numpy --with 'tokenizers<1' python experiments/step5/paired_validation.py
```

Neither analysis launches runs or requires model weights.
