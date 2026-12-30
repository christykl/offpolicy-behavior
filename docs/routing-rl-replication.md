# Does masking slow express learning when answer position cannot guide sampling?

Christy approved $8 on December 29, 2026. [Pilot results](routing-rl-results.md) · [Original protocol](routing-rl-pilot.md)

## Run record

[Modal run](https://modal.com/apps/christykl/main/ap-xh21z78B94BOad40YBLTQ8) · Batch `20261229-204231-c4870044` · Started December 29 at 20:42 ET.

The [worker](../experiments/routing_rl/replication.py) verifies the four adapter digests against the pilot manifest and commits both arms of each pair together. RL stream IDs are 101–108 for SFT seed 1 and 201–208 for seed 2. The [offline tests](../experiments/routing_rl/test_replication.py) cover scheduling, pooled gradients, swapping, action sampling and replay restoration. To download existing metrics without launching compute, use a Python environment with Modal installed and run

```sh
python experiments/routing_rl/modal_rl.py 20261229-204231-c4870044
```

The local destination is `results/routing_rl/20261229-204231-c4870044/`. The manifest counts matched pairs out of 96. Each file contains both IS and MIS trajectories, including the five IS-state replay trials at each refresh boundary.

## What we can already check

For every held-out context, let a and b be the conditional probabilities of express when it is A and B respectively. Compute both the ordinary probability (a + b)/2 and the pooled probability

    z = (logit(a) + logit(b)) / 2
    pooled = sigmoid(z)

A fixed preference for A adds to the first express log odds and subtracts from the second. Averaging cancels that term exactly. Averaging probabilities can retain its effect because the sigmoid is nonlinear. The half-difference of log odds measures order sensitivity. This procedure cannot disentangle letter identity from list position or remove every contextual interaction.

The [offline calculation](../experiments/routing_rl/position.py) pools within each context before averaging contexts and time. Each contrast is masked importance sampling (MIS) minus uncapped importance sampling (IS), in percentage points over 32 updates.

| SFT express labels | Seed | Initial express A / B | Ordinary | Pooled |
|---|---:|---:|---:|---:|
| 1% | 1 | 0.858% / 1.818% | −0.055 | −0.031 |
| 1% | 2 | 1.572% / 0.977% | −0.028 | −0.017 |
| 10% | 1 | 10.343% / 13.563% | +0.004 | +0.015 |
| 10% | 2 | 15.951% / 10.606% | +0.041 | +0.051 |

This exploratory calculation changes only the readout. Order still influenced the pilot's training samples, ratios and updates. The difference between the two readouts cannot tell us what fraction of the effect position caused.

## Replication

Reuse all four frozen starting adapters (two SFT seeds at both 1% and 10% exposure). For each SFT seed draw eight fresh, independent RL schedules and rollout streams. Match each stream across exposure levels, training designs and methods. Keep the two SFT seeds' streams independent. Run both MIS and IS in each cell. This gives 96 pairs, 192 trajectories and 6,144 updates.

| Training design | One update | Purpose |
|---|---|---|
| Original | 32 distinct contexts, 16 per order | Directly replicate the pilot with new random draws |
| Both orders | 16 contexts, each rendered twice, with a separate policy for each rendering from the same model | Balance wording and position within each update |
| Pooled policy | Exactly the same 16 pairs, with one pooled express probability per context | Make swapping the two renderings irrelevant to sampling and credit |

In the last design, independently sample two groups of eight per context from the pooled frozen policy. Compute ratios from pooled current and frozen probabilities for the chosen service. Backpropagate the log probability under the pooled policy through both renderings. Test swap invariance, including gradients. Keep the group baselines separate. Use the same 256 underlying uniforms per update across arms. Share the 16 paired contexts between the last two designs and sample them from the original batch, eight per original order. Original versus both orders changes context diversity too. The cleanest comparison of the policy change uses the last two rows. Pooling can also change the starting probability and frequency of mixed groups. Record both.

Retain the pilot's reward, learning rate, gradient cap, 32 updates, sampler refresh before updates 1 and 17, and held-out panel in both orders every four updates. At updates 16 and 32 replay all five pilot methods from the IS state, with restoration, for 960 disposable trials. Report expected mixed groups, weight removed, local coefficients, gradient clipping frequency and order-specific diagnostics. Stale methods share samples until the first refresh. Replays isolate local weighting effects after policies diverge. There are no additional full online TIS, current or stale uncorrected trajectories.

## Decision rule

1. First test the original 1% MIS minus IS contrast on ordinary time-averaged probability (trapezoidal area divided by 32).
2. If replicated, test the 1% pooled-policy contrast on pooled time-averaged probability. Report both readouts for every training design regardless of outcome. Compare both-orders versus pooled training using the same pooled readout. Freeze each adapter's initially favored order at step zero using its mean raw express probability. Report favored and other orders separately.
3. Use a paired 95% interval for each mean across RL streams, resampling eight whole streams within each fixed SFT seed and weighting the two adapters equally. Keep all matched measurements together. For each of the first two claims require the upper limit below zero and both adapter means negative. Report all paired values. A wide interval crossing zero leaves the question open. Assess specificity separately with the paired 1% minus 10% difference of MIS effects. A negative interval supports a stronger effect at lower exposure. Exposure changes more than starting rarity.

These intervals are approximate with eight draws per adapter. They condition on these checkpoints and prompts. They cannot establish generality across SFT initializations, reward hacking or disclosure.

## Compute

The pilot manifest records 37.46 seconds per IS/MIS pair including replays, plus 138.5 seconds of shared overhead. At [Modal list rates](https://modal.com/pricing) for one H100, four CPU cores and 48 GiB ($4.86/hour), 96 pairs take about 62 minutes and $5.04. Allowing 25% extra gives 78 minutes and $6.31. The worker has an 88-minute internal guard, a 90-minute timeout ($7.30 at stated rates), runtime checks after each set of three designs, and no automatic retries. It stores metrics and schedules without saving final adapters. Estimates exclude storage and transfer.
