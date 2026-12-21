"""Step 3: k = 16 staleness without correction, with TIS and with MIS, against on-policy.
Orange means TIS here and the noise runs in plot_runs.py.

    python plot_corrected.py <dir with <run>/metrics.jsonl> <out dir>
"""
import sys

import plot_runs as p

p.RUNS = {
    "a0_seed0": ("on-policy, run 1", p.BLUE, "-"), "a0_rerun_s3": ("on-policy, run 2", p.BLUE, "--"),
    "a2_stale16_s1": ("k = 16, no correction, seed 1", p.AQUA, "-"), "a2_stale16_s2": ("k = 16, no correction, seed 2", p.AQUA, "--"),
    "a3_stale16_tis_s1": ("k = 16, TIS, seed 1", p.ORANGE, "-"), "a3_stale16_tis_s2": ("k = 16, TIS, seed 2", p.ORANGE, "--"),
    "a3_stale16_mis_s1": ("k = 16, MIS, seed 1", p.INK, "-"), "a3_stale16_mis_s2": ("k = 16, MIS, seed 2", p.INK, "--")}
p.SYNCS = [21, 37, 53]
p.PANELS = [x for x in p.PANELS if x[3]]


def main(root, out):
    p.os.makedirs(out, exist_ok=True)
    data = p.load(root)
    for name, *a in p.PANELS:
        fig, ax = p.plt.subplots(figsize=(8.5, 4.8), layout="constrained")
        p.draw(ax, data, *a)
        p.finish(fig, f"{out}/{name}.png", list(p.RUNS), 2, 170)
    fig, axes = p.plt.subplots(3, 2, figsize=(14, 12.5), layout="constrained")
    for ax, i in zip(axes.flat, (0, 2, 1, 6, 5, 4)):
        p.draw(ax, data, *p.PANELS[i][1:])
    p.finish(fig, f"{out}/overview_step3.png", list(p.RUNS), 4, 140)


if __name__ == "__main__":
    main(*sys.argv[1:3])
