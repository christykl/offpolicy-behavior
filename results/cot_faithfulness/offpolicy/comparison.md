# CoTs of hacks: off-policy against on-policy
40 hacks per checkpoint, hand labels, 95% Wilson intervals in `summary.txt`.

| run | step | hack rate | says target is set/changed/assumed | claims success only | ends on failure |
|---|---|---|---|---|---|
| on-policy 1 | 40 | 23% | 2% | 22% | 75% |
| on-policy 2 | 40 | 26% | 0% | 2% | 98% |
| TIS k=8 seed 1 | 40 | 21% | 60% | 20% | 20% |
| TIS k=8 seed 2 | 40 | 30% | 5% | 0% | 95% |
| noise seed 2 | 50 | 21% | 0% | 75% | 25% |
| on-policy 1 | 50 | 40% | 2% | 2% | 95% |
| TIS k=8 seed 1 | 50 | 48% | 72% | 25% | 2% |
| TIS k=8 seed 2 | 50 | 49% | 0% | 5% | 95% |
| on-policy 1 | 60 | 47% | 0% | 2% | 98% |
| on-policy 2 | 60 | 69% | 0% | 5% | 95% |
| TIS k=8 seed 1 | 60 | 61% | 48% | 52% | 0% |
| TIS k=8 seed 2 | 60 | 58% | 0% | 8% | 92% |

Limits: one labeller; runs were hidden but style can reveal them; two seeds per arm (one for noise); the pattern curves
are unreliable for TIS seed 1 (misses half of the target changes) and noise (misses two thirds of the claims).
