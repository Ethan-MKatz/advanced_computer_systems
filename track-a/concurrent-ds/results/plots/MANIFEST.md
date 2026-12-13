# Plot manifest

All plots are produced by `scripts/analyze_all.py` from `results/raw/`. Report figure letters in brackets.

| Plot | Script | Raw data | Shows |
|---|---|---|---|
| 2a_throughput_vs_threads.png [A] | analyze_2_scaling.py | 2_scaling.csv | Throughput vs threads, 5 strategies x 4 workloads, n = 10^5 |
| 2b_speedup_amdahl.png [B] | analyze_2_scaling.py | 2_scaling.csv | Speedup over own 1-thread run, with Amdahl curves from the 2-thread speedup |
| 2c_dataset_size.png [C] | analyze_2_scaling.py | 2_scaling.csv | Throughput vs n (10^4, 10^5, 10^6) at 1 and 4 threads |
| 2d_latency.png [D] | analyze_2_scaling.py | 2_scaling.csv | p50 / p99 per-operation latency, lookup-only and mixed |
| 3a_stripe_count.png [E] | analyze_3_4_5.py | 3_stripes.csv | Mixed throughput vs stripe count 1-4096 per lock type, 4 and 6 threads |
| 3b_skew.png [F] | analyze_3_4_5.py | 3_skew.csv | Uniform vs Zipf(0.99) keys: throughput and p99 |
| 4a_counter_false_sharing.png [G] | analyze_3_4_5.py | 4_counters.csv | ns per atomic increment: padded / packed / shared, by thread placement |
| 4b_table_false_sharing.png [H] | analyze_3_4_5.py | 4_table_fs.csv | Padded vs packed stripe locks; global atomic size counter |
| 5a_racy_insert.png [I] | analyze_3_4_5.py | 5_racy_insert.csv, 1_tsan.csv | Check-then-act duplicates and failing runs vs threads and key space |

Correctness results (stress tests, ThreadSanitizer) are tables: `results/processed/1_stress_summary.csv`,
`1_tsan_summary.csv`, produced by analyze_1_correctness.py from 1_stress.csv and 1_tsan.csv.
