#!/usr/bin/env python3
"""Experiment 4 (AI-resilience checkpoint) -> 4a (unpinned co-runner vs pinned placements),
4b (frequency: the naive sibling-vs-solo comparison mixes in DVFS)."""
import numpy as np
import pandas as pd

import oc_style as cs

e1 = cs.load_pair("1_smt_matrix.csv", 275)
e3 = cs.load_pair("3_smt_x_thp.csv", 420)
e4 = cs.load_pair("4_unpinned_pitfall.csv", 20)


def mode_cpu(s):
    """'1:0.970|2:0.030' -> (cpu with the largest share, share)."""
    parts = [p.split(":") for p in str(s).split("|") if p]
    c, f = max(((int(c), float(f)) for c, f in parts), key=lambda t: t[1])
    return c, f


e4[["agg_main_cpu", "agg_main_share"]] = e4["agg_cpus"].apply(lambda s: pd.Series(mode_cpu(s)))
e4.to_csv(cs.PROC / "4_unpinned_pitfall_with_cpu.csv", index=False)

CASES = [("alu", "alu", e1, "ALU victim + ALU co-runner"),
         ("chase:2048:4:0", "chase:8192:1:0", e3,
          "4 KiB chase victim (8 MiB span) + 4 KiB TLB thrasher")]
CPU_COLOR = {1: cs.ORANGE, 2: cs.BLUE, 3: cs.BLUE, 12: cs.AQUA, 13: cs.AQUA}
CPU_NAME = {1: "SMT sibling", 2: "other P-core", 3: "other P-core", 12: "LP E-core",
            13: "LP E-core"}

rows = []
fig, axes = cs.plt.subplots(1, 2, figsize=(13, 5.6))
for ax, (v, a, src, name) in zip(axes, CASES):
    groups = [("alone\n(pinned)", src[(src["victim"] == v) & (src["placement"] == "solo")]),
              ("co-runner pinned\nto SMT sibling", src[(src["victim"] == v) & (src["aggressor"] == a) & (src["placement"] == "sibling")]),
              ("co-runner pinned\nto other P-core", src[(src["victim"] == v) & (src["aggressor"] == a) & (src["placement"] == "other_core")]),
              ("co-runner\nNOT pinned", e4[(e4["victim"] == v) & (e4["aggressor"] == a)])]
    rng = np.random.default_rng(0)
    for i, (lab, g) in enumerate(groups):
        y = g["victim_ns_per_unit"].values
        xs = i + rng.uniform(-0.12, 0.12, len(y))
        if "NOT" in lab:
            cols = [CPU_COLOR.get(c, cs.MUTED) for c in g["agg_main_cpu"]]
        else:
            cols = [cs.INK2] * len(y)
        ax.scatter(xs, y, c=cols, s=36, zorder=3, edgecolors="white", linewidths=0.5)
        ax.hlines(np.median(y), i - 0.25, i + 0.25, color=cs.INK, lw=2)
        rows.append(dict(case=name, group=lab.replace("\n", " "), n=len(y), median=np.median(y),
                         min=y.min(), max=y.max(), cv_pct=100 * y.std(ddof=1) / y.mean()))
    ax.set_xticks(range(4), [g[0] for g in groups])
    ax.set_ylim(bottom=0)
    ax.set_title(name, loc="left", fontsize=10.5)
    ax.set_ylabel("Victim time per unit (ns)")
for c, col in [("SMT sibling", cs.ORANGE), ("other P-core", cs.BLUE), ("LP E-core", cs.AQUA)]:
    axes[0].scatter([], [], c=col, s=36, label=f"unpinned co-runner ran mostly on {c}")
cs.fig_legend(fig, axes[0], ncol=3)
cs.title(fig, "4a  Pitfall: an unpinned co-runner does not test SMT interference",
         "Victim pinned to CPU 0 in all cases. Pinned results: 5 trials from experiments 1 and 3; "
         "unpinned: 10 trials (experiment 4), coloured by the CPU where the co-runner spent most of "
         "the timed window (sched_getcpu samples). Bars = medians.")
cs.save(fig, "4a_unpinned_corunner_pitfall.png")
pd.DataFrame(rows).to_csv(cs.PROC / "4a_pitfall_summary.csv", index=False)
print(pd.DataFrame(rows).to_string(index=False))
print(e4[["victim", "trial", "victim_ns_per_unit", "agg_cpus"]].to_string(index=False))

# ---- 4b: victim frequency per placement (ALU co-runner) ---------------------------------
VICTIMS = ["alu", "chase:4:64:1", "chase:256:64:1", "chase:16384:64:1", "stream:262144:1"]
fr = []
for v in VICTIMS:
    for place, agg in [("solo", "none"), ("sibling", "alu"), ("other_core", "alu")]:
        g = e1[(e1["victim"] == v) & (e1["placement"] == place) & (e1["aggressor"] == agg)]
        fr.append(dict(victim=v, placement=place, mhz=g["victim_mhz"].median(),
                       mhz_min=g["victim_mhz"].min(), mhz_max=g["victim_mhz"].max(),
                       ns=g["victim_ns_per_unit"].median()))
fr = pd.DataFrame(fr)
fr.to_csv(cs.PROC / "4b_frequency_by_placement.csv", index=False)
print(fr.to_string(index=False))
fig, ax = cs.plt.subplots(figsize=(12, 5.4))
x = np.arange(len(VICTIMS))
for k, (place, color, lab) in enumerate([("solo", cs.INK2, "alone"),
                                         ("sibling", cs.ORANGE, "ALU co-runner on SMT sibling"),
                                         ("other_core", cs.BLUE, "ALU co-runner on other P-core")]):
    s = fr[fr["placement"] == place].set_index("victim").loc[VICTIMS]
    bars = ax.bar(x + (k - 1) * 0.27, s["mhz"], 0.25, color=color, label=lab,
                  yerr=np.vstack([s["mhz"] - s["mhz_min"], s["mhz_max"] - s["mhz"]]), capsize=3,
                  ecolor=cs.MUTED)
    for b, m in zip(bars, s["mhz"]):
        ax.text(b.get_x() + b.get_width() / 2, m + 40, f"{m:.0f}", ha="center", fontsize=8)
ax.set_xticks(x, [cs.kernel_label(v) for v in VICTIMS])
ax.set_ylabel("Victim CPU frequency during the run (MHz)")
ax.set_xlabel("Victim kernel")
cs.fig_legend(fig, ax, ncol=3)
cs.title(fig, "4b  The frequency confound: the victim's clock depends on what else runs",
         "Mean of scaling_cur_freq samples (every 10 ms, read from CPU 13) for CPU 0 during the "
         "timed window; median of 5 trials, whiskers min..max. SMT siblings share one core clock. "
         "On battery, governor powersave, EPP 'power' (not changed).")
cs.save(fig, "4b_frequency_by_placement.png")
