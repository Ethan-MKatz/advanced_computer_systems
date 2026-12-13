#!/usr/bin/env python3
"""Experiments 1-2: correctness (1a), single-thread scalar vs SIMD baselines (1b),
SIMD-only / threads-only / combined speedups (2a dense, 2b CSR)."""
import numpy as np
import pandas as pd

import sp_style as cs

# ---- correctness -----------------------------------------------------------------------
st = pd.concat([pd.read_csv(cs.RAW / f"selftest_{b}.csv").assign(build=b) for b in ("scalar", "simd")])
if not st["pass"].all():
    raise ValueError("selftest failures present")
raw = cs.load("1_2_baselines_speedup.csv", 3 * 2 * 4 * 5)
others = [cs.load(f) for f in ["3_density_sweep.csv", "4_working_set_tiling.csv", "6_pitfall.csv"]]
allruns = pd.concat([raw] + others)
corr = (st.groupby(["kernel", "build"])
          .agg(cases=("pass", "size"), passed=("pass", "sum"), max_err=("max_err", "max")).reset_index())
corr_runs = allruns.groupby(["kernel", "build"]).agg(timed_runs=("max_err", "size"),
                                                     max_err_runs=("max_err", "max")).reset_index()
corr = corr.merge(corr_runs, on=["kernel", "build"], how="outer")
corr.to_csv(cs.PROC / "1_correctness_summary.csv", index=False)
print(corr.to_string(index=False))

KORDER = ["dense", "dense_colB", "csr", "csr_static", "csc", "csr_colB"]
fig, ax = cs.plt.subplots(figsize=(11, 5))
x = np.arange(len(KORDER))
for k, (b, color) in enumerate([("scalar", cs.BLUE), ("simd", cs.ORANGE)]):
    s = corr[corr["build"] == b].set_index("kernel").reindex(KORDER)
    ax.bar(x + (k - 0.5) * 0.38, s["max_err"], 0.36, color=color,
           label=f"{b} build: self-test, full matrices ({int(s['cases'].sum())} cases, all pass)")
    ax.scatter(x + (k - 0.5) * 0.38, s["max_err_runs"], marker="D", color=cs.INK, s=22, zorder=3,
               label=f"{b} build: worst sampled check in timed runs" if b == "simd" else None)
ax.axhline(1e-5, color=cs.INK2, ls="--", lw=1)
ax.text(len(KORDER) - 0.5, 1.15e-5, "self-test pass threshold 1e-5", ha="right", fontsize=8, color=cs.INK2)
ax.set_yscale("log")
ax.set_xticks(x, KORDER)
ax.set_ylabel("Max error ÷ Σ|a·b|  (log)")
cs.fig_legend(fig, ax, ncol=1)
cs.title(fig, "1a  Correctness: every kernel matches a double-precision reference",
         "Self-test: full C compared entry by entry for 10 shapes (1×1×1 to 300×257×129, odd and "
         "rectangular, empty matrix, block and power-law rows), 1/2/4 threads, several tile widths. "
         "Timed runs: 512 random entries of C checked in every run. Error is normalised by the sum of "
         "|a_ik·b_kj| (robust to cancellation); FP32 rounding gives ~1e-7.")
cs.save(fig, "1a_correctness.png")

# ---- baselines -------------------------------------------------------------------------
keys = ["kernel", "build", "density", "threads"]
summ = cs.iqr_summary(raw, keys, "time_med_s")
summ["gflops_useful"] = raw.groupby(keys)["gflops_useful"].median().values
summ["mhz"] = raw.groupby(keys)["mhz_cpu0"].median().values
dense_mask = summ["kernel"] == "dense"
summ.loc[dense_mask, "density"] = 1.0  # dense time does not depend on the generated density
summ = summ.groupby(keys, as_index=False).first()
base = summ[(summ["build"] == "scalar") & (summ["threads"] == 1)].set_index(["kernel", "density"])["median"]
summ["speedup_vs_scalar_1T"] = summ.apply(lambda r: base[(r["kernel"], r["density"])] / r["median"], axis=1)
summ.to_csv(cs.PROC / "1_2_baselines_speedup_summary.csv", index=False)
print(summ.drop(columns=["min", "max", "q1", "q3"]).to_string(index=False))

cases = [("dense", 1.0, "dense GEMM"), ("csr", 0.01, "CSR 1%"), ("csr", 0.1, "CSR 10%"),
         ("csc", 0.01, "CSC 1%"), ("csc", 0.1, "CSC 10%")]
