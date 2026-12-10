#!/usr/bin/env python3
"""Experiment 4: working-set transitions (4a) and tiling knobs (4b).
Experiment 5: roofline with measured compute peak and bandwidth (5a)."""
import numpy as np
import pandas as pd

import sp_style as cs

SIZES = [128, 256, 384, 512, 768, 1024, 1536, 2048, 3072]
raw = cs.load("4_working_set_tiling.csv", 3 * (len(SIZES) * 3 + 7 + 8))
keys = ["experiment", "kernel", "M", "N", "K", "density", "tile"]
summ = cs.iqr_summary(raw, keys, "gflops_useful")
summ["time_s"] = raw.groupby(keys)["time_med_s"].median().values
summ["nnz"] = raw.groupby(keys)["nnz"].median().values
ws = summ[summ["experiment"] == "working_set"].copy()


def footprint(r):
    n = r["M"]
    if r["kernel"] == "dense":
        return 4 * 3 * n * n
    return 8 * r["nnz"] + 4 * (n + 1) + 4 * n * n * 2  # CSR arrays + B + C


ws["bytes"] = ws.apply(footprint, axis=1)
summ.to_csv(cs.PROC / "4_working_set_tiling_summary.csv", index=False)
ws.to_csv(cs.PROC / "4_working_set_footprints.csv", index=False)
print(ws[["kernel", "M", "density", "median", "q1", "q3", "bytes"]].to_string(index=False))

fig, ax = cs.plt.subplots(figsize=(11, 5.8))
for (k, d), name, color in [(("dense", 0.01), "dense GEMM", cs.INK2), (("csr", 0.1), "CSR SpMM, 10%", cs.ORANGE),
                            (("csr", 0.01), "CSR SpMM, 1%", cs.BLUE)]:
    s = ws[(ws["kernel"] == k) & ((ws["density"] == d) | (k == "dense"))].sort_values("bytes")
    if k == "dense":
        s = s.groupby("M", as_index=False).first().sort_values("bytes")
    ax.errorbar(s["bytes"] / 1024, s["median"], yerr=cs.yerr(s), marker="o", color=color, capsize=3,
                label=name)
    for _, r in s.iterrows():
        if r["M"] in (256, 1024, 3072):
            ax.annotate(f"n={int(r['M'])}", (r["bytes"] / 1024, r["median"]), textcoords="offset points",
                        xytext=(0, 8), ha="center", fontsize=7.5, color=color)
cs.cache_marks(ax)
ax.set_xscale("log", base=2)
ticks = [2 ** p for p in range(7, 18, 2)]
ax.set_xticks(ticks, [cs.kib_label(t) for t in ticks])
ax.minorticks_off()
ax.set_xlabel("Working set: A (or CSR arrays) + B + C, log scale")
ax.set_ylabel("Useful GFLOP/s, 1 thread")
ax.set_ylim(bottom=0)
cs.fig_legend(fig, ax, ncol=3)
cs.title(fig, "4a  Working-set transitions: square n×n×n from n = 128 to 3072 (SIMD, 1 thread)",
         "Median of 3 trials, IQR whiskers. Dashed lines: nominal P-core cache capacities (sysfs). "
         "Dense GEMM is blocked (256×256 B panels), so its rate should not depend on the total "
         "footprint; CSR SpMM re-reads one B row per nonzero, so its rate follows where B lives.")
cs.save(fig, "4a_working_set_transitions.png")

fig, (ax, bx) = cs.plt.subplots(1, 2, figsize=(13, 5.2))
dt = summ[summ["experiment"] == "dense_tile"].sort_values("tile")
ax.errorbar(dt["tile"], dt["median"], yerr=cs.yerr(dt), marker="o", color=cs.INK2, capsize=3)
for t, m in zip(dt["tile"], dt["median"]):
    ax.annotate(f"{m:.1f}", (t, m), textcoords="offset points", xytext=(0, 7), ha="center", fontsize=8)
ax.set_xscale("log", base=2)
ax.set_xticks(dt["tile"], [f"{int(t)}\n({cs.kib_label(t * t * 4 / 1024)})" for t in dt["tile"]])
ax.minorticks_off()
ax.set_xlabel("Dense tile KB = NB (B panel size)")
ax.set_ylabel("Useful GFLOP/s")
ax.set_ylim(bottom=0)
ax.set_title("Dense GEMM 2048³: B-panel tile size", loc="left", fontsize=10.5)
ct = summ[summ["experiment"] == "csr_tile"].sort_values("tile")
bx.errorbar(ct["tile"], ct["median"], yerr=cs.yerr(ct), marker="o", color=cs.ORANGE, capsize=3)
for t, m in zip(ct["tile"], ct["median"]):
    bx.annotate(f"{m:.1f}", (t, m), textcoords="offset points", xytext=(0, 7), ha="center", fontsize=8)
bx.set_xscale("log", base=2)
bx.set_xticks(ct["tile"], [f"{int(t)}" + ("\n(no tiling)" if t == 4096 else "") for t in ct["tile"]])
bx.minorticks_off()
bx.set_xlabel("CSR column-strip width (floats of B/C per pass)")
bx.set_ylabel("Useful GFLOP/s")
bx.set_ylim(bottom=0)
bx.set_title("CSR SpMM 4096³ at 0.5%: inner-loop tile width", loc="left", fontsize=10.5)
cs.title(fig, "4b  Blocking / tiling knobs (SIMD, 1 thread)",
         "Left: dense GEMM with KB = NB = tile (labels: B panel bytes); the 6×16 register tile and 48-row "
         "blocks are fixed. Right: CSR processes each C row in strips of the given width, re-walking "
         "the row's nonzeros once per strip. Median of 3 trials, IQR whiskers.")
