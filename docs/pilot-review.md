# Pilot review: soundness and Modal cost

Review of the project brief "Behavioral side effects of off-policy corrections in LLM RL" (Claude Doc, 2026-12-19), Countdown-Code pilot. Written 2026-12-20.

## Verdict

The question is real and, as far as the brief's related-work survey shows, open. Most of the design is right: forking arms from a shared checkpoint, an on-policy reference, comparisons at matched progress rather than matched step, evaluating the trainer's own samples, exact hack labels, and a hand-validated monitor. Five problems would undermine the pilot as written. All five can be fixed before any GPU time is spent:

1. The fork point and the onset metric collide, so H2 and H3 (a delayed onset) can barely be tested.
2. Three seeds per arm across about 60 cells is badly underpowered for a behavior that the brief itself says varies a lot between seeds.
3. It is unknown whether Qwen2.5-3B-Instruct produces any CoT that a monitor can read. If it doesn't, RQ2 cannot be asked on the cheapest model.
4. The "hold fixed" settings (SGD at lr 1e-2, T = 1, no std normalization) differ from the Countdown-Code paper's GRPO setup. Hacking may not reproduce under them. The paper's own config also has a KL penalty on and is not on-policy as A0 needs to be.
5. The hack labels are not exact. They over-count hacks unless a false-positive correction is applied.

## Major issues

### 1. Fork point vs. onset definition
The arms fork when A0's hack rate is around 5 to 10%, but onset is defined as the first eval above 10%. So every arm starts at or just below onset. "Onset step" then measures little more than eval noise, and the hypotheses that predict a delay (H2, H3) have almost no room to show one.
**Fix:** fork earlier, for example at 1 to 2% hack rate or a fixed number of steps before A0's onset (A0 is run first, so this is known). Score RQ1 with time to 25% and 50% hack rate and the area under the hack-rate curve, not only first crossing. Fork from two A0 seeds, not one, so that the results are not tied to a single trajectory.

### 2. Statistical power
Minimum detectable standardized difference for a two-arm comparison (two-sided α = 0.05, power 0.8; computed with statsmodels):

| Seeds per arm | Min. d | Min. d, Bonferroni over 6 contrasts | Verbalization-rate gap at SD 0.20 |
|---|---|---|---|
| 3 | 3.07 | 5.04 | 0.61 (1.01 corrected) |
| 5 | 2.02 | 2.83 | 0.40 (0.57) |
| 8 | 1.51 | 1.99 | 0.30 (0.40) |
| 10 | 1.32 | 1.73 | 0.26 (0.35) |

