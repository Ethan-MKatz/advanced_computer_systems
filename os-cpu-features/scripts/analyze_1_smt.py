#!/usr/bin/env python3
"""Experiment 1: SMT interference matrix -> 1a (slowdown heatmaps), 1b (SMT-specific
penalty), 1c (combined throughput of same-kernel pairs: SMT yield)."""
import numpy as np
import pandas as pd

import oc_style as cs

VICTIMS = ["alu", "chase:4:64:1", "chase:256:64:1", "chase:16384:64:1", "stream:262144:1"]
AGGS = ["alu", "stream:16:1", "stream:1024:1", "stream:262144:1", "chase:16384:64:1"]
raw = cs.load_pair("1_smt_matrix.csv", 5 * len(VICTIMS) * (1 + 2 * len(AGGS)))
bad = raw[(raw["victim_cpu_seen"] != raw["victim_cpu"])]
if len(bad):
    raise ValueError(f"victim migrated in {len(bad)} rows")

keys = ["victim", "aggressor", "placement"]
summ = cs.iqr_summary(raw, keys, "victim_ns_per_unit")
for col in ["victim_mhz", "agg_mhz", "agg_ns_per_unit", "victim_nivcsw", "victim_huge_KiB", "agg_huge_KiB"]:
    summ["median_" + col] = raw.groupby(keys)[col].median().values
solo = summ[summ["placement"] == "solo"].set_index("victim")["median"]
summ["slowdown_vs_solo"] = summ["median"] / summ["victim"].map(solo)
oc = summ[summ["placement"] == "other_core"].set_index(["victim", "aggressor"])["median"]
summ["sibling_over_other_core"] = np.where(
    summ["placement"] == "sibling",
    summ["median"] / summ.set_index(["victim", "aggressor"]).index.map(oc).values, np.nan)
summ.to_csv(cs.PROC / "1_smt_matrix_summary.csv", index=False)
print(summ[["victim", "aggressor", "placement", "median", "slowdown_vs_solo",
            "sibling_over_other_core", "median_victim_mhz"]].to_string(index=False))

vl = [cs.kernel_label(v) for v in VICTIMS]
al = [cs.kernel_label(a) for a in AGGS]
UNIT = {"alu": "ns/iter", "chase": "ns/load", "stream": "ns/line"}


def matrix(place, col="slowdown_vs_solo"):
    s = summ[summ["placement"] == place].set_index(["victim", "aggressor"])[col]
    return np.array([[s[(v, a)] for a in AGGS] for v in VICTIMS])


# ---- 1a: slowdown heatmaps, sibling vs other core -------------------------------------
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm  # noqa: E402

cmap = LinearSegmentedColormap.from_list(
    "div", [(0, "#1baf7a"), (0.5, "#fcfcfb"), (0.75, "#eb6834"), (1, "#8a2a0a")])
m_sib, m_oc = matrix("sibling"), matrix("other_core")
vmax = max(m_sib.max(), m_oc.max())
norm = TwoSlopeNorm(vcenter=1.0, vmin=min(0.8, m_sib.min(), m_oc.min()), vmax=vmax)
fig, axes = cs.plt.subplots(1, 2, figsize=(13, 5.8), sharey=True)
for ax, m, name in zip(axes, [m_sib, m_oc], [f"Aggressor on SMT sibling (CPU 1)",
                                             f"Aggressor on another P-core (CPU 2): control"]):
    ax.imshow(m, cmap=cmap, norm=norm, aspect="auto")
    ax.grid(False)
    for i in range(len(VICTIMS)):
        for j in range(len(AGGS)):
            ax.text(j, i, f"{m[i, j]:.2f}×", ha="center", va="center", fontsize=9,
                    color="white" if m[i, j] > 2.2 else cs.INK)
    ax.set_xticks(range(len(AGGS)), al, rotation=25, ha="right")
    ax.set_yticks(range(len(VICTIMS)), [f"{l}\nsolo {solo[v]:.1f} {UNIT[v.split(':')[0]]}"
                                        for l, v in zip(vl, VICTIMS)])
    ax.set_title(name, loc="left", fontsize=10.5)
    ax.set_xlabel("Aggressor kernel")
