# Project 6 (A3): Approximate Membership Filters

A blocked Bloom filter (baseline) and two advanced filters, **XOR** (static: built once, query-only)
and **cuckoo** (dynamic: insert / query / delete), on an Intel Core Ultra 7 255U
(ThinkPad X1 Carbon Gen 13, Linux 6.17, g++ 13.3, OpenMP). All three filters are implemented
from scratch in `src/amf.cpp`; no filter library is used.

| Exp | Topic | Plots |
|---|---|---|
| 1 | Correctness: self-test (no false negatives, FPR vs. model, cuckoo full/stash/delete, SWAR probe) | 1a |
| 2 | Space vs. accuracy: bits per entry vs. achieved FPR (sweep); filters sized for 5% / 1% / 0.1%; build cost | 2a, 2b |
| 3 | Lookup throughput and p50/p95/p99/p99.9 latency vs. negative share (0/50/90%); fingerprint width 8/12/16; cuckoo probe variants | 3a-3d |
| 4 | Cache behaviour: lookup cost vs. filter size (16K-32M keys); 4 KiB pages vs. transparent huge pages | 4a, 4b |
| 5 | Dynamic: cuckoo insert/delete cost, evictions and FPR vs. load factor; load at first failure; Bloom overfill | 5a-5c |
| 6 | Read-only thread scaling (1/2/4/6 threads) | 6a |
| 7 | AI-resilience checkpoint: four correctness / validation pitfalls | 7a |

Key and negative sets: `key(i) = splitmix64_finalizer(i + salt)` is a bijection, so keys are distinct
by construction and negatives (counters >= 2^40) are provably not in the set. Every FPR is measured on
10M such negatives (2M inside the dynamic sweeps) and compared with each filter's model.

```
src/        amf.cpp (filters, key generation, all experiment modes, self-test)
scripts/    build.sh, lib.sh, collect_env.sh, run_*.sh, run_all.sh, analyze_*.py, analyze_all.py, af_style.py
results/raw/        raw CSVs (one row per measurement, with trial, AC state, battery, timestamp), environment, run log
results/processed/  summaries used in the report
results/plots/      plots + MANIFEST.md
report/     methodology_and_results.md, ACS Report 6 (PDF + DOCX), source/ (report text + build script)
```

Reproduce (about 45 minutes; refuses to overwrite existing raw files):

```bash
cd scripts && ./run_all.sh && ../../../.venv/bin/python analyze_all.py
```