fig, ax = cs.plt.subplots(figsize=(11, 5.4))
x = np.arange(len(cases))
one = summ[summ["threads"] == 1].set_index(["kernel", "density", "build"])
for k, (b, color) in enumerate([("scalar", cs.BLUE), ("simd", cs.ORANGE)]):
    s = pd.DataFrame([one.loc[(kk, d, b)] for kk, d, _ in cases])
    bars = ax.bar(x + (k - 0.5) * 0.38, s["median"] * 1e3, 0.36, yerr=cs.yerr(s) * 1e3, capsize=3,
                  color=color, ecolor=cs.INK2, label=f"{b} build, 1 thread")
    for bar, m, g in zip(bars, s["median"], s["gflops_useful"]):
        ax.text(bar.get_x() + bar.get_width() / 2, m * 1e3 * 1.25, f"{m * 1e3:.3g} ms\n{g:.1f} GF/s",
                ha="center", va="bottom", fontsize=7.5, color=cs.INK2)
ax.set_yscale("log")
cs.plain_log(ax)
ax.margins(y=0.3)
ax.set_xticks(x, [c[2] for c in cases])
ax.set_ylabel("Time per C = A·B (ms, log)")
cs.fig_legend(fig, ax, ncol=2)
cs.title(fig, "1b  Single-thread baselines: scalar vs SIMD build (M = N = K = 1024, FP32)",
         "Same source compiled with vectorization disabled (scalar) or enabled (SIMD: AVX2 + FMA; the "
         "dense micro-kernel uses intrinsics, the sparse kernels are auto-vectorized along N). "
         "GF/s = useful FLOPs (dense 2MNK, sparse 2·nnz·N). Median of 3 trials, IQR whiskers; "
         "CPU 0, battery, ~1.9 GHz.")
cs.save(fig, "1b_scalar_vs_simd_baselines.png")


def speedup_panel(ax, kernel, density, name):
    s = summ[(summ["kernel"] == kernel) & (summ["density"] == density)]
    th = sorted(s["threads"].unique())
    simd1 = s[(s["build"] == "simd") & (s["threads"] == 1)]["speedup_vs_scalar_1T"].iloc[0]
    ax.plot(th, [simd1] * len(th), color=cs.YELLOW, ls=":", label="SIMD only (1 thread)")
    for b, color, lab in [("scalar", cs.BLUE, "threads only (scalar build)"),
                          ("simd", cs.ORANGE, "SIMD + threads")]:
        q = s[s["build"] == b].sort_values("threads")
        ax.plot(q["threads"], q["speedup_vs_scalar_1T"], marker="o", color=color, label=lab)
        for t, v in zip(q["threads"], q["speedup_vs_scalar_1T"]):
            ax.annotate(f"{v:.1f}×", (t, v), textcoords="offset points", xytext=(0, 7), ha="center",
                        fontsize=8, color=cs.INK2)
    ax.set_xticks(th)
    ax.set_xlabel("Threads")
    ax.set_title(name, loc="left", fontsize=10.5)
    ax.set_ylim(0, s["speedup_vs_scalar_1T"].max() * 1.15)


fig, ax = cs.plt.subplots(figsize=(10, 5.4))
speedup_panel(ax, "dense", 1.0, "Dense GEMM 1024³")
ax.set_ylabel("Speedup vs scalar, 1 thread")
cs.fig_legend(fig, ax, ncol=3)
cs.title(fig, "2a  Dense GEMM: SIMD-only, threads-only and combined speedup",
         cs.THREAD_NOTE + ". Median of 3 trials.")
cs.save(fig, "2a_dense_speedup.png")

fig, axes = cs.plt.subplots(1, 2, figsize=(13, 5.4), sharey=True)
speedup_panel(axes[0], "csr", 0.01, "CSR SpMM, 1% density")
speedup_panel(axes[1], "csr", 0.1, "CSR SpMM, 10% density")
axes[0].set_ylabel("Speedup vs scalar, 1 thread")
cs.fig_legend(fig, axes[0], ncol=3)
cs.title(fig, "2b  CSR SpMM: SIMD-only, threads-only and combined speedup (1024³)",
         cs.THREAD_NOTE + ". Median of 3 trials.")
cs.save(fig, "2b_csr_speedup.png")