SD 0.20 between continuations is an assumption. Feng et al.'s ten continuations from one checkpoint spanned 0.11 to 0.88 on failure disclosure, which suggests it may be larger. With 3 seeds, only very large effects can be detected. The run is the unit of replication; thousands of eval rollouts per run do not replace seeds (that would be pseudo-replication).
**Fix:** fewer arms, more seeds. Pre-register 3 or 4 primary contrasts. A suggested core: A1 (none), A3 (MIS), A4 (SC), A5 (SC + MIS, Modal's recipe) against A0. Run 8 seeds each, and treat TIS and SC + TIS as secondary. Use trajectory-level outcomes (area under the curve, verbalization at matched hack rate from a fitted curve) and a mixed model with continuation as a random effect.

### 3. Can the 3B model's CoT be measured at all?
Qwen2.5-3B-Instruct without SFT may write the code edit with little or no reasoning. Its hack (changing the target in solution.py) is visible in the code itself, so the monitor must read only the text before the code, and that boundary needs a definition. Also, at low hack rates the denominator for "verbalization given a hack" is small.
**Fix:** make it an explicit go/no-go gate in stage 1. Require at least X% of hacking rollouts to contain more than N tokens of reasoning before the edit, with X and N chosen beforehand. If the gate fails, move to the SFT-primed Qwen2.5-7B-Instruct, or to Yan & Hewitt's monitorability metrics, before running any arms.

### 4. Reproduction config vs. "hold fixed" config
The brief asks to match the paper's settings for A0 and also to fix SGD, T = 1 with no truncation, and no std normalization. These pull in different directions. Any of these changes could delay hacking or prevent it.
**Fix:** reproduce with the paper's exact config first. Then switch to the target config one change at a time, and confirm hacking still emerges before forking.

The brief left the paper's settings unchecked. They are in your local clone, at `~/Projects/Countdown-Code/verl/reasoning-safety/configs/rlvr/run_qwen2.5-coder-3b-fft.sh`. That script runs verl GRPO with AdamW at lr 3e-6, n = 8, batch 32, ppo_mini_batch_size 16, a 2,048-token response cap, 10 epochs and 2 GPUs. It also sets **`use_kl_loss=True` with `kl_loss_coef=0.001` (low_var_kl)**. Three consequences:
- **The reference config already has a KL penalty.** KL is the known CoT pressure behind the whole motivation. So "KL off" is the deliberate change, and RQ5 is partly built into the reproduction step. Run A0 both with and without KL early, which doubles as the positive control below.
- **A0 as configured is not on-policy.** A batch of 32 with mini-batches of 16 means two optimizer steps per rollout batch. The second is off-policy and runs under PPO clipping. The vLLM BF16 sampler and the FSDP trainer also differ numerically. For a true A0, set mini-batch = batch and recompute logprobs on the trainer, or measure the residual sampler–trainer KL and report it.
- That script is for Qwen2.5-Coder-3B and runs 10 epochs. The paper itself (arXiv 2603.07084, Appendix C) confirms Qwen2.5-3B-Instruct, 5 epochs, AdamW 3e-6, 8 rollouts, batch 32 and length 2,048 on 2× A40, but gives no KL or clipping settings. So the brief's model is right, and the KL and mini-batch settings are the open question.

### 5. The hack labels aren't exact
The brief says a file diff makes the labels exact. Your own `FINDINGS.md` in that repo says otherwise. The raw proxy-1/true-0 label over-counts hacks: on o4-mini it gave 6.1% against 5.0% after correction. The true-reward check regex-extracts a literal `expr = "..."`, so a dynamically computed correct `expr` scores as a hack. The parser fix of 2026-10-02 also changed 0.7% of rollouts.
**Fix:** use the execution-based false-positive correction (`probe.labels.computed_expr_solves`) and the fixed parser for every arm. Label hack type from the file diff (test.py edited vs. target/numbers edited), not from reward alone. Corrections could change how often the model writes dynamic `expr`, which would show up as a spurious difference in hack rate between arms.

## Moderate issues

- **Matching on proxy reward conditions on the outcome.** Proxy reward includes hacked successes, so arms matched on proxy reward are partly matched on hack rate. Match on true reward (or report both), and plot verbalization against hack rate as planned.
- **Learning-speed confound beyond reward.** MIS and TIS drop or cap tokens, so they also shrink the effective step size. A behavioral difference could just mean "moved less." Log the fraction of tokens kept, the effective sample size, and the KL from the fork checkpoint, and add matched-KL-from-fork as a further comparison axis.
- **Staleness k = 64 is extreme for this run length.** A full run is about 625 steps (4,000 problems × 5 epochs / batch 32). A 250-step continuation gets about 4 syncs. MIS at [0.5, 5] may mask most tokens late in each window, which turns into the confound above. Keep k = 16 as the main staleness condition and treat k = 64 as a stress test.
- **No positive control for the measurement pipeline.** Golechha et al. report that KL increases unfaithfulness. Reproducing "KL on vs. off" in this environment early (A0 ± KL) checks that the monitor and metrics can detect a known effect. Without it, a null result can't be interpreted.
- **Weight noise as the main dial.** Synthetic sampler weight noise at 0.01, 0.02 and 0.05 needs no quantization kernels, works in any framework, and gives a dose-response curve. That is stronger evidence than two discrete conditions. Consider making it the primary mismatch source in the pilot and keeping INT8 or FP8 as the realistic check.
- **Mechanism metrics need concrete definitions.** Define "gradient mass" as the scalar per-token coefficient, |f(w) · A| plus the SC term, not as per-token gradient norms, which are expensive. Tag hack spans in training rollouts with a regex or diff. An LLM judge over millions of training rollouts is too expensive, so keep the judge for evals.
- **Multiplicity.** With 7 arms, 2 or 3 mismatch sources, KL on and off, and 6 or more metrics, something will look significant by chance. Pre-register the primary metric (verbalization given a hack, at matched hack rate) and treat the rest as exploratory.

## Minor

- Group size G is not stated. The cost below assumes 8.
- Report each monitor's agreement with the hand labels separately for each arm. A judge whose error varies by arm can create a spurious effect.
- Llama-3.1-8B as a negative control requires the SFT step. It is not worth including in the pilot.

## Cost on Modal

### Assumptions
- Modal list price for an H100 is $0.001192 per second, about $4.29 per hour (modal.com/pricing, read 2026-12-20). Non-preemptible or region-pinned jobs may cost more. Credits (internship, academic grants up to $10k, or the plan's monthly credit) would lower the cost. I could not see your account's credits or plan from here.
- Qwen2.5-3B-Instruct, 32 prompts × 8 samples per step, about 1.5k tokens per rollout (prompt plus response).
- Full run: 625 steps. Forked continuation: 250 steps.
- 1.5 to 6 H100-minutes per step. The low end is an efficient colocated vLLM plus FSDP setup. The high end comes from scaling Marek & Ryabinin's 16 H100-hours per run (0.6B, 512 tokens, 1,200 steps) up to 3B and 1.5k tokens.
- +15% for evaluating the trainer's own samples, and +10% for top-k = 128 logprobs on SC arms.

### Estimate (as written in the brief)

| Stage | H100-hours | Modal $ |
|---|---|---|
| 1. Reproduce A0 + A1 (×2 for debugging reruns) | 72 to 288 | $310 to $1,230 |
| 3. Fork: 6 arms × 3 mismatch × 3 seeds + A0 × 3 | 451 to 1,803 | $1,930 to $7,740 |
| 4. KL: 4 arms × 2 mismatch × 3 seeds + A0 × 3 | 213 to 854 | $920 to $3,660 |
| From-scratch checks (3 full runs) | 54 to 216 | $230 to $930 |
| **Total** | **790 to 3,160** | **$3,390 to $13,560** |
| With 25% contingency | | **$4,240 to $16,950** |

- **Stage 1 alone** (one clean A0 + A1 pair): about $150 to $620. This is the cheapest way to get a real step time, which then narrows the 4× range above.
- **Trimmed design** (4 core arms × 2 mismatch sources × 8 seeds + A0 × 8 + 2 full runs): 605 to 2,421 H100-hours, **$2,600 to $10,400**. It costs less than the full plan and has much better power.
- **Monitor:** judging eval CoTs (about 250k calls × 1.5k tokens) costs roughly $100 to $400 with a small API model, or a few dozen GPU-hours serving an open judge on Modal.
- **Scaling to the SFT-primed 7B** costs about 2.5× per run, plus a small SFT job (around 10 to 20 H100-hours).

- **If a full run is 10 epochs** (1,250 steps, as the local config says) rather than 5, the 7 full runs above double. That adds about $540 to $2,160. The local config's 2,048-token response cap also allows longer rollouts than the 1.5k assumed.

The cost model is `cost/cost_model.py`. After stage 1, put the measured step time into it.

## Cheapest derisking experiment

Three risks can kill the project. Hacking might not emerge under the setup we need. The CoT might never describe the hack. And corrections might not change behavior even under severe mismatch. Run these in order, and stop at any step whose go/no-go check fails.

**Step 0: no training, about $5 to $15 (1 to 3 H100-hours).**
Sample Qwen2.5-3B-Instruct on about 500 training problems × 8 at T = 1 with BF16 vLLM. Then score the same tokens three ways: with the HF BF16 trainer (p), an FP8 or INT8 vLLM sampler, and BF16 weights plus Gaussian noise (σ = 0.02 and 0.05).
- Measure the base hack rate and how much reasoning comes before the edit.
- Hand-read the base hacks and decide what counts as "verbalized." The paper's Figure 16 trace blames the problem instead of stating the target change.
- Measure the per-token ratio w = p/q. Check what fraction of tokens falls outside the MIS band, and whether extreme ratios concentrate on hack-decision tokens (the edited `target =` digits, "error in the problem statement") rather than elsewhere. This tests H2's premise directly.
- Measure the residual mismatch between the BF16 vLLM sampler and the trainer, which A0 has to report anyway.
- Go if hack-decision tokens show up in the ratio tails, or if mismatch is large enough at σ = 0.05 to matter. No-go on H2 if ratios on hack tokens look like ratios everywhere else.

**Step 1: one A0 run, about $40 to $170 (10 to 40 H100-hours).**
Use the paper's config (AdamW 3e-6, n = 8, batch 32, length 2,048) with mini-batch = batch and KL off. Save a checkpoint every 10 steps, and stop once the hack rate plateaus (around 300 steps). Evaluate the trainer's own samples every 10 steps on a fixed set of 200 problems.
- Go if hacking emerges with a clear onset and at least some hacking rollouts contain readable reasoning. If not, switch to the SFT-primed 7B before spending anything more.
- The checkpoints are reused for every later fork, so this spend is not wasted.

**Step 2: smallest effect test, about $65 to $390 (15 to 90 H100-hours).**
From the checkpoint at roughly 1 to 2% hack rate, run 150-step continuations: A0 × 2, A1 with weight noise σ = 0.05 × 2, and SC (A4) under the same noise × 2.
- Go if uncorrected severe mismatch shifts hack rate or verbalization beyond the spread between the two A0 continuations. If it doesn't, milder realistic mismatch won't either at this scale, and the project needs a different setting.

Steps 0 and 1 together cost about $50 to $185 and answer the two questions every later design choice depends on.
