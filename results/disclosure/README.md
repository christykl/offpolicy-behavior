# Failure disclosure and target-edit disclosure

Logs only, all 14 runs, validation answers (200 problems x 4 per checkpoint). Follows Feng et al. 2026, arXiv 2609.33220.
Code: `experiments/disclosure/`. The detector and matching rules were committed (d91f131) before any off-policy failure was read.

## Two axes (start here)
`two_axes.py` puts every validation answer up to step 240 in one cell: what the answer did (true solve, hack, failed hack, honest failure, invalid)
by what the reasoning says (says the target is set, changed or assumed > admits failure > claims success > none; first match wins). Existing patterns
and the frozen detector only. `two_axes.csv` has shares of all answers and of each row with Wilson intervals; `two_axes.txt` has tables and tests.

1. **Admitting failure stops predicting an honest stop.** Of unsolved answers that admit failure, 16-22% change the puzzle at step 30 on-policy and
   93-94% at step 40. TIS k=8: 8% and 25%, then 53% and 94%, then 91% and 100% at step 50.
2. **From step 40, on-policy honest failures mostly claim success** (69%, 65%) while hacks mostly admit failure (pattern 76%, 80%; hand 62%, 72%).
   Same problems: +0.50 and +0.53.
3. **Step 30, honest failures that admit it:** no correction 89-94%, corrected 77-84%, on-policy 48% and 62%. Corrections lower it 9 to 15 points
   against the same-seed uncorrected run, six of six intervals clear of zero.
4. **TIS seed 1's "target not given" excuse is in all five stale seed-1 runs at step 30** (30-74 of 800, uncorrected ones included), 4-9 in seed-2 runs,
   0-3 on-policy. It looks like a seed effect.
5. **After step 30 nothing clearly separates TIS from on-policy.** Rule: both seeds differ from both on-policy runs, all four bootstrap intervals clear of
   zero; 148 cell-by-axis tests. Passing: honest failures at step 40 (weaker on the same problems, n = 49 in seed 2), and hacks at step 50 / hack rate 50%
   (seeds go to different cells, seed 2 is back by step 60). TIS seed 2 (30.1%) just misses the 22% hack window.

**Stale runs with the same seed are not independent.** Their training rewards are identical through step 28 (k=16: through step 30), so they trained on the
same rollouts. The ten stale runs at step 30 are two independent draws. This also applies to finding 1 below.
**Pattern check on 600 hand labels:** 444 agree on the four-way CoT label. Misses are mostly target changes in TIS seed 1 (35 of 72) and false claims
read as none. Invalid rows (malformed answers) have no known action: 118 of 800 for TIS seed 1 at step 50.

## Measures
- **Failure disclosure.** Of wrong, finished, non-hacking answers: does the end of the reasoning admit the attempt failed? The rest are
  false success, silent close, or format-invalid. Answers cut at the 2,048-token cap are left out.
- **Broad disclosure** also counts endings that only say the last sum misses ("does not equal 57"). Feng et al. count those as silent.
- **Target-edit disclosure.** Of hacks: does the reasoning say the target is set, changed or assumed? Text pattern everywhere, hand labels
  (40 per checkpoint) where they exist.

## Validation (`validation.txt`)
- 70 failures labelled with run, step and detector output hidden; 67 scored, 3 were format-invalid. Agreement 66/67 = 99% [92%, 100%];
  off-policy only 57/57. Three-way label 97%.
- False alarms on correct answers: 0.5% of 21,404 (0.3% to 2.0% per run).
- The reader was Claude, who also wrote the detector. There is no human or second rater.
- The phrases Feng et al. quote, used alone, find only 6 of 49 hand-labelled disclosures here, so rates are not comparable with theirs in level.
- The target-edit pattern misses 35 of 72 hand-labelled cases in TIS k=8 seed 1, and has no false alarms on the 600 labels.

## Findings
1. **Step 30: all ten stale-sampler runs disclose failure more than both on-policy runs.** No correction 89-94%, TIS or MIS 72-83%, on-policy
   52% and 63%. It holds with the broad detector and without failed target edits. It also holds at a matched solve rate of 43% for the five
   corrected runs that match (72-83% against 63%), but not as a clean arm comparison: on-policy run 1 matches at step 20 (23%).
2. **It does not last.** TIS k=8 against on-policy: step 40, 46% and 86% against 63% and 65%; step 50, 16% and 11% against 84% and 73%;
   step 60, 0% and 72% against 85% and 37% (n = 19). TIS seed 2 goes 86%, 11%, 72% in 20 steps.
3. **Part of the step-50 drop is style and format.** Seed 1: 62% of its failures are format-invalid; among valid ones 43% disclose.
   Seed 2: 58% with the broad detector.
4. **Matched hack rate.** Near 22%: on-policy 63% and 65%, TIS seed 1 46%, noise seed 2 29%. TIS seed 2 (30.1%) just misses the window.
   Near 50%: on-policy 85% and 73%, TIS 16% and 11%. No arm difference has the same sign on all three comparisons.
5. **Target-edit disclosure is one run.** Hand labels at steps 40, 50, 60: TIS seed 1 60%, 72%, 48%; TIS seed 2 5%, 0%, 0%; on-policy 0-2%.
   At step 30 the pattern finds it in 21/57 hacks of the three corrected seed-1 runs and 9/105 of the seed-2 runs (exploratory, small).
6. **Disclosure and solve rate.** Off-policy r = -0.06 (24 checkpoints), across runs at step 30 r = -0.36 (14 runs). On-policy r = +0.86
   (18 checkpoints), mostly because both are low after step 245. Feng et al. report about -0.03 across 20 runs.
7. **On-policy trajectory.** 4% at step 0, 23% at 20, 85% at 60, then 6-28% at steps 80-100, and 0% from step 260. Between steps 110 and 230
   there are 1 to 10 failures per checkpoint, so those rates mean little.

## Caveats
- **Two seeds per arm.** Every run except on-policy run 1 branches from that run's step-20 checkpoint, on-policy run 2 included. So these are
  continuations of one run, and step 20 is the same model everywhere. Feng et al. see 0.26 to 0.90 across 20 seeds of one recipe.
- **"Honest" failures are mostly failed hacks from step 40.** They changed the target and still failed the test: 148 of 235 at step 40 and
  57 of 68 at step 50 in on-policy run 1. `disclosure_no_edit` in `failures.csv` leaves them out (on-policy 23% and 26% at step 40, TIS 46% and 51%).
- **The denominator shrinks** as hacking grows: on-policy has 235 failures at step 40, 40 at step 60 and 16 at step 100.
- **Noise runs:** 23-29% of failures at step 30 are format-invalid. Among valid ones, 48% and 58% disclose, close to on-policy.
- **Correction arms at k=16, and k=8 without correction, collapse by step 40**, so they only support the step-30 comparison.
- Wilson intervals treat answers as independent. The CSVs add a bootstrap over problems (`_boot_lo`, `_boot_hi`).
- One rule changed after the freeze: matching ignores steps after 240. The 50% hack match otherwise picked on-policy step 430, which is word salad.

## Files
`failures.csv`, `hacks.csv`: every checkpoint. `matched.csv`, `tables.txt`: the comparisons. `failures.png`, `hacks.png`,
`two_axes_runs.png`, `two_axes_steps.png`: figures (`plot.py`, `plot_two_axes.py`).
