"""Exp 6-7: read-only thread scaling; correctness / validation pitfalls.

Plots: 6a_thread_scaling.png, 7a_pitfalls.png
"""

import numpy as np
import pandas as pd

from af_style import (AQUA, BLUE, FCOLOR, FILTERS, FLABEL, FMARK, INK2, MUTED, ORANGE, PROC, THREAD_NOTE, YELLOW,
                      fig_legend, iqr_summary, nlabel, plt, save, title, yerr, load)


def main():
    PROC.mkdir(parents=True, exist_ok=True)
    th = load("6_threads.csv", 108)
    th["mops"] = 1e3 / th["ns_per_op_med"]
    s = th.groupby(["filter", "n", "threads"]).agg(mops=("mops", "median"), q1=("mops", lambda x: x.quantile(.25)),
                                                  q3=("mops", lambda x: x.quantile(.75)), cpus=("cpus", "first")).reset_index()
    base = s[s["threads"] == 1].set_index(["filter", "n"])["mops"]
    s["speedup"] = s.apply(lambda r: r["mops"] / base[(r["filter"], r["n"])], axis=1)
    s.to_csv(PROC / "6_threads_summary.csv", index=False)
    print(s.to_string(index=False))
    ns = sorted(th["n"].unique())
    fig, axes = plt.subplots(1, len(ns), figsize=(13.5, 4.8))
    for ax, n in zip(axes, ns):
        for f in FILTERS:
            d = s[(s["filter"] == f) & (s["n"] == n)]
            ax.errorbar(d["threads"], d["mops"], yerr=[d["mops"] - d["q1"], d["q3"] - d["mops"]], marker=FMARK[f],
                        color=FCOLOR[f], label=FLABEL[f], capsize=3)
            for _, r in d.iterrows():
                if r["threads"] > 1:
                    ax.annotate(f"{r['speedup']:.1f}x", (r["threads"], r["mops"]), textcoords="offset points",
                                xytext=(4, 4), fontsize=7.5, color=FCOLOR[f])
        mb = th[th["n"] == n].groupby("filter")["bytes"].first() / 2**20
        ax.set_title(f"n = {nlabel(n)}  (" + ", ".join(f"{mb[f]:.0f} MiB" for f in FILTERS) + ")", fontsize=10)
        ax.set_xticks([1, 2, 4, 6]); ax.set_xlabel("Threads"); ax.set_ylim(bottom=0)
    axes[0].set_ylabel("Million lookups/s (50% negatives)")
    title(fig, "6a  Read-only lookups: ~2x on two P-cores, SMT adds most at the L3 edge, the LP E-cores slow everything",
          "Filters are immutable while queried, so threads share them without locks (OpenMP static split of 4M "
          "queries, so slow E-core threads become stragglers). Labels: speedup over 1 thread. " + THREAD_NOTE +
          ". Median of 3 seeds; whiskers = IQR.")
    fig_legend(fig, axes[0], ncol=3)
    save(fig, "6a_thread_scaling.png")

    # ---- 7a: pitfalls
    pt = load("7_pitfalls.csv", 50)
    # rows of one invocation are contiguous; a new run starts at each pitfall's first metric
    first = {"victim": "first_failure_load", "delete_nonmember": "nonmember_deletes_attempted",
             "bloom_double_hash": "bpk", "key32": "duplicate_keys"}
    pt["run"] = (pt["metric"] == pt["pitfall"].map(first)).cumsum()
    def val(p, v, m):
        return pt[(pt["pitfall"] == p) & (pt["variant"] == v) & (pt["metric"] == m)]["value"]
    rows = []
    fig, axs = plt.subplots(2, 2, figsize=(13, 9.6))
    axes = axs.ravel()
    # (1) victim stash vs drop
    ax = axes[0]
    st_fn, dr_fn = val("victim", "victim_stash", "false_negatives"), val("victim", "drop_victim", "false_negatives")
    dr_fail = val("victim", "drop_victim", "failures")
    ax.bar([0, 1], [st_fn.median(), dr_fn.median()], color=[AQUA, ORANGE], width=0.6)
    for x, v in zip([0, 1], [st_fn, dr_fn]):
        ax.text(x, v.median() + 0.4, f"{v.median():.0f}\n({v.min():.0f}-{v.max():.0f})", ha="center", fontsize=8)
    ax.set_xticks([0, 1], ["victim stash\n(stop at full)", "drop the evicted\nfingerprint"])
    ax.set_ylabel("False negatives among keys reported inserted")
    ax.set_title(f"Failed cuckoo insert\n(drop variant: {dr_fail.median():.0f} failed inserts)", fontsize=9.5)
    ax.set_ylim(0, max(dr_fn.max() * 1.35, 1))
    rows += [("victim", "stash false negatives (median)", st_fn.median()), ("victim", "drop false negatives (median)", dr_fn.median()),
             ("victim", "drop failed inserts (median)", dr_fail.median())]
    # (2) deleting non-members
    ax = axes[1]
    dn = pt[pt["pitfall"] == "delete_nonmember"].pivot_table(index=["run", "n"], columns="metric", values="value").reset_index()
    dn["lost_pct"] = dn["member_false_negatives"] / dn["n"] * 100
    g = dn.groupby("fbits").agg(lost=("lost_pct", "median"), lo=("lost_pct", "min"), hi=("lost_pct", "max"),
                                removed=("nonmember_deletes_that_removed_something", "median")).reset_index()
    ax.bar(np.arange(len(g)), g["lost"], color=ORANGE, width=0.6)
    for i, r in g.iterrows():
        ax.text(i, r["lost"] * 1.03 + 0.02, f"{r['lost']:.2f}%\n({r['removed']:.0f} deletes\nhit a member)", ha="center", fontsize=8)
    ax.set_xticks(np.arange(len(g)), [f"f = {int(f)}" for f in g["fbits"]])
    ax.set_ylabel("Members lost (now false negatives), % of 1M")
    ax.set_title("Deleting 1M never-inserted keys\nfrom a 1M-key cuckoo filter", fontsize=9.5)
    ax.set_ylim(0, g["lost"].max() * 1.45)
    for _, r in g.iterrows():
        rows.append(("delete_nonmember", f"f={int(r['fbits'])} members lost %", r["lost"]))
    # (3) Bloom double hashing
    ax = axes[2]
    dh = pt[pt["pitfall"] == "bloom_double_hash"].pivot_table(index=["run", "variant"], columns="metric", values="value").reset_index()
    gg = dh.groupby(["bpk", "variant"]).agg(fpr=("fpr", "median"), model=("model_fpr", "median"), k=("k", "first")).reset_index()
    bpks = sorted(gg["bpk"].unique()); w = 0.27
    for j, (v, c, lab) in enumerate([("independent_bits", BLUE, "independent 9-bit fields"), ("double_hash", ORANGE, "double hashing a + i*d")]):
        d = gg[gg["variant"] == v].set_index("bpk").loc[bpks]
        ax.bar(np.arange(len(bpks)) + (j - 0.5) * w, d["fpr"] * 100, w, color=c, label=lab)
    m = gg[gg["variant"] == "independent_bits"].set_index("bpk").loc[bpks]
    ax.scatter(np.arange(len(bpks)), m["model"] * 100, marker="_", s=400, color=INK2, zorder=5, label="model")
    for i, b in enumerate(bpks):
        r = gg[(gg["bpk"] == b)].set_index("variant")
        ratio = r.loc["double_hash", "fpr"] / r.loc["independent_bits", "fpr"]
        ax.text(i + 0.5 * w, r.loc["double_hash", "fpr"] * 100 * 1.15, f"{ratio:.1f}x", ha="center", fontsize=8)
        rows.append(("bloom_double_hash", f"bpk={b:g} k={int(r.loc['double_hash', 'k'])} fpr ratio", ratio))
    ax.set_yscale("log"); ax.set_xticks(np.arange(len(bpks)), [f"{b:g} bits/key (k = {int(gg[gg['bpk'] == b]['k'].iloc[0])})" for b in bpks])
    ax.set_ylim(gg["fpr"].min() * 100 / 3, gg["fpr"].max() * 100 * 3)
    ax.set_ylabel("Blocked Bloom FPR, % (log)"); ax.legend(fontsize=8, loc="upper right")
    ax.set_title("Same blocked Bloom filter, two ways to pick the k bits in its 512-bit block\n(labels: double-hash FPR / independent FPR)", fontsize=9.5)
    # (4) 32-bit key universe
    ax = axes[3]
    k = pt[pt["pitfall"] == "key32"]
    naive = k[k["metric"] == "naive_fpr_all_random_queries"]["value"]
    true_ = k[k["metric"] == "true_fpr_nonmembers_only"]["value"]
    model = k[k["metric"] == "model_fpr"]["value"]
    dup = k[k["metric"] == "duplicate_keys"]["value"]
    raw_ok = k[(k["variant"] == "xor_raw_keys") & (k["metric"] == "build_ok")]["value"]
    raw_att = k[(k["variant"] == "xor_raw_keys") & (k["metric"] == "attempts")]["value"]
    raw_s = k[(k["variant"] == "xor_raw_keys") & (k["metric"] == "build_s")]["value"]
    vals = [naive.median() * 100, true_.median() * 100, model.median() * 100]
    ax.bar([0, 1, 2], vals, color=[ORANGE, BLUE, MUTED], width=0.6)
    for x, v in zip([0, 1, 2], vals):
        ax.text(x, v * 1.03, f"{v:.3f}%", ha="center", fontsize=8)
    ax.set_xticks([0, 1, 2], ["naive: random\n32-bit queries", "non-members\nonly", "model\n2^-10"])
    ax.set_ylabel("Measured FPR of a 10-bit XOR filter, %")
    ax.set_title(f"10M random 32-bit keys ({dup.median():.0f} duplicates). XOR build on the raw keys:\n"
                 f"{int(raw_ok.sum())}/{len(raw_ok)} succeeded (gave up after {raw_att.median():.0f} attempts, {raw_s.median():.0f} s); "
                 "deduplicated keys: built first try", fontsize=9.5)
    ax.set_ylim(0, max(vals) * 1.3)
    rows += [("key32", "duplicates (median)", dup.median()), ("key32", "naive FPR %", vals[0]),
             ("key32", "true FPR %", vals[1]), ("key32", "model %", vals[2]), ("key32", "raw-key builds succeeded", raw_ok.sum())]
    title(fig, "7a  AI-resilience checkpoint: four ways a filter (or its evaluation) looks right and is wrong",
          "(1) dropping the evicted fingerprint after max kicks turns failed inserts into false negatives; (2) cuckoo "
          "delete trusts the caller: deleting a non-member that is a false positive erases a member; (3) double hashing "
          "inside a cache-line block inflates FPR; (4) a 32-bit key universe has duplicates (XOR peeling can never "
          "finish) and random 'negatives' that are members. Medians over 5 seeds (1, 2) or 3 seeds (3, 4).")
    save(fig, "7a_pitfalls.png")
    pd.DataFrame(rows, columns=["pitfall", "metric", "value"]).to_csv(PROC / "7_pitfalls_summary.csv", index=False)
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()
