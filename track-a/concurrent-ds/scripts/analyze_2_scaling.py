"""Exp 2: throughput, speedup (with Amdahl fit), dataset size and latency per strategy.

Plots: 2a_throughput_vs_threads.png, 2b_speedup_amdahl.png, 2c_dataset_size.png, 2d_latency.png
"""

import numpy as np
import pandas as pd

from cd_style import (INK2, MUTED, PROC, SCOLOR, SLABEL, SMARK, STRATS, THREAD_NOTE, WLABEL, WORKLOADS,
                      fig_legend, iqr_summary, nlabel, plain_log, plt, save, title, yerr, load)

N_MAIN = 100_000


def main():
    PROC.mkdir(parents=True, exist_ok=True)
    d = load("2_scaling.csv", 720)
    s = d.groupby(["strategy", "workload", "n", "threads"]).agg(
        mops=("mops", "median"), q1=("mops", lambda x: x.quantile(.25)), q3=("mops", lambda x: x.quantile(.75)),
        p50=("lat_p50_ns", "median"), p95=("lat_p95_ns", "median"), p99=("lat_p99_ns", "median"),
        p999=("lat_p999_ns", "median"), mhz=("mhz", "median")).reset_index()
    base = s[s["threads"] == 1].set_index(["strategy", "workload", "n"])["mops"]
    s["speedup"] = s.apply(lambda r: r["mops"] / base[(r["strategy"], r["workload"], r["n"])], axis=1)
    coarse1 = s[(s["strategy"] == "coarse") & (s["threads"] == 1)].set_index(["workload", "n"])["mops"]
    s["vs_coarse_1t"] = s.apply(lambda r: r["mops"] / coarse1[(r["workload"], r["n"])], axis=1)
    s.to_csv(PROC / "2_scaling_summary.csv", index=False)
    m = s[s["n"] == N_MAIN]
    print(m.pivot_table(index=["workload", "strategy"], columns="threads", values="mops").round(2).to_string())

    # ---- 2a: throughput vs threads, n = 1e5
    fig, axes = plt.subplots(1, 4, figsize=(15, 4.9))
    for ax, w in zip(axes, WORKLOADS):
        for st in STRATS:
            a = m[(m["workload"] == w) & (m["strategy"] == st)]
            ax.errorbar(a["threads"], a["mops"], yerr=[a["mops"] - a["q1"], a["q3"] - a["mops"]], marker=SMARK[st],
                        color=SCOLOR[st], label=SLABEL[st], capsize=2)
        # value labels at 4 threads, nudged apart so close values don't overprint
        labs = sorted(((m[(m["workload"] == w) & (m["strategy"] == st) & (m["threads"] == 4)]["mops"].iloc[0], st)
                       for st in STRATS))
        gap = (max(v for v, _ in labs) or 1) * 0.055; prev = -1e9
        for v, st in labs:
            y = max(v, prev + gap); prev = y
            ax.annotate(f"{v:.1f}", (4, v), xytext=(4.12, y), textcoords="data", va="center",
                        fontsize=7, color=SCOLOR[st])
        ax.set_title(WLABEL[w], fontsize=9.5); ax.set_xticks([1, 2, 4, 6]); ax.set_xlabel("Threads")
        ax.set_ylim(bottom=0)
    axes[0].set_ylabel("Million operations/s (all threads)")
    title(fig, "2a  Striping scales across the two P-cores and their SMT siblings; the global lock gets slower with every thread",
          f"n = 10^5 keys (key space 2n, ~50% present), hash table with 2^18 buckets, 0.4 s per run (insert-only: "
          f"repeated rounds of n fresh keys). Labels: value at 4 threads. {THREAD_NOTE}. Median of 3 seeds; whiskers = IQR.")
    fig_legend(fig, axes[0], ncol=5)
    save(fig, "2a_throughput_vs_threads.png")

    # ---- 2b: speedup and Amdahl serial fraction from the 2-thread (two physical cores) speedup
    rows = []
    for (st, w, n), g in s.groupby(["strategy", "workload", "n"]):
        s2 = g.set_index("threads").loc[2, "speedup"]
        f = min(1.0, max(0.0, 2.0 / s2 - 1.0)) if s2 > 0 else np.nan  # S2 = 1 / (f + (1-f)/2)
        rows.append({"strategy": st, "workload": w, "n": n, "speedup_2": s2,
                     "speedup_4": g.set_index("threads").loc[4, "speedup"],
                     "speedup_6": g.set_index("threads").loc[6, "speedup"], "serial_fraction_from_S2": f})
    am = pd.DataFrame(rows)
    am.to_csv(PROC / "2_amdahl.csv", index=False)
    print(am[am["n"] == N_MAIN].round(3).to_string(index=False))
    fig, axes = plt.subplots(1, 4, figsize=(15, 4.9), sharey=True)
    tt = np.array([1, 2, 4, 6])
    for ax, w in zip(axes, WORKLOADS):
        ax.plot([1, 2], [1, 2], color=MUTED, ls=":", lw=1)
        ax.axhline(1, color=MUTED, lw=0.8)
        for st in STRATS:
            a = m[(m["workload"] == w) & (m["strategy"] == st)]
            ax.plot(a["threads"], a["speedup"], marker=SMARK[st], color=SCOLOR[st], label=SLABEL[st])
            f = am[(am["strategy"] == st) & (am["workload"] == w) & (am["n"] == N_MAIN)]["serial_fraction_from_S2"].iloc[0]
            if st.startswith("striped"):
                x = np.linspace(1, 2, 20)
                ax.plot(x, 1 / (f + (1 - f) / x), color=SCOLOR[st], ls="--", lw=1)
        ax.set_title(WLABEL[w], fontsize=9.5); ax.set_xticks([1, 2, 4, 6]); ax.set_xlabel("Threads")
        ax.set_yscale("log", base=2); ax.set_yticks([0.125, 0.25, 0.5, 1, 2, 4], ["1/8", "1/4", "1/2", "1", "2", "4"])
    axes[0].set_ylabel("Speedup over the same strategy on 1 thread (log2)")
    title(fig, "2b  Speedup: striping gives 1.5-2x on two cores (insert-only: none); a global lock falls to ~1/3x",
          "Dotted: ideal on two physical cores. Dashed (striped only): Amdahl curve with the serial fraction implied by the "
          "2-thread speedup, f = 2/S2 - 1. Beyond 2 threads the extra hardware is SMT siblings and slow E-cores, so "
          "Amdahl's 'n processors' no longer holds. n = 10^5, median of 3 seeds.")
    fig_legend(fig, axes[0], ncol=5)
    save(fig, "2b_speedup_amdahl.png")

    # ---- 2c: dataset size
    fig, axes = plt.subplots(1, 4, figsize=(15, 4.9))
    for ax, w in zip(axes, WORKLOADS):
        for st in STRATS:
            for T, ls in [(1, ":"), (4, "-")]:
                a = s[(s["workload"] == w) & (s["strategy"] == st) & (s["threads"] == T)]
                ax.plot(a["n"], a["mops"], marker=SMARK[st], ls=ls, color=SCOLOR[st], label=f"{SLABEL[st]}" if T == 4 else None)
        ax.set_xscale("log"); ax.set_xticks([1e4, 1e5, 1e6], ["10^4", "10^5", "10^6"]); ax.minorticks_off()
        ax.set_title(WLABEL[w], fontsize=9.5); ax.set_xlabel("Keys n (table 2n buckets x 8 B + n nodes x 24 B)")
        ax.set_ylim(bottom=0)
    axes[0].set_ylabel("Million operations/s")
    title(fig, "2c  Dataset size: from 10^4 to 10^6 every op gets 3-6x slower, but striping's gain over 1 thread grows",
          "Solid = 4 threads, dotted = 1 thread. Footprint (bucket array + ~n 24-byte nodes): ~0.5 MiB at n = 10^4 "
          "(fits L2), ~4.4 MiB at 10^5 (L3), ~40 MiB at 10^6 (DRAM). Median of 3 seeds.")
    fig_legend(fig, axes[0], ncol=5)
    save(fig, "2c_dataset_size.png")

    # ---- 2d: latency
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.9), sharey=True)
    for ax, (w) in zip(axes, ["lookup", "mixed"]):
        for st in STRATS:
            a = m[(m["workload"] == w) & (m["strategy"] == st)]
            ax.plot(a["threads"], a["p50"], marker=SMARK[st], color=SCOLOR[st], ls=":", lw=1.2)
            ax.plot(a["threads"], a["p99"], marker=SMARK[st], color=SCOLOR[st], label=SLABEL[st])
            last = a[a["threads"] == 6].iloc[0]
            ax.annotate(f"{last['p99']:.0f}", (6, last["p99"]), textcoords="offset points", xytext=(4, 0), fontsize=7, color=SCOLOR[st])
        ax.set_yscale("log"); plain_log(ax, "y"); ax.set_xticks([1, 2, 4, 6]); ax.set_xlabel("Threads")
        ax.set_title(WLABEL[w], fontsize=10)
    axes[0].set_ylabel("Per-operation latency, ns (solid p99, dotted p50)")
    title(fig, "2d  Tail latency: a contended global lock turns 100 ns operations into 10 us p99s",
          "Every 16th operation timed with rdtsc (includes lock acquisition and waiting). n = 10^5; median of 3 seeds.")
    fig_legend(fig, axes[0], ncol=5)
    save(fig, "2d_latency.png")


if __name__ == "__main__":
    main()
