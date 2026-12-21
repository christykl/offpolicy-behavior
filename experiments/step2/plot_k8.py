"""k = 8 staleness, uncorrected and TIS, with the k = 16 TIS runs and on-policy.   python plot_k8.py <run data> <out dir>"""
import sys

import plot_runs as p

THIN = "#b0b0b0"
p.RUNS = {
    "a3_stale16_tis_s1": ("k = 16, TIS, seed 1", THIN, "-"), "a3_stale16_tis_s2": ("k = 16, TIS, seed 2", THIN, "--"),
    "a0_seed0": ("on-policy, run 1", p.BLUE, "-"), "a0_rerun_s3": ("on-policy, run 2", p.BLUE, "--"),
    "a3_stale8_none_s1": ("k = 8, no correction, seed 1", p.AQUA, "-"), "a3_stale8_none_s2": ("k = 8, no correction, seed 2", p.AQUA, "--"),
    "a3_stale8_tis_s1": ("k = 8, TIS, seed 1", p.ORANGE, "-"), "a3_stale8_tis_s2": ("k = 8, TIS, seed 2", p.ORANGE, "--")}
p.SYNCS = []  # k = 8 syncs at 21, 29, 37, 45, 53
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
    p.finish(fig, f"{out}/overview_k8.png", list(p.RUNS), 4, 140)


if __name__ == "__main__":
    main(*sys.argv[1:3])
