#!/usr/bin/env python3
"""Experiment 3: SMT x huge pages -> 3a (victim time per load), 3b (translation
interference isolated by swapping only the aggressor's page size)."""
import numpy as np
import pandas as pd

import oc_style as cs

VP = [128, 512, 1024, 2048, 4096, 8192]
T4K, THP = "chase:8192:1:0", "chase:8192:1:1"
raw = cs.load_pair("3_smt_x_thp.csv", 5 * len(VP) * 2 * 7)
if (raw["victim_cpu_seen"] != raw["victim_cpu"]).any():
    raise ValueError("victim migrated")
raw["vpages"] = raw["victim"].str.split(":").str[1].astype(int)
raw["vthp"] = raw["victim"].str.split(":").str[3].astype(int)
keys = ["vpages", "vthp", "aggressor", "placement"]
summ = cs.iqr_summary(raw, keys, "victim_ns_per_unit")
for col in ["agg_ns_per_unit", "victim_mhz", "victim_huge_KiB", "agg_huge_KiB"]:
    summ["median_" + col] = raw.groupby(keys)[col].median().values
summ.to_csv(cs.PROC / "3_smt_x_thp_summary.csv", index=False)

# Translation interference per trial: victim time with the 4 KiB-page thrasher minus the
# THP thrasher (same lines, same cache footprint), same trial and placement.
piv = raw.pivot_table(index=["vpages", "vthp", "placement", "trial"], columns="aggressor",
                      values="victim_ns_per_unit").reset_index()
piv["tlb_interference_ns"] = piv[T4K] - piv[THP]
ti = cs.iqr_summary(piv.dropna(subset=["tlb_interference_ns"]), ["vpages", "vthp", "placement"],
                    "tlb_interference_ns")
solo = summ[summ["placement"] == "solo"].set_index(["vpages", "vthp"])["median"]
ti["pct_of_solo"] = 100 * ti["median"] / ti.set_index(["vpages", "vthp"]).index.map(solo).values
ti.to_csv(cs.PROC / "3_translation_interference.csv", index=False)
print(summ.drop(columns=["min", "max", "q1", "q3"]).to_string(index=False))
print(ti.to_string(index=False))

spans = [p * 4 for p in VP]
SERIES = [("none", "solo", "alone", cs.INK2, "-", "o"),
          ("alu", "sibling", "sibling: ALU kernel (no memory)", cs.AQUA, "-", "^"),
          (THP, "sibling", "sibling: thrasher on THP", cs.YELLOW, "-", "s"),
          (T4K, "sibling", "sibling: thrasher on 4 KiB pages", cs.ORANGE, "-", "D"),
          (T4K, "other_core", "other P-core: thrasher on 4 KiB pages", cs.BLUE, "--", "D")]
fig, axes = cs.plt.subplots(1, 2, figsize=(13.5, 5.8), sharey=True)
for ax, vthp, name in zip(axes, [0, 1], ["Victim on 4 KiB pages", "Victim on 2 MiB THP"]):
    for agg, place, lab, color, ls, mk in SERIES:
        s = summ[(summ["vthp"] == vthp) & (summ["aggressor"] == agg) &
                 (summ["placement"] == place)].sort_values("vpages")
        ax.errorbar(s["vpages"] * 4, s["median"], yerr=cs.yerr(s), color=color, ls=ls, marker=mk,
                    capsize=3, label=lab)
    cs.size_axis(ax, spans, "Victim address span (8192 lines = 512 KiB of data, spread over span/4 KiB slots)")
    ax.axvline(2048 * 4, color=cs.MUTED, ls=":", lw=1, zorder=0)
    ax.set_title(name, loc="left", fontsize=10.5)
axes[0].set_ylabel("Victim time per dependent load (ns)")
axes[0].set_ylim(bottom=0)
cs.fig_legend(fig, axes[0], ncol=3)
a4 = summ[(summ["aggressor"] == T4K)]["median_agg_ns_per_unit"].median()
ah = summ[(summ["aggressor"] == THP)]["median_agg_ns_per_unit"].median()
cs.title(fig, "3a  SMT × huge pages: a sibling's translation pressure slows a 4 KiB-page victim",
         f"Victim pinned to CPU 0, 30 M loads, median of 5 trials, IQR whiskers. Thrasher = 8192 "
         f"lines, one per 4 KiB slot over 32 MiB: the 4 KiB and THP variants touch the same lines "
         f"(same cache footprint), only translation differs. The THP thrasher runs faster "
         f"({ah:.0f} vs {a4:.0f} ns/load), so it issues more loads. Dotted line: span of 2048 4 KiB "
         f"entries (reference).")
cs.save(fig, "3a_smt_x_thp_victim_latency.png")

fig, ax = cs.plt.subplots(figsize=(11, 5.4))
for vthp, place, lab, color, ls in [(0, "sibling", "4 KiB victim, thrasher on sibling", cs.ORANGE, "-"),
                                    (0, "other_core", "4 KiB victim, thrasher on other P-core", cs.BLUE, "--"),
                                    (1, "sibling", "THP victim, thrasher on sibling", cs.YELLOW, "-"),
                                    (1, "other_core", "THP victim, thrasher on other P-core", cs.AQUA, "--")]:
    s = ti[(ti["vthp"] == vthp) & (ti["placement"] == place)].sort_values("vpages")
    ax.errorbar(s["vpages"] * 4, s["median"], yerr=cs.yerr(s), color=color, ls=ls, marker="o",
                capsize=3, label=lab)
    if vthp == 0 and place == "sibling":
        for p, m, pc in zip(s["vpages"], s["median"], s["pct_of_solo"]):
            ax.annotate(f"+{pc:.0f}%", (p * 4, m), textcoords="offset points", xytext=(6, 6),
                        ha="left", fontsize=8, color=cs.INK2)
ax.axhline(0, color=cs.INK2, lw=1)
ax.axvline(2048 * 4, color=cs.MUTED, ls=":", lw=1, zorder=0)
cs.size_axis(ax, spans, "Victim address span (512 KiB of data)")
ax.set_ylabel("Victim ns/load: 4 KiB thrasher − THP thrasher")
cs.fig_legend(fig, ax, ncol=2)
cs.title(fig, "3b  Translation interference isolated: only the aggressor's page size changes",
         "Per trial, victim time with the 4 KiB-page thrasher minus with the THP thrasher (same "
         "cache lines), then median and IQR over 5 trials. Labels: interference as % of the "
         "victim's solo time. Positive = the sibling's page walks / TLB misses cost the victim "
         "time; the other-core curves are the control (no shared TLB).")
cs.save(fig, "3b_translation_interference.png")
