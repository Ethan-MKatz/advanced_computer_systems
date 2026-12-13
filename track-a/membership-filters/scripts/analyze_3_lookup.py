"""Exp 3: lookup throughput and tail latency vs negative share; fingerprint width; cuckoo variants.

Plots: 3a_lookup_vs_negative_share.png, 3b_tail_latency.png, 3c_fingerprint_width.png,
       3d_cuckoo_probe_variants.png
"""

import numpy as np
import pandas as pd

from af_style import (BLUE, FCOLOR, FILTERS, FLABEL, FMARK, INK2, ORANGE, AQUA, YELLOW, PROC, fig_legend,
                      iqr_summary, nlabel, plt, save, title, yerr, load)


def main():
    PROC.mkdir(parents=True, exist_ok=True)
    lk = load("3_lookup.csv", 81)
    shares = [0, 0.5, 0.9]

    # ---- summary table
    cols = ["ns_per_op_med", "lat_p50_ns", "lat_p95_ns", "lat_p99_ns", "lat_p999_ns", "lat_pos_p99_ns",
            "lat_neg_p99_ns", "lat_mhz", "mhz_after", "bpe", "fpr_queries"]
    summ = lk.groupby(["filter", "n", "neg_share"])[cols].median().reset_index()
    summ["throughput_mops"] = 1e3 / summ["ns_per_op_med"]
    summ["p50_over_ns_per_op"] = summ["lat_p50_ns"] / summ["ns_per_op_med"]
    summ.to_csv(PROC / "3_lookup_summary.csv", index=False)
    print(summ[["filter", "n", "neg_share", "ns_per_op_med", "lat_p50_ns", "lat_p99_ns", "lat_mhz"]].to_string(index=False))

    # ---- 3a: ns/op vs negative share, one panel per n
    ns = sorted(lk["n"].unique())
    fig, axes = plt.subplots(1, len(ns), figsize=(13, 4.8))
    for ax, n in zip(axes, ns):
        for f in FILTERS:
            d = lk[(lk["filter"] == f) & (lk["n"] == n)]
            a = iqr_summary(d, ["neg_share"], "ns_per_op_med")
            ax.errorbar(a["neg_share"] * 100, a["median"], yerr=yerr(a), marker=FMARK[f], color=FCOLOR[f],
                        label=FLABEL[f], capsize=3)
            for _, r in a.iterrows():
                ax.annotate(f"{r['median']:.0f}", (r["neg_share"] * 100, r["median"]), textcoords="offset points",
                            xytext=(5, 3), fontsize=7.5, color=FCOLOR[f])
        mb = lk[lk["n"] == n].groupby("filter")["bytes"].first() / 2**20
        ax.set_title(f"n = {nlabel(n)} keys  (" + ", ".join(f"{f} {mb[f]:.1f} MiB" for f in FILTERS) + ")", fontsize=9)
        ax.set_xticks([0, 50, 90]); ax.set_xlabel("Negative (non-member) lookups, %")
        ax.set_ylim(0, lk[lk["n"] == n]["ns_per_op_med"].max() * 1.15)
    axes[0].set_ylabel("ns per lookup (1 thread, independent lookups)")
    title(fig, "3a  Lookup cost vs. negative share: only the early-exit Bloom filter cares, and only while it fits in cache",
          "1% target FPR, 1 thread, 4M shuffled queries per pass, passes repeated for >= 1 s; median of 3 seeds, "
          "whiskers = IQR. Positive queries are drawn uniformly from the key set; negatives are fresh non-members. "
          "XOR always reads 3 slots and the cuckoo default always probes both buckets; the Bloom filter stops at the first "
          "clear bit, so a mix of positives and negatives makes that branch unpredictable. Note the different y scales.")
    fig_legend(fig, axes[0], ncol=3)
    save(fig, "3a_lookup_vs_negative_share.png")

    # ---- 3b: tail latency (fenced, one lookup at a time) at the largest n
    nmax = max(ns)
    fig, axes = plt.subplots(1, 3, figsize=(13, 4.8), sharey=True)
    pc = [("lat_p50_ns", "p50", BLUE), ("lat_p95_ns", "p95", ORANGE), ("lat_p99_ns", "p99", AQUA),
          ("lat_p999_ns", "p99.9", YELLOW)]
    for ax, f in zip(axes, FILTERS):
        d = lk[(lk["filter"] == f) & (lk["n"] == nmax)]
        for col, lab, c in pc:
            a = iqr_summary(d, ["neg_share"], col)
            ax.errorbar(a["neg_share"] * 100, a["median"], yerr=yerr(a), marker="o", color=c, label=lab, capsize=3)
            for _, r in a.iterrows():
                if col in ("lat_p50_ns", "lat_p99_ns"):
                    ax.annotate(f"{r['median']:.0f}", (r["neg_share"] * 100, r["median"]), textcoords="offset points",
                                xytext=(5, 3), fontsize=7.5, color=c)
        a = iqr_summary(d, ["neg_share"], "ns_per_op_med")
        ax.plot(a["neg_share"] * 100, a["median"], color=INK2, ls="--", marker="x", label="throughput ns/op (3a)")
        ax.set_title(FLABEL[f], fontsize=10); ax.set_xticks([0, 50, 90]); ax.set_xlabel("Negative lookups, %")
        ax.set_yscale("log")
    axes[0].set_ylabel(f"ns per lookup, n = {nlabel(nmax)} (log)")
    from af_style import plain_log
    plain_log(axes[0], "y")
    mhz = lk[lk["n"] == nmax]["lat_mhz"].median()
    title(fig, f"3b  Tail latency of a single lookup at n = {nlabel(nmax)}: several times the throughput cost",
          "Each lookup bracketed by lfence/rdtsc ... rdtscp/lfence, so its cache misses cannot overlap the next "
          f"lookup's; median timer overhead subtracted. 1M samples per run, 3 seeds (whiskers = IQR). Core clock "
          f"during the latency loop: median {mhz:.0f} MHz (power-saver profile).")
    fig_legend(fig, axes[0], ncol=5)
    save(fig, "3b_tail_latency.png")

    # ---- 3c: fingerprint width knob (XOR, cuckoo) at 10M
    fb = load("3_lookup_fbits.csv", 18)
    fs = fb.groupby(["filter", "param"]).agg(ns=("ns_per_op_med", "median"), q1=("ns_per_op_med", lambda s: s.quantile(.25)),
                                             q3=("ns_per_op_med", lambda s: s.quantile(.75)), bpe=("bpe", "median"),
                                             fpr=("fpr_queries", "median"), p99=("lat_p99_ns", "median"),
                                             mib=("bytes", lambda s: s.iloc[0] / 2**20)).reset_index()
    fs.to_csv(PROC / "3_fbits_summary.csv", index=False)
    print(fs.to_string(index=False))
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    w = 0.38
    for i, f in enumerate(["xor", "cuckoo"]):
        d = fs[fs["filter"] == f].sort_values("param")
        x = np.arange(len(d)) + (i - 0.5) * w
        axes[0].bar(x, d["ns"], w, color=FCOLOR[f], label=FLABEL[f],
                    yerr=[d["ns"] - d["q1"], d["q3"] - d["ns"]], capsize=3)
        for xi, (_, r) in zip(x, d.iterrows()):
            axes[0].text(xi, r["q3"] + 2, f"{r['ns']:.0f}\n{r['mib']:.0f} MiB", ha="center", va="bottom", fontsize=7.5)
        axes[1].bar(x, d["bpe"], w, color=FCOLOR[f])
        for xi, (_, r) in zip(x, d.iterrows()):
            axes[1].text(xi, r["bpe"] + 0.3, f"{r['bpe']:.1f}\nFPR {r['fpr'] * 100:.2g}%", ha="center", va="bottom", fontsize=7.5)
    for ax in axes:
        ax.set_xticks(np.arange(3), ["f = 8", "f = 12", "f = 16"])
    axes[0].set_ylabel("ns per lookup (50% negatives, 1 thread)"); axes[0].set_ylim(0, fs["q3"].max() * 1.3)
    axes[1].set_ylabel("Bits per entry"); axes[1].set_ylim(0, fs["bpe"].max() * 1.3)
    title(fig, "3c  Fingerprint width at n = 10M: wider fingerprints cost space and, past the L3, time",
          "XOR and cuckoo (94% load) with 8/12/16-bit fingerprints, 10M keys, 50% negatives; median of 3 seeds, "
          "whiskers = IQR. Labels: ns/lookup and table size (left); bits/entry and measured FPR (right).")
    fig_legend(fig, axes[0], ncol=2)
    save(fig, "3c_fingerprint_width.png")

    # ---- 3d: cuckoo probe variants
    cv = load("3_lookup_cuckoo_variants.csv", 72)
    vs = cv.groupby(["n", "variant", "neg_share"])["ns_per_op_med"].median().unstack("neg_share")
    vs.to_csv(PROC / "3_cuckoo_variants_summary.csv")
    print(vs.to_string())
    order = ["swar=1;early_exit=0", "swar=1;early_exit=1", "swar=0;early_exit=0", "swar=0;early_exit=1"]
    vlab = {"swar=1;early_exit=0": "SWAR, both buckets (default)", "swar=1;early_exit=1": "SWAR, early exit",
            "swar=0;early_exit=0": "4 slot reads, both buckets", "swar=0;early_exit=1": "4 slot reads, early exit"}
    vcol = dict(zip(order, [AQUA, BLUE, ORANGE, YELLOW]))
    fig, axes = plt.subplots(1, 2, figsize=(12, 4.8))
    for ax, n in zip(axes, sorted(cv["n"].unique())):
        w = 0.2
        for i, v in enumerate(order):
            d = cv[(cv["n"] == n) & (cv["variant"] == v)]
            a = iqr_summary(d, ["neg_share"], "ns_per_op_med")
            x = np.arange(len(a)) + (i - 1.5) * w
            ax.bar(x, a["median"], w, color=vcol[v], label=vlab[v], yerr=yerr(a), capsize=2)
            for xi, m in zip(x, a["median"]):
                ax.text(xi, m * 1.02 + 0.5, f"{m:.0f}", ha="center", va="bottom", fontsize=7)
        ax.set_xticks(np.arange(3), [f"{s * 100:g}% neg" for s in shares])
        ax.set_title(f"n = {nlabel(n)} keys ({cv[cv['n'] == n]['bytes'].iloc[0] / 2**20:.2g} MiB)", fontsize=10)
        ax.set_ylabel("ns per lookup (1 thread)")
    title(fig, "3d  Cuckoo probe: the branch-free 'both buckets' probe wins in cache and loses at DRAM size",
          "Same filter (1% target, f = 10, 94% load), four probe implementations. SWAR: one 64-bit load per bucket "
          "and a has-zero-lane test; slot reads: four bit-unpacking reads. Early exit skips bucket 2 when bucket 1 "
          "matches. In cache, early exit adds a mispredicted branch (worst at 50% negatives); at 10M, skipping bucket 2 for "
          "positives saves a DRAM miss, which is worth far more. Median of 3 seeds; whiskers = IQR.")
    fig_legend(fig, axes[0], ncol=2)
    save(fig, "3d_cuckoo_probe_variants.png")


if __name__ == "__main__":
    main()
