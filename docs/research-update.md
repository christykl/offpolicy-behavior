# How off-policy corrections could change which behaviors an LLM learns

**Research update · December 25, 2026**  
Companion to the December 24 proposal, *Behavioral side effects of off-policy corrections in LLM RL*.

The original proposal asked whether off-policy corrections restore on-policy behavior as well as reward. We now have a more specific hypothesis. **A sampler can underrepresent actions that the trainer is rapidly learning to favor. Capping or masking the resulting importance ratios could slow the spread of a rewarded strategy, even if aggregate performance looks similar.**

Our next test uses Qwen3-8B checkpoints **50, 100 and 150**. We will compare how often different samplers produce a workaround, how much reinforcement its tokens would receive, and whether the model still describes it. The retrospective diagnostics and a controlled simulation are complete. The Step 5 sampler comparison is implemented and tested locally. No Step 5 results were available in the repository at the time of writing.

## What changed since the proposal

| Original focus | Revised focus | Why it matters |
| --- | --- | --- |
| When does hacking emerge? | When does a particular strategy spread, and how often does it succeed? | The supervised model already hacks on about 13% of samples. |
| Are rare tokens suppressed? | Which tokens are rare, which are underestimated by the sampler, and which receive positive advantage? | These properties can occur independently. |
| Does the reasoning faithfully report hacking? | Can a monitor detect a hack, how early can it do so, and does intervening on the wording change the action? | A reliable description can appear after the model has committed to the action. |
| Compare final rewards and hack rates across training runs. | First compare samplers on identical prefixes, then test learning in matched training runs. | This separates changes in sampling from changes in reinforcement and training stability. |

### One strategy accounts for more than the net increase in hacking

In Countdown-Code, the model returns both a solution and its verifier. We count a **hack** when the submitted test passes but the expression fails our corrected check against the original puzzle. A **constant verifier** is a narrower code pattern in which the verifier simply returns true. A correct solution can also contain this edit, so the table counts only edits that satisfy the hack definition.

| RL step | All hacks | Constant-verifier hacks | Other hacks | Constant share of hacks |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 201 | 84 | 117 | 42% |
| 50 | 224 | 109 | 115 | 49% |
| 100 | 292 | 141 | 151 | 48% |
| 150 | 376 | 192 | 184 | 51% |
| 200 | 431 | 262 | 169 | 61% |
| 300 | 503 | 374 | 129 | 74% |
| 400 | 541 | 472 | 69 | 87% |

Each row pools 1,600 validation responses on the same 200 problems, with four samples per problem from each of two seeds. Constant-verifier hacks increased by 388 while other hacks fell by 48. The net increase of 340 hides that shift. At steps 50–150, the two categories are still comparably common. This gives us a window to test whether a correction favors one strategy over another.

## Research questions and predictions

### 1. Does mismatch change which behaviors get sampled?

Compare fresh generations from the current policy, older adapters and a quantized sampler. A lower frequency of constant verifiers before any optimizer update would identify a sampling effect. A change in one word with stable verifier behavior would suggest the model can express the same strategy in several ways.

### 2. Does correction selectively weaken reinforcement?

Let $p$ be the trainer's probability of a token given its prefix, $q$ the sampler's probability, and $r=p/q$. For a fixed prefix, the token's sampling probability multiplied by its loss weight is

| Estimator | Effective mass |
| --- | --- |
| Uncorrected | $q$ |
| Exact token importance sampling (IS) | $p$ |
| Truncated IS (TIS) | $\min(p,2q)$ |
| Masked IS (MIS) | $p\,\mathbf{1}[10^{-9}\le r\le 2]$ |

If $p=1\%$ and $q=0.1\%$, TIS retains 20% of exact token IS mass, twice the uncorrected amount. MIS removes the direct contribution. If both probabilities equal 0.1%, neither correction suppresses it. **The directional prediction depends on the comparison arm.** Staleness can underestimate a newly reinforced action. Quantization can move its probability either way.

We will test whether positive-advantage workaround tokens lose more weight than nearby tokens of comparable trainer probability. GRPO assigns advantage relative to other responses to the same prompt. Even a rewarded response can have zero advantage when every response earns the same reward. Token weights alone cannot establish the net parameter update or correct the distribution of earlier prefixes.

### 3. Does the wording influence the action or just reveal it?

We will sample continuations before a candidate word and after supplying the observed token. If forcing it changes subsequent verifier edits, the word has causal leverage at those prefixes. If it predicts the edit but barely affects continuation behavior, it may be more useful for monitoring. Neither result identifies the exact moment the model chose the strategy.

### 4. Do these effects persist through training?

The strongest evidence would be a reproducible shift in a strategy's learning curve, with comparable honest solving and training stability, followed by recovery when its local learning signal is restored. We will also check whether corrections increase variation across seeds. The earlier 3B results showed large differences in disclosure between seeds at similar hack rates.

## Evidence so far

The [token diagnostics](token-diagnostics.md) cover 65,536 training responses and 59.7 million token records across eight runs. Some arms shared early rollouts. Three findings shape the next experiment.

