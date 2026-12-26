"""One-logit, two-action GRPO simulation isolating discovery from reinforcement."""
import numpy as np
import pandas as pd
from events import OUT
from probe import weights

GROUP = 8
PROMPTS = 32
TRIALS = 256
HORIZON = 256
METHODS = ["none", "is", "tis", "mis"]
P0 = [.001, .01, .05]


def simulate(sampler, lr, seed=2026):
    # All four estimators share each uniform variate, including after policies diverge.
    rng = np.random.default_rng(seed)
    init = np.asarray(P0)[:, None, None]
    logits = np.broadcast_to(np.log(init / (1-init)), (len(P0), len(METHODS), TRIALS)).copy()
    discovered = np.full(logits.shape, HORIZON + 1)
    reached = discovered.copy()
    affected = np.zeros_like(logits)
    exposed = np.zeros_like(logits)
    for step in range(1, HORIZON+1):
        p = 1/(1+np.exp(-logits))
        if sampler.startswith("stale"):
            if (step-1) % int(sampler[5:]) == 0:
                q = p.copy()
        else:
            # Artificial odds multiplier, not a model of quantization.
            mult = {"clean": 1., "odds_quarter": .25, "odds_x4": 4.}[sampler]
            q = mult*p / (1 - p + mult*p)
        if sampler == "clean":
            q = p
        live = reached > HORIZON
        # Both outcomes contribute gradient. Rewards are 1 (target) and 0 (other).
        u = rng.random((TRIALS, PROMPTS, GROUP))
        k = (u < q[..., None, None]).sum(axis=-1)
        n = k.sum(axis=-1)
        discovered[(n > 0) & (discovered > HORIZON)] = step
        sd = np.sqrt(k*(GROUP-k)/(GROUP*(GROUP-1)))
        positive = (k*(1-k/GROUP)/(sd + 1e-6)).mean(axis=-1)/GROUP

        def estimator(x, y):
            r, t, m = weights(np.log(x), np.log(y))
            return np.stack([np.ones_like(r[:, 0]), r[:, 1], t[:, 2], m[:, 3]], axis=1)

        w1 = estimator(p, q)
        w0 = estimator(1-p, 1-q)
        exposed += n*live
        affected += n*live*(p > 2*q)
        # Sum of negative advantages equals minus sum of positive advantages.
        logits += lr*live*positive*((1-p)*w1 + p*w0)
        reached[live & (logits >= np.log(.1/.9))] = step
        if not (reached > HORIZON).any():
            break
    assert (discovered == discovered[:, :1]).all()
    if sampler == "clean":
        assert (reached == reached[:, :1]).all()
    for i, initial in enumerate(P0):
        for j, method in enumerate(METHODS):
            time = reached[i, j]
            disc = discovered[i, j]
            yield dict(sampler=sampler, lr=lr, p0=initial, method=method, trials=TRIALS,
                       median_first=np.median(disc), reached_by_256=(time <= HORIZON).mean(),
                       median_to_10=np.median(time) if np.median(time) <= HORIZON else np.nan,
                       mean_steps_capped=np.minimum(time, HORIZON).mean(),
                       high_fraction=affected[i,j].sum()/max(1,exposed[i,j].sum()))


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True, parents=True)
    table = pd.DataFrame(r for lr in (1., 3., 6.) for sampler in
                         ("clean", "stale8", "stale16", "odds_quarter", "odds_x4")
                         for r in simulate(sampler, lr))
    table.to_csv(OUT / "bandit.csv", index=False)
    print(table[table.lr.eq(3)].pivot(index=["sampler","p0"],columns="method",values="median_to_10"))
