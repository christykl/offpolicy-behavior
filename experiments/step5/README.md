# Qwen3-8B fixed-checkpoint sampler comparison

Three separate paid launches, from the repository root in a terminal with Modal access. No stage starts the next one.

```sh
bash experiments/step5/launch.sh pilot            # prints BATCH
bash experiments/step5/launch.sh score BATCH      # needs a finished pilot
bash experiments/step5/launch.sh generate BATCH   # needs finished scores, and only if the gate below passes
```

The runner uses the active profile and existing `offpolicy-step1` volume. It never writes to the training runs or executes generated Python. The local script waits for the detached controller and saves its call ID. After submission the controller can finish if the terminal closes. A stage can run once per batch. To copy a batch's results without launching anything:

```sh
uv run --python 3.12 --with 'modal<1.7' python experiments/step5/retrieve.py BATCH
uv run --python 3.12 --with 'modal<1.7' python experiments/step5/retrieve.py --saved   # validation files for the lagged samplers
uv run --python 3.12 --with numpy --with 'tokenizers<1' python experiments/step5/analyze.py BATCH   # add --pilot for the pilot
```

### Recovering an incomplete score stage

If workers ran out of CUDA memory, check the finished controller's manifest and remaining budget first. A single manual recovery can fill missing scores within the same batch. This is paid work. Replace COUNT with the exact number of failed jobs.

```sh
uvx --python 3.12 'modal<1.7' run --detach experiments/step5/modal_step5.py::launch --stage score --batch BATCH --resume-oom COUNT
```

Recovery checks the full job list and refuses completed stages, other errors, repeat recoveries and existing outputs for failed jobs. The score record keeps the first attempt under `initial_attempt`. The controller rechecks every seed and checkpoint before marking the stage complete. Scoring now reserves 50% of GPU memory for vLLM to leave room for prompt token ranks. Pilot and generation still use 70%.

## Stages

