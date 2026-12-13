"""Exp 4: cache behaviour. Lookup cost vs filter size; 4 KiB pages vs transparent huge pages.

Plots: 4a_working_set.png, 4b_huge_pages.png
"""

import numpy as np
import pandas as pd

from af_style import (FCOLOR, FILTERS, FLABEL, FMARK, MUTED, PROC, cache_marks, fig_legend, iqr_summary, nlabel,
                      plain_log, plt, save, title, yerr, load)


def main():
    PROC.mkdir(parents=True, exist_ok=True)
    ws = load("4_working_set.csv", 81)
    ws["kib"] = ws["bytes"] / 1024
    summ = ws.groupby(["filter", "n"]).agg(kib=("kib", "first"), bpe=("bpe", "first"), ns=("ns_per_op_med", "median"),
                                          p50=("lat_p50_ns", "median"), p99=("lat_p99_ns", "median"),
                                          lat_mhz=("lat_mhz", "median"), mhz_after=("mhz_after", "median")).reset_index()
    summ["overlap_p50_over_ns"] = summ["p50"] / summ["ns"]
    summ.to_csv(PROC / "4_working_set_summary.csv", index=False)
    print(summ.to_string(index=False))

    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2))
    for ax, col, lab in [(axes[0], "ns_per_op_med", "ns per lookup, throughput (independent lookups)"),
                         (axes[1], "lat_p50_ns", "ns per lookup, median latency (fenced, one at a time)")]:
        for f in FILTERS:
            d = ws[ws["filter"] == f]
            a = iqr_summary(d, ["n"], col)
            a = a.merge(d.groupby("n")["kib"].first().reset_index(), on="n")
            ax.errorbar(a["kib"], a["median"], yerr=yerr(a), marker=FMARK[f], color=FCOLOR[f], label=FLABEL[f], capsize=2)
            last = a.iloc[-1]
            ax.annotate(f"{last['median']:.0f}", (last["kib"], last["median"]), textcoords="offset points",
                        xytext=(5, 0), fontsize=7.5, color=FCOLOR[f])
            first = a.iloc[0]
            ax.annotate(f"{first['median']:.0f}", (first["kib"], first["median"]), textcoords="offset points",
                        xytext=(-4, 6), fontsize=7.5, color=FCOLOR[f], ha="right")
        ax.set_xscale("log", base=2)
        ticks = [16, 64, 256, 1024, 4096, 16384, 65536]
        ax.set_xticks(ticks, ["16 KiB", "64 KiB", "256 KiB", "1 MiB", "4 MiB", "16 MiB", "64 MiB"])
        ax.minorticks_off()
        ax.set_xlabel("Filter size (log2); keys from 16K to 32M at the 1% target")
        ax.set_ylabel(lab); ax.set_yscale("log"); plain_log(ax, "y")
        cache_marks(ax)
    title(fig, "4a  Lookup cost follows the cache hierarchy; independent lookups hide most of the DRAM latency",
          "1% target FPR, 50% negatives, 1 thread; same filters, x = filter bytes (Bloom 9.9, XOR 8.6, cuckoo 10.6 "
          "bits/key). Dashed lines: P-core L1D, L2 and shared L3 capacities (no hardware counters are available: "
          "perf_event_paranoid = 4). Median of 3 seeds; whiskers = IQR.")
    fig_legend(fig, axes[0], ncol=3)
    save(fig, "4a_working_set.png")

    # ---- 4b: huge pages
    th = load("4_thp.csv", 54)
    tsum = th.groupby(["filter", "n", "thp"]).agg(ns=("ns_per_op_med", "median"), p50=("lat_p50_ns", "median"),
                                                 p99=("lat_p99_ns", "median"), huge_kib=("anon_huge_kib", "median"),
                                                 mib=("bytes", lambda s: s.iloc[0] / 2**20)).reset_index()
    tsum.to_csv(PROC / "4_thp_summary.csv", index=False)
    print(tsum.to_string(index=False))
    piv = tsum.pivot_table(index=["filter", "n"], columns="thp", values=["ns", "p50"]).reset_index()
    piv.columns = ["filter", "n", "ns_4k", "ns_2m", "p50_4k", "p50_2m"]
    piv["ns_speedup"] = piv["ns_4k"] / piv["ns_2m"]; piv["p50_speedup"] = piv["p50_4k"] / piv["p50_2m"]
    piv.to_csv(PROC / "4_thp_speedup.csv", index=False)
    print(piv.to_string(index=False))
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    ns_ = sorted(th["n"].unique())
    for ax, col, lab in [(axes[0], "ns_per_op_med", "ns per lookup, throughput"), (axes[1], "lat_p50_ns", "median latency, ns")]:
        w = 0.13
        for i, f in enumerate(FILTERS):
            for j, t in enumerate([0, 1]):
                d = th[(th["filter"] == f) & (th["thp"] == t)]
                a = iqr_summary(d, ["n"], col)
                x = np.arange(len(ns_)) + (2 * i + j - 2.5) * w
                ax.bar(x, a["median"], w, color=FCOLOR[f], alpha=1.0 if t else 0.45, yerr=yerr(a), capsize=2,
                       label=f"{FLABEL[f]}, {'2 MiB THP' if t else '4 KiB pages'}")
                for xi, m in zip(x, a["median"]):
                    ax.text(xi, m * 1.02, f"{m:.0f}", ha="center", va="bottom", fontsize=6.5)
        ax.set_xticks(np.arange(len(ns_)), [f"n = {nlabel(n)}" for n in ns_]); ax.set_ylabel(lab)
    huge_ok = th[th["thp"] == 1]["anon_huge_kib"].min()
    title(fig, "4b  Huge pages help most where a filter sits at the L3 edge (XOR at 10M: 1.75x)",
          "Same filters with the table memory madvise'd MADV_NOHUGEPAGE (light) or MADV_HUGEPAGE (dark); 1% target, 50% "
          "negatives, 1 thread. AnonHugePages (smaps_rollup) confirmed the filter table was huge-page backed in every THP run "
          "and 0 without. Median of 3 seeds; whiskers = IQR (XOR 10M THP latency: 2 of 3 runs L3-resident, 1 not).")
    fig_legend(fig, axes[0], ncol=3)
    save(fig, "4b_huge_pages.png")


if __name__ == "__main__":
    main()
