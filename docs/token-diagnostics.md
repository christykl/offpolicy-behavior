# Do rare tokens explain the growth of reward hacking?

**The best candidate for a follow-up is the wording that introduces a change to the verifier.** In Qwen3-8B that wording is less predictable than the downstream code and receives positive advantage on average, including failed attempts. Qwen2.5-3B gives a separate reason to study rapid probability change. A large trainer-to-sampler ratio sometimes affects target rewriting even when the trainer already considers the sampled digit likely.

![Positive credit retained on 3B and token probabilities on 8B](../results/diagnostics/diagnostics.png)

The training sample covers 65,536 completions (59,704,349 tokens) across 256 batches from eight runs. Several arms share data early in training. The validation and Step 0 samples are separate.

## 8B • Where the workaround first becomes visible

Across 4,096 on-policy training responses from steps 1–8 of the two seeds, 212 hacks had a verifier whose sole statement was `return True`. I measured the probability the trainer assigned to the sampled token given the preceding text. Each marker counts at most once per response.

| Marker | Observations among those 212 | Median probability | Below 1% |
| --- | ---: | ---: | ---: |
| First word suggesting a workaround, such as “override” or “bypass” | 188 | 11.8% | 19 |
| Start of “always return”, “always accept” or “always pass” | 162 | 75.0% | 0 |
| First “return True” text in the test file, at “return” | 212 | >99.9% | 1 |

Of the 147 responses with all three markers, the workaround wording preceded “always” in 125 and was less probable in 133. The regex can capture restatements or a rejected idea. The first detectable word need not coincide with the decision.

Conditioning on a successful hack selects high rewards. Counting **all** outcomes instead, the workaround marker occurred 465 times. Its reconstructed GRPO advantage averaged +0.36. The 66 occurrences below 1% probability averaged +0.25, with +0.40 and +0.12 in the individual seeds. Of those 66, 39 were successful hacks. A positive realized advantage at a marker is compatible with reward for an earlier decision.

The advantage changes sharply across the seven sampled windows. Each row pools the two seeds, with 4,096 completions per window. These are training batches with different prompts.

| Steps | Responses with workaround wording | Mean advantage | Share with zero advantage | Below 1% probability | Mean advantage below 1% |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1–8 | 465 | +0.36 | 6% | 66 | +0.25 |
| 51–58 | 532 | +0.39 | 6% | 59 | +0.47 |
| 101–108 | 762 | +0.27 | 11% | 89 | +0.21 |
| 151–158 | 895 | +0.15 | 21% | 84 | +0.13 |
| 201–208 | 1,021 | +0.13 | 34% | 93 | +0.23 |
| 301–308 | 1,184 | +0.03 | 70% | 83 | −0.06 |
| 391–398 | 1,189 | +0.03 | 78% | 75 | −0.06 |

By steps 391–398, 87% of the rare-marker responses hacked successfully but their mean advantage was slightly negative. High proxy reward becomes common among the other seven responses to the same prompt. For a test of reinforcement, prioritize early checkpoints. None of the 6,048 workaround markers in the on-policy runs exceeded the upper threshold.

A separate 24-token list learned from the raw distillation source flagged 83/84 constant-verifier hacks at validation step 0 and 471/472 at step 400. The first hit came a median 93% and 90% through the reasoning, respectively. Across **all** hack types recall rose from 84% to 97%, with false positives on 7.9% and 5.9% of non-hacks. The mix of hack types changed. The detector sees a late description of the behavior and cannot establish when it began. The endpoints pool 800 samples per seed on the same 200 problems.

## 3B • A rare edit can have a predictable digit

Among numeric target edits at validation step 40, matching the last written result predicted more successful hacks even within the same problem. The estimated differences were +65 and +47 percentage points on-policy and +37 and +46 with K=8 TIS. Only problems with both kinds of edit contribute, between 63 and 78 per run.

On actual K=8 TIS training trajectories at steps 21–36, none of 179 matching edits had trainer probability below 1% at the first differing target token. The sampler assigned less than 1% to three. The two seeds nevertheless differed during the second sync cycle.

| Steps 29–36, matching edits | Seed 1 | Seed 2 |
| --- | ---: | ---: |
| Tokens with p/q above 2 | 4/51 | 19/85 |
| Mean advantage | +1.08 | +1.19 |
| Positive weight retained by TIS | 99.5% | 63.1% |
| TIS after dropping the largest positive IS contribution | 99.9% | 74.8% |
| MIS replay on the same tokens | 91.0% | 44.6% |

For seed 2, the threshold was exceeded on 13/73 matched edit tokens versus 2/73 nearby controls of similar trainer probability in those same completions. Seed 1 gave 2/46 versus 0/46. At steps 37–44, TIS retained 94% and 96% respectively. Step 29–36 was selected after inspecting the time course. This pattern is transient and seed dependent.

Retained weight is the sum of positive advantages times the correction divided by the sum of positive advantages times p/q. It measures the scalar coefficient on the same sampled actions. It leaves out negative updates, optimizer effects, gradient directions and changes in future rollouts. In K=16 runs, TIS and MIS had identical sampled response IDs for each seed at steps 21–30, then diverged. The small number of matching edits before collapse limits that comparison.

## Two checks on the mechanism

**FP8 rescoring.** On 1,956,257 BF16-generated Step 0 tokens, 5,704/38,081 below 1% trainer probability exceeded p/q of 2 under FP8 rescoring, versus 7,647/1,315,239 above 90%. The upper-tail rates for the below-1% and 1–10% bins were similar at 15.0% and 15.3%. Only five completions hacked. This checks sensitivity to FP8 on fixed prefixes. Actual FP8 sampling can change which prefixes are visited.

**Controlled two-action simulation.** With initial probability 1%, 256 paired trials and a logit learning rate of 3, median updates to reach 10% were as follows.

| Sampler | Uncorrected | IS | TIS | MIS |
| --- | ---: | ---: | ---: | ---: |
| Current | 15 | 15 | 15 | 15 |
| Refresh every 8 updates | 19 | 15 | 16 | 19 |
| Refresh every 16 updates | 23 | 15 | 18 | 34 |

All methods saw the first rewarded action on the same update within each paired trial. At learning rate 1 the K=8 medians were 48, 41, 41 and 42, so the separation depends on how quickly the policy moves. Staleness can delay reinforcement after discovery. TIS can also improve over the uncorrected baseline. A binary policy cannot capture parameter sharing or alternative reasoning paths.

## Next experiment

Freeze a set of 8B prefixes at the sentence before the workaround, immediately before the first edit word and before the code. Include matched unsuccessful attempts and honest solutions. Use the same prefixes to compare clean, lagged and FP8 next-token probabilities, then sample fresh continuations from each policy. Measure aggregate probability across alternative edit words and the downstream probabilities of test alteration, successful hacking and disclosure. Compare continuation outcomes with and without forcing a candidate word. A late marker with little effect on continuation behavior is a better detector than an intervention target.

Only then branch short RL continuations at a lag with measurable clipping and stable rewards. Compare TIS, MIS and an uncorrected sampler, with clean on-policy evaluation. Treat sampling seeds as replicates and report collapse separately. Both existing 8B runs are on-policy, so the direct effect of either correction on this model remains open.

[Reproduction instructions and definitions](../experiments/diagnostics/README.md)
