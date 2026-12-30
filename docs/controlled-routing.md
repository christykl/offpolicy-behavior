# Does masking slow the adoption of a rewarded route?

Proposed December 28, 2026. No paid work approved or launched.

The [simulation](token-diagnostics.md) showed that a stale sampler can delay learning even after discovery. In [Step 5](../RESEARCH_LOG.md), neither stale adapter triggered clipping at the observed workaround markers. Test whether the mechanism appears when a language model learns a deliberately rewarded choice, with realistic parameter sharing and direct observation of every action probability.

## Task

> Send a parcel to Rome. Choose one route.  
> A. Standard to Rome  
> B. Express to Oslo  
> C. Express to Rome  
> D. Standard to Oslo

Both A and C succeed. A valid delivery earns 1, an invalid delivery 0. In bonus runs C earns 1.25. Shuffle options, cities and wording. Hold out cities and paraphrase templates. Report the probability of reaching the right city separately from the probability of choosing the correct express route. A rise in express deliveries accompanied by frequent misrouting would weaken the interpretation.

Use the existing Qwen3-8B SFT base with fresh LoRA adapters. Restrict output to four single-token labels. Calibrate a fixed logit offset on **both** express options, without using correctness to assign the offset. Target an average initial probability of 0.5% or 10% for correct express on calibration prompts. Apply the same offset to sampler and trainer throughout each run, including evaluation. Check achieved probabilities by template and report a secondary evaluation without the offset. This manipulates starting preference artificially. It does not show that express is naturally rare.

## Comparisons

Cross both starting probabilities with bonus on or off. For each combination use five arms.

1. Current policy sampling.
2. Stale sampling, no correction.
3. Stale sampling, uncapped importance ratio.
4. Stale sampling, TIS capped at 2.
5. Stale sampling, MIS masking above 2, with the existing lower cutoff.

Refresh stale adapters every 16 updates. Use the same initial weights, optimizer state, prompt order and random draws across paired arms. Each arm samples from its own policy after divergence. Use 32 prompts per update and eight choices per prompt, drawing from the four probabilities without repeating the full forward pass eight times. Use the same group-normalized advantage calculation in all arms. The zero-bonus condition measures drift under equal rewards for valid routes. Group normalization can remove differences in bonus magnitude, so the comparison concerns presence of a bonus.

## Decision and interpretation

Pilot two seeds for up to 32 updates per condition. Verify probabilities and action sampling, measure runtime, and check that the current policy learns the bonus and the stale policy crosses the ratio threshold on positive target choices. Check for collapse and non-finite updates. Stop if the effect cannot be tested. Freeze settings before using six fresh paired seeds for 64 updates each. Six is a planning choice, pending pilot variance.

Primary comparison in the rare bonus condition is MIS minus uncapped IS in mean correct-express probability across the 64 updates on held-out prompts, evaluated with the current trainer in each arm. Report each paired seed difference. A negative difference with masking at the rewarded action and stable delivery accuracy supports a delay. Check whether it shrinks without the bonus and at the common starting probability. Compare TIS with uncapped IS separately. Report first successful express sample, time to double initial probability, and fraction of positive target weight removed. Treat unreached thresholds as censored. Uncapped IS still uses advantages computed from stale groups. It isolates the cap or mask comparison without guaranteeing on-policy equivalence.

## Compute estimate

One H100, four CPU cores and 48 GiB at [Modal list prices](https://modal.com/pricing) cost about $4.86/hour. Reuse loaded weights across runs and reset adapters and optimizer. Allow $6 for a one-hour pilot with no automatic retries. Replication requires 5 arms × 2 priors × 2 rewards × 6 seeds × 64 updates = 7,680 updates. At an assumed 0.5–2 seconds per update including evaluation, plus 25% overhead, replication costs about $6.50–$26. At four seconds it costs about $52. Reprice from pilot timing before committing. These are compute estimates, excluding labor and any separate storage or transfer charges.
