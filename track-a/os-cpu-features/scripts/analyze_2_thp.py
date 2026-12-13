#!/usr/bin/env python3
"""Experiment 2: transparent huge pages -> 2a (translation reach), 2b (first-touch cost
and fault tail latency), 2c (memory bloat under sparse use)."""
import numpy as np
import pandas as pd

import oc_style as cs

PAGES = [16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768, 65536]
PG = {0: ("4 KiB pages (MADV_NOHUGEPAGE)", cs.BLUE), 1: ("2 MiB THP (MADV_HUGEPAGE)", cs.ORANGE)}

# ---- 2a --------------------------------------------------------------------------------
raw = cs.load_pair("2a_thp_reach.csv", 5 * len(PAGES) * 2)
raw["pages"] = raw["victim"].str.split(":").str[1].astype(int)
raw["thp"] = raw["victim"].str.split(":").str[3].astype(int)
keys = ["pages", "thp"]
summ = cs.iqr_summary(raw, keys, "victim_ns_per_unit")
summ["min_huge_KiB"] = raw.groupby(keys)["victim_huge_KiB"].min().values
summ["median_mhz"] = raw.groupby(keys)["victim_mhz"].median().values
summ.to_csv(cs.PROC / "2a_thp_reach_summary.csv", index=False)
print(summ.drop(columns=["min", "max"]).to_string(index=False))
partial = summ[(summ["thp"] == 1) & (summ["min_huge_KiB"] < summ["pages"] * 4 * 0.99)]
if len(partial):
    print("WARNING: THP rows not fully backed by huge pages:\n", partial)

fig, (ax, bx) = cs.plt.subplots(2, 1, figsize=(11, 8.2), sharex=True,
                                gridspec_kw=dict(height_ratios=[3, 2]))
for thp, (name, color) in PG.items():
    s = summ[summ["thp"] == thp].sort_values("pages")
    ax.errorbar(s["pages"] * 4, s["median"], yerr=cs.yerr(s), marker="o", color=color,
                capsize=3, label=name)
a4 = summ[summ["thp"] == 0].set_index("pages")
ah = summ[summ["thp"] == 1].set_index("pages")
diff = (a4["median"] - ah["median"]).loc[PAGES]
ratio = (a4["median"] / ah["median"]).loc[PAGES]
bx.bar(np.array(PAGES) * 4, ratio, width=np.array(PAGES) * 4 * 0.5, color=cs.BLUE)
bx.axhline(1, color=cs.INK2, lw=1)
for p, r, d in zip(PAGES, ratio, diff):
    bx.text(p * 4, r + 0.05, f"{r:.2f}×\n+{d:.1f} ns" if d > 0.5 else f"{r:.2f}×", ha="center",
            va="bottom", fontsize=7.5, color=cs.INK2)
bx.set_ylim(0, ratio.max() * 1.35)
for ref, lab in [(64 * 4, "64 × 4 KiB entries"), (2048 * 4, "2048 × 4 KiB entries")]:
    for a in (ax, bx):
        a.axvline(ref, color=cs.MUTED, ls="--", lw=1, zorder=0)
    ax.text(ref * 1.07, 0.97, lab + "\n(reference reach)", transform=ax.get_xaxis_transform(),
            va="top", fontsize=7.5, color=cs.INK2)
ax.set_ylabel("Time per dependent load (ns, log)")
ax.set_yscale("log")
cs.plain_log(ax)
bx.set_ylabel("4 KiB ÷ THP time")
cs.size_axis(bx, [p * 4 for p in PAGES], "Address span = page slots × 4 KiB (one 64 B line per slot)")
cs.fig_legend(fig, ax, ncol=2)
cs.title(fig, "2a  Translation reach: the same chase with 4 KiB pages vs 2 MiB huge pages",
         "One random line in each 4 KiB slot, one random cycle, victim alone on CPU 0, 10 M loads, "
         "median of 5 trials (IQR whiskers). Data touched = slots × 64 B (1 KiB to 4 MiB), "
         "identical for both page sizes, so the gap (bottom: ratio, and difference in ns) is translation "
         "cost; inferred from timing (no TLB counters). At 256 MiB the core clock fell to ~0.7-0.9 GHz "
         "(memory-stall downclocking), so that point mixes in frequency. Dashed lines mark the span covered by 64 and 2048 4 KiB "
         "TLB entries, published L1 dTLB / STLB sizes for this core family: references, not "
         "measured on this CPU.")
cs.save(fig, "2a_thp_translation_reach.png")

# ---- 2b / 2c ---------------------------------------------------------------------------
t = pd.read_csv(cs.RAW / "2b_thp_tradeoff.csv")
cs.require(t, ["size_MiB", "thp", "stride_KiB", "total_ms", "minor_faults", "rss_delta_KiB",
               "anon_huge_delta_KiB", "p50_ns", "p99_ns", "p999_ns", "max_ns", "experiment"],
           5 * 4 * 2 + 3 * 6 * 2, "2b_thp_tradeoff")
