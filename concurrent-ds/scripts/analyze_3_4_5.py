"""Exp 3-5: stripe count, key skew, false sharing (microbenchmark and in-table), global counter
hot spot, and the check-then-act pitfall.

Plots: 3a_stripe_count.png, 3b_skew.png, 4a_counter_false_sharing.png, 4b_table_false_sharing.png,
       5a_racy_insert.png
"""

import numpy as np
import pandas as pd

from cd_style import (AQUA, BLUE, INK2, MUTED, ORANGE, PROC, RAW, SCOLOR, SLABEL, STRATS, THREAD_NOTE, YELLOW,
                      fig_legend, iqr_summary, plain_log, plt, save, title, yerr, load)

LCOLOR = {"mutex": BLUE, "spin": AQUA, "rw": ORANGE}
LLABEL = {"mutex": "std::mutex stripes", "spin": "spinlock stripes", "rw": "std::shared_mutex stripes"}


def main():
    PROC.mkdir(parents=True, exist_ok=True)
    # ---- 3a: stripe count
    sp = load("3_stripes.csv", 126)
    a = sp.groupby(["lock", "stripes", "threads"]).agg(mops=("mops", "median"), q1=("mops", lambda x: x.quantile(.25)),
                                                       q3=("mops", lambda x: x.quantile(.75)), p99=("lat_p99_ns", "median")).reset_index()
    a.to_csv(PROC / "3_stripes_summary.csv", index=False)
    print(a.pivot_table(index=["lock", "threads"], columns="stripes", values="mops").round(2).to_string())
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.9), sharey=True)
    for ax, T in zip(axes, [4, 6]):
        for lock in ["mutex", "spin", "rw"]:
            d = a[(a["lock"] == lock) & (a["threads"] == T)]
            ax.errorbar(d["stripes"], d["mops"], yerr=[d["mops"] - d["q1"], d["q3"] - d["mops"]], marker="o",
                        color=LCOLOR[lock], label=LLABEL[lock], capsize=2)
            for _, r in d[d["stripes"].isin([1, 16, 256, 4096])].iterrows():
                ax.annotate(f"{r['mops']:.1f}", (r["stripes"], r["mops"]), textcoords="offset points", xytext=(3, 4),
                            fontsize=7, color=LCOLOR[lock])
        ax.set_xscale("log", base=2); ax.set_xticks([1, 4, 16, 64, 256, 1024, 4096], ["1", "4", "16", "64", "256", "1024", "4096"])
        ax.minorticks_off(); ax.set_xlabel("Stripes (locks); 1 = coarse global lock"); ax.set_title(f"{T} threads", fontsize=10)
        ax.set_ylim(bottom=0)
    axes[0].set_ylabel("Million operations/s (mixed 70/30, n = 10^5)")
    title(fig, "3a  Stripe count: 1 -> 64 locks gives 5-12x, and more stripes keep helping up to 4096",
          "Same table and workload, only the number of padded stripe locks changes (bucket b uses lock b mod S). "
          "Median of 3 seeds; whiskers = IQR. The spinlock dip at 256 stripes / 4 threads is one bimodal point "
          "(trials 11, 24 and 40 Mops), not a trend.")
    fig_legend(fig, axes[0], ncol=3)
    save(fig, "3a_stripe_count.png")

    # ---- 3b: skew
    sk = load("3_skew.csv", 72)
    b = sk.groupby(["strategy", "zipf", "threads"]).agg(mops=("mops", "median"), p99=("lat_p99_ns", "median")).reset_index()
    b.to_csv(PROC / "3_skew_summary.csv", index=False)
    print(b.pivot_table(index=["strategy", "threads"], columns="zipf", values=["mops", "p99"]).round(2).to_string())
    strats = ["coarse", "striped", "striped_spin", "striped_rw"]
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.9))
    w = 0.1
    for ax, col, lab in [(axes[0], "mops", "Million operations/s"), (axes[1], "p99", "p99 latency, ns")]:
        for i, st in enumerate(strats):
            for j, z in enumerate([0.0, 0.99]):
                d = b[(b["strategy"] == st) & (b["zipf"] == z)].sort_values("threads")
                x = np.arange(3) + (2 * i + j - 3.5) * w
                ax.bar(x, d[col], w, color=SCOLOR[st], alpha=0.45 if z == 0 else 1.0,
                       label=f"{SLABEL[st]}, {'uniform' if z == 0 else 'Zipf 0.99'}")
                for xi, v in zip(x, d[col]):
                    ax.text(xi, v * 1.02, f"{v/1000:.1f}k" if v >= 1000 else (f"{v:.0f}" if v >= 10 else f"{v:.1f}"),
                            ha="center", va="bottom", fontsize=6.5)
        ax.set_xticks(np.arange(3), ["1 thread", "4 threads", "6 threads"]); ax.set_ylabel(lab)
    axes[1].set_yscale("log"); plain_log(axes[1], "y")
    title(fig, "3b  Key skew: Zipf 0.99 raises mutex/rwlock-stripe p99 2-8x; spinlock stripes are hurt least",
          "Mixed 70/30, n = 10^5, keys uniform (light) or Zipf(0.99) over the 2n key space (dark). With Zipf 0.99 the "
          "hottest key gets ~7% of all operations, so the stripe holding it is a serialization point. Median of 3 seeds.")
    fig_legend(fig, axes[0], ncol=4)
    save(fig, "3b_skew.png")

    # ---- 4a: counter microbenchmark
    fs = pd.read_csv(RAW / "4_counters.csv")
    if (fs["ok"] != 1).any():
        raise SystemExit("counter benchmark lost increments")
    c = fs.groupby(["layout", "cpus"]).agg(ns=("ns_per_op", "median"), lo=("ns_per_op", "min"), hi=("ns_per_op", "max"),
                                           threads=("threads", "first")).reset_index()
    c.to_csv(PROC / "4_counters_summary.csv", index=False)
    print(c.to_string(index=False))
    order = ["0", "0 1", "0 2", "0 2 1 3", "0 2 1 3 12 13"]
    olab = ["1 thread\n(CPU 0)", "2 threads, SMT\nsiblings (0,1)", "2 threads, two\ncores (0,2)", "4 threads\n(both cores + SMT)", "6 threads\n(+ LP E-cores)"]
    fig, ax = plt.subplots(figsize=(11, 5))
    w = 0.27
    for i, (lay, col, lab) in enumerate([("padded", AQUA, "padded: one counter per 64-B line"),
                                         ("packed", ORANGE, "packed: 8-B counters in one line (false sharing)"),
                                         ("shared", INK2, "shared: one counter (true sharing)")]):
        d = c[c["layout"] == lay].set_index("cpus").loc[order]
        x = np.arange(len(order)) + (i - 1) * w
        ax.bar(x, d["ns"], w, color=col, label=lab, yerr=[d["ns"] - d["lo"], d["hi"] - d["ns"]], capsize=2)
        for xi, v in zip(x, d["ns"]):
            ax.text(xi, v * 1.05, f"{v:.1f}", ha="center", va="bottom", fontsize=7.5)
    ax.set_yscale("log"); plain_log(ax, "y"); ax.set_xticks(np.arange(len(order)), olab)
    ax.set_ylabel("ns per increment, per thread (log)")
    title(fig, "4a  False sharing: neighbouring counters cost almost as much as one shared counter",
          "Each thread does 10M relaxed atomic fetch_add on its own counter (padded or packed) or on one shared counter. "
          "SMT siblings share an L1, so their line never leaves the core; across cores every increment moves the line. "
          "Median of 3 runs; whiskers = min-max.")
    fig_legend(fig, ax, ncol=3)
    save(fig, "4a_counter_false_sharing.png")

    # ---- 4b: false sharing and hot spots inside the table
    tf = load("4_table_fs.csv", 240)
    tf["variant"] = tf["strategy"] + "_S" + tf["stripes"].astype(str)
    t = tf.groupby(["variant", "workload", "threads"]).agg(mops=("mops", "median"), p99=("lat_p99_ns", "median")).reset_index()
    t.to_csv(PROC / "4_table_fs_summary.csv", index=False)
    print(t.pivot_table(index=["workload", "variant"], columns="threads", values="mops").round(2).to_string())
    fig, axes = plt.subplots(1, 2, figsize=(13, 5.2), sharey=False)
    styles = [("spin_pad1_S16", AQUA, "-", "spin, 16 stripes, padded"), ("spin_pad0_S16", AQUA, ":", "spin, 16 stripes, packed (1 line)"),
              ("spin_pad1_S256", BLUE, "-", "spin, 256 stripes, padded"), ("spin_pad0_S256", BLUE, ":", "spin, 256 stripes, packed"),
              ("mutex_pad1_S16", YELLOW, "-", "mutex, 16 stripes, padded"), ("mutex_pad0_S16", YELLOW, ":", "mutex, 16 stripes, packed"),
              ("spin_globalcount_S256", ORANGE, "--", "spin 256 padded + global atomic size counter"),
              ("mutex_globalcount_S256", INK2, "--", "mutex 256 padded + global atomic size counter")]
    for ax, w in zip(axes, ["update", "mixed"]):
        for v, col, ls, lab in styles:
            d = t[(t["variant"] == v) & (t["workload"] == w)].sort_values("threads")
            ax.plot(d["threads"], d["mops"], color=col, ls=ls, marker="o", ms=4, label=lab)
        ax.set_xticks([1, 2, 4, 6]); ax.set_xlabel("Threads"); ax.set_ylim(bottom=0)
        ax.set_title({"update": "update-heavy (50% insert / 50% erase)", "mixed": "mixed 70/30"}[w], fontsize=10)
    axes[0].set_ylabel("Million operations/s (n = 10^5)")
    title(fig, "4b  Inside the table: packed stripe locks and a global size counter are coherence hot spots",
          "Packed: 4-byte spinlocks (or 40-byte mutexes) side by side, so 16 spinlocks share one cache line; padded: one lock "
          "per 64-byte line. Global counter: one std::atomic size incremented/decremented by every successful insert/erase. "
          f"Median of 3 seeds. {THREAD_NOTE}.")
    fig_legend(fig, axes[0], ncol=2)
    save(fig, "4b_table_false_sharing.png")

    # ---- 5a: check-then-act
    rc = pd.read_csv(RAW / "5_racy_insert.csv")
    r = rc.groupby(["keys", "threads"]).agg(dup=("duplicates", "median"), lo=("duplicates", "min"), hi=("duplicates", "max"),
                                            runs=("ok", "size"), failed=("ok", lambda s: int((s == 0).sum()))).reset_index()
    r["dup_pct_of_keys"] = r["dup"] / r["keys"] * 100
    r.to_csv(PROC / "5_racy_insert_summary.csv", index=False)
    print(r.to_string(index=False))
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.6))
    kc = {64: ORANGE, 512: BLUE, 4096: AQUA, 65536: INK2}
    keys = sorted(r["keys"].unique()); thr = [1, 2, 4, 6]; w = 0.2
    for i, k in enumerate(keys):
        d = r[r["keys"] == k].set_index("threads").reindex(thr)
        x = np.arange(len(thr)) + (i - 1.5) * w
        axes[0].bar(x, d["dup"], w, color=kc[k], label=f"{k} distinct keys",
                    yerr=[d["dup"] - d["lo"], d["hi"] - d["dup"]], capsize=2, error_kw=dict(lw=0.8))
        axes[1].bar(x, d["failed"], w, color=kc[k])
        for xi, v in zip(x, d["dup"]): axes[0].text(xi, v + 0.08, f"{v:.0f}", ha="center", va="bottom", fontsize=7)
        for xi, v in zip(x, d["failed"]): axes[1].text(xi, v + 0.05, f"{v:.0f}", ha="center", va="bottom", fontsize=7)
    for ax in axes: ax.set_xticks(np.arange(len(thr)), [f"{t} thread" + ("s" if t > 1 else "") for t in thr])
    axes[0].set_ylabel("Duplicate keys (median, min-max)")
    axes[1].set_ylabel("Runs with >= 1 duplicate (of 5)"); axes[1].set_ylim(0, 5.6)
    ts = pd.read_csv(RAW / "1_tsan.csv")
    racy_w = int(ts[ts["mode"] == "racy_insert"]["tsan_warnings"].sum())
    unl = ts[ts["mode"] == "unlocked_find"]
    title(fig, "5a  Check-then-act: insert-if-absent from two locked calls creates duplicate keys",
          "if (!find(k)) insert_nocheck(k): each call holds the right stripe lock, but another thread can insert k between "
          "them. 100K attempts per thread, 64 stripes, no erases, so each key can race only once (on its first insert). "
          "ThreadSanitizer reported "
          f"{racy_w} warnings for this bug (no data race exists) but flagged the unlocked find in "
          f"{int((unl['tsan_warnings'] > 0).sum())}/{len(unl)} runs. 5 seeds per point.")
    fig_legend(fig, axes[0], ncol=4)
    save(fig, "5a_racy_insert.png")


if __name__ == "__main__":
    main()
