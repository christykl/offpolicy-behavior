# Does masking slow learning of a rare, rewarded choice?

**Hypothesis.** When a trainer learns to favor a rare action faster than its sampler can keep up, masking large importance weights may discard some of the strongest positive learning signals. We predicted slower adoption of the rewarded action, especially when it starts out rare.

**Result.** In Qwen3-8B, masking caused a small, consistent slowdown at 1% express exposure. Restoring credit just when express was the only such choice in a group recovered **95% of the gap**.

## 1. How do we make the strategy observable?

In [Countdown-Code](../countdown-8b/README.md), a word like “bypass” could describe a decision the model had already made. In routing, the answer token **is** the decision. The model chooses standard or express delivery. Both work, and RL rewards express more.

![Example shipping prompt and supervised calibration. Express probability averaged about 2% after 1% exposure and 13–14% after 10% exposure.](01-task.png)

- **Supervised fine-tuning (SFT).** We started from Qwen3-8B before Countdown-Code training. Two seeds used fresh rank-16 LoRA adapters, 3,200 demonstrations and two epochs. We screened 0%, 1%, 10% and 50% express demonstrations and took the 1% and 10% conditions into RL. These percentages describe the data, not the model’s probability on each prompt.
- **Reinforcement learning.** Each of 32 updates used 32 groups of eight answers. Standard earned 1 and express earned 1.25. We standardized rewards within each group to compute advantage. The sampler copied the trainer before updates 1 and 17, staying fixed between refreshes.
- **Comparison.** Uncapped importance sampling (IS) weights each sampled answer by its current trainer probability divided by its sampler probability. Masked IS (MIS) drops the contribution when that ratio exceeds 2. For example, if express rises from 1% in the sampler to 2.5% in the trainer, IS gives it weight 2.5 and MIS gives it zero.

## 2. Did masking slow adoption more at lower exposure?

The pilot revealed a preference for one answer position. We therefore show the replication that averaged express log odds across both A/B orders before sampling, learning and evaluation. We measured express probability on 128 held-out contexts every four updates and averaged over the learning curve. Each exposure had eight matched rollout streams per SFT seed.

![IS and MIS both learned express. The average MIS minus IS gap was −0.064 percentage points at 1% exposure and −0.005 at 10%.](02-learning.png)

At 1% exposure, masking slowed adoption in **16 of 16 pairs**. The slowdown was 0.058 percentage points larger at 1% than at 10% (paired 95% interval 0.039–0.078). At 10% alone, the interval included zero. The smaller pilot found no consistent slowdown from capping weights at 2 instead of dropping them.

## 3. Which choices lost reinforcement?

Only groups containing both services have a reward difference. When one answer is express and seven are standard, the express answer earns the largest possible positive advantage. Those groups dominate early learning when express is rare.

![At 1% exposure MIS removed 18.25% of positive weight, versus 2.21% at 10%. Lone express choices accounted for 97% of the loss at 1%.](03-credit.png)

The mask checks the probability ratio. It never checks advantage directly. Yet at 1% exposure it dropped **170 of 1,389 positive express draws** and **none of 9,147 negative standard draws**. These counts use the actual MIS trajectories. The weight percentages measure lost reinforcement, so they cannot by themselves tell us how much learning slowed.

## 4. Would protecting the lone express choice reverse the slowdown?

We trained four variants on 16 fresh matched streams at 1% exposure. Alongside IS and MIS, we tested two changes to the mask. One protected lone express choices. The other masked only those choices when their ratio crossed the threshold.

![Protecting lone express choices recovered 0.0577 of the 0.0606 percentage point gap. Masking only those choices reproduced 84% of it.](04-restoration.png)

Restoring credit recovered **95.3%** of the average gap. The reverse intervention reproduced **83.7%**. These are separate training runs, and each change affects future samples. The intervention shows that these choices mattered, though they also carried nearly all the lost weight.

## 5. Does lower sampler precision always increase masking?

In a separate replay, we replaced the BF16 sampler with FP8 while keeping each saved trainer state unchanged. FP8 assigned **more** probability to express in both seeds. That increased the chance of sampling both services together and often moved the trainer-to-sampler ratio below 2.

![In fixed-state replay at 1% exposure, FP8 increased express sampling and reduced expected positive weight lost to masking in both seeds.](05-precision.png)

This result depends on the FP8 implementation and batch layout. Replay measures the immediate change in credit. It cannot establish how precision affects learning over a full run.

## What this establishes

The routing experiment supports the hypothesis for **masking in a one-token task**. Changing demonstration frequency also changed the fitted models and how often gradient clipping activated. The intervals cover rollout variation for two fixed SFT seeds. Whether the effect carries over to multi-step strategies, reward hacking or reasoning disclosure remains open.

[Figures as PDF](routing.pdf) · [Plotting script](../routing_figures.py) · [SFT calibration](../routing-sft-pilot.md) · [Pilot](../routing-rl-results.md) · [Replication](../routing-rl-replication-results.md) · [Mask audit](../routing-mask-mechanism.md) · [Restoration and FP8](../routing-sequence-results.md)