axes[0].set_ylabel("Victim kernel (pinned to CPU 0)")
cs.title(fig, "1a  Victim slowdown vs running alone (median time per unit ÷ solo median)",
         "5 trials per cell, configs interleaved. 1.00× = no interference; green < 1 = victim got "
         "faster. Sibling shares the core's ports, L1D, L2 and TLBs; the other P-core shares only "
         "L3, memory and the package power budget. All buffers use THP (verified), so the cells "
         "measure cache/port sharing, not translation.")
cs.save(fig, "1a_smt_slowdown_heatmap.png")

# ---- 1b: SMT-specific penalty = sibling / other core ----------------------------------
fig, ax = cs.plt.subplots(figsize=(12, 5.6))
x = np.arange(len(VICTIMS))
w = 0.16
COLORS = [cs.BLUE, cs.AQUA, cs.YELLOW, cs.ORANGE, "#7a5bd1"]
sib = summ[summ["placement"] == "sibling"].set_index(["victim", "aggressor"])
for k, (a, color) in enumerate(zip(AGGS, COLORS)):
    vals = [sib.loc[(v, a), "sibling_over_other_core"] for v in VICTIMS]
    ax.bar(x + (k - 2) * w, vals, w * 0.92, color=color, label=cs.kernel_label(a))
ax.axhline(1, color=cs.INK2, lw=1)
ax.set_xticks(x, vl)
ax.set_ylabel("Victim time, sibling ÷ other-core (×)")
ax.set_xlabel("Victim kernel")
cs.fig_legend(fig, ax, ncol=5, title="Aggressor:", alignment="left")
cs.title(fig, "1b  SMT-specific penalty: what sharing a physical core costs beyond sharing the chip",
         "Ratio of victim medians with the same aggressor on the sibling vs on another P-core. "
         "Dividing by the other-core result (not by solo) removes effects common to both "
         "placements: shared L3/DRAM bandwidth and package frequency.")
cs.save(fig, "1b_smt_specific_penalty.png")

# ---- 1c: SMT yield for same-kernel pairs -----------------------------------------------
pairs = [("alu", "alu"), ("chase:16384:64:1", "chase:16384:64:1"),
         ("stream:262144:1", "stream:262144:1")]
rows = []
for v, a in pairs:
    for place in ["sibling", "other_core"]:
        r = raw[(raw["victim"] == v) & (raw["aggressor"] == a) & (raw["placement"] == place)]
        y = (1 / r["victim_ns_per_unit"] + 1 / r["agg_ns_per_unit"]) * solo[v]
        rows.append(dict(kernel=v, placement=place, median=y.median(), q1=y.quantile(.25),
                         q3=y.quantile(.75), n=len(y)))
yld = pd.DataFrame(rows)
yld.to_csv(cs.PROC / "1c_smt_yield.csv", index=False)
print(yld.to_string(index=False))
fig, ax = cs.plt.subplots(figsize=(10, 5.2))
x = np.arange(len(pairs))
for k, (place, color, name) in enumerate([("sibling", cs.ORANGE, "two threads on one core (SMT siblings)"),
                                          ("other_core", cs.BLUE, "two threads on two P-cores")]):
    s = yld[yld["placement"] == place].set_index("kernel").loc[[p[0] for p in pairs]]
    bars = ax.bar(x + (k - 0.5) * 0.38, s["median"], 0.36, yerr=cs.yerr(s), capsize=3,
                  color=color, ecolor=cs.INK2, label=name)
    for b, m in zip(bars, s["median"]):
        ax.text(b.get_x() + b.get_width() / 2, m + 0.04, f"{m:.2f}×", ha="center", fontsize=9)
ax.axhline(1, color=cs.INK2, lw=1)
ax.axhline(2, color=cs.MUTED, lw=1, ls="--")
ax.set_xticks(x, [cs.kernel_label(p[0]) for p in pairs])
ax.set_ylabel("Combined throughput ÷ one thread alone")
ax.set_ylim(0, 2.4)
cs.fig_legend(fig, ax, ncol=2)
cs.title(fig, "1c  SMT yield: how much extra work a second hardware thread delivers",
         "Two copies of the same kernel run together; (victim rate + aggressor rate) ÷ solo rate, "
         "rates = 1/(time per unit) over the same window. 2× (dashed) = perfect scaling, 1× = no "
         "gain. Median of 5 trials, IQR whiskers.")
cs.save(fig, "1c_smt_yield.png")
