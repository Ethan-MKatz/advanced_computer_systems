# Plot manifest

All plots are produced by `scripts/analyze_all.py` from `results/raw/`.

| Plot | Script | Raw data | Shows |
|---|---|---|---|
| 1a_fpr_vs_model.png | analyze_1_2_space.py | 2_space.csv, 2_space_targets.csv, 1_selftest.csv | Measured vs model FPR, all 156 builds |
| 2a_space_vs_accuracy.png | analyze_1_2_space.py | 2_space.csv, 2_space_targets.csv | Bits per entry vs achieved FPR, with bounds |
| 2b_targets_bpe_build.png | analyze_1_2_space.py | 2_space_targets.csv | Bits per entry at 5/1/0.1% targets; build throughput |
| 3a_lookup_vs_negative_share.png | analyze_3_lookup.py | 3_lookup.csv | ns/lookup vs negative share, n = 1M/5M/10M |
| 3b_tail_latency.png | analyze_3_lookup.py | 3_lookup.csv | p50/p95/p99/p99.9 single-lookup latency at 10M |
| 3c_fingerprint_width.png | analyze_3_lookup.py | 3_lookup_fbits.csv | 8/12/16-bit fingerprints: cost, size, FPR |
| 3d_cuckoo_probe_variants.png | analyze_3_lookup.py | 3_lookup_cuckoo_variants.csv | SWAR vs slot reads, early exit vs both buckets |
| 4a_working_set.png | analyze_4_cache.py | 4_working_set.csv | Throughput and median latency vs filter size |
| 4b_huge_pages.png | analyze_4_cache.py | 4_thp.csv | 4 KiB pages vs 2 MiB THP |
| 5a_cuckoo_insert_delete.png | analyze_5_dynamic.py | 5_dynamic.csv | Insert cost, evictions, delete cost vs load |
| 5b_occupancy_lookup_fpr.png | analyze_5_dynamic.py | 5_dynamic.csv | Lookup cost and FPR vs load; Bloom overfill |
| 5c_cuckoo_max_load.png | analyze_5_dynamic.py | 5_max_load.csv | Load at first failure vs fingerprint width |
| 6a_thread_scaling.png | analyze_6_7_threads_pitfalls.py | 6_threads.csv | Read-only scaling 1/2/4/6 threads |
| 7a_pitfalls.png | analyze_6_7_threads_pitfalls.py | 7_pitfalls.csv | AI-resilience checkpoint: four pitfalls |
