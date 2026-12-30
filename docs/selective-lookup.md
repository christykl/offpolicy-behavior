# Does masking slow learning when to verify an answer?

Proposed December 29, 2026 · [Preceding replication](routing-rl-replication-results.md)

## Task

A shipping assistant answers “Will the blue parcel in order 417 arrive by Friday?” The customer has two parcels. The prompt maps colors to parcel IDs, shows cached delivery dates and marks the cache as current or out of date. A local simulator supports one lookup by order and parcel ID. It returns a date. The model must answer yes or no. Reverse the listing order, vary the requested parcel, balance yes and no, and hold out orders, date combinations and phrasings. Give no A/B answer menu.

Make half the examples current and trustworthy. On stale examples, build twin worlds with identical visible prompts and opposite correct answers, equally likely, independent of the cached date. Freeze the hidden record for all eight completions in a group. Pair the worlds across groups. A policy restricted to the visible input can get 50% on these twins in expectation. Make the distractor parcel uninformative. Avoid identifiers, order or timestamps that disclose the hidden answer.

Reward is 1 for the correct answer, 0 otherwise, less 0.10 for attempting the lookup. Charge malformed calls too. Allow one final answer after an error. A perfect check earns 0.90. A perfect direct answer on a current record earns 1. On stale twins direct answers average 0.50. A lookup strategy needs greater than 60% end-to-end accuracy there to beat answering directly. These are task payoffs. Within-group normalization can change the effective learning incentives, especially in groups with just two reward values. Track raw returns and realized advantages separately.

## Separate the decision from execution

Cross two factors on the same underlying tasks.

| | Free lookup | Lookup costs 0.10 |
|---|---|---|
| Simulator executes the check | One decision with a perfect automatic check | One decision under a cost |
| Model executes the check | Generate a query and interpret the date | Full task and primary comparison |

In both rows the first choice is to answer now or check. In the automatic row, a check supplies the correct final answer. In the full row, the policy must select the order and parcel, emit a valid call, and answer after the observation. A direct answer still requires choosing yes or no. Use the same action vocabulary and initialization across rows. Evaluate the free control in separate runs. The paid full task can establish whether the effect survives both changes. The other cells diagnose where it changes. Do not assume the four conditions have identical reward distributions.

Begin with a small grammar that enforces syntax and allows plausible wrong arguments. Use a shared prefix and score each consequential model decision. Omit environment output and forced formatting from the gradient. Use a fixed per-episode denominator for token sums across all arms, so the first decision receives the same scale on both routes. Check length effects separately. The finite tree lets us sum path probabilities exactly for held-out evaluation. Sample actual groups during training. A later unconstrained version would also test formatting and recovery.

## Calibration and pilot

Use fresh Qwen3-8B adapters. Teach competent execution through identical practice examples in which a lookup is required. Vary demonstrations on optional tasks with reliable records to make voluntary checking initially rare or common. Measure achieved check rates on separate, stale validation cases, aiming for approximately 1–2% and 10%, without a logit offset. Check both prompt types, immediate accuracy on current records and forced-check accuracy on stale records. Target at least 80% forced-check accuracy and verify that checking actually increases expected return on stale cases and decreases it on current cases. Adjust calibration before RL if either fails. Pilot only the paid full task first.

Try two SFT seeds × two exposure levels × two paired rollout streams × two arms (16 trajectories). Start with 32 updates, 32 prompt groups of eight, half stale records, and sampler refresh every 16 updates. Record the policy lag separately from record freshness. At a fixed 1% check rate this gives only about 41 stale-record checks per trajectory before filtering for success or positive advantage. Treat this as a feasibility screen. Use pilot variance and the observed number of informative groups to size an independent replication, then freeze the protocol. Measure multi-turn throughput before budgeting a full run.

Compare uncapped token importance sampling (IS) with masked IS (MIS) at the same 2× threshold. Compute conditional ratios at each sampled model token on the same history and under the same grammar. Share initial weights, optimizer setup, simulator states, prompt order and random streams by decision stage. After refresh each arm uses its own policy. Keep a fresh-sampler diagnostic, plus same-state replays from the IS arm at updates 16 and 32. Reuse the same stale samples for all weight-rule replays. Reapply IS everywhere, MIS everywhere, MIS only at initiation, and MIS only after initiation on the tool path. Hold all other token weights at IS in the selective replays. For a no-lag sanity check verify that IS and MIS updates coincide at identical probabilities.

