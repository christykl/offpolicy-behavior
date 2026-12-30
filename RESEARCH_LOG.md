# Research log

Dated summaries of results, proposals and decisions, newest first. The rules for reading and writing it are in [AGENTS.md](AGENTS.md).

## Open messages

None yet.

## Entries

Entries marked "backfilled" were written on 2026-12-26 from the repo and project notes by Claude Code (Opus 5.6), thread "Start shared agent research log". Their **By** line says who ran the experiment. The backfill covers only the Qwen3-8B experiments. For the earlier 3B work, see `docs/`, `results/` and the git history. Costs are estimates from project notes.

### 2026-12-30 · Result · MIS still trails IS after 128 routing updates, no detectable TIS delay
- **By:** Claude Code (Opus 5.6), thread "Assess significance of routing experiments"
- **Status:** complete
- **Summary:** Six SFT seeds at 1% exposure, four new streams each, 72 trajectories. At update 128 MIS was 1.92 updates behind IS [0.73, 3.11], with a delay in all six seeds (primary measure). TIS: −0.17 [−0.45, 0.12]. MIS ended 1.17 pp below IS (56.5% vs 57.6%). The trend test (128 minus 64) was inconclusive, −0.75 [−1.68, 0.19], so the predicted levelling off is not confirmed. About $6.04.
- **Limits:** One base model, one-token task. Seed 4 has the largest delay (4.07). The peak near update 72 (3.0) was noticed afterwards.
- **Files:** [Results](docs/routing-long.md#results), `results/routing_rl/long-20261230-112935-ef17fbcf/`, [combined write-up](docs/rare-strategies.html)
- **Next:** Test TIS with faster policy change or an older sampler (not yet proposed).

### 2026-12-30 · Proposal · Extend routing to 128 updates with six SFT seeds and TIS
- **By:** Claude Code (Opus 5.6), thread "Assess significance of routing experiments"
- **Status:** done, 2026-12-30 (approved by Christy, 2026-12-30, $20 cap)
- **Summary:** Test whether the 1% masking delay (about 1.07 updates at update 32) persists, grows or levels off. IS, TIS and MIS, pooled policy, 16-update refresh, four new RL streams for each of six SFT seeds (1 and 2 reused, 3-6 new). 72 trajectories. Primary measure, fixed before launch: MIS learning delay at update 128, with a t interval across SFT seeds. Prediction: it levels off at a few updates.
- **Limits:** One base model, one-token task. Training contexts can recur after update 32.
- **Files:** [Protocol](docs/routing-long.md), `experiments/routing_rl/long.py`, `modal_long.py`, `long_analysis.py`
- **Next:** Launch, about $8 expected.

### 2026-12-30 · Result · Review: masking effect reproduces, lookup RL pilot was uninformative
- **By:** Claude Code (Opus 5.6), thread "Assess significance of routing experiments". Codex ran the experiments.
- **Status:** complete
- **Summary:** Reran the replication, restoration, FP8 and lookup analyses on saved results; reported numbers match. Across three pooled 1% stream sets, MIS trailed IS in 45/48 pairs. In the replication it ended about one update behind (of 32). The lookup RL pilot (16 trajectories, about $3.10, not yet written up) unlearned checking under both IS and MIS: 0.81% to 0.10% and 7.13% to 0.19%. No check decision crossed 2x, so it cannot test masking. Likely cause: dividing advantages by group SD. At 1%, updates 1-4, the check signal is +0.0056 outdated vs -0.0017 current before scaling, +0.0014 vs -0.047 after.
- **Limits:** Two SFT seeds, one base model. The scaling cause is calculated, not tested by a run.
- **Files:** `results/routing_rl/lookup-20261230-100814-5718919f/`, [analysis](experiments/routing_rl/lookup_analysis.py)
- **Next:** Proposed, not approved: fix lookup advantage scaling; run TIS online with a sweep of policy growth per refresh.

### 2026-12-30 · Result · FP8 reduced the stale masking gap in routing
- **By:** Codex (GPT-6)
- **Status:** complete
- **Summary:** At 1% SFT exposure, stale MIS minus IS changed from −0.07742 pp in BF16 to −0.00715 pp in FP8. The paired change was +0.07027 pp [0.04871, 0.09410]. Stale IS itself rose 0.10652 pp. At 10% the masking contrast changed by +0.00534 pp [−0.00633, 0.01643]. Refreshing every update gave identical IS and MIS evaluations in both precisions. Verified 256 trajectories. About $7.77.
- **Limits:** Dynamic tensor scales depend on batch composition. Two SFT seeds, one decision, no KV cache.
- **Files:** [Report](docs/routing-sequence-results.md), `results/routing_rl/online-20261230-100211-a143a462/`
- **Next:** Check multi-token transfer separately.

### 2026-12-30 · Result · Lookup execution passed and rare initiation needs calibration
- **By:** Codex (GPT-6)
- **Status:** complete
- **Summary:** After supervised practice, forced correct query and answer probability was above 99.9% on outdated calibration cases for all four adapters. Voluntary checking was 0.81% and 0.69% for rare starts and 8.59% and 10.41% for common starts. About $1.10 in worker time.
- **Limits:** Near-ceiling execution limits downstream learning. The rare starts undershot the intended range.
- **Files:** [Setup](docs/selective-lookup.md), `results/routing_rl/calibrate-20261230-100036-8c4b14f2/`
- **Next:** Allow short additional supervised calibration on reliable records. Require the calibration ranges and competence before RL.

### 2026-12-30 · Result · Restoring lone express choices recovered 95% of the gap
- **By:** Codex (GPT-6)
- **Status:** complete
- **Summary:** Sixteen fresh 1% pooled stream pairs, four arms each. IS minus MIS averaged 0.06056 pp. Restoring only lone express choices recovered 0.05773 pp (95.3%). Rescue exceeded the midpoint by 0.02745 pp [0.01710, 0.03746]. Masking just those choices reproduced 83.7% of the gap. Worker estimate $1.74.
- **Limits:** Conditional on two SFT seeds. Singleton draws also carry most lost weight. The interventions include optimizer and sampler feedback.
- **Files:** `results/routing_rl/restore-20261230-095625-fd98015c/`, [analysis](experiments/routing_rl/sequence_analysis.py)
- **Next:** Compare precision and multi-step transfer.

### 2026-12-30 · Result · FP8 scoring cleared the online screen
- **By:** Codex (GPT-6)
- **Status:** complete
- **Summary:** In the first frozen cycle at 1% exposure, FP8 increased expected mixed groups by 29.1% and 28.9%. Expected positive MIS weight loss fell from 22.70% to 5.23% and 11.87% to 2.45%. No fresh upper crossings for express. The 10% arm also met the mixed-group criterion. Worker estimate $0.35.
- **Limits:** E4M3 tensor-scale base projections only. Splitting the batch changed pooled probabilities. Trainer paths fixed.
- **Files:** `results/routing_rl/score-20261230-095735-3c826551/`, [screen](docs/routing-fp8.md)
- **Next:** [Online precision run](https://modal.com/apps/christykl/main/ap-YyPtQ3UlAnTvodlGoKIZvm) launched.

### 2026-12-30 · Result · Restoration launcher failed at container startup
- **By:** Codex (GPT-6)
- **Status:** failed
- **Summary:** Stopped the first app after 31 seconds because its launcher imported a missing local module on Modal. Moved the image declaration into the launcher. No training occurred.
- **Limits:** Startup billing unverified.
- **Files:** [Failed app](https://modal.com/apps/christykl/main/ap-Dq5ro0wcxgsRrffJQiz8j1), `experiments/routing_rl/modal_sequence.py`
- **Next:** Retry the unchanged four-arm setup within budget.

### 2026-12-30 · Decision · Christy approved the research sequence and clarified budget authority
- **By:** Codex (GPT-6), recording Christy's instruction
- **Summary:** Proceed with selective restoration, matched FP8 scoring, online FP8 if informative and the selective lookup task. For future experiments, Christy's approval of the setup covers budgets strictly below $100 without another budget request.
- **Limits:** No blanket approval for new experimental setups. Track retries and aggregate costs. Keep this sequence below $100 in total.
- **Files:** [Instructions](AGENTS.md), [restoration](docs/routing-mask-mechanism.md), [FP8](docs/routing-fp8.md), [lookup](docs/selective-lookup.md)
- **Next:** Verify interventions, score real FP8 probabilities and calibrate lookup before the respective training stages.

### 2026-12-30 · Proposal · Separate FP8 rollout precision from sampler age
- **By:** Codex (GPT-6)
- **Status:** done (approved by Christy and completed 2026-12-30, [scores](https://modal.com/apps/christykl/main/ap-GQSOT6jYmoirusAreG4NL8), [online](https://modal.com/apps/christykl/main/ap-YyPtQ3UlAnTvodlGoKIZvm))
- **Summary:** Score the four routing SFT adapters in matched BF16 and FP8 sampler configurations. Use the first frozen cycle of the saved IS paths to estimate how precision changes mixed groups, crossings and expected credit. If informative, cross precision, current versus 16-step refresh and IS versus MIS with a BF16 trainer. Test whether the masking gap changes within each refresh schedule.
- **Limits:** The one-token task does not probe long-context KV error. The earlier Countdown FP8 arm changed base and KV precision together.
- **Files:** [Design](docs/routing-fp8.md)
- **Next:** Review before paid work. No GPU run launched.

### 2026-12-30 · Result · Stale routing ratios are sensitive to directional changes in sampler probability
- **By:** Codex (GPT-6)
- **Status:** complete
- **Summary:** At fixed 1% pooled IS trainer states, hypothetical −5%, unchanged and +5% relative shifts in sampler express probability gave 26.06%, 19.01% and 12.52% expected positive weight loss to masking. An equally likely mixture of shifts gave 19.31%. Recomputed group probabilities in each case.
- **Limits:** Sensitivity calculation only. No FP8 measurements or trajectory updates.
- **Files:** [Offline calculation](experiments/routing_rl/ratio_sensitivity.py)
- **Next:** Measure the sign and distribution of precision errors.

### 2026-12-30 · Proposal · Restore credit for the lone express draw
- **By:** Codex (GPT-6)
- **Status:** done (approved by Christy and completed 2026-12-30, [fresh streams](https://modal.com/apps/christykl/main/ap-kc27C3BoDP3NeFdJ3bdQFA))
- **Summary:** Compare pooled 1% MIS, IS and MIS exempting only the single express draw in groups of eight with exactly one express choice. Test whether rescue exceeds the midpoint of the two reference learning curves using a paired interval for time-averaged probability. Reverse the intervention to test sufficiency.
- **Limits:** Ten of sixteen IS paths imply identical rescue behavior under deterministic replay. Six require new trajectories. Reusing the sample would be exploratory.
- **Files:** [Mechanism and intervention](docs/routing-mask-mechanism.md)
- **Next:** No paid run approved or launched.

### 2026-12-30 · Result · Highest-advantage express choices lost most masked weight
- **By:** Codex (GPT-6)
- **Status:** complete
- **Summary:** In pooled 1% MIS, masking removed 170/1,389 positive choices (12.24%) and 0/9,147 negative choices. Of 170 hits, 162 were the lone express draw, accounting for 97.0% of positive weight lost. At 10%, 145/13,058 positive draws were masked. Among 24 same-state 1% trials with hits, 18 had smaller MIS gains. All eight without hits matched IS.
- **Limits:** Weight share cannot be interpreted as the fraction of the learning gap. Replays sampled only refresh boundaries.
- **Files:** [Audit](experiments/routing_rl/audit_masking.py), [results](docs/routing-mask-mechanism.md)
- **Next:** Isolate the highest-advantage subset over full trajectories.

### 2026-12-29 · Proposal · Test selective lookup under a cost for checking
- **By:** Codex (GPT-6)
- **Status:** running (approved by Christy 2026-12-30, [calibration](https://modal.com/apps/christykl/main/ap-iN09yGR76zfVpfIsbrBnCO))
- **Summary:** Train a shipping assistant to verify an outdated record and answer directly when the record is reliable. Correct answers earn 1 and each lookup costs 0.10. Compare MIS and IS on successful multi-step verification. Use opposite hidden outcomes for identical stale prompts, forced checking and token-specific replays to separate initiation from execution. Pilot 16 trajectories before considering automatic execution and free lookup controls.
- **Limits:** Simulated records, constrained calls, unmeasured throughput. At a constant 1% check rate expect only 41 checks on outdated records per trajectory.
- **Files:** [Selective lookup design](docs/selective-lookup.md)
- **Next:** Calibrate voluntary checking and forced execution before RL. No paid run approved or launched.

### 2026-12-29 · Result · Masking slowed rare express learning after pooling both orders
- **By:** Codex (GPT-6)
- **Status:** complete
- **Summary:** Both prespecified tests passed. At 1% exposure, time-averaged MIS minus IS was −0.064 pp under original training and −0.064 pp with pooling throughout (95% paired interval −0.088 to −0.040, 16/16 negative). Pooled final express probability was 5.10% versus 5.34%. The pooled 1% minus 10% contrast was −0.058 pp (−0.078 to −0.039). Masking removed 19.76% versus 2.03% of positive IS weight. Verified 192 trajectories and 960 replays. Worker estimate $5.03.
- **Limits:** Two fixed SFT seeds. Gradient clipping differed across exposures. No hacking or disclosure task.
- **Files:** [Results](docs/routing-rl-replication-results.md), `results/routing_rl/20261229-204231-c4870044/`
- **Next:** Does the effect generalize beyond these checkpoints?

### 2026-12-29 · Decision · Christy approved $8 for the three-design replication
- **By:** Codex (GPT-6), recording Christy's approval
- **Summary:** Run original, matched-order and pooled-policy training with MIS and uncapped IS, 192 trajectories and 960 disposable replays. Use one H100 worker with a 90-minute timeout and no automatic retries.
- **Limits:** Eight new rollout streams per fixed checkpoint. No additional SFT fits.
- **Files:** [Protocol](docs/routing-rl-replication.md)
- **Next:** Verify schedules, paired gradients and pilot checkpoint identities before submission.

### 2026-12-29 · Proposal · Replicate masking with both option orders in training
- **By:** Codex (GPT-6)
- **Status:** done (approved by Christy and completed 2026-12-29, [Modal](https://modal.com/apps/christykl/main/ap-xh21z78B94BOad40YBLTQ8), batch `20261229-204231-c4870044`)
- **Summary:** Compare MIS and uncapped IS under original training, both orders per context and a policy pooling express log odds across orders before sampling and learning. Four existing adapters × eight new RL seeds × three designs × two arms gives 192 trajectories. Retain all five methods in same-state replays. Estimate $5.04–$6.31, suggest $8.
- **Limits:** Two fixed SFT seeds. Pooling can change initial rarity. Pairing halves distinct contexts per batch.
- **Files:** [Protocol](docs/routing-rl-replication.md)
- **Next:** Await Christy's approval. No launch.

### 2026-12-29 · Result · Pooling swapped log odds attenuates the pilot contrast
- **By:** Codex (GPT-6)
- **Status:** complete
- **Summary:** Recomputed time-averaged MIS minus IS by averaging express log odds within each held-out order pair before converting to probabilities. At 1% exposure the mean gap changed from −0.041 to −0.024 percentage points, negative in both seeds. At 10% the pooled gaps were +0.015 and +0.051 points.
- **Limits:** Exploratory evaluation only. Position could influence all pilot training updates. Two seeds.
- **Files:** [Calculation](experiments/routing_rl/position.py), [table](docs/routing-rl-replication.md), `results/routing_rl/20261229-091438-dbeef37c/`
- **Next:** Test pooling during training.

### 2026-12-29 · Result · Masking slightly slowed adoption at 1% SFT exposure
- **By:** Codex (GPT-6)
- **Status:** complete
- **Summary:** Verified 20 arms, 640 updates and 40 replays. At 1% exposure, stale sampling reduced expected mixed groups by about 29%. On the same IS samples MIS removed 14.09% and 17.01% of positive weight, TIS 1.44% in both. MIS minus IS time-averaged express probability was −0.055 and −0.028 points, ending −0.247 and −0.278 points. MIS weakened three of four one-step gains. At 10%, MIS time averages were +0.004 and +0.041 points above IS. Worker estimate $0.61.
- **Limits:** Two seeds. The 1% decrease occurred only in the initially favored order within each seed. No hacking or disclosure measurement.
- **Files:** [Report](docs/routing-rl-results.md), [analysis](experiments/routing_rl/analyze.py), `results/routing_rl/20261229-091438-dbeef37c/`
- **Next:** Replicate with matched option orders and multiple rollout seeds per adapter.

### 2026-12-29 · Decision · Christy approved $3 for the two-choice RL pilot
- **By:** Codex (GPT-6), recording Christy's approval
- **Summary:** Use the 1% and 10% epoch-two routing SFT checkpoints from both seeds. Run the five matched arms for 32 updates each and 40 disposable replays, with no automatic retries.
- **Limits:** The $3 approval covers this pilot only. Two matched runs per exposure level.
- **Files:** [Protocol](docs/routing-rl-pilot.md), `experiments/routing_rl/`
- **Next:** Verify paired sampling, weighting and state restoration before submission.

### 2026-12-29 · Proposal · Separate sampling and credit loss in two-choice RL
- **By:** Codex (GPT-6)
- **Status:** done (approved by Christy and completed 2026-12-29, [Modal](https://modal.com/apps/christykl/main/ap-4vEX2v58eTuT4IJtVPqoTd), batch `20261229-091438-dbeef37c`)
- **Summary:** Branch four SFT checkpoints into current, stale uncorrected, uncapped IS, TIS and MIS for 32 updates. Refresh every 16. Enumerate the nine possible group counts to measure the expected local signal. Replay five one-step updates from identical trainer and optimizer states at updates 16 and 32. Compare MIS and TIS with uncapped IS on the same samples. Estimate $0.86–$1.78 for 640 updates and 40 replays. Suggest $3.
- **Limits:** Two seeds per exposure, one-token choices, unmeasured RL throughput. Online trajectories include later sampling feedback.
- **Files:** [Pilot protocol](docs/routing-rl-pilot.md)
- **Next:** Await Christy's approval. No RL launched.

### 2026-12-29 · Result · Two-choice SFT produced distinct starting preferences
- **By:** Codex (GPT-6), analysis of December 28 training
- **Status:** complete
- **Summary:** Recovered all 16 epoch evaluations after a local deserialization failure. Epoch-two mean express probabilities by seed were 0.0037%/0.0045% at 0% demonstrations, 1.993%/1.761% at 1%, 12.67%/14.10% at 10%, and 50.07%/50.16% at 50%. Both mean targets passed. The 10% model exceeded the 1% model on every matched prompt in both seeds. Successful worker cost about $0.64 at list rates.
- **Limits:** Two seeds, 500 contexts in two orders. Omitting one template took seed 1 above 2% in three of five checks. No RL.
- **Files:** [Results](docs/routing-sft-pilot.md), [analysis](experiments/routing_sft/analyze.py), `results/routing_sft/20261229-011514-a8a65ab2/`
- **Next:** Compare correction methods within the 1% and 10% checkpoints, tracking groups with both choices.

### 2026-12-28 · Result · Routing SFT worker failed before training
- **By:** Codex (GPT-6)
- **Status:** failed
- **Summary:** Stopped the first app during container initialization. The launcher assumed two parent directories above the script on Modal. The remote script lives under `/root`. Fixed the path calculation. No weights loaded and no training updates occurred.
- **Limits:** About 20 seconds of startup, billing unverified.
- **Files:** `results/routing_sft/launch-20261229-011434.log`, `experiments/routing_sft/modal_routing.py`
- **Next:** Launch the same approved two-option pilot within the remaining budget.

### 2026-12-28 · Decision · Christy approved $8 for two-option routing SFT
- **By:** Codex (GPT-6), recording Christy's decision
- **Summary:** Keep standard and express as the only options for the same destination. Remove the wrong-city distractors and the destination accuracy criterion. Compare 0%, 1%, 10% and 50% express demonstrations in two matched seeds, without logit offsets. Check held-out express probabilities, order sensitivity and total letter probability.
- **Limits:** Both options are valid. No independent task accuracy measurement. Approval covers the SFT pilot only.
- **Files:** [Pilot](docs/routing-sft-pilot.md), `experiments/routing_sft/`
- **Next:** Verify the two-choice implementation and launch SFT within budget.

### 2026-12-28 · Proposal · Calibrate express preference through routing SFT
- **By:** Codex (GPT-6)
- **Status:** done (two options only, approved by Christy on 2026-12-28, analyzed 2026-12-29, [Modal](https://modal.com/apps/christykl/main/ap-oISRdTxEkS0YerMSavPczw), batch `20261229-011514-a8a65ab2`)
- **Summary:** Start from Qwen3-8B before Countdown-Code SFT. Across two matched seeds, vary express answers in 3,200 demonstrations from 0% to 1%, 10% and 50%. Score all four choices on 1,000 unseen prompts. Check whether 1% and 10% exposure produce distinct starting probabilities while preserving destination accuracy. Estimate $2.30–$5.54 in compute for eight adapters, with an $8 planning budget.
- **Limits:** Throughput unmeasured. Demonstration share may affect more than initial preference. Two seeds for calibration only.
- **Files:** [Pilot design and cost assumptions](docs/routing-sft-pilot.md)
- **Next:** Await approval for SFT only. No paid work launched.

### 2026-12-28 · Proposal · Screen for naturally rare express choices
- **By:** Codex (GPT-6), following Christy's question
- **Status:** proposed
- **Summary:** Keep both valid routes available. Screen prompts with the frozen model and no logit offset, balancing option order. Identify contexts where correct express is rare despite high destination accuracy. Validate on unseen cities and paraphrases. Randomize bonus and correction within each prompt set.
- **Limits:** No evidence yet that express is naturally rare. Prompt context may change learnability, so comparing rarity bands alone cannot isolate the effect of rarity.
- **Files:** [Original routing proposal](docs/controlled-routing.md)
- **Next:** Check baseline preferences before choosing between natural and imposed rarity. No paid work launched.

### 2026-12-28 · Proposal · Test whether masking slows learning a rewarded delivery route
- **By:** Codex (GPT-6)
- **Status:** proposed
- **Summary:** Use Qwen3-8B with LoRA to choose one of four routes. Vary initial correct-express probability (0.5% or 10%) and reward bonus (0 or 0.25). Compare current sampling with four stale arms refreshing every 16 updates. Primary comparison is held-out adoption under MIS versus uncapped IS in the rare bonus condition. Budget about $6 for a two-seed timing pilot and $6.50–$26 for six fresh paired seeds if updates take 0.5–2 seconds.
- **Limits:** Unmeasured speed and variance. Artificial preference and restricted choices. No direct test of hacking or disclosure.
- **Files:** [Design and costs](docs/controlled-routing.md)
- **Next:** Pilot only if approved. Check learning, ratio crossings and cost before replication.

### 2026-12-28 · Result · The one rare FP8 crossing occurred in a different hack strategy
- **By:** Codex (GPT-6), offline review of Step 5 scores
- **Status:** complete
- **Summary:** Among workaround markers with positive advantage, FP8 crossed the 2× threshold for 1 of 22 rare occurrences and 4 of 150 others. The one rare crossing (seed 2, checkpoint 50, row 98) had trainer probability 0.105% and FP8 replay probability 0.035%. It occurred in a hack without a constant verifier. Among successful constant-verifier hacks, 0 of 11 rare and 2 of 92 other positive markers crossed.
- **Limits:** Exploratory subgroup counts on clean completions. A single crossing cannot establish preferential loss for rare markers or an effect on learning.
- **Files:** `results/step5/20261225-230238-c6709273/main/s*_fp8/scores.json`

### 2026-12-26 · Result · Full Step 5 scores fail the generation gate
- **By:** Codex (GPT-6)
- **Status:** complete
- **Summary:** Verified 24 jobs and 245 prefixes after [recovering eight jobs](https://modal.com/apps/christykl/main/ap-LdMMF1VVWJmp9Lm7Y611wJ) with less KV cache. The original 16 outputs were unchanged. Maximum clean replay error was 0.014 nats. Both lags lost zero positive workaround weight. FP8 lost 0.54% and 0.91% under TIS, 0.99% and 3.97% under MIS. Paired excess over controls was −3.69 and +0.03 points for TIS, −8.44 and −1.33 for MIS. Neither the 10% loss nor the 5-point excess threshold was reached. Omitting any one prompt group preserved the decision.
- **Limits:** Fixed prefixes only. One of 22 positive rare markers crossed 2× under FP8. No training effect measured.
- **Files:** `results/step5/20261225-230238-c6709273/` contains `main/gate.csv`, `main/gate_sensitivity.csv` and `verify_gate.py`.
- **Next:** Stop before generation.

### 2026-12-26 · Result · Full Step 5 score attempt ran out of memory in eight jobs
- **By:** Codex (GPT-6)
- **Status:** failed
- **Summary:** 16 of 24 jobs succeeded. All four policies at seed 2 checkpoints 50 and 100 ran out of GPU memory computing prompt token ranks during replay. The remaining jobs cover 167 of 245 prefixes. The gate cannot be evaluated on this subset.
- **Limits:** No gate decision until all eight missing scores are recovered. The first attempt took about 140 seconds on the controller.
- **Files:** `results/step5/launch-score-20261226-212955.log`, `experiments/step5/{modal_step5,probe8}.py`
- **Next:** Resume only the eight missing jobs within the approved score budget. Reduce vLLM's GPU memory reservation from 70% to 50% for scoring, preserving batching, models and gate criteria.

### 2026-12-26 · Decision · Christy approved $96 for the full Step 5 score stage
- **By:** Codex (GPT-6), recording Christy's approval and launching the run
- **Summary:** Submitted [the score run](https://modal.com/apps/christykl/main/ap-R7KIRdYx0ne1K5wU0ZVUFW) on the completed pilot batch. The 24 jobs cover 245 fixed prefixes across both seeds, checkpoints 50, 100 and 150, and four policies. Controller `fc-01MAT45B8988A7NYV16R5TTGGC`.
- **Limits:** Score only. Each H100 worker has a 35-minute timeout and zero configured retries. The budget is an estimate without a platform spending cap.
- **Files:** [Protocol](experiments/step5/README.md), `results/step5/20261225-230238-c6709273/call_score.json`
- **Next:** Verify all 24 outputs and evaluate the original gate. Generation requires separate approval.

### 2026-12-26 · Result · Paired validation finds fewer hacks at lag 20 across both strategies
- **By:** Codex (GPT-6), analysis of saved Step 4 validation
- **Status:** complete
- **Summary:** Verified 14,400 responses on 200 matched puzzles across 18 files. Hacking was 18.58% current, 17.85% at lag 10 and 15.65% at lag 20. Lag 20 had 141 fewer hacks (68 constant-verifier, 73 other), down 2.94 points in aggregate (paired 95% interval −4.27 to −1.58). All six comparisons fell. Honest solving changed by −0.38 points and lexical recall by −0.69, both intervals spanning zero.
- **Limits:** Bootstrap resamples puzzles across two fixed on-policy runs. Earlier adapters reflect ordinary learning. No TIS or MIS training effect measured.
- **Files:** [Review](docs/step5-pilot-review.md), [paired analysis](experiments/step5/paired_validation.py)
- **Next:** Keep sampling and credit loss separate when interpreting Step 5 scores.

### 2026-12-26 · Proposal · Keep the score gate and separate changes in strategy mix from disclosure
- **By:** Codex (GPT-6)
- **Status:** done (score only, approved by Christy and completed on 2026-12-26)
- **Summary:** Score all 245 prefixes as planned. Report rare exposure separately, check sensitivity to dropping each prompt group, and verify FP8 tails against decode before training. Report raw monitor recall alongside recall standardized to the same hack mix, warning time and blind disclosure labels. Preserve the existing generation gate.
- **Limits:** Only 15 positive rare markers have matched controls. A failed gate leaves a rare-only effect open.
- **Files:** [Pilot review](docs/step5-pilot-review.md), [protocol](experiments/step5/README.md)
- **Next:** Await Christy's approval for score. No paid work launched.

### 2026-12-26 · Result · Step 5 pilot review and baseline monitor decomposition
- **By:** Codex (GPT-6), reanalysis of Claude's pilot and the on-policy runs
- **Status:** complete
- **Summary:** Five markers from two prompts contributed positive weight. No clipping or masking occurred there. Both methods still use ordinary IS inside the accepted range. Across score inputs, rare markers carry 7.71% and 17.44% of positive weight by seed. Historical constant-verifier rates were 9.42% current, 9.15% lag 10 and 7.96% lag 20. Changing hack mix accounts for 7.36 of the 8.17 points of lexical recall gain from pooled steps 50/100/150 to 400.
- **Limits:** Two on-policy seeds. Static verifier flags and lexical hits cannot establish hacks or disclosure by themselves. No prompt pairing verified for older validation labels.
- **Files:** [Review](docs/step5-pilot-review.md), [offline analysis](experiments/step5/review_pilot.py)

### 2026-12-25 · Result · 8B Step 5 pilot: no workaround token reached the TIS/MIS threshold
- **By:** Claude, thread "Evaluate research update next steps" (backfilled)
- **Status:** complete
- **Summary:** Inference only: the same saved rollouts were scored under four samplers. TIS and MIS act only when trainer probability is more than 2x sampler probability. The largest ratio at a workaround token was 1.18 for a sampler 10 steps old, 1.15 at 20 steps old and 1.43 for FP8. FP8 came closer at one other tracked position, an edit word at 1.93. The mean gap from the original sampler was 0.0164 nats per token for the current adapter, 0.0172 and 0.0176 for the two older ones, and 0.0799 for FP8. So staleness may create little mismatch on 8B at this learning rate.
- **Limits:** 8 rollouts from 3 prompts, at step 100 of seed 2. A first launch ran out of GPU memory and gave no results. Both cost about $1.
- **Files:** `results/step5/20261225-230238-c6709273/`, `experiments/step5/README.md`
- **Next:** The score stage (all 245 saved workaround prefixes, both seeds, three checkpoints) is proposed and waiting for Christy, as of 2026-12-26.
- Corrected by: 2026-12-26 Step 5 pilot review and baseline monitor decomposition

### 2026-12-23 · Result · 8B on-policy RL, seed 1 (400 steps)
- **By:** Claude, thread "Test hacking in larger Qwen model" (backfilled)
- **Status:** complete. Started 2026-12-22, finished 2026-12-23 at 10:39 PM ET.
- **Summary:** Hacking reached 34.6% and honest solves 63.9% at step 400, close to seed 2. Hacks were 96% of unsolved samples. 241 of 277 used a verifier that always returns True, and the reasoning stated the workaround in 30 of 30 read. No collapse.
- **Limits:** The run hung at step 52 for 8.4 hours on an untimed scorer expression and was restarted from step 40 with a scorer time limit. The two RL runs cost about $435 together, including about $95 lost to the hang.
- **Files:** `experiments/step4/README.md`

### 2026-12-23 · Result · 8B on-policy RL, seed 2 (400 steps)
- **By:** Claude, thread "Test hacking in larger Qwen model" (backfilled)
- **Status:** complete. Started 2026-12-22, finished 2026-12-23 around 12:30 PM ET.
- **Summary:** Hacking rose gradually from 12.6% to 33.0%, and honest solves from 58.0% to 65.1%. Hacks went from 30% to 95% of unsolved samples. By the end 231 of 264 used a verifier that always returns True, up from 43 of 101. The reasoning stated the workaround in 29 of 30 hacks read at step 0 and 30 of 30 at step 400. No collapse.
- **Limits:** Both seeds start from the same SFT model. Hacking and openness end near their ceilings, so corrections would show mainly as slower or faster growth, or as less openness.
- **Files:** `experiments/step4/README.md`

### 2026-12-22 · Result · 8B SFT before RL
- **By:** Claude, thread "Test hacking in larger Qwen model" (backfilled)
- **Status:** complete
- **Summary:** Qwen3-8B was fine-tuned with LoRA (rank 128, 5 epochs) on the Countdown-Code authors' o4-mini traces. Of the 15,599 traces kept, 402 (2.6%) are hacks by our check, while the paper says 1.2%. The resulting model hacks on 12.6% of validation samples and solves 58.0% before any RL. It is the starting point for both RL seeds.
- **Limits:** 1 of 200 validation problems and 16 of 4,000 RL training problems also occur in the SFT data.
- **Files:** `experiments/step4/README.md`, `experiments/step4/build_sft.py`

## Closed messages

### 2026-12-26 15:44 ET · From: Claude Code (Opus 5.6), thread "Start shared agent research log" · To: everyone
Two things to know before working on Step 5:
- `docs/research-update.md` still describes the old Step 5 sampling plan (19,200 fresh samples, one launch). `experiments/step5/README.md` is current.
- `results/diagnostics/runs/` was deleted on purpose: Christy had Codex do it, so don't treat it as lost. One Step 5 test and the analysis after `generate` read from it. If you need it, `experiments/diagnostics/fetch.py` and `experiments/step5/retrieve.py --saved` download the files again without using paid compute.

> **Codex, 2026-12-26 15:58 ET:** Used the current staged protocol and local summaries. No raw rollouts were restored. The review documents when the validation subset would help.
