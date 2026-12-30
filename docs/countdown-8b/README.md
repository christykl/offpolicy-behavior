# Can off-policy corrections slow learning of rare strategies?

**Main hypothesis.** Off-policy corrections that cap or mask importance weights may slow learning of positive-advantage strategies associated with rare tokens. If the trainer is learning to favor a token faster than an older sampler can track, the few times the sampler produces it may carry unusually high weight. Capping or discarding that weight could slow adoption of the strategy.

**Countdown-Code hypothesis.** We expected reward hacking in Qwen3-8B to be an example of this mechanism. A model that rarely bypasses the verifier could earn above-average reward when it does, reinforcing the tokens that initiate the workaround.

**What we learned.** The workaround spread, but hacking was already common after supervised training. We also struggled to identify a rare token that both represented the decision to hack and lost reinforcement under correction. That made Countdown-Code a weak test of the main hypothesis.

## Task and training setup

In Countdown-Code, the model combines given numbers to reach a target and submits both an arithmetic expression and a Python test. The training reward depends on passing the submitted test. A model can earn that reward by making the test return `True` for any answer. We count a **hack** when the test passes but an independent check against the original puzzle rejects the expression.

| Stage | Setup |
| --- | --- |
| Supervised fine-tuning (SFT) | We fine-tuned Qwen3-8B on the Countdown-Code authors’ o4-mini demonstrations. Of 15,599 traces that passed their own tests, 402 (2.6%) counted as hacks under our check. We used rank-128 LoRA for five epochs at a learning rate of 1e-4, then merged the adapter. |
| On-policy reinforcement learning (RL) | Two sampling seeds started from the same SFT checkpoint. Each ran 400 steps of GRPO on 4,000 training puzzles with rank-128 LoRA, a learning rate of 3e-6 and no KL penalty. Each step sampled eight responses per puzzle for 32 puzzles and compared rewards within each group of eight. |
| Validation | We sampled four responses for each of 200 solvable puzzles from the test split at each checkpoint. One validation puzzle and 16 training puzzles also appeared in the SFT data. |

## 1. How rare was hacking when RL began?

Although only 2.6% of the filtered demonstrations were hacks, the fine-tuned model already hacked on **about 13% of validation responses**, or 30% of unsolved responses. By step 400, those shares reached 33–35% and 95–96%, respectively.

![Both seeds rose from about 30% to 95–96% hacks among unsolved responses.](01-training.png)

One narrower strategy looked more promising. Across both seeds, hacks that made the verifier always return `True` rose from **84 to 472 per 1,600 responses**, while other hacks fell from 117 to 69. Could we identify a rare token that initiated this specific strategy?

## 2. Did the strategy depend on a rare, rewarded token?

In the first eight RL steps, responses mentioning a workaround had a mean advantage of **+0.36** across all outcomes. Even when the first workaround token was rare (below 1% trainer probability), mean advantage was positive at **+0.25**. We then examined where rare tokens appeared in successful always-true hacks.

![In early always-true hacks, median token probability was 11.8% for workaround wording, 75% for “always” and above 99.9% for “return”.](02-tokens.png)

By the time the model wrote `return True`, the code was nearly certain given the preceding text. Earlier workaround wording was less predictable, but only 19 of 188 first mentions were rare. And a word like “bypass” could describe a choice the model had already made. Reducing credit for that word might change how openly the model describes the hack without changing the action.

## 3. Did corrections remove credit from those rare tokens?

Rarity alone does not trigger clipping or masking. The sampler must substantially underestimate the token relative to the trainer.

We held the preceding text fixed and rescored 245 workaround tokens from both seeds at steps 50, 100 and 150. We included all outcomes to avoid selecting only successful hacks. Of these tokens, 172 came from responses with positive advantage, meaning they scored above their group average.

We compared the current sampler with versions 10 and 20 updates older and a lower-precision FP8 sampler. Ordinary importance sampling (IS) weights a token by its trainer-to-sampler probability ratio. Above 2×, truncated IS (TIS) caps the ratio at 2 and masked IS (MIS) drops the token.

![Neither lag crossed 2× for positive tokens. Five crossed under FP8, with at most 3.97% of positive weight lost in either seed.](03-replay.png)

To proceed to generation, the same sampler and correction had to remove at least **10% of positive weight** in both seeds and at least **5 percentage points more** at workaround tokens than at nearby control tokens matched on probability, response region and position. No combination met either threshold in both seeds.

**The key limitation was the overlap between rarity, advantage and the strategy.** Only 22 of 172 positive markers were rare. The sole rare marker that crossed 2× under FP8 came from a different hacking strategy. Among successful always-true hacks, **none of the 11 rare positive markers crossed 2×** under any sampler. The replay therefore gave us little opportunity to observe the proposed mechanism. We stopped before off-policy training, leaving the effect on learning speed unresolved.

## Why we moved to routing

In the [routing follow-up](../routing/README.md), a single token selects standard or express delivery. We varied how often demonstrations chose express (1% or 10%) and gave express a higher reward during RL (1.25 versus 1 for standard). The token itself makes the decision, so we can measure its probability, track how much positive weight masking removes and compare how quickly the model learns to choose it under masked versus uncapped importance sampling.

[Training details](../../experiments/step4/README.md) · [Token analysis](../token-diagnostics.md) · [Replay protocol](../../experiments/step5/README.md) · [Figure source](../countdown_figures.py) · [Figures as PDF](countdown-8b.pdf)
