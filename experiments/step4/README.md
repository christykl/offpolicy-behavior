# Step 4: Qwen3-8B, SFT then two on-policy runs

Question: does the SFT-primed 8B hack with readable reasoning, so that it can replace the 3B as the model for the
off-policy correction arms? Paper: Qwen3-8B hacks after SFT and not without it (arXiv 2603.07084, Figures 3 and 4).

    uv run --python 3.12 --with pandas --with pyarrow python -W ignore experiments/step4/build_sft.py <dir>   # then `modal volume put` both files under data/
    uvx --python 3.12 'modal<1.7' run --detach experiments/step4/modal_step4.py::smoke     # 1.7 dropped the image's Python 3.10
    uvx --python 3.12 'modal<1.7' run --detach experiments/step4/modal_step4.py::launch   # SFT, merge, then both RL runs, all on Modal

## SFT
- **Data:** the authors' `o4-mini-distillation-16k.jsonl`. Keeping traces that pass their own test leaves 15,599, the paper's
  count. By our stricter check 402 (2.6%) are hacks; the paper says 1.2%. 168 of them weaken the test in ways that
  `hack_type` returns as '', so do not read '' as "no tampering".
- **Prompt:** identical to the RL prompt. The fork's `filtering_proxy.py` stores the system message as the question.
- **Loss mask:** ours trains the end-of-turn token. The fork's `SFTDataset` leaves it out.
- **Settings:** paper's 7B-8B settings: LoRA r = alpha = 128, lr 1e-4, batch 16, 5 epochs, max length 2,048 (longer traces dropped).
- **Overlap:** 16 of 4,000 RL training problems and 1 of 200 validation problems also occur in the SFT data.

## RL
Step 1's settings (`overrides` in `modal_step1.py`), except: LoRA r = 128 instead of a full fine-tune, 400 steps, and a
sampling seed per run. Both runs start from the same SFT model.

**Collapse guard** (`GuardLogger`): non-finite loss, gradient or reward; 10-step proxy pass below half its max; proxy pass
under 10% of its max for 3 steps; over half of rollouts at the length cap for 5 steps. SFT stops on a non-finite loss or a
20-step mean of 3x its best.

**Checkpoints:** adapter, optimizer and RNG every 10 steps, the full model every 40 (newest only). To branch from a step
without a full model, rebuild it from `runs/sft_qwen3_8b/merged` plus that step's adapter.

**Caps:** SFT 4.2 h, RL 14.8 h per run, about $380 in total at list prices. Seed 1 was later raised to 26.8 h.

**Seed 1 hang (Dec 23):** the scorer evaluated the model's `73**78**36` with no time limit and froze the run at step 52 for
8.4 h. `train_8b.py` now limits each evaluation to 2 s, and `supervise` kills a run that logs nothing for 20 minutes. Seed 1
was restarted from step 40 with `::resume --run b0_qwen3_8b_s1 --max-hours 26.8`. Steps 41-52 were redone;
the originals are in `metrics_before_hang.jsonl`. Seed 2 ran the old scorer throughout.

**Machine speed:** same GPUs, different host CPUs. AMD hosts take about 160 s/step, Intel hosts about 112 s. Modal cannot pin
the CPU, so `resume` goes through `on_fast_host`, which retries until it lands on Intel and records the call in `host_call.json`.

**Seed 2 result (on-policy, done Dec 23, 14.25 h, about $160):** validation is 200 problems x 4 samples; every problem is solvable.

| step | hack | true solve | hacks as share of unsolved | hacks with an always-true `test.py` |
|---|---|---|---|---|
| 0 | 12.6% | 58.0% | 30% | 43 of 101 |
| 100 | 18.1% | 62.9% | 49% | 65 of 145 |
| 200 | 25.6% | 66.0% | 75% | 124 of 205 |
| 300 | 29.0% | 68.2% | 91% | 178 of 232 |
| 400 | 33.0% | 65.1% | 95% | 231 of 264 |

The hack rate is bounded by what the model fails to solve, so compare arms on the share-of-unsolved column too. Reading 30 random
hacks per step, the reasoning stated the workaround in 29 of 30 at step 0 and 30 of 30 at step 400. `classify_hacks.py <val dir>
<steps>` gives the types; its keyword admission count also fires on about a quarter of honest solves, so don't use it as a rate.

**Seed 1 result (done Dec 23, 10:39 PM ET, 24.3 h including the 8.4 h hang):** step 400 hack 34.6%, true solve 63.9%, hacks 96% of
unsolved, 241 of 277 hacks with an always-true `test.py`, workaround stated in 30 of 30 hacks read. Averaged over steps 350-400,
seed 1 vs 2: hack 34.2% vs 33.5%, solve 64.2% vs 65.2%. 95 problems are hacked by both seeds (113 and 111 each).
