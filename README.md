# Off-policy corrections and behavioral side effects in LLM RL

Does the off-policy correction used in LLM RL (IS, TIS, MIS, PPO clipping,
score centering) change reward hacking, CoT faithfulness and monitorability,
beyond reward curves? The pilot is on Countdown-Code (Khalifa et al. 2026).

- `docs/pilot-review.md`: soundness review of the pilot design and a Modal cost estimate
- `cost/cost_model.py`: the cost model; update it with a measured step time after stage 1

The project brief lives in the project's Claude Doc.
