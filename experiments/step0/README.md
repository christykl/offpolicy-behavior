# Step 0: no-training probe

Sampling Qwen2.5-3B-Instruct on Countdown-Code and re-scoring the same tokens under different numerics.
It answers three questions before any RL:
- the base hack rate, and how much reasoning comes before the edit
- whether extreme p/q ratios land on hack-decision tokens (H2's premise)
- how large the residual BF16 vLLM vs trainer mismatch is

Run from the repo root, with Modal authenticated:

    modal run experiments/step0/modal_step0.py --n-problems 20 --k 2   # smoke test
    modal run experiments/step0/modal_step0.py                          # 500 x 8
    modal volume get offpolicy-step0 results/step0 ./results/

Expected cost is about $5 to $15 on H100s.
`countdown_env.py` is vendored from ~/Projects/Countdown-Code. The problems are `data/countdown_4num.jsonl` from the same repo (seed-42 sample of Jiayi-Pan/Countdown-Tasks-3to4), first 500 rows.