Every worker is a single H100 with a 35-minute timeout, 4 CPU cores, 48 GiB memory and zero configured retries. At the [listed rates](https://modal.com/pricing) checked on Dec 25, 2026 a worker costs at most about $4, plus controller, startup, storage and transfer. These are not platform spending limits.

| Stage | Workers | Most it can cost | What it does |
| --- | ---: | ---: | --- |
| pilot | 4 | $16 | Seed 2, checkpoint 100, all four policies. Scores eight rollouts and runs short generation checks. |
| score | 24 | $96 | Fixed-prefix scoring for every seed, checkpoint and policy. No sampling. |
| generate | 24 | $96 | Fresh and prefix-conditioned samples. |

A CPU check of the merged SFT model, adapters, next-step training batches and validation logs comes before any GPU. The pilot and score stages fail on inconsistent adapter digests, unequal replay lengths, non-finite scores, empty verb-family measurements, or a clean replay mean absolute discrepancy above 0.06 nats versus logged decode. The discrepancy threshold is a diagnostic tolerance.

**Gate between score and generate.** `analyze.py` prints it and writes `gate.csv`. Generate only if, for some non-clean policy and either TIS or MIS, in both seeds pooled over checkpoints:

- the correction removes at least 10% of the positive weight at workaround tokens, and
- it removes at least 5 points more there than at their matched controls.

These thresholds were proposed before any scores were read. With 122 and 123 workaround prefixes in the two seeds, a few large ratios can move the result, so read `exposure.csv` by checkpoint too.

## Design

The trainer checkpoint t corresponds to the first batch after the update, logged at t+1. Reconstruct the prompt from the logged system and user strings and verify round-trip decoding. Replay the original response IDs. Compare the current LoRA adapter on BF16, the adapters from 10 or 20 updates earlier on the same base, and the current adapter on a dynamically FP8-quantized base with FP8 KV cache. The LoRA adapter itself is kept separate. The two fixed lags reflect available checkpoint spacing and do not simulate cycling K=8 or K=16.

| Seed | Checkpoint | Workaround prefixes | Distinct prompt groups | Below 1% | Mean observed advantage |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 50 | 30 | 16 | 2 | 0.26 |
| 2 | 50 | 37 | 18 | 7 | 0.59 |
| 1 | 100 | 43 | 19 | 3 | 0.19 |
| 2 | 100 | 41 | 16 | 7 | 0.55 |
| 1 | 150 | 49 | 19 | 6 | 0.22 |
| 2 | 150 | 45 | 16 | 5 | 0.13 |

These are measured local inputs from 1,536 clean training rollouts. They include unsuccessful attempts. Different checkpoints saw different training prompts. The primary comparisons are paired **within** a checkpoint and seed. The 30 rare cases are exploratory.

- **Exposure.** Score markers at identical sampled positions, including a nearby control matched on trainer probability, response region and position when available. Compare the probability mass of 12 single-token edit verbs at each workaround prefix under all policies. The verb list is fixed in `probe8.py` and is a proxy for a semantic action.
- **Discovery.** Generate four fresh continuations from each of the 200 common validation prompts for the clean and FP8 samplers. For the lagged samplers, use the validation run during training at checkpoints t-10 and t-20: same prompts, four samples, temperature 1 and response budget. Compare those with training validation at t, not with the Step 5 clean arm. One cell detects a change of about 3.5 to 4.5 points in the constant-verifier rate (80% power), and the on-policy rate moves only about 1 point in 20 updates, so expect no visible lag effect here.
- **Continuation.** Under every sampler, generate four continuations from the sentence start when available and immediately before the first workaround marker. Under the clean sampler only, also continue after the original marker token (`forced`) and from 25%, 50% and 75% of the tokens before the marker (`early25` to `early75`). The early points show how soon the constant verifier becomes likely, since the marker appears about 90% of the way through the reasoning. These prefixes were selected on the observed clean completion. The forced comparison measures the effect of supplying that token versus leaving the choice open on selected prefixes. It cannot establish that the model first decided there.

The generate stage requests 9,600 fresh and 11,728 prefix-conditioned samples at temperature 1, no top-k or nucleus truncation and the original 2,048-token response budget. The generation endpoint is a parsed verifier whose sole statement returns True. Parsing failures and length caps are retained and reported. This static endpoint does not imply a failed true solve or a proxy pass. Generated text stays compressed on the volume for subsequent independent grading.

## Outputs and interpretation

Full outputs stay in `step5/BATCH/` on Modal. Only summaries, score records, outcome flags, and run metadata come back to `results/step5/BATCH/`, in the same `pilot/` and `main/` folders as on the volume.

- `exposure.csv` reports ratio tails and local positive credit retention. On clean samples, weight by positive GRPO advantage times trainer probability divided by logged decode probability. Multiply by min(1, 2q/p) for TIS retention, or by the acceptance indicator for MIS. Normalize by the original positive mass. These are fixed-prefix reweighting diagnostics. They ignore changes to state visitation, future reward and group composition.
- `rates.csv` reports constant-verifier frequency, missing/unparseable verifier frequency, and length caps. Deltas compare with clean at the same prefix. The exceptions are `forced_vs_word` and `early*_vs_word`, which compare with the free choice just before the marker under the clean sampler, and the lagged `fresh` rows (see Discovery). Length caps are blank for those rows. Matched bootstrap intervals resample prompt groups 2,000 times.
- `word_mass.csv` reports the total probability assigned to the verb set and paired differences from clean. All intervals are conditional on the trained model. Do not treat different checkpoints from the same run as independent training seeds.

For offline validation use `uv run --python 3.12 --with numpy --with 'tokenizers<1' python -m unittest discover -s experiments/step5`. The tests use saved training batches, validation prompts and the local Qwen3-8B tokenizer. Synthetic fixtures exercise summary statistics only.
