"""Exp 1-2: correctness (self-test, measured vs model FPR) and space vs accuracy.

Plots: 1a_fpr_vs_model.png, 2a_space_vs_accuracy.png, 2b_targets_bpe_build.png
"""

import numpy as np
import pandas as pd

from af_style import (FCOLOR, FILTERS, FLABEL, FMARK, INK2, MUTED, PROC, RAW, fig_legend, iqr_summary,
                      nlabel, plain_log, plt, save, title, yerr, load)


def main():
    PROC.mkdir(parents=True, exist_ok=True)
    # test,result,detail,<4 tail fields>; the detail text may itself contain commas
    lines = (RAW / "1_selftest.csv").read_text().splitlines()[1:]
    recs = []
    for ln in lines:
        head, rest = ln.split(",", 2)[:2], ln.split(",", 2)[2]
        detail, *tail = rest.rsplit(",", 4)
        recs.append(head + [detail] + tail)
    st = pd.DataFrame(recs, columns=["test", "result", "detail", "trial", "ac_online", "battery_pct", "time"])
    n_pass, n_fail = int((st["result"] == "pass").sum()), int((st["result"] != "pass").sum())
    print(f"selftest: {n_pass} pass, {n_fail} fail")
    if n_fail:
        raise SystemExit("self-test failures recorded")

    sw = load("2_space.csv", 75)
    tg = load("2_space_targets.csv", 81)
    for d in (sw, tg):
        if (d["failed"] != 0).any():
            raise SystemExit("a build failed in the space experiment")
    allr = pd.concat([sw.assign(src="sweep"), tg.assign(src="target")], ignore_index=True)

    # ---- 1a: measured FPR vs each filter's model, every configuration and trial
    allr["ratio"] = allr["fpr"] / allr["fpr_model"]
    # 95% interval of a binomial proportion (normal approx.) relative to the model
    allr["ci_rel"] = 1.96 * np.sqrt(allr["fpr_model"] / allr["negatives"]) / allr["fpr_model"]
    allr["within_ci"] = (allr["ratio"] - 1).abs() <= allr["ci_rel"]
    rat = allr.groupby("filter").agg(configs=("ratio", "size"), ratio_median=("ratio", "median"),
                                     ratio_min=("ratio", "min"), ratio_max=("ratio", "max"),
                                     within_95ci=("within_ci", "mean")).reset_index()
    rat.to_csv(PROC / "1_fpr_vs_model.csv", index=False)
    print(rat.to_string(index=False))

    fig, ax = plt.subplots(figsize=(7.2, 5.4))
    lo, hi = 3e-6, 0.3
    ax.plot([lo, hi], [lo, hi], color=MUTED, lw=1, ls="--", label="measured = model")
    for f in FILTERS:
        d = allr[allr["filter"] == f]
        ax.scatter(d["fpr_model"], d["fpr"], s=26, marker=FMARK[f], color=FCOLOR[f], alpha=0.75,
                   label=FLABEL[f], edgecolor="none")
    ax.set_xscale("log"); ax.set_yscale("log"); ax.set_xlim(lo, hi); ax.set_ylim(lo, hi)
    from matplotlib.ticker import FixedLocator, NullLocator
    dec = [1e-5, 1e-4, 1e-3, 1e-2, 1e-1]
    for a in (ax.xaxis, ax.yaxis):
        a.set_major_locator(FixedLocator(dec)); a.set_minor_locator(NullLocator())
    ax.set_xticks(dec, ["0.001%", "0.01%", "0.1%", "1%", "10%"]); ax.set_yticks(dec, ["0.001%", "0.01%", "0.1%", "1%", "10%"])
    ax.set_xlabel("Model false-positive rate"); ax.set_ylabel("Measured false-positive rate (10M negatives)")
    title(fig, "1a  Achieved false-positive rate matches each filter's model",
          f"Every space configuration and trial ({len(allr)} builds, n = 1M-10M keys). FPR measured on 10M "
          "fresh keys that are provably not in the set. Models: blocked Bloom = Poisson mixture over block "
          "occupancy; XOR = 2^-f; cuckoo = 1-(1-1/(2^f-1))^(8*load). Self-test: "
          f"{n_pass}/{n_pass + n_fail} cases pass (no false negatives anywhere).")
    fig_legend(fig, ax, ncol=4)
    save(fig, "1a_fpr_vs_model.png")

    # ---- 2a: bits per entry vs achieved FPR
    g = sw.groupby(["filter", "param"]).agg(bpe=("bpe", "median"), fpr=("fpr", "median"),
                                            fpr_min=("fpr", "min"), fpr_max=("fpr", "max"),
                                            model=("fpr_model", "median"), k=("k", "first"),
                                            load=("load_or_fill", "median")).reset_index()
    g.to_csv(PROC / "2_space_sweep_summary.csv", index=False)
    fig, ax = plt.subplots(figsize=(9, 5.6))
    eps = np.logspace(np.log10(5e-6), np.log10(0.3), 100)
    ax.plot(np.log2(1 / eps), eps, color=INK2, lw=1.2, ls=":", label="lower bound log2(1/e)")
    ax.plot(1.44 * np.log2(1 / eps), eps, color=MUTED, lw=1.2, ls="--", label="ideal Bloom 1.44 log2(1/e)")
    for f in FILTERS:
        d = g[g["filter"] == f].sort_values("bpe")
        ax.errorbar(d["bpe"], d["fpr"], yerr=[d["fpr"] - d["fpr_min"], d["fpr_max"] - d["fpr"]],
                    marker=FMARK[f], color=FCOLOR[f], label=FLABEL[f] + " (sweep)", capsize=2)
        lab = {"bloom": "bits/key", "xor": "f", "cuckoo": "f"}[f]
        for _, r in d.iterrows():
            if f == "bloom" and r["param"] in (4, 12, 16, 24) or f != "bloom" and r["param"] in (4, 8, 12, 16):
                off, ha = ((5, 4), "left") if f != "cuckoo" else ((9, -9), "left")
                if f == "xor":
                    off, ha = ((-6, -10), "right")
                ax.annotate(f"{lab}={r['param']:g}", (r["bpe"], r["fpr"]), textcoords="offset points",
                            xytext=off, ha=ha, fontsize=7.5, color=FCOLOR[f])
    t10 = tg[tg["n"] == 10_000_000].groupby(["filter", "target_fpr"]).agg(bpe=("bpe", "median"), fpr=("fpr", "median")).reset_index()
    for f in FILTERS:
        d = t10[t10["filter"] == f]
        ax.scatter(d["bpe"], d["fpr"], s=90, facecolor="none", edgecolor=FCOLOR[f], lw=1.6, zorder=5)
    for t in (0.05, 0.01, 0.001):
        ax.axhline(t, color=MUTED, lw=0.7, ls="-", zorder=0)
        ax.text(31.5, t * 1.08, f"target {t * 100:g}%", ha="right", va="bottom", fontsize=7.5, color=INK2)
    ax.set_yscale("log"); plain_log(ax, "y"); ax.set_ylim(5e-6, 0.3); ax.set_xlim(2, 32)
    ax.set_xlabel("Measured bits per entry (filter bytes x 8 / keys)")
    ax.set_ylabel("Achieved false-positive rate")
    title(fig, "2a  Space vs. accuracy: XOR stays closest to the bound at every FPR",
          "n = 1M keys; lines sweep bits/key (Bloom) or fingerprint width f (XOR, cuckoo at 94% load); median of 3 seeds, "
          "whiskers = min-max. Hollow circles = each filter sized by its own model for the 5% / 1% / 0.1% targets at "
          "n = 10M. XOR costs 1.23 f bits/key; cuckoo costs f/0.94 bits/key but needs 3 more fingerprint bits (8 slots probed); "
          "blocked Bloom tracks the ideal Bloom line at high FPR and falls away below ~0.5% (uneven block loads), where cuckoo overtakes it.")
    fig_legend(fig, ax, ncol=3)
    save(fig, "2a_space_vs_accuracy.png")

    # ---- 2b: target configurations: bits per entry and build throughput
    ts = tg.groupby(["filter", "target_fpr", "n"]).agg(param=("param", "first"), k=("k", "first"),
                                                       bpe=("bpe", "median"), fpr=("fpr", "median"),
                                                       fpr_min=("fpr", "min"), fpr_max=("fpr", "max"),
                                                       build_mkeys=("build_mkeys_s", "median"),
                                                       build_s=("build_s", "median"),
                                                       attempts=("attempts_or_kicks", "median"),
                                                       load=("load_or_fill", "median")).reset_index()
    ts.to_csv(PROC / "2_targets_summary.csv", index=False)
    fig, axes = plt.subplots(1, 2, figsize=(12, 5), gridspec_kw={"width_ratios": [1.15, 1]})
    ax = axes[0]
    targets = [0.05, 0.01, 0.001]; w = 0.26
    for i, f in enumerate(FILTERS):
        d = ts[(ts["filter"] == f) & (ts["n"] == 10_000_000)].set_index("target_fpr").loc[targets]
        x = np.arange(3) + (i - 1) * w
        ax.bar(x, d["bpe"], w, color=FCOLOR[f], label=FLABEL[f])
        for xi, (_, r) in zip(x, d.iterrows()):
            p = f"k={r['k']:g}" if f == "bloom" else f"f={r['param']:g}"
            ax.text(xi, r["bpe"] + 0.3, f"{r['bpe']:.1f}\n{r['fpr'] * 100:.3g}%\n{p}", ha="center", va="bottom", fontsize=7)
    ax.set_xticks(np.arange(3), [f"target {t * 100:g}%" for t in targets])
    ax.set_ylabel("Bits per entry (n = 10M)"); ax.set_ylim(0, 22)
    ax.set_title("Bits per entry; labels: bits/entry, achieved FPR, k or f", fontsize=10)
    ax = axes[1]
    for f in FILTERS:
        d = tg[(tg["filter"] == f) & (tg["target_fpr"] == 0.01)]
        a = iqr_summary(d, ["n"], "build_mkeys_s")
        ax.errorbar(a["n"], a["median"], yerr=yerr(a), marker=FMARK[f], color=FCOLOR[f], capsize=3)
        for _, r in a.iterrows():
            ax.annotate(f"{r['median']:.1f}", (r["n"], r["median"]), textcoords="offset points", xytext=(6, 2),
                        fontsize=7.5, color=FCOLOR[f])
    ax.set_xscale("log"); ax.set_xticks([1e6, 5e6, 1e7], ["1M", "5M", "10M"]); ax.minorticks_off()
    ax.set_xlabel("Keys"); ax.set_ylabel("Build / insert throughput (million keys/s, 1 thread)")
    ax.set_title("Construction cost at the 1% target", fontsize=10)
    ax.set_ylim(bottom=0)
    title(fig, "2b  Sized for the same target, XOR needs the fewest bits; it also builds the slowest and cannot add keys",
          "Each filter sized by its own model: Bloom bits/key and k from the blocked model; XOR f = ceil(log2(1/target)); "
          "cuckoo f = smallest width meeting the target at 94% load. Build = hashing + insertion (Bloom, cuckoo) or "
          "hypergraph peeling + assignment (XOR). Median of 3 seeds; whiskers = IQR.")
    fig_legend(fig, axes[0], ncol=3)
    save(fig, "2b_targets_bpe_build.png")
    print(ts[ts["n"] == 10_000_000][["filter", "target_fpr", "param", "k", "bpe", "fpr", "build_mkeys", "load"]].to_string(index=False))


if __name__ == "__main__":
    main()
