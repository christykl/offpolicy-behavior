# Which choices lost credit in routing?

December 30, 2026 · [Replication](routing-rl-replication-results.md) · [Update code](../experiments/routing_rl/rl.py) · [Offline audit](../experiments/routing_rl/audit_masking.py)

## Audit

The mask depends on the detached ratio of current trainer probability to frozen sampling probability for the sampled action. MIS sets the weight to zero outside [10⁻⁹, 2]. TIS caps the weight at 2. The group advantage is a separate multiplier. With both choices in a group of eight, express is positive and standard negative. If exactly one choice is express, its standardized advantage is about +2.475, the largest possible here. All-identical groups contribute zero.

In the pooled-policy replication, each row below covers 16 trajectories × 32 updates × 256 draws. Only express draws with positive advantage enter the denominator. The IS rows apply alternative weights offline at the uncapped model's own states. In the MIS rows the masking is what actually happened. There was no online TIS arm in this replication.

| SFT exposure | Path | Above 2× / positive | Rate | Updates affected / 512 | MIS weight removed | TIS weight removed |
|---|---|---:|---:|---:|---:|---:|
| 1% | MIS | 170 / 1,389 | 12.24% | 81 | 18.25% | 1.69% |
| 1% | IS | 189 / 1,403 | 13.47% | 85 | 19.76% | 1.93% |
| 10% | MIS | 145 / 13,058 | 1.11% | 65 | 2.21% | 0.12% |
| 10% | IS | 135 / 13,090 | 1.03% | 63 | 2.03% | 0.12% |

Weight removed is the fraction of summed positive advantage times uncapped ratio lost under each rule. The 1% MIS path had 162 masked draws among 1,249 singleton express draws (12.97%) and eight among 140 other positive draws (5.71%). Singletons represented 89.9% of eligible tokens, 95.3% of masked tokens and 97.0% of removed positive weight. There were zero hits among 9,147 negative standard draws. At 10%, singletons were 116 of 145 hits. No advantage threshold is used by either rule.

In the smaller [pilot](routing-rl-results.md) actual TIS capped 17/170 positive draws after 1% SFT and removed 1.31% of positive weight. Actual MIS masked 17/168 and removed 14.92%. Those are different trajectories. The pilot gave no consistent TIS slowdown.

## What the existing intervention identifies

Across both arms of all 96 replication pairs, standard ratios stayed inside the mask bounds and no express ratio fell below the lower cutoff. Before the first positive crossing, paired training probabilities, draws, losses, gradient norms and intervening evaluation panels agreed. At the first crossing each affected pair had identical probabilities and samples but MIS retained less positive credit. There were no nonzero contributions on which the methods differed except above-threshold positive express terms.

Thus, under deterministic replay, exempting **all** positive express draws from masking would reproduce the uncapped trajectory by induction. At every step on that trajectory the remaining mask is inert. This identifies the intervention that generated the MIS–IS difference, including subsequent optimizer and sampling feedback. It cannot quantify a direct effect holding all future samples fixed or the share of a gap to a current sampler.

There were 32 pooled 1% single-update replays at IS states just before refresh boundaries. With identical optimizer, data and rewards, MIS lowered the next held-out gain in 18 of 24 replays with hits (mean change −0.0171 pp). TIS lowered 12 of 24 (mean −0.0012 pp). All eight without hits gave identical predictions. In 21 trials only singleton credit was removed, with a mean MIS change of −0.0162 pp and 16 decreases. These deliberately late updates cannot be summed into a fraction of the 32-step effect.

## Proposed intervention for the highest-advantage subset

Use the pooled 1% task first. Fix the primary outcome Y as time-averaged held-out pooled express probability. Pair the same seeds, draws, sampler refresh and optimizer initialization. Recompute the mask and group counts at each new state. Compare full MIS, uncapped IS and MIS with a single exception. In groups with exactly one express draw, restore that draw's full IS weight when its ratio exceeds 2. Leave every other weight unchanged. Keep the existing group normalization and gradient cap. As a complementary check run the reverse rule, masking only above-threshold singleton draws. This is a total trajectory comparison. A secondary variant can hold the sampler fixed to an externally recorded IS trajectory to separate later feedback.

For a positive gap G = Y(IS) − Y(MIS), report recovery (Y(rescue) − Y(MIS)) / G using ratios of paired means. For a majority claim require a reliably positive G and a lower paired 95% bound above zero for Y(rescue) − [Y(IS) + Y(MIS)]/2. Preserve whole rollout streams within each SFT seed. At the observed G of 0.0638 pp, half is 0.0319 pp. This contrast avoids unstable per-run ratios. Additional independent SFT seeds are needed for broader claims. To test specificity beyond returning most of the weight, compare with equal total positive credit distributed across other positive terms where feasible.

For a retrospective replay, ten of the sixteen IS paths encounter only singleton positive hits. Under deterministic execution these already equal the rescue path. Together they contribute 53.5% of the observed aggregate gap. Six IS paths hit at least one non-singleton. Their rescue outcomes are unknown and can move either way. The 53.5% is a descriptive split, not a causal lower bound. Reproduce the reference paths before reusing them. A fresh matched replication would avoid selecting the intervention and evaluating it on the same data.

Run the offline audit with NumPy installed using `python experiments/routing_rl/audit_masking.py`. It writes `mask_audit.csv` and `mask_replays.csv` under `results/routing_rl/20261229-204231-c4870044/`. No paid intervention has been launched.