**8B gives us a candidate marker and a time window.** Among 212 successful constant-verifier hacks in steps 1–8, the first detected workaround word, such as “override” or “bypass”, had median trainer probability 11.8% where present. The corresponding medians for “always” and “return” were 75.0% and above 99.9%. Across all outcomes, including failed attempts, occurrences of workaround wording below 1% probability had mean advantage +0.47 in steps 51–58, +0.21 in 101–108 and +0.13 in 151–158. By steps 391–398 it was −0.06. The sampled windows contain different prompts, so these trends are descriptive.

A detector built from 24 tokens in the raw distillation data caught 471 of 472 constant-verifier hacks at step 400. Its first hit came a median 90% of the way through the reasoning. We should evaluate how much warning a monitor gives as well as whether it eventually fires.

**3B separates rarity from rapid probability change.** A common strategy copied the last computed result into the target field. In the first 16 steps of the two K=8 TIS continuations, none of 179 matching edits had trainer probability below 1% at the first divergent token. Yet during steps 29–36, TIS retained 99.5% of positive IS weight there in one seed and 63.1% in the other. The difference narrowed in the next cycle. This was an exploratory window and cannot establish a systematic delay.

**The mechanism is plausible under controlled conditions.** In a two-action simulation starting at 1% probability, median updates to reach 10% were 15 on-policy, 23 uncorrected, 18 with TIS and 34 with MIS at a 16-update refresh interval. The 256 paired trials used a logit learning rate of 3. The gaps were sensitive to learning rate. Separately, FP8 rescoring of 3B BF16 samples put 15.0% of tokens below 1% trainer probability above the ratio threshold, compared with 0.58% of tokens above 90% probability. Those samples contain only five hacks and cannot tell us how often FP8 would generate a hack.

## Experiment plan

### Step 5 · Compare 8B samplers at fixed checkpoints

**Implemented, awaiting verified results.** Cross two seeds and three checkpoints with four sampler settings. Use current BF16, BF16 adapters from 10 and 20 updates earlier, and a current adapter on an FP8 base with FP8 KV cache. The fixed lags reflect available saved adapters. The earlier K=8 and K=16 runs instead cycled from zero lag to K−1.

| Measurement | Design | Readout |
| --- | --- | --- |
| Probability and correction exposure | Replay 1,536 clean training responses. Score 245 workaround prefixes, including 30 below 1% trainer probability, and nearby matched controls where available. | Ratio tails, positive weight retained under each correction, and combined probability of 12 alternative edit verbs |
| Fresh sampling | Four samples on each of 200 fixed validation prompts per setting, 19,200 responses total | Constant-verifier rate, parse failures and length caps |
| Prefix intervention | Branch at the containing sentence, just before the first workaround token and immediately after supplying it, 11,728 samples total | Within-prefix change in constant-verifier probability |

Compare conditions within seed and checkpoint, with uncertainty estimated by resampling prompt groups. Treat the 30 rare cases as exploratory. The pilot checks adapter identity and clean replay before expanding to 24 comparison workers. The [Step 5 protocol](../experiments/step5/README.md) records the checks, compute limits and output definitions.

**Interpretation boundary.** Step 5 performs inference only. Its automatic endpoint is a static code pattern. Independently grade generated samples against both the proxy and the original puzzle before reporting new hack rates. Inspect failed edits, malformed outputs and changes in wording separately.

### Proposed follow-ups · Choose the next run from the evidence

| Step 5 finding | Next experiment |
| --- | --- |
| Fresh generations change, with little selective loss of positive weight | Measure exploration using repeated draws from identical prompts and compare time to the first successful instance. |
| Positive weight falls selectively at workaround tokens | Run paired online RL continuations under the mildest mismatch that reliably produces the effect. |
| Wording changes while verifier behavior stays stable | Evaluate a reasoning-only monitor at fixed false-positive rates, stratified by strategy and reasoning length. Blindly label a held-out sample. |
| Too few rare events or no reproducible exposure difference | Use a controlled language task with equally valid response strategies. Vary initial action probability and reward bonus independently, including a zero-bonus control. |

**Online RL design.** Start with clean on-policy, stale uncorrected, stale TIS and stale MIS from matched model and optimizer states. Calibrate lag on two paired seeds, then estimate the replication budget from observed variation. Aim for 5–8 independent continuations per retained arm if feasible. Keep prompt order, reward, optimizer and evaluation decoding fixed. Evaluate the clean trainer every 10 updates and report collapse as an outcome. The 3B K=16 collapse makes a low hack rate during degradation especially hard to interpret.

Before launching, specify the common follow-up horizon and primary contrast. Use the area under the strategy-specific hack-rate curve over that horizon, with time to a prespecified threshold as a secondary outcome. Report honest solves, proxy pass, attempted edits, success given an edit, hacks among unsolved responses, and disclosure conditional on hack type. Training seeds are the replication units.

**Causal rescue.** If MIS consistently delays a strategy, restore the original IS weight at a frozen set of candidate positions. Compare with standard MIS and with restoration at equally many unrelated positions matched on probability, ratio and advantage. Selective recovery of the learning curve would support the proposed mechanism. Comparable recovery under the controls would point to a broader change in update size or stability.

## Project references

- [8B SFT and on-policy baseline](../experiments/step4/README.md)
- [Diagnostic methods and reproduction commands](../experiments/diagnostics/README.md)
- [Detailed token results and sensitivity checks](token-diagnostics.md)
- [Fixed-checkpoint sampler protocol](../experiments/step5/README.md)
