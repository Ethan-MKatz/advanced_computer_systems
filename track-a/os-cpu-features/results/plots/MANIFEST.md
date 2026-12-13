# Plot manifest: Project 4 (A1, OS/CPU features: SMT × THP)

All plots are generated from measured data by `scripts/analyze_all.py` (or the per-experiment
script listed). No plot uses synthetic data. Full console output of the last analysis run:
`results/processed/analysis_output.txt`.

| # | Plot file | Shows | Raw data (`results/raw/`) | Processed (`results/processed/`) | Script (`scripts/`) |
|---|---|---|---|---|---|
| 1a | `1a_smt_slowdown_heatmap.png` | victim slowdown vs solo, sibling vs other-core | `1_smt_matrix.csv` | `1_smt_matrix_summary.csv` | `analyze_1_smt.py` |
| 1b | `1b_smt_specific_penalty.png` | sibling ÷ other-core ratio | `1_smt_matrix.csv` | `1_smt_matrix_summary.csv` | `analyze_1_smt.py` |
| 1c | `1c_smt_yield.png` | combined throughput of same-kernel pairs | `1_smt_matrix.csv` | `1c_smt_yield.csv` | `analyze_1_smt.py` |
| 2a | `2a_thp_translation_reach.png` | 4 KiB vs THP time per load vs address span | `2a_thp_reach.csv` | `2a_thp_reach_summary.csv` | `analyze_2_thp.py` |
| 2b | `2b_thp_first_touch_cost.png` | first-touch time, faults, per-touch latency | `2b_thp_tradeoff.csv` (rows `2b_dense`) | `2b_2c_thp_tradeoff_summary.csv` | `analyze_2_thp.py` |
| 2c | `2c_thp_sparse_bloat.png` | Rss and time under sparse use | `2b_thp_tradeoff.csv` (rows `2c_sparse`) | `2b_2c_thp_tradeoff_summary.csv` | `analyze_2_thp.py` |
| 3a | `3a_smt_x_thp_victim_latency.png` | victim time per load by aggressor/placement/page size | `3_smt_x_thp.csv` | `3_smt_x_thp_summary.csv` | `analyze_3_interaction.py` |
| 3b | `3b_translation_interference.png` | 4 KiB-thrasher − THP-thrasher victim time (per trial) | `3_smt_x_thp.csv` | `3_translation_interference.csv` | `analyze_3_interaction.py` |
| 4a | `4a_unpinned_corunner_pitfall.png` | unpinned co-runner vs pinned placements | `4_unpinned_pitfall.csv`, `1_smt_matrix.csv`, `3_smt_x_thp.csv` | `4a_pitfall_summary.csv`, `4_unpinned_pitfall_with_cpu.csv` | `analyze_4_pitfall.py` |
| 4b | `4b_frequency_by_placement.png` | victim core frequency by placement | `1_smt_matrix.csv` | `4b_frequency_by_placement.csv` | `analyze_4_pitfall.py` |

Hardware-counter plots (TLB-miss or cache-miss counts) are **not possible** on this system:
`perf_event_open` returns EACCES for every event (`results/raw/counter_probe.csv`).
