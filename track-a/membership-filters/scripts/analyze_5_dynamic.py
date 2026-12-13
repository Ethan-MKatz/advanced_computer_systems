"""Exp 5: dynamic behaviour: cuckoo insert/delete vs load factor, evictions, failure load;
Bloom overfill.

Plots: 5a_cuckoo_insert_delete.png, 5b_occupancy_lookup_fpr.png, 5c_cuckoo_max_load.png
"""

import numpy as np
import pandas as pd

from af_style import (AQUA, BLUE, FCOLOR, INK2, MUTED, ORANGE, PROC, YELLOW, fig_legend, nlabel, plain_log, plt,
                      save, title, load)

FB_COLOR = {8: BLUE, 12: ORANGE, 16: AQUA}


def main():
    PROC.mkdir(parents=True, exist_ok=True)
    dy = load("5_dynamic.csv", 100)
    ck = dy[dy["filter"] == "cuckoo"].copy()
    bl = dy[dy["filter"] == "bloom"].copy()
    # integrity: every cuckoo run ended full with no false negatives and an empty table after deletes
    summ = ck[ck["phase"] == "summary"]
    empt = ck[ck["phase"] == "empty_check"]
    if not (summ["status"] == "fn=0").all() or not (empt["status"] == "empty").all():
        raise SystemExit("dynamic integrity check failed")
    print(f"cuckoo runs: {len(summ)}; all full-load checks fn=0; all {len(empt)} tables empty after deletes")

    ins = ck[ck["phase"] == "insert"].copy(); ins["lb"] = (ins["load"] * 100).round().astype(int)
    dele = ck[ck["phase"] == "delete"].copy(); dele["lb"] = (dele["load"] * 100).round().astype(int)
    agg_i = ins.groupby(["n", "param", "lb"]).agg(load=("load", "median"), ns=("ns_per_op", "median"),
                                                 kicks=("kicks_per_op", "median"), pos=("lookup_pos_ns", "median"),
                                                 neg=("lookup_neg_ns", "median"), fpr=("fpr", "median"),
                                                 model=("fpr_model", "median")).reset_index()
    agg_d = dele.groupby(["n", "param", "lb"]).agg(load=("load", "median"), ns=("ns_per_op", "median"),
                                                  pos=("lookup_pos_ns", "median")).reset_index()
    agg_i.to_csv(PROC / "5_cuckoo_insert_by_load.csv", index=False)
    agg_d.to_csv(PROC / "5_cuckoo_delete_by_load.csv", index=False)
    s2 = summ.groupby(["n", "param"]).agg(full_load_med=("load", "median"), full_load_min=("load", "min"),
                                          full_load_max=("load", "max"), kicks_per_insert=("kicks_per_op", "median")).reset_index()
    s2.to_csv(PROC / "5_cuckoo_full_summary.csv", index=False)
    print(s2.to_string(index=False))
    for n in sorted(ins["n"].unique()):
        for f in (8, 12, 16):
            a = agg_i[(agg_i["n"] == n) & (agg_i["param"] == f)].set_index("lb")
            d = agg_d[(agg_d["n"] == n) & (agg_d["param"] == f)]
            pick = [x for x in (10, 50, 80, 90, 95) if x in a.index]
            print(f"n={nlabel(n)} f={f}: insert ns " + ", ".join(f"{x}%={a.loc[x, 'ns']:.0f}" for x in pick)
                  + f"; kicks@90%={a.loc[90, 'kicks']:.2f}; delete ns median={d['ns'].median():.0f}")

    # ---- 5a: insert cost, kicks, delete cost vs load
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.8))
    for n, ls in [(10_000_000, "-"), (1_000_000, "--")]:
        for f in (8, 12, 16):
            a = agg_i[(agg_i["n"] == n) & (agg_i["param"] == f)]
            lab = f"f = {f}, {nlabel(n)} slots"
            axes[0].plot(a["load"] * 100, a["ns"], ls=ls, color=FB_COLOR[f], lw=1.6, label=lab)
            axes[1].plot(a["load"] * 100, a["kicks"].clip(lower=1e-4), ls=ls, color=FB_COLOR[f], lw=1.6)
            d = agg_d[(agg_d["n"] == n) & (agg_d["param"] == f)]
            axes[2].plot(d["load"] * 100, d["ns"], ls=ls, color=FB_COLOR[f], lw=1.6)
    axes[0].set_yscale("log"); plain_log(axes[0], "y")
    axes[0].set_ylabel("ns per insert (window of 1% of capacity)")
    axes[1].set_yscale("log"); axes[1].set_ylabel("Evictions (kicks) per insert, log")
    axes[1].set_ylim(1e-4, 100)
    axes[2].set_ylabel("ns per delete (window of 1% of capacity)"); axes[2].set_ylim(bottom=0)
    axes[2].invert_xaxis()
    for ax, t in zip(axes, ["Insert cost", "Evictions", "Delete cost (filter emptied in random order)"]):
        ax.set_xlabel("Load factor at end of window, %"); ax.set_title(t, fontsize=10)
    title(fig, "5a  Cuckoo insert cost climbs steeply past ~80% load (evictions); delete cost stays flat",
          "Fresh keys inserted until the filter reports full (one victim stashed, nothing lost), then every key deleted "
          "in random order. Solid = 10M slots (DRAM-sized), dashed = 1M slots; median of 3 seeds per 1% window. "
          "Every run: no false negatives at full load, table verified empty at the end.")
    fig_legend(fig, axes[0], ncol=6)
    save(fig, "5a_cuckoo_insert_delete.png")

    # ---- 5b: lookup cost and FPR vs occupancy; Bloom overfill
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.8))
    pr = agg_i.dropna(subset=["fpr"])
    for n, ls in [(10_000_000, "-"), (1_000_000, "--")]:
        a = pr[(pr["n"] == n) & (pr["param"] == 12)]
        axes[0].plot(a["load"] * 100, a["pos"], ls=ls, marker="o", ms=3, color=BLUE, label=f"positive, {nlabel(n)} slots")
        axes[0].plot(a["load"] * 100, a["neg"], ls=ls, marker="s", ms=3, color=ORANGE, label=f"negative, {nlabel(n)} slots")
    axes[0].set_ylabel("ns per lookup (f = 12, 500K queries, best of 3)"); axes[0].set_ylim(bottom=0)
    axes[0].set_xlabel("Load factor, %"); axes[0].set_title("Cuckoo lookup cost vs load", fontsize=10)
    axes[0].legend(fontsize=7.5, loc="center right")
    for f in (8, 12, 16):
        a = pr[(pr["n"] == 10_000_000) & (pr["param"] == f)]
        axes[1].plot(a["load"] * 100, a["fpr"], marker="o", ms=3, color=FB_COLOR[f], label=f"f = {f} measured")
        axes[1].plot(a["load"] * 100, a["model"], color=FB_COLOR[f], ls=":", lw=1.2)
    axes[1].set_yscale("log"); plain_log(axes[1], "y"); axes[1].set_xlabel("Load factor, %")
    axes[1].set_ylabel("FPR (2M fresh negatives); dotted = model")
    axes[1].set_title("Cuckoo FPR grows linearly with occupancy (10M slots)", fontsize=10)
    axes[1].legend(fontsize=7.5)
    b = bl.copy(); b["fill"] = b["status"].str.replace("fill=", "").astype(float)
    bb = b.groupby(["n", "load"]).agg(fpr=("fpr", "median"), model=("fpr_model", "median"), ns=("ns_per_op", "median"),
                                      fill=("fill", "median"), neg=("lookup_neg_ns", "median")).reset_index()
    bb.to_csv(PROC / "5_bloom_overfill.csv", index=False)
    for n, ls in [(10_000_000, "-"), (1_000_000, "--")]:
        a = bb[bb["n"] == n]
        axes[2].plot(a["load"] * 100, a["fpr"], ls=ls, color=FCOLOR["bloom"], marker="o", ms=3, label=f"measured, {nlabel(n)} design")
    a = bb[bb["n"] == 10_000_000]
    axes[2].plot(a["load"] * 100, a["model"], color=INK2, ls=":", label="blocked model")
    axes[2].axhline(0.01, color=MUTED, lw=0.8); axes[2].axvline(100, color=MUTED, lw=0.8)
    axes[2].text(102, 0.012, "design point: 1% FPR", fontsize=7.5, color=INK2)
    axes[2].set_yscale("log"); plain_log(axes[2], "y")
    axes[2].set_xlabel("Keys inserted, % of design size"); axes[2].set_ylabel("Bloom FPR (2M fresh negatives)")
    axes[2].set_title("Bloom never refuses an insert; it silently degrades", fontsize=10)
    axes[2].legend(fontsize=7.5)
    title(fig, "5b  Occupancy: cuckoo FPR rises with load and the filter stops at ~96%; an overfilled Bloom filter keeps accepting",
          "Lookup cost and FPR measured every 5% of load during the insert sweep of 5a (median of 3 seeds). Bloom sized "
          "for 1% at its design n, then filled to 2x in 5% steps.")
    save(fig, "5b_occupancy_lookup_fpr.png")
    print(bb[bb["load"].isin([0.5, 1.0, 1.5, 2.0])].to_string(index=False))

    # ---- 5c: load at first failure vs fingerprint width and table size
    ml = load("5_max_load.csv", 90)
    ml = ml[ml["phase"] == "summary"]
    if not (ml["status"] == "fn=0").all():
        raise SystemExit("max-load runs recorded false negatives")
    mls = ml.groupby(["n", "param"]).agg(med=("load", "median"), lo=("load", "min"), hi=("load", "max"),
                                         seeds=("load", "size")).reset_index()
    mls.to_csv(PROC / "5_max_load_summary.csv", index=False)
    print(mls.to_string(index=False))
    fig, ax = plt.subplots(figsize=(9, 5))
    ncol = {65536: AQUA, 1_000_000: BLUE, 10_000_000: ORANGE}
    for k, n in enumerate(sorted(ml["n"].unique())):
        d = ml[ml["n"] == n]
        x = d["param"] + (k - 1) * 0.25
        ax.scatter(x, d["load"] * 100, s=18, color=ncol[n], alpha=0.8, label=f"{nlabel(n)} slots ({len(d) // 6} seeds each)")
        m = mls[mls["n"] == n]
        ax.plot(m["param"] + (k - 1) * 0.25, m["med"] * 100, color=ncol[n], lw=1)
    ax.set_xticks([4, 6, 8, 10, 12, 16]); ax.set_xlabel("Fingerprint bits f")
    ax.set_ylabel("Load factor when the first insert fails, %")
    title(fig, "5c  Load at first failure: ~96% for f >= 6 at every size; 4-bit fingerprints fail early in big tables",
          "Partial-key cuckoo hashing derives the alternate bucket from the fingerprint, so an f-bit fingerprint gives "
          "at most 2^f - 1 = 15 distinct alternate-bucket offsets at f = 4, too few to spread a 2.5M-bucket table. "
          "4 slots/bucket, max 500 kicks, fill-only runs, 5 seeds per point (line = median).")
    fig_legend(fig, ax, ncol=3)
    save(fig, "5c_cuckoo_max_load.png")


if __name__ == "__main__":
    main()