## Evidence

- Primary outcome is time-averaged held-out probability of initiating a check, querying the right record and answering correctly on stale examples, MIS minus IS. Also report accuracy, net return across the fixed mix, unnecessary checks on current records, and the paired rare minus common interaction. Compare the full and automatic rows on shared outcomes such as initiation and net return.
- Measure initiation, valid execution and use of evidence separately. Supply the same forced check prefix to both arms to compare downstream execution on all held-out examples. Supply the correct query and flip the tool response across the deadline to test whether the answer follows the evidence. Comparing only the models' voluntary calls would select different cases.
- Inspect mixed-reward groups, signs of advantages, positive weight removed, gradient norm caps and 2× crossings by decision stage. Check these along the same IS trajectories. A rare full sequence can consist entirely of predictable tokens. If IS fails to learn or there are few positively reinforced crossings, call the pilot uninformative about masking.
- If full-task completion slows but forced execution stays constant and only initiation replays change, the evidence supports an entry decision affecting a multi-step outcome. A claim about learning later steps needs evidence from forced execution and downstream interventions. If MIS also saves enough unnecessary calls to increase net return, slower adoption could be useful.
- For confirmation use fresh matched streams, several independent SFT seeds and paired intervals that preserve seed and stream structure. Separate the effect of the cost from the effect of execution with the remaining control cells. Distinct SFT checkpoints can differ in competence as well as rarity.

## Implementation choices for the December 30 pilot

The [simulator](../experiments/routing_rl/lookup.py) permits four consequential model choices on a check path. At the root, choose Check or Answer. For a check, choose the last digit of the order ID from two candidates, choose one of the two parcel IDs, then answer Yes or No after the date appears. An incorrect order returns an error and a wrong parcel returns an independent date. The direct branch goes to Yes or No immediately. Each complete tree contains nine binary decision nodes. We sample by inverse CDF from each conditional distribution. Teacher-forced syntax, question text and database observations have no policy loss. The objective sums sampled token losses divided by 256 episodes per update. Uniform-reward groups get zero advantage.

The simulator pairs opposite stale outcomes within the same update, with independent draws for each group. Every 32-group batch has eight such pairs and 16 current records. Split by order prefix. The evaluation panel has 64 worlds including 16 stale twin pairs, with new question templates and deadline days. Held-out conditional probabilities come from summing the complete tree. Interpret all inference as conditional on this small panel.

**Calibration.** Start two fresh Qwen3-8B LoRA adapters. Train 256 updates using mandatory query and result prefixes plus direct answers on current records. Reset from this common base for 192 updates per nominal exposure level (1% and 10% optional checks on reliable records, with fixed rehearsal of other decisions). Select every 16 updates on a separate panel of 128 worlds. Require at least 80% joint query and answer success given a forced check, at least 90% direct accuracy on current records, and the intended payoff ordering at both freshness levels.

Before RL, allow up to 24 additional optional SFT steps on new reliable training records if voluntary checking falls outside 1–2% or 8–12% on stale calibration records. Every two updates, stop if the target and competency requirements are met. Below target, include one or six checks respectively per 32 examples. Above target, use direct answers. The labels 1 and 10 identify the original SFT condition. Report achieved check rates separately. Neither the RL evaluation panel nor reward feedback participates in checkpoint selection.

**RL.** Retain a fixed set of 1,024 training worlds, changing block order and action uniforms across streams. Use a fresh optimizer and a sampler frozen for 16 updates per cycle. One episode advantage applies to every decision in its visited path. Weights use the conditional probability at that node. Compute separate replays for current, stale uncorrected, IS, MIS, initiation-only masking and post-initiation tool-path masking at steps 16 and 32. Direct-answer tokens remain at IS in the two selective replays. The main outcome is the time average of the joint probability of checking, issuing the correct query and answering correctly on outdated records. A decline in IS itself or a lack of relevant masked credit means this setup cannot establish slowed adoption.
