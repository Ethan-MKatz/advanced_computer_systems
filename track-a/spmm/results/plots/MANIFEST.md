# Plot manifest: Project 5 (A2, dense vs. sparse matrix multiplication)

All plots are generated from measured data by `scripts/analyze_all.py`. No plot uses synthetic
or superseded data (`results/raw/superseded_v1/` is not read by any script).

| # | Plot file | Raw data (`results/raw/`) | Processed (`results/processed/`) | Script (`scripts/`) |
|---|---|---|---|---|
| 1a | `1a_correctness.png` | `selftest_scalar.csv`, `selftest_simd.csv`, all timed-run CSVs | `1_correctness_summary.csv` | `analyze_1_2_baselines.py` |
| 1b | `1b_scalar_vs_simd_baselines.png` | `1_2_baselines_speedup.csv` | `1_2_baselines_speedup_summary.csv` | `analyze_1_2_baselines.py` |
| 2a | `2a_dense_speedup.png` | `1_2_baselines_speedup.csv` | `1_2_baselines_speedup_summary.csv` | `analyze_1_2_baselines.py` |
| 2b | `2b_csr_speedup.png` | `1_2_baselines_speedup.csv` | `1_2_baselines_speedup_summary.csv` | `analyze_1_2_baselines.py` |
| 3a | `3a_density_breakeven_square.png` | `3_density_sweep.csv` | `3_density_summary.csv`, `3_breakeven.csv` | `analyze_3_density.py` |
| 3b | `3b_density_breakeven_rectangular.png` | `3_density_sweep.csv` | `3_density_summary.csv`, `3_breakeven.csv` | `analyze_3_density.py` |
| 3c | `3c_structure_effect.png` | `3_density_sweep.csv` | `3_density_summary.csv` | `analyze_3_density.py` |
| 4a | `4a_working_set_transitions.png` | `4_working_set_tiling.csv` | `4_working_set_footprints.csv` | `analyze_4_5_ws_roofline.py` |
| 4b | `4b_tiling_knobs.png` | `4_working_set_tiling.csv` | `4_working_set_tiling_summary.csv` | `analyze_4_5_ws_roofline.py` |
| 5a | `5a_roofline.png` | `5_peak_bandwidth.csv` (+ points from 1-2 and 3) | `5_peak_bandwidth_summary.csv`, `5_roofline_points.csv` | `analyze_4_5_ws_roofline.py` |
| 6a | `6a_conversion_amortization.png` | `3_density_sweep.csv` | `6_conversion_amortization.csv` | `analyze_3_density.py` |
| 7a | `7a_layout_pitfall.png` | `6_pitfall.csv` (experiment `layout`) | `7_pitfall_summary.csv` | `analyze_6_pitfall.py` |
| 7b | `7b_schedule_pitfall.png` | `6_pitfall.csv` (experiment `schedule`) | `7_pitfall_summary.csv` | `analyze_6_pitfall.py` |

Reference BLAS timings (context only, not plotted): `results/raw/blas_context.csv`.
