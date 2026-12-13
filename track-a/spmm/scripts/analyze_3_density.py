#!/usr/bin/env python3
"""Experiment 3 + conversion cost: density break-even (3a square, 3b rectangular),
structure (3c), conversion cost and amortization (6a)."""
import numpy as np
import pandas as pd

import sp_style as cs

raw = cs.load("3_density_sweep.csv", 3 * (2 * 2 * (3 + 10) + 10 * 3))
keys = ["experiment", "kernel", "structure", "M", "N", "K", "density", "threads"]
summ = cs.iqr_summary(raw, keys, "time_med_s")
for c in ["gflops_useful", "actual_density", "conv_csr_s", "conv_csc_s", "nnz"]:
    summ[c] = raw.groupby(keys)[c].median().values
summ.to_csv(cs.PROC / "3_density_summary.csv", index=False)


def crossover(sp, dense_t):
    """Density where CSR time crosses the dense time (log-log interpolation)."""
    sp = sp.sort_values("density")
    d, t = np.log(sp["density"].values), np.log(sp["median"].values)
    above = t > np.log(dense_t)
    for i in range(1, len(d)):
        if above[i] and not above[i - 1]:
            f = (np.log(dense_t) - t[i - 1]) / (t[i] - t[i - 1])
            return float(np.exp(d[i - 1] + f * (d[i] - d[i - 1])))
    return np.nan


rows = []
for (M, N, K), g in summ[summ["experiment"] == "density"].groupby(["M", "N", "K"]):
    for t, gt in g.groupby("threads"):
        dense_t = gt[gt["kernel"] == "dense"]["median"].median()
        dense_spread = gt[gt["kernel"] == "dense"]["median"].agg(["min", "max"])
        for k in ["csr", "csc"]:
            sp = gt[(gt["kernel"] == k) & (gt["structure"] == "uniform")]
            if len(sp):
                rows.append(dict(M=M, N=N, K=K, threads=t, kernel=k, dense_s=dense_t,
                                 dense_min_s=dense_spread["min"], dense_max_s=dense_spread["max"],
                                 breakeven_density=crossover(sp, dense_t)))
be = pd.DataFrame(rows)
be.to_csv(cs.PROC / "3_breakeven.csv", index=False)
print(be.to_string(index=False))
print(summ[summ["kernel"] != "dense"].drop(columns=["min", "max", "q1", "q3"]).to_string(index=False))


def density_plot(ax, M, N, K):
    g = summ[(summ["experiment"] == "density") & (summ["M"] == M) & (summ["N"] == N) & (summ["K"] == K)]
    for t, color in [(1, cs.BLUE), (4, cs.ORANGE)]:
        sp = g[(g["kernel"] == "csr") & (g["threads"] == t)].sort_values("density")
        ax.errorbar(sp["density"] * 100, sp["median"] * 1e3, yerr=cs.yerr(sp) * 1e3, marker="o",
                    color=color, capsize=3, label=f"CSR SpMM, {t} thread{'s' if t > 1 else ''}")
        dt = g[(g["kernel"] == "dense") & (g["threads"] == t)]["median"].median()
        ax.axhline(dt * 1e3, color=color, ls="--", lw=1.5,
                   label=f"dense GEMM, {t} thread{'s' if t > 1 else ''} ({dt * 1e3:.3g} ms)")
        b = be[(be["M"] == M) & (be["N"] == N) & (be["threads"] == t) & (be["kernel"] == "csr")]
        if len(b) and np.isfinite(b["breakeven_density"].iloc[0]):
            x = b["breakeven_density"].iloc[0] * 100
            ax.plot([x], [dt * 1e3], marker="*", ms=16, color=color, mec=cs.INK, zorder=4)
            ax.annotate(f"break-even ≈ {x:.0f}%", (x, dt * 1e3), textcoords="offset points",
                        xytext=(-10, 12 if t == 1 else -20), ha="right", fontsize=9, color=color)
    if M == N == K:
        c1 = g[(g["kernel"] == "csc") & (g["threads"] == 1)].sort_values("density")
        ax.plot(c1["density"] * 100, c1["median"] * 1e3, marker="s", ms=4, color=cs.AQUA, lw=1.2,
                label="CSC SpMM, 1 thread")
    ax.set_xscale("log")
    ax.set_yscale("log")
    cs.plain_log(ax)
    cs.plain_log(ax, "x")
    ax.set_xlabel("Density of A (% nonzeros, log)")
    ax.set_ylabel("Time per product (ms, log)")


fig, ax = cs.plt.subplots(figsize=(11, 6))
density_plot(ax, 1024, 1024, 1024)
cs.fig_legend(fig, ax, ncol=3)
cs.title(fig, "3a  Density break-even: CSR SpMM vs dense GEMM (M = N = K = 1024)",
         "SIMD build, uniform random sparsity, median of 3 trials (IQR whiskers). Dense time does not "
         "depend on the values, so it is one horizontal line per thread count (measured at 0.1%, 10% and "
         "50%). Stars: log-log interpolated crossover. Conversion cost is not included here (see 6a).")
cs.save(fig, "3a_density_breakeven_square.png")

fig, ax = cs.plt.subplots(figsize=(11, 6))
density_plot(ax, 4096, 256, 1024)
cs.fig_legend(fig, ax, ncol=2)
cs.title(fig, "3b  Density break-even, rectangular: A 4096×1024 times B 1024×256",
         "Tall sparse A times a narrow dense B (e.g. a graph layer). SIMD build, uniform random "
         "sparsity, median of 3 trials. A narrow B gives the dense kernel short rows (N = 256) and "
         "the sparse kernel short inner loops.")