tk = ["experiment", "size_MiB", "stride_KiB", "thp"]
ts = t.groupby(tk).median(numeric_only=True).reset_index()
ts["n"] = t.groupby(tk).size().values
ts.to_csv(cs.PROC / "2b_2c_thp_tradeoff_summary.csv", index=False)
print(ts[tk + ["total_ms", "minor_faults", "rss_delta_KiB", "anon_huge_delta_KiB", "p50_ns",
               "p99_ns", "max_ns"]].to_string(index=False))

d = t[t["experiment"] == "2b_dense"]
sizes = sorted(d["size_MiB"].unique())
fig, (ax, bx) = cs.plt.subplots(1, 2, figsize=(13, 5.4))
x = np.arange(len(sizes))
for k, (thp, (name, color)) in enumerate(PG.items()):
    s = cs.iqr_summary(d[d["thp"] == thp], ["size_MiB"], "total_ms").set_index("size_MiB").loc[sizes]
    f = d[d["thp"] == thp].groupby("size_MiB")["minor_faults"].median().loc[sizes]
    bars = ax.bar(x + (k - 0.5) * 0.38, s["median"], 0.36, yerr=cs.yerr(s), capsize=3, color=color,
                  ecolor=cs.INK2, label=name)
    for b, m, fl in zip(bars, s["median"], f):
        ax.text(b.get_x() + b.get_width() / 2, m * 1.15, f"{m:.0f} ms\n{int(fl)} faults",
                ha="center", va="bottom", fontsize=7.5, color=cs.INK2)
ax.set_yscale("log")
cs.plain_log(ax)
ax.margins(y=0.25)
ax.set_xticks(x, [f"{s} MiB" for s in sizes])
ax.set_xlabel("Region first-touched (one write per 4 KiB)")
ax.set_ylabel("Time to fault in the whole region (ms, log)")
ax.set_title("Total first-touch time", loc="left", fontsize=10.5)

big = max(sizes)
PCT = [("p50_ns", "p50"), ("p99_ns", "p99"), ("p999_ns", "p99.9"), ("max_ns", "max")]
xx = np.arange(len(PCT))
for k, (thp, (name, color)) in enumerate(PG.items()):
    s = d[(d["thp"] == thp) & (d["size_MiB"] == big)]
    med = [s[c].median() / 1000 for c, _ in PCT]
    lo = [s[c].min() / 1000 for c, _ in PCT]
    hi = [s[c].max() / 1000 for c, _ in PCT]
    bars = bx.bar(xx + (k - 0.5) * 0.38, med, 0.36, color=color,
                  yerr=np.vstack([np.subtract(med, lo), np.subtract(hi, med)]), capsize=3,
                  ecolor=cs.INK2)
    for b, m in zip(bars, med):
        bx.text(b.get_x() + b.get_width() / 2, m * 1.3, f"{m:.3g}", ha="center", fontsize=7.5,
                color=cs.INK2)
bx.set_yscale("log")
cs.plain_log(bx)
bx.margins(y=0.2)
bx.set_xticks(xx, [p for _, p in PCT])
bx.set_ylabel("Latency of one touch (µs, log)")
bx.set_xlabel(f"Per-touch latency percentile ({big} MiB region; whiskers min..max of 5 trials)")
bx.set_title("Where the time goes: per-touch latency", loc="left", fontsize=10.5)
cs.fig_legend(fig, ax, ncol=2)
cs.title(fig, "2b  First-touch cost: THP faults 512× less often and finishes ~3× sooner, but each fault stalls ~0.35 ms",
         "Fresh mmap region per run, pinned to CPU 0, median of 5 trials. A 4 KiB fault allocates "
         "and zeroes 4 KiB; a THP fault allocates and zeroes 2 MiB (with defrag=madvise the kernel "
         "may also compact memory synchronously). Minor-fault counts from getrusage.")
cs.save(fig, "2b_thp_first_touch_cost.png")

sp = t[t["experiment"] == "2c_sparse"]
strides = sorted(sp["stride_KiB"].unique())
fig, (ax, bx) = cs.plt.subplots(1, 2, figsize=(13, 5.2))
for thp, (name, color) in PG.items():
    s = sp[sp["thp"] == thp].groupby("stride_KiB").median(numeric_only=True).loc[strides]
    ax.plot(strides, s["rss_delta_KiB"] / 1024, marker="o", color=color, label=name)
    bx.plot(strides, s["total_ms"], marker="o", color=color)
for a in (ax, bx):
    a.set_xscale("log", base=2)
    a.set_xticks(strides, [cs.kib_label(s) for s in strides])
    a.minorticks_off()
    a.set_yscale("log")
    cs.plain_log(a)
    a.set_xlabel("Touch stride in a 512 MiB region (one byte per stride)")
ax.set_ylabel("Resident memory added (MiB, log; smaps Rss)")
ax.set_title("Memory actually consumed", loc="left", fontsize=10.5)
bx.set_ylabel("Time for all touches (ms, log)")
bx.set_title("Time to touch", loc="left", fontsize=10.5)
cs.fig_legend(fig, ax, ncol=2)
cs.title(fig, "2c  Memory bloat: sparse use of a huge-page region",
         "One byte written every stride; 512 MiB region, CPU 0, median of 3 trials. With 4 KiB pages "
         "only touched pages become resident; with THP every touched 2 MiB extent is backed and "
         "zeroed in full (internal fragmentation).")
cs.save(fig, "2c_thp_sparse_bloat.png")
