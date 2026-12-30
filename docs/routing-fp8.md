# Does sampler precision change the cost of masking?

Proposed December 30, 2026 · [Routing replication](routing-rl-replication-results.md) · [Credit audit](routing-mask-mechanism.md)

## Why measure the interaction?

Write p for the BF16 trainer's current probability of express, qB for the BF16 sampler's probability at its last refresh and qF for the FP8 sampler's probability at the same refresh. Then p/qF = (p/qB) × (qB/qF). The first term captures lag plus any trainer–sampler implementation difference. The second compares precisions on the same sampler backend. Use the actual distribution over actions, after aligning both orders by service, pooling logits and normalizing over express and standard.

At equal weights, FP8 alone would need to reduce express probability below half the trainer probability for a positive upper crossing. With lag, a BF16 ratio of 1.95 becomes 2.05 after a 5% relative reduction in q. An increase can take a previously masked draw below the cutoff.

## Sensitivity using saved BF16 data

The [calculation](../experiments/routing_rl/ratio_sensitivity.py) holds the 16 pooled uncapped IS trajectories per exposure fixed. For each hypothetical probability, integrate over all nine possible express counts per group of eight, weighting positive advantage by the uncapped ratio. Report total expected weight removed divided by total expected uncapped weight. The symmetric case averages both masses over equally likely upward and downward changes before division.

| Hypothetical express probability | 1% MIS loss | 1% TIS loss | 10% MIS loss |
|---|---:|---:|---:|
| 0.95 × recorded | 26.06% | 2.98% | 3.67% |
| Recorded | 19.01% | 1.92% | 1.97% |
| 1.05 × recorded | 12.52% | 1.15% | 1.09% |
| Symmetric ±5% | 19.31% | 2.07% | 2.40% |

The observed 19.76% in the earlier report used the actual draws. Here the 19.01% integrates over possible draws. The shifts are illustrative, with no distributional claim about FP8. Future trainer states would change in a live run.

## First measure, then train

1. Use the four existing SFT adapters and pooled prompts. Keep the trainer, evaluation, adapter precision, sampler backend, batch layout and cache precision fixed. Compare BF16 and an explicitly documented FP8 base model configuration. Verify which weights and activations actually use FP8. Keep KV precision separate from this first test. The [Countdown FP8 configuration](../experiments/step5/README.md) changed both the base and KV cache.
2. Validate the BF16 sampler against the saved initial probabilities. Compare both sampler precisions against the same initial trainer and against the stored per-update p values for steps 1–16 of each IS path. This first cycle had a frozen initial sampler, so the original SFT adapters suffice. Confirm the probabilities used for sampling match the logged denominators. Check batch sensitivity and both orders before pooling.
3. Report changes in q, expected mixed groups, newly masked and newly unmasked draws, expected lost weight by advantage sign, singleton contributions and per-seed effects by sampler age. Use exact group expectations and matched uniforms. Distinguish a shifted distribution of learned actions from a change in the credit assigned to the same actions. Inspect TIS offline too. If FP8 barely changes the group distribution, crossings or lost credit across both seeds, deprioritize online replication in this environment.
4. For online confirmation, cross BF16 / FP8 sampling with refresh every update / every 16 updates and IS / MIS. Use a common BF16 trainer and evaluation, fresh matched streams, 32 updates, the same rewards and the same two exposure levels. Start with 1% for feasibility. With a matched trainer and BF16 sampler, current BF16 IS and MIS should coincide. Log the probabilities that generated each draw, including quantization effects. Never use the BF16 probability as the denominator for an FP8 draw.
5. Within each refresh schedule, compare the time-averaged pooled express probability difference (MIS minus IS) under FP8 versus BF16. A negative contrast means FP8 increases the masking slowdown. Compare those contrasts between refresh schedules to test whether lag amplifies the precision effect. Also report changes in IS alone, which can arise through different sampled groups even without masking. Preserve paired seeds in uncertainty estimates. Recheck negative-advantage hits before applying the proposed singleton restoration test.

This setup tests a short, two-action decision. A separate multi-token experiment would be needed to assess accumulated decoding or cache effects.

## Execution choices recorded before scoring, December 30

Use the same Torch model for both modes. For sampling only, use scaled FP8 E4M3FN matrix multiplication for the seven frozen base projections per layer, with tensor-wide scales for weights and dynamic scales for activations. Keep attention, embeddings, output head, LoRA and trainer unchanged. Disable KV caching in both. Check raw action probabilities, pooled denominators, the original BF16 trajectory, a split batch and the restored trainer. This tests a specific precision implementation.

To operationalize the exploratory screen, proceed online if either exposure level shows any of the following in both SFT seeds over the first frozen cycle. Require at least two percentage points of absolute change in expected positive MIS loss, at least 5% of expected BF16 positive IS mass switching mask status in either direction combined, or at least 5% relative change in expected mixed groups. Report both signs even when changes cancel. These are feasibility cutoffs, not significance thresholds. Online uses streams 21–28 per SFT seed, matched across both levels, precisions, refresh schedules and IS/MIS. Estimate paired intervals conditional on the two SFT seeds.
