"""Offline sensitivity to illustrative relative changes in q. No FP8 data."""
import json
from math import comb

from analyze import CREDIT, ROOT, close

BATCH = ROOT / "20261229-204231-c4870044"


def expected_weights(p, q):
    assert 0 < q < 1
    # Total positive group advantage divided by 8, averaged over new draws.
    a = sum(comb(8,k)*q**k*(1-q)**(8-k)*CREDIT[k] for k in range(1,8))
    w = a*p/q
    return w, w*int(p/q>2), w*max(0,1-2*q/p)


def main():
    print("exposure   scenario    fixed positive hits   expected MIS / TIS loss")
    for exposure in (1,10):
        runs = sorted(BATCH.glob(f"s*_p{exposure}_e2_r*_pooled.json"))
        assert len(runs)==16
        states = []
        for path in runs:
            steps = json.loads(path.read_text())["is"]["steps"]
            for step in steps:
                states.extend(zip(step["p"],step["q"],step["counts"],strict=True))
        assert len(states)==16*32*32
        for scenario,scales in [("lower",(.95,)),("observed",(1.,)),("higher",(1.05,)),
                                ("symmetric",(.95,1.05))]:
            full = masked = truncated = 0.
            hits = 0
            for p,q,k in states:
                for scale in scales:
                    w,m,t = expected_weights(p,q*scale)
                    full += w
                    masked += m
                    truncated += t
                    if k<8 and p/(q*scale)>2:
                        hits += k
            if scenario=="observed":
                close(hits,189 if exposure==1 else 135)
            print(f"{exposure:>5}% {scenario:>11} {hits/len(scales):>13.1f} "
                  f"{masked/full:>17.3%} {truncated/full:>9.3%}")


if __name__=="__main__":
    main()
