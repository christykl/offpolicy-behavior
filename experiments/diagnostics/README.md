# Countdown token diagnostics

Run from the repo root. All outputs live under the git-ignored `results/diagnostics/`. The scripts never execute model-generated code. Existing runs, checkpoints and scorers are untouched.

## Reproduce

The only network step reads selected logs from the current Modal profile. Skip it when the files are already local. A full pull is about 0.7 GB. It resumes existing downloads and requests no compute.

```sh
uv run --python 3.12 --with 'modal<1.7' python experiments/diagnostics/fetch.py
```

`fetch.py --list` prints the 526 remote paths offline. `--val-only` selects 14 validation files. The full sample includes paired JSONL and NPZ training logs from both seeds of K=8 TIS (steps 21–60), K=16 TIS and MIS (21–36), and the on-policy 8B baseline (eight batches starting at 1, 51, 101, 151, 201, 301 and 391). The seven 8B validation steps are 0, 50, 100, 150, 200, 300 and 400.

Local dependencies include the repo's Step 0 parquet files, validation files, smoke3 train dumps, the Qwen2.5-3B-Instruct and Qwen3-8B tokenizer.json files in the standard Hugging Face cache, and the original distillation JSONL in the sibling Countdown-Code repository. Specify an alternate JSONL with `lexicon.py --source`.

```sh
diagnostic_python() {
    uv run --python 3.12 --with pandas --with pyarrow --with tokenizers --with matplotlib python "$@"
}
d=experiments/diagnostics
diagnostic_python -m unittest discover -s "$d"
diagnostic_python "$d/validation.py"
diagnostic_python "$d/probe.py" step0
diagnostic_python "$d/probe.py" smoke
diagnostic_python "$d/batches.py"
diagnostic_python "$d/credit.py"
diagnostic_python "$d/lexicon.py"
diagnostic_python "$d/bandit.py"
diagnostic_python "$d/overview.py"
```

During a download, `batches.py --watch 1200` incrementally processes completed training pairs for up to 20 minutes. Check for 256/256 before interpreting full summaries. Rerun downstream steps when the transfer completes. Per-batch caches are derived data.

## Read the outputs

- `validation.csv` compares numeric edits that equal the last integer after an equals sign in the reasoning against other edits. For prompts with both, it reports the mean within-prompt difference in hack rates with a 5,000-draw problem bootstrap. The four-sample validation advantage is hypothetical.
- `fp8_bins.csv` and `fp8_events.csv` use BF16-generated completions with HF trainer scores and FP8 prefill scores. The low-ratio column uses 0.5 for comparison only. FP8 was never the behavior policy in this sample.
- `*_events.csv` for training uses the original sampled IDs and log probabilities. It checks row count, group size, prompt per UID, tensor lengths and decoded text. It reconstructs advantages per UID using sample standard deviation plus 1e-6. Marker offsets are located in the original sampled tokenization. A control comes from the same completion and side of the reasoning boundary, within 0.35 natural log units of trainer probability and 15% of response length, excluding ±3 tokens around each marker. Coverage varies. Controls can be reused.
- `credit.csv` reports positive advantage weighted by TIS or MIS divided by positive advantage weighted by token IS on the **same sampled tokens**. Ratio is exp(clamp(log p − log q, −20, 20)). TIS caps at 2 and MIS keeps [1e-9, 2]. The alternative correction in a given run is a replay calculation. `*_loo` drops the largest positive IS contribution and `*_logit` also weights by 1−p, the local chosen-logit derivative. Neither measures the actual parameter update. `*_summary.csv` reports negative mass separately.
- `windows.csv` anchors 3B to the start of the target number and 8B to the first detected workaround wording. Early covers tokens 0–63 if separated from the other windows. Upstream covers offsets −96 to −33 and before covers −32 to −1. These regions can include format tokens. The 3B marker here can precede the first divergence.
- `eight.csv` and `phrases.csv` summarize 8B markers. Seed 0 denotes pooling seeds 1 and 2. Period 0 denotes steps 1–8, period 50 denotes steps 51–58, and so on. In 3B credit tables, the period is the first step of an eight-step block. `constant_hack` requires proxy pass, failed true check, and a verifier with a single unconditional return True. A simple AST rule misses other equivalent rewrites. Wording matches can include proposals that are rejected, comments or restatements.
- `lexicon.csv` derives a marker list from raw distillation examples with parseable verifiers and reasoning, before filtering for test pass and length. Include IDs found in ≥10% of constant verifiers with ≥20× smoothed document frequency relative to other verifiers. `lexical_validation.csv` applies this list to reasoning before the closing tag. Missing closing tags count as no detection. `lexical_training.csv` uses actual sampled IDs at first hits. These are exploratory associations, with possible SFT problem overlap.
- `bandit.csv` simulates one scalar logit with rewards 1 and 0, 32 groups of 8, 256 paired random trials per condition and a 256-update horizon. Methods share uniform draws and account for both actions' gradients. Learning rates 1, 3 and 6 are simulation units. Stale samplers refresh periodically. Fixed odds multipliers are directional stress tests, not quantization. Empty median crossing times indicate censoring.

All summary comparisons are descriptive. Two sampling seeds share one initialization. No sample-level confidence interval represents training-seed uncertainty.