cs.save(fig, "4b_tiling_knobs.png")

# ---- roofline ----------------------------------------------------------------------------
pk = pd.read_csv(cs.RAW / "5_peak_bandwidth.csv")
cs.require(pk, ["kernel", "build", "threads", "value"], 3 * 4 * 3, "5_peak_bandwidth")
roof = pk.groupby(["kernel", "build", "threads"])["value"].agg(["median", "min", "max"]).reset_index()
roof.to_csv(cs.PROC / "5_peak_bandwidth_summary.csv", index=False)
print(roof.to_string(index=False))
peak = lambda b, t: roof[(roof["kernel"] == "peak") & (roof["build"] == b) & (roof["threads"] == t)]["median"].iloc[0]
bw = lambda t: roof[(roof["kernel"] == "triad") & (roof["threads"] == t)]["median"].iloc[0]

b12 = pd.read_csv(cs.PROC / "1_2_baselines_speedup_summary.csv")
den = pd.read_csv(cs.PROC / "3_density_summary.csv")


def ai_dense(n):
    return 2 * n ** 3 / (4 * 3 * n * n)


def ai_csr(n, nnz):
    return 2 * nnz * n / (8 * nnz + 4 * (n + 1) + 4 * n * n * 2)


pts = []
for t, mk in [(1, "o"), (4, "s")]:
    d = b12[(b12["kernel"] == "dense") & (b12["build"] == "simd") & (b12["threads"] == t)]
    pts.append(dict(name=f"dense GEMM, {t}T", ai=ai_dense(1024), gf=d["gflops_useful"].iloc[0], marker=mk,
                    color=cs.INK2, threads=t))
    sq = den[(den["experiment"] == "density") & (den["kernel"] == "csr") & (den["M"] == 1024) &
             (den["N"] == 1024) & (den["threads"] == t)]
    for _, r in sq.iterrows():
        pts.append(dict(name=f"CSR {r['density'] * 100:g}%, {t}T", ai=ai_csr(1024, r["nnz"]),
                        gf=r["gflops_useful"], marker=mk, color=cs.ORANGE if t == 1 else cs.BLUE, threads=t,
                        density=r["density"]))
pts = pd.DataFrame(pts)
pts.to_csv(cs.PROC / "5_roofline_points.csv", index=False)
print(pts.to_string(index=False))

fig, ax = cs.plt.subplots(figsize=(11.5, 6.4))
xs = np.logspace(-2.3, 2.6, 200)
for (b, t, color, lab) in [("simd", 1, cs.ORANGE, "1 P-core"), ("simd", 4, cs.BLUE, "2 P-cores + SMT")]:
    P, B = peak(b, t), bw(t)
    ax.plot(xs, np.minimum(P, B * xs), color=color, lw=1.6, alpha=0.8,
            label=f"roof, {lab}: {P:.0f} GF/s (measured FMA peak), {B:.1f} GB/s (triad)")
ax.axhline(peak("scalar", 1), color=cs.MUTED, ls=":", lw=1.2, label=f"scalar FMA peak, 1 thread ({peak('scalar', 1):.1f} GF/s)")
ax.axvline(0.5, color=cs.MUTED, ls="--", lw=1)
ax.text(0.52, 0.03, "AI = 0.5: SpMM if every nonzero\nre-reads its B row from memory", transform=ax.get_xaxis_transform(),
        fontsize=7.5, color=cs.INK2)
for _, r in pts.iterrows():
    ax.scatter(r["ai"], r["gf"], marker=r["marker"], color=r["color"], s=40, zorder=3, edgecolors="white",
               linewidths=0.5)
    if r["name"].startswith("dense") or r.get("density") in (0.001, 0.01, 0.1, 0.5):
        ax.annotate(r["name"], (r["ai"], r["gf"]), textcoords="offset points", xytext=(6, -3), fontsize=7.5,
                    color=r["color"])
ax.scatter([], [], marker="o", color=cs.ORANGE, label="CSR SpMM 1 thread (0.1–50%)")
ax.scatter([], [], marker="s", color=cs.BLUE, label="CSR SpMM 4 threads (0.1–50%)")
ax.scatter([], [], marker="o", color=cs.INK2, label="dense GEMM (1 and 4 threads)")
ax.set_xscale("log")
ax.set_yscale("log")
cs.plain_log(ax)
cs.plain_log(ax, "x")
ax.set_xlabel("Arithmetic intensity (useful FLOP per compulsory DRAM byte, log)")
ax.set_ylabel("Achieved GFLOP/s (log)")
cs.fig_legend(fig, ax, ncol=2)
cs.title(fig, "5a  Roofline: measured roofs, 1024³ products placed by compulsory-traffic intensity",
         "Roofs measured on this machine: FMA peak = 12 independent AVX2 FMA chains per thread; bandwidth = "
         "triad over 3×256 MiB arrays (12 B/element, STREAM convention). Intensity assumes each "
         "matrix crosses DRAM once (dense: 2n³ / 12n²; CSR: 2·nnz·n / (8·nnz + 8n²)), an upper bound "
         "for SpMM. At n = 1024, B and C are 4 MiB each and fit the 12 MiB L3, so the DRAM roof is "
         "not the binding limit for most points. Battery, ~1.9 GHz.")
cs.save(fig, "5a_roofline.png")
