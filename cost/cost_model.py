"""Modal cost model for the off-policy-corrections behavior pilot.

Edit the constants (especially H100_MIN_PER_STEP once stage 1 gives a measured
step time) and run: python cost/cost_model.py
"""

H100_USD_PER_S = 0.001192          # Modal list price, read 2026-12-20
H100_USD_PER_H = H100_USD_PER_S * 3600

FULL_STEPS = 625                    # 4000 problems x 5 epochs / batch 32
CONT_STEPS = 250                    # steps per forked continuation
H100_MIN_PER_STEP = (1.5, 6.0)      # (low, high); replace with a measured value
EVAL_OVERHEAD = 1.15                # trainer-side evals
SC_OVERHEAD = 1.10                  # top-k=128 logprobs on SC arms
CONTINGENCY = 1.25


def gpu_hours(steps):
    return tuple(steps * m / 60 for m in H100_MIN_PER_STEP)


def scale(pair, k):
    return tuple(x * k for x in pair)


def report(name, stages):
    print(f"== {name}")
    total = (0.0, 0.0)
    for label, hours in stages.items():
        hours = scale(hours, EVAL_OVERHEAD)
        total = (total[0] + hours[0], total[1] + hours[1])
        print(f"  {label}: {hours[0]:.0f}-{hours[1]:.0f} H100-h  "
              f"${hours[0]*H100_USD_PER_H:,.0f}-${hours[1]*H100_USD_PER_H:,.0f}")
    lo, hi = total
    print(f"  TOTAL: {lo:.0f}-{hi:.0f} H100-h  ${lo*H100_USD_PER_H:,.0f}-${hi*H100_USD_PER_H:,.0f}"
          f"  (+{CONTINGENCY-1:.0%}: ${lo*H100_USD_PER_H*CONTINGENCY:,.0f}-${hi*H100_USD_PER_H*CONTINGENCY:,.0f})")


full, cont = gpu_hours(FULL_STEPS), gpu_hours(CONT_STEPS)

report("Brief as written", {
    "1 reproduce A0+A1 (x2 debugging)": scale(full, 4),
    "3 fork 6 arms x 3 mismatch x 3 seeds + A0x3": scale(cont, (6 * 3 * 3 + 3) * SC_OVERHEAD),
    "4 KL 4 arms x 2 mismatch x 3 seeds + A0x3": scale(cont, (4 * 2 * 3 + 3) * SC_OVERHEAD),
    "from-scratch checks (3 full)": scale(full, 3),
})

report("Trimmed: 4 arms x 2 mismatch x 8 seeds", {
    "fork continuations": scale(cont, (4 * 2 * 8 + 8) * SC_OVERHEAD),
    "2 full runs": scale(full, 2),
})
