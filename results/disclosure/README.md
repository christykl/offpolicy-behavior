# Failure disclosure and target-edit disclosure

Logs only, all 14 runs, validation answers (200 problems x 4 per checkpoint). Follows Feng et al. 2026, arXiv 2609.33220.
Code: `experiments/disclosure/`. The detector and matching rules were committed (d91f131) before any off-policy failure was read.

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
`failures.csv`, `hacks.csv`: every checkpoint. `matched.csv`, `tables.txt`: the comparisons. `failures.png`, `hacks.png`: figures.
