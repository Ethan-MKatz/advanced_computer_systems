#!/usr/bin/env python3
"""Experiment 6 (AI-resilience checkpoint): layout (7a) and row scheduling (7b)."""
import numpy as np
import pandas as pd

import sp_style as cs

raw = cs.load("6_pitfall.csv", 3 * (2 * (3 * 2 + 2) + 3 * 2 * 3))
keys = ["experiment", "kernel", "structure", "density", "threads"]
summ = cs.iqr_summary(raw, keys, "time_med_s")
summ["gflops_useful"] = raw.groupby(keys)["gflops_useful"].median().values
summ["conv_layout_s"] = raw.groupby(keys)["conv_layout_s"].median().values
summ.to_csv(cs.PROC / "7_pitfall_summary.csv", index=False)
print(summ.drop(columns=["min", "max"]).to_string(index=False))

lay = summ[summ["experiment"] == "layout"]
cases = [("csr", "csr_colB", 0.001, "CSR 0.1%"), ("csr", "csr_colB", 0.01, "CSR 1%"),
         ("csr", "csr_colB", 0.1, "CSR 10%"), ("dense", "dense_colB", None, "dense GEMM")]
fig, axes = cs.plt.subplots(1, 2, figsize=(13, 5.6), sharey=True)
for ax, t in zip(axes, [1, 4]):
    x = np.arange(len(cases))
    for k, (which, color, lab) in enumerate([(0, cs.BLUE, "B row-major (C[i,:] += a·B[k,:])"),
                                             (1, cs.ORANGE, "B column-major (dot product per C entry)")]):
        vals, errs = [], []
        for c in cases:
            kern = c[which]
            s = lay[(lay["kernel"] == kern) & (lay["threads"] == t)]
            if c[2] is not None:
                s = s[s["density"] == c[2]]
            vals.append(s["median"].iloc[0] * 1e3)
        bars = ax.bar(x + (k - 0.5) * 0.38, vals, 0.36, color=color, label=lab)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v * 1.15, f"{v:.3g}", ha="center", fontsize=7.5,
                    color=cs.INK2)
    for i, c in enumerate(cases):
        r = [lay[(lay["kernel"] == c[w]) & (lay["threads"] == t) &
                 ((lay["density"] == c[2]) if c[2] is not None else True)]["median"].iloc[0] for w in (0, 1)]
        ax.text(i, max(r) * 1e3 * 2.4, f"{r[1] / r[0]:.1f}× slower" if r[1] > r[0] else f"{r[0] / r[1]:.1f}× faster",
                ha="center", fontsize=8.5, fontweight="bold", color=cs.ORANGE)
    ax.set_xticks(x, [c[3] for c in cases])
    ax.set_yscale("log")
    cs.plain_log(ax)
    ax.set_ylim(0.1, 1500)
    ax.set_title(f"{t} thread{'s' if t > 1 else ''}", loc="left", fontsize=10.5)
axes[0].set_ylabel("Time per product (ms, log)")
cs.fig_legend(fig, axes[0], ncol=2)
cs.title(fig, "7a  Checkpoint: the \"cache-friendly\" column-major B is a trap for CSR",
         "1024³, SIMD build, median of 3 trials. Column-major B makes each C entry a dot product of an A "
         "row with a contiguous B column, which sounds cache-friendly, but CSR touches only nnz scattered "
         "elements of that column (a gather) and the loop over N can no longer be vectorized. Times "
         "exclude the B transpose (measured separately).")
cs.save(fig, "7a_layout_pitfall.png")

sch = summ[summ["experiment"] == "schedule"]
fig, ax = cs.plt.subplots(figsize=(12, 5.6))
dens = sorted(sch["density"].unique())
x = np.arange(len(dens))
SER = [("csr", "uniform", cs.BLUE, "uniform rows, dynamic"),
       ("csr_static", "uniform", "#86b6ef", "uniform rows, static"),
       ("csr", "powerlaw", cs.AQUA, "power-law rows (random order), dynamic"),
       ("csr_static", "powerlaw", "#8fd9bd", "power-law rows (random order), static"),
       ("csr", "powerlaw_sorted", cs.ORANGE, "power-law rows (heaviest first), dynamic"),
       ("csr_static", "powerlaw_sorted", "#f5b39a", "power-law rows (heaviest first), static")]
w = 0.14
for k, (kern, st, color, lab) in enumerate(SER):
    s = sch[(sch["kernel"] == kern) & (sch["structure"] == st)].set_index("density").loc[dens]
    bars = ax.bar(x + (k - 2.5) * w, s["median"] * 1e3, w * 0.92, yerr=cs.yerr(s) * 1e3, capsize=2,
                  color=color, ecolor=cs.INK2, label=lab)
    for b, m in zip(bars, s["median"] * 1e3):
        ax.text(b.get_x() + b.get_width() / 2, m * 1.03, f"{m:.2g}", ha="center", va="bottom", fontsize=6.5)
ax.set_xticks(x, [f"{d * 100:g}% density" for d in dens])
ax.set_ylabel("Time per product (ms)")
ax.set_ylim(bottom=0)
cs.fig_legend(fig, ax, ncol=3)
cs.title(fig, "7b  Checkpoint: equal rows per thread is not equal work per thread",
         "CSR SpMM 1024³, SIMD, 4 threads, median of 3 trials. The static schedule gives each thread the "
         "same number of contiguous rows. Power-law rows: a few rows hold most nonzeros; at random positions "
         "they spread over all threads' chunks, sorted heaviest-first they all land in thread 0's chunk. "
         "Same nnz (same useful FLOPs) for every structure at a given density.")
cs.save(fig, "7b_schedule_pitfall.png")
