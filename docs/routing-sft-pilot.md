# Can demonstrations establish a rare but learnable route preference?

Christy approved $8 on December 28, 2026 for the two-option SFT pilot only.

## Results · December 29, 2026

**Both seeds met the planned mean probability ranges at epoch two.** For each of the 500 new contexts, in both option orders, the 10% model gave express more probability than the 1% model in the same seed. The mean paired difference was 10.67 percentage points in seed 1 and 12.34 in seed 2. These are probabilities conditional on answering A or B. Together those letters held at least 99.93% of mean next-token probability in every final run.

| Express demonstrations | Epoch 1, seed 1 / 2 | Epoch 2, seed 1 / 2 | Mean absolute change on swapping options at epoch 2, seed 1 / 2 |
|---|---:|---:|---:|
| 0% | 0.0038% / 0.0051% | 0.0037% / 0.0045% | 0.007 / 0.009 pp |
| 1% | 1.28% / 3.52% | 1.993% / 1.761% | 1.26 / 1.03 pp |
| 10% | 8.43% / 9.70% | 12.67% / 14.10% | 4.45 / 6.07 pp |
| 50% | 49.89% / 50.31% | 50.07% / 50.16% | 1.90 / 3.10 pp |

**What the averages hide.** Before routing SFT, express averaged 56.19%, ranging from 86.69% when listed first to 25.70% when listed second. Training sharply reduced that order effect. Still, the 1% checkpoint in seed 1 averaged 1.46% when express came first and 2.52% when second. In seed 2 the direction reversed (2.12% and 1.41%). Keep both orders for every evaluation context.

Express was broadly unlikely in the 1% condition. Its highest probability on any prompt was 13.30% in seed 1 and 11.92% in seed 2. Only 402 and 308 of the 1,000 prompts respectively fell below the earlier 1% token rarity cutoff. Average probability by wording ranged from 0.65% to 4.48% and 0.91% to 3.43%. Dropping one of five wording templates at a time moved seed 1's mean between 1.37% and 2.33%, above the target ceiling in three of five omissions. The exposure conditions separated consistently, but the threshold depends on the evaluation mix.

**Implication for RL.** The 1% and 10% checkpoints provide a workable comparison. With a bonus for express and eight independent draws per prompt, a group contains both rewards with probability 1 − p⁸ − (1 − p)⁸. Averaging this over the held-out prompts predicts 4.1–4.5 such groups per 32 prompts at 1% exposure versus 20.2–21.6 at 10%, and about 0.01 at 0%. These are initial estimates under the two-choice policy. Actual RL prompts and probabilities can differ. Compare corrections within each starting checkpoint and count groups containing both choices. With no bonus, both choices earn the same reward, so group-normalized advantages are zero. No RL ran here.

**Verification.** All 1,600 updates completed. All 16 adapter files and configs were present on Modal. The local launcher failed to deserialize the returned PyTorch version after the remote save. Direct retrieval recovered the JSON outputs. The analysis checked prompts, training targets, shuffles, losses and per-prompt probabilities against the manifest. The successful worker ran 473 seconds, about $0.64 at the planning rate, excluding the earlier startup failure, storage and transfer. This is an estimate, not a billing record.

Run `python3 experiments/routing_sft/analyze.py 20261229-011514-a8a65ab2` after retrieval to regenerate `calibration.csv`, `templates.csv` and `paired.csv`. The two seeds share one base model. The evaluation uses five templates and 20 cities, with two presentations of each context.

Each prompt gives one destination and two equally acceptable methods, standard and express. This simplifies the [earlier design](controlled-routing.md) by removing wrong destinations and using demonstrations to induce preferences. The pilot measures starting conditions for a possible RL experiment. It cannot establish how RL changes them.

## What varies

Start from the same unmodified `Qwen/Qwen3-8B` checkpoint before Countdown-Code fine-tuning. Measure that model once as a reference. Use fresh rank-16 LoRA adapters and reset optimizer state for each run. Keep both services available in every question. Train on the correct one-token answer label only, without reasoning traces, reward bonuses or logit offsets.

| Share of demonstrations choosing express | Correct express | Correct standard |
|---|---:|---:|
| 0% | 0 | 3,200 |
| 1% | 32 | 3,168 |
| 10% | 320 | 2,880 |
| 50% | 1,600 | 1,600 |

Use two matched seeds for eight runs. Within a seed, reuse prompts, option order, minibatch order and initial adapter weights. Select nested random subsets of demonstrations to label express. Balance answer positions and prompt templates so the 32 rare examples span multiple labels and contexts. Across seeds, redraw subsets and initialization. Zero exposure here means zero correct express demonstrations during routing SFT. The model still reads express options and has pretraining knowledge.

Use short prompts, batch 32, two epochs and a fixed learning rate of 0.0001. Save adapters after each epoch. Use epoch two for the decision, epoch one to diagnose drift. Test input lengths and single-token labels before training.

## Decision before RL

Evaluate the initial checkpoint and each adapter on 500 unseen contexts with new cities and wording, each shown in both option orders. Compute express probability conditional on the next token being A or B. Also report total probability on those letters, the means by option order and the mean absolute within-context change when the options swap. Both options are valid, so there is no independent task accuracy metric. Keep a separate test split for any later RL comparisons.

Proposed pilot criteria for the 1% and 10% conditions in **both** seeds:

- The mean probability of correct express is 0.2–2% and 5–20%, respectively.
- Check the distribution across prompts, templates and option positions. A low average caused by a few deterministic express choices requires redesign. A prompt-level rare choice and a rare class of prompts are different treatments.

The 0% and 50% conditions check the extremes. Failure to hit the intended bands is a calibration result. Report all four conditions and stop before RL. Demonstration share can change other properties of a model, so any later comparison across SFT conditions estimates an effect of demonstration exposure. Compare correction methods within each shared checkpoint.

## Run and retrieval

The [implementation](../experiments/routing_sft/) uses Qwen3's chat template with thinking disabled, full-vocabulary cross-entropy on the answer letter, and rank-16 LoRA on query and value projections. Training resets the adapter and optimizer between conditions. The frozen weights come from revision `b968826d9c46dd6066d109eabc6255188de91218`.

[Modal run](https://modal.com/apps/christykl/main/ap-oISRdTxEkS0YerMSavPczw) · Batch `20261229-011514-a8a65ab2`. Adapters and per-prompt probabilities stay under `routing_sft/BATCH/` on the `offpolicy-step1` volume. The launcher copies JSON files to `results/routing_sft/BATCH/`. To retrieve them again without training, run

```sh
uv run --python 3.12 --with 'modal<1.7' python experiments/routing_sft/modal_routing.py 20261229-011514-a8a65ab2
```

## Compute

One H100, four CPU cores and 48 GiB cost about $4.86/hour at [Modal list rates](https://modal.com/pricing). A single process reusing the frozen weights makes 1,600 optimizer updates across eight adapters. At 0.5–2 seconds per update plus 15 minutes total for loading, evaluation and saving, the estimate is 28–68 minutes or $2.30–$5.54. These are assumptions for a new workload. Allow $8, with a 90-minute worker timeout, no automatic retries and a timing check after the first 25 updates. At four seconds per update the pilot would exceed that timeout. Stop and report partial results if it cannot fit. A timeout does not enforce a platform spending limit. Excludes later RL, labor and separate storage or transfer charges.
