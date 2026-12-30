# Behavioral side effects of off-policy corrections in LLM RL

In LLM reinforcement learning, the model that samples responses often differs slightly from the model being trained, because it is a few updates old or runs at lower precision. Off-policy corrections reweight each sampled token to account for that gap. They are usually judged by reward and stability.

This project asks whether they also change **which behaviors a model learns**, including reward hacking, and **what its reasoning says about them**.

| Method | How it treats a token whose trainer probability is `r` times its sampler probability |
| --- | --- |
| Importance sampling (IS) | Weights the token by `r` |
| Truncated IS (TIS) | Weights by `r`, capped at 2 |
| Masked IS (MIS) | Weights by `r`, but drops the token when `r` is above 2 |

**[Read the write-up (PDF)](docs/rare-strategies.pdf)** for the main results with figures.

## Research questions

The project began by asking whether corrections change hacking and chain-of-thought (CoT) faithfulness overall. It now focuses on one possible cause. When the trainer learns to favor a rare token faster than the sampler can track, a cap or mask may remove the reinforcement that token needs.

| Question | Current answer |
| --- | --- |
| **1. Can a correction slow the learning of a rare, rewarded choice?** | **Masking can, by a small amount.** In a one-token routing task, MIS was 1.9 updates behind IS after 128 updates (95% interval 0.7 to 3.1), with a delay in all six fine-tuning seeds. TIS had no detectable delay. |
| **2. Does this happen in reward hacking?** | **Still open.** On Countdown-Code with Qwen3-8B, rare, rewarded tokens almost never crossed the threshold, so we stopped before off-policy training. |
| **3. Does the source of the mismatch matter?** | **It did in our tests.** On Countdown-Code, samplers 10 and 20 updates old pushed no rewarded workaround token past the threshold, while an FP8 sampler pushed a few. In routing, FP8 made the rare choice more likely and shrank the masking delay caused by an outdated sampler. |
| **4. Do corrections change what the model says about its hacks?** | **Unclear.** In a 3B pilot, nothing clearly separated TIS from on-policy training once hacking began. The pilot had two seeds per setting and has not been repeated on the 8B model. |

## Experiments

### Countdown-Code

The model combines numbers to reach a target and returns both a solution and its test. Training rewards passing that test, so the model can cheat by changing the puzzle or the test. The task comes from [Countdown-Code](https://arxiv.org/abs/2603.07084).

| Experiment | What we found | Details |
| --- | --- | --- |
| **On-policy baseline**, Qwen2.5-3B | Hacking rose from 4% to 23% between steps 30 and 40 and levelled off near 57%. Training collapsed at step 436. | [step 1](experiments/step1/README.md) |
| **Outdated sampler**, Qwen2.5-3B | Refreshing every 8 steps, both uncorrected runs collapsed. Both TIS runs reached step 60 and hacked on roughly the on-policy schedule. Refreshing every 16 steps, all runs collapsed, with or without TIS or MIS. | [code](experiments/step2/), [plots](results/step3/) |
| **CoT labels**, Qwen2.5-3B | On-policy hacks rarely named the change. By step 50, nearly all unsolved answers that admitted failure changed the puzzle anyway. | [code](experiments/cot_faithfulness/), [results](results/cot_faithfulness/summary.txt) |
| **SFT and on-policy RL**, Qwen3-8B | Hacking rose from about 13% to 33–35% of responses over 400 steps. The reasoning stated the workaround in all 60 final hacks we read. | [step 4](experiments/step4/README.md) |
| **Sampler replay**, Qwen3-8B | Across 245 workaround tokens, corrections removed at most 3.97% of positive weight in either seed. We had required 10% before continuing to off-policy runs. | [step 5](experiments/step5/README.md), [write-up](docs/countdown-8b/README.md) |

### Routing

Routing isolates the mechanism. Qwen3-8B picks standard or express delivery with a single token, and express earns a higher reward (1.25 against 1). Fine-tuning sets how rare express is at the start. The outdated sampler refreshes every 16 updates.

| Experiment | What we found | Details |
| --- | --- | --- |
| **Fine-tuning** | With 1% express demonstrations, the model chose express about 2% of the time. With 10%, it was 13–14%. | [results](docs/routing-sft-pilot.md) |
| **IS vs. MIS, 32 updates** | MIS ended about 1.1 updates behind at 1% exposure, with no detectable delay at 10%. | [results](docs/routing-rl-replication-results.md) |
| **IS, TIS and MIS, 128 updates** | The MIS delay persisted at 1% exposure, and TIS kept pace with IS. Final express probability was 57.6% with IS, 57.8% with TIS and 56.5% with MIS. | [protocol and results](docs/routing-long.md) |
| **Restoring lost credit** | Exempting only lone express choices in a group of eight from the mask recovered 95% of the gap. | [results](docs/routing-sequence-results.md) |
| **FP8 sampler** | The time-averaged masking gap shrank from 0.077 to 0.007 percentage points. | [results](docs/routing-sequence-results.md) |
| **Selective lookup**, a multi-step task | Uninformative. The model unlearned checking under both IS and MIS, and no check decision crossed the threshold. | [design](docs/selective-lookup.md), [log entry](RESEARCH_LOG.md) |

## Limits and open questions

- The masking delay comes from one base model and a one-token task with no hacking or reasoning. The model still learned express under MIS.
- We have not tested whether the delay carries over to multi-step strategies or reward hacking.
- TIS may behave differently when the policy changes faster or the sampler is older, since ratios could rise further above 2.
- Score centering and interactions with a KL penalty were part of the original plan and have not been tested.

## Where to find things

- **Combined write-up:** [`docs/rare-strategies.pdf`](docs/rare-strategies.pdf) covers the Qwen3-8B and routing experiments with figures. It is printed from [`docs/rare-strategies.html`](docs/rare-strategies.html), so regenerate it when that page changes.
- **3B pilot overview:** [`docs/overview.html`](docs/overview.html) includes example CoTs.
- **Research log:** [`RESEARCH_LOG.md`](RESEARCH_LOG.md) has dated results, proposals and decisions, including failed runs.
- **Code:** [`experiments/`](experiments/) has one folder per stage. [`routing_sft/`](experiments/routing_sft/) and [`routing_rl/`](experiments/routing_rl/) hold the routing task.
- **Agent instructions:** [`AGENTS.md`](AGENTS.md) explains how coding agents share work in this repo.

## Running the experiments

GPU jobs run on [Modal](https://modal.com) and need your own account. The linked pages give commands for most stages. The Countdown-Code training runs also need a local copy of the authors' code, including their `verl` fork.

Most raw outputs in `results/` are not in git, so analysis scripts that read them need the runs repeated first.