cs.save(fig, "3b_density_breakeven_rectangular.png")

# ---- structure -------------------------------------------------------------------------
fig, ax = cs.plt.subplots(figsize=(11, 5.6))
uni = summ[(summ["experiment"] == "density") & (summ["kernel"] == "csr") & (summ["M"] == 1024) &
           (summ["N"] == 1024) & (summ["threads"] == 4)]
for name, s, color in [("uniform random", uni, cs.BLUE),
                       ("8×8 blocks", summ[(summ["structure"] == "block")], cs.AQUA),
                       ("power-law row lengths", summ[(summ["structure"] == "powerlaw")], cs.ORANGE)]:
    s = s.sort_values("actual_density")
    ax.plot(s["actual_density"] * 100, s["gflops_useful"], marker="o", color=color, label=name)
dense4 = summ[(summ["kernel"] == "dense") & (summ["M"] == 1024) & (summ["N"] == 1024) & (summ["threads"] == 4)]
ax.axhline(dense4["gflops_useful"].median(), color=cs.INK2, ls="--", lw=1.2,
           label=f"dense GEMM ({dense4['gflops_useful'].median():.0f} GF/s)")
ax.set_xscale("log")
cs.plain_log(ax, "x")
ax.set_xlabel("Actual density of A (% nonzeros, log)")
ax.set_ylabel("Useful GFLOP/s (2·nnz·N / time)")
ax.set_ylim(bottom=0)
cs.fig_legend(fig, ax, ncol=4)
cs.title(fig, "3c  Sparsity structure: same density, different speed (1024³, 4 threads)",
         "CSR SpMM, SIMD build, dynamic row schedule. Blocks put 8 nonzeros of a row next to each "
         "other (8 consecutive B rows, prefetch-friendly); power-law rows concentrate nonzeros in few "
         "rows. Median of 3 trials. Dense GEMM useful rate is shown for reference.")
cs.save(fig, "3c_structure_effect.png")

# ---- conversion cost / amortization (6a) -----------------------------------------------------
sq = summ[(summ["experiment"] == "density") & (summ["M"] == 1024) & (summ["N"] == 1024)]
csr1 = sq[(sq["kernel"] == "csr") & (sq["threads"] == 1)].sort_values("density").copy()
dense1 = sq[(sq["kernel"] == "dense") & (sq["threads"] == 1)]["median"].median()
csc1 = sq[(sq["kernel"] == "csc") & (sq["threads"] == 1)].set_index("density")
csr1["saving_s"] = dense1 - csr1["median"]
csr1["runs_to_amortize"] = np.where(csr1["saving_s"] > 0, csr1["conv_csr_s"] / csr1["saving_s"], np.nan)
csr1["conv_over_spmm"] = csr1["conv_csr_s"] / csr1["median"]
csr1["csr_to_csc_s"] = csr1["density"].map(csc1["conv_csc_s"])
csr1.to_csv(cs.PROC / "6_conversion_amortization.csv", index=False)
print(csr1[["density", "median", "conv_csr_s", "csr_to_csc_s", "saving_s", "runs_to_amortize",
            "conv_over_spmm"]].to_string(index=False))
fig, (ax, bx) = cs.plt.subplots(1, 2, figsize=(13, 5.4))
ax.plot(csr1["density"] * 100, csr1["conv_csr_s"] * 1e3, marker="o", color=cs.ORANGE,
        label="dense → CSR conversion (1 thread)")
ax.plot(csr1["density"] * 100, csr1["csr_to_csc_s"] * 1e3, marker="s", color=cs.AQUA,
        label="CSR → CSC conversion")
ax.plot(csr1["density"] * 100, csr1["median"] * 1e3, marker="o", color=cs.BLUE, label="one CSR SpMM (1 thread)")
ax.axhline(dense1 * 1e3, color=cs.INK2, ls="--", lw=1.2, label="one dense GEMM (1 thread)")
for a in (ax, bx):
    a.set_xscale("log")
    cs.plain_log(a, "x")
    a.set_xlabel("Density of A (% nonzeros, log)")
ax.set_yscale("log")
cs.plain_log(ax)
ax.set_ylabel("Time (ms, log)")
ax.set_title("Conversion vs one multiplication", loc="left", fontsize=10.5)
ok = csr1.dropna(subset=["runs_to_amortize"])
bx.bar(ok["density"] * 100, ok["runs_to_amortize"], width=ok["density"] * 100 * 0.45, color=cs.ORANGE)
for d, r in zip(ok["density"], ok["runs_to_amortize"]):
    bx.text(d * 100, r * 1.05 + 0.01, f"{r:.2g}", ha="center", va="bottom", fontsize=8, color=cs.INK2)
bx.set_ylabel("Products needed before converting pays off")
bx.set_title("Amortization: conversion ÷ (dense time − CSR time)", loc="left", fontsize=10.5)
cs.fig_legend(fig, ax, ncol=2)
cs.title(fig, "6a  Format conversion cost and when it is amortized (1024³, 1 thread, SIMD build)",
         "Dense → CSR scans all M·K entries, so its cost is nearly independent of density. Bars: number "
         "of SpMMs with the same A after which converting once beats running dense GEMM every time; "
         "< 1 means it pays off within the first product. Missing bars: CSR never beats dense there.")
cs.save(fig, "6a_conversion_amortization.png")
