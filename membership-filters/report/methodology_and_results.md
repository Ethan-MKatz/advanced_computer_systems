# Project 6 (A3): Approximate Membership Filters: Methodology, Results, Limitations

Blocked Bloom (baseline), XOR (static) and cuckoo (dynamic) filters, all implemented in
`src/amf.cpp`. The full narrative with figures is the report PDF; this file is the technical record:
what was run, how it was checked, what the numbers are, and what they don't show.

## 1. Environment (`results/raw/environment_*.txt`)

- Intel Core Ultra 7 255U, Ubuntu 24.04, Linux 6.17, g++ 13.3 `-O3 -march=native -fopenmp`.
- CPUs available to the shell: 0-3 (two P-cores x SMT; 48 KiB L1D, 2 MiB L2 per core; 12 MiB L3
  shared with CPUs 0-11) and 12-13 (low-power E-cores). `OMP_PLACES={0},{2},{1},{3},{12},{13}`,
  `OMP_PROC_BIND=close`: 1 thread = one P-core, 2 = both P-cores, 4 = + SMT siblings, 6 = + LP E-cores.
- Governor `powersave`, EPP `power`, platform profile `low-power` for the whole campaign.
  In-cache runs hold 1.9 GHz; DRAM-stalled runs drop to 1.0-1.5 GHz (recorded per row as
  `lat_mhz` / `mhz_after`).
- Power: AC for experiments 1-4a; the laptop was unplugged at 01:49 and experiments 4b (from its
  8th row), 5, 6 and 7 ran on battery (77-81%). Every raw row records `ac_online` and `battery_pct`.
  Overlapping configurations agree (Bloom 10M, 50% negatives: 58.7 ns/op on AC, 59-61 on battery).
- THP `madvise`; filters explicitly `MADV_NOHUGEPAGE` unless `--thp 1`.
- `perf_event_paranoid = 4`, no root: no hardware counters. Cache explanations use size sweeps,
  page-size experiments and latency/throughput comparisons.
- Load average 2.4-5.8 (desktop session in the background).

## 2. Implementation (`src/amf.cpp`)

| Filter | Layout | Lookup | Sizing |
|---|---|---|---|
| Blocked Bloom | 512-bit blocks; k bits per key in one block; each position an independent 9-bit hash field | 1 cache line, early exit at first clear bit | smallest bits/key (step 0.05) whose best k meets the target under a Poisson block-occupancy model |
| XOR | 3 segments, 1.23n + 32 f-bit slots; built by hypergraph peeling, retry with new seed on failure | fp(h) == T[h0] ^ T[h1] ^ T[h2]: 3 lines | f = ceil(log2(1/target)) |
| Cuckoo | buckets of 4 f-bit fingerprints (0 = empty); alt(i, fp) = (H(fp) - i) mod m (involution, any m); 500 max kicks; 1-entry victim stash | SWAR probe of both buckets (one 64-bit load per bucket + has-zero-lane test); `--early_exit`, `--swar 0` variants | m = ceil(n / (4 x 0.94)); f = smallest width meeting target at 94% load |

All fingerprints are bit-packed at any width 1-16 (no padding). Tables are 2 MiB-aligned mmap
memory, pre-touched before timing.

Keys: `key(i) = splitmix64_finalizer(i + salt)`, a bijection, so keys are distinct and negatives
(counters >= 2^40) are provably non-members. Filters hash with murmur3 fmix64 and a per-run seed.

### Correctness

- `amf selftest` (96 cases, `results/raw/1_selftest.csv`): packed-table round trips (w = 1-16);
  no false negatives and FPR within 5 sigma + 12% of model for 11 filter configurations x 5 sizes
  (0, 1, 7, 1000, 200000 keys); target sizing; cuckoo fill-to-full / all keys present (incl. stash) /
  delete-all-to-empty for f = 6, 8, 12, 16; 200,000 random cuckoo inserts/deletes vs. a reference set;
  SWAR probe == slot-by-slot probe for f = 2-16; XOR rejects duplicates; alt() is an involution.
  **96/96 pass.**
- Every `space` run checks all inserted keys (false_negatives column, all 0); every `lookup` run
  checks its query stream and its hit count on every timed pass; every `dynamic` run checks all
  keys at full load (`fn=0`) and that the table is empty after deleting everything (`empty`).
  The analysis scripts refuse to plot if any of these failed.
- FPR vs. model over 156 builds (plot 1a, `1_fpr_vs_model.csv`): median measured/model ratio
  1.000 (XOR), 1.004 (cuckoo), 1.009 (Bloom; model independence approximation runs ~1% low).

## 3. Experiments, hypotheses, results

Trials use seeds 1-3 (keys, negatives, hash seed all change) interleaved; plots show median and IQR.

### Exp 2: Space vs. accuracy (plots 2a, 2b)
Hypothesis: XOR ~1.23 log2(1/e), cuckoo ~(log2(1/e) + 3)/0.94, blocked Bloom ~1.44 log2(1/e) plus
a penalty that grows as e falls.

| n = 10M | 5% target | 1% target | 0.1% target |
|---|---|---|---|
| Bloom (bits/entry, achieved FPR) | 6.35, 4.94% (k=4) | 9.90, 1.01% (k=6) | 15.5, 0.101% (k=9) |
| XOR | 6.15, 3.12% (f=5) | 8.61, 0.78% (f=7) | 12.3, 0.097% (f=10) |
| Cuckoo (94% load) | 8.51, 2.91% (f=8) | 10.6, 0.73% (f=10) | 13.8, 0.093% (f=13) |

Confirmed. Blocked Bloom: on the ideal Bloom line at 5-1%, 0.085% vs ideal 0.046% at 16 bits/key,
0.0053% vs 0.0010% at 24. Cuckoo uses fewer bits than blocked Bloom below ~0.5% FPR.
Build at 10M / 1% target: Bloom 16.6 Mkeys/s, cuckoo 3.5, XOR 1.8 (5.4 s); every XOR build
peeled on the first attempt.

### Exp 3: Lookup throughput and latency (plots 3a-3d)
Throughput (independent shuffled lookups, 1 thread, ns/op) at 0/50/90% negatives:

| | 1M | 5M | 10M |
|---|---|---|---|
| Bloom | 18 / 31 / 36 | 23 / 37 / 40 | 53 / 59 / 58 |
| XOR | 11 / 11 / 11 | 17 / 17 / 17 | 55 / 58 / 64 |
| Cuckoo | 21 / 22 / 22 | 32 / 34 / 34 | 109 / 112 / 118 |

Only Bloom depends on the negative share (mispredicted early exit), and only while in cache.
Single-lookup latency (lfence/rdtsc bracket, 26 ns timer overhead subtracted) at 10M, 50% neg:
p50/p95/p99/p99.9 = Bloom 79/342/412/641, XOR 321/373/495/697, cuckoo 356/414/566/888 ns.
XOR's p50 is DRAM because a lookup needs all 3 lines while the 10.3 MiB filter only partly fits
in L3; Bloom needs 1 line. Latency/throughput ratio (in-flight lookups) ~5.5 for XOR at 10M.
Fingerprint width (10M, 50% neg): XOR 79/87/114 ns (11.7/17.6/23.5 MiB), cuckoo 77/128/136 ns
(10.1/15.2/20.3 MiB) for f = 8/12/16.
Cuckoo probe variants: at 100K keys SWAR-both 17-18 ns beats slot reads (27-28) and early exit
(21-33); at 10M early exit wins for positives (76 vs 126 ns at 0% neg; 103 vs 105 at 90%).

### Exp 4: Cache behaviour (plots 4a, 4b)
16K-32M keys (17 KiB-41 MiB). In L1/L2: XOR 9-10, cuckoo 16-18, Bloom 24-27 ns. At 32M:
XOR 95, Bloom 118, cuckoo 142 ns; p50 latency 369-427 ns. Latency jumps to DRAM at 8M for
cuckoo, 16M for Bloom/XOR. THP (4 KiB -> 2 MiB) speedup: XOR 10M 1.75x (p50 294 -> 61 ns in
2/3 runs), Bloom 10M 1.29x, cuckoo 32M 1.20x, <= 1.13x elsewhere. AnonHugePages confirms backing.

### Exp 5: Dynamic behaviour (plots 5a-5c)
Cuckoo, 1% windows: evictions start ~25% load, 1/insert at ~80%, 4.4 at 90%. Insert ns at
10/50/80/90/95% load: 10M slots f=12 72/120/449/1352/4731; 1M slots 26/50/87/200/700.
Delete flat: 54-61 ns (1M), 92/145/191 ns (10M, f = 8/12/16). Full at 95.7-96.2% (median);
average 1.1-1.3 kicks per insert over a whole fill. FPR grows linearly with load (f=12, 10M:
0.188% at 95.9%, model 0.187%). Bloom overfill: 1.0% at design n, 4.8% at 1.5x, 12.4% at 2x
(matches the blocked model). Load at first failure: 95.2-96.7% for f >= 6 at all sizes; f = 4
median 89% at 10M slots (82-95%), one 1M run at 63%.

### Exp 6: Thread scaling (plot 6a)
Read-only, OpenMP static split of 4M queries, 50% negatives. Two P-cores: ~2x everywhere (XOR 10M
2.4x). SMT: +0.1-0.8x at 1M (most for Bloom), +1.0-1.4x at 10M, ~0 at 32M (saturates at 13-21
Mlookups/s). 6 threads (LP E-cores) slower than 4 in every cache-resident case (static-split
stragglers).

### Exp 7: AI-resilience checkpoint (plot 7a, `7_pitfalls_summary.csv`)
1. Drop the evicted fingerprint on a failed cuckoo insert: 20 failed inserts -> exactly 20 false
   negatives (5/5 seeds). Victim stash: 0.
2. Deleting 1M never-inserted keys: 2.83% (f=8) / 0.19% (f=12) of members become false negatives.
3. Double hashing inside a Bloom block: FPR 1.16x (10 b/key, k=7), 2.6x (16, k=11), 6.4x (20, k=14).
4. 10M random 32-bit keys: 11,609 duplicates; XOR build fails all 10 attempts (3/3 seeds), succeeds
   first try after dedup; naive FPR over random 32-bit queries 0.331% vs true 0.097% (model 0.098%).

Bugs found during development (before the campaign): double-hashed Bloom positions (FPR 2.3x
model at 16 b/key), then a hash-word refill bug (positions 8+ nearly constant, FPR 1.33x model);
slow slot-by-slot cuckoo probe (replaced by SWAR); a comma in self-test detail strings broke CSV
parsing (analysis parses the raw file robustly; the source no longer emits commas).

## 4. Limitations

- No hardware counters: cache/TLB/MLP explanations are inferences from footprints, sweeps,
  page-size changes and latency vs. throughput, not miss counts.
- Power-saver profile: clock drops to 1.0-1.5 GHz in DRAM-bound phases, so DRAM-sized numbers
  are somewhat worse than under a performance profile, and the clock differs between filters at
  the same n when one is DRAM-bound and another is not.
- AC -> battery change during the campaign (recorded per row; same profile; overlapping
  configurations agree within a few percent).
- p99 at cache-resident sizes (220-380 ns) is dominated by events outside the filter (interrupts,
  harness writes, clock changes); tails are only interpreted at DRAM sizes.
- Two physical cores; read-only concurrency only (no concurrent inserts).
- Synthetic uniform 64-bit keys. Two advanced filters (XOR, cuckoo); no quotient filter.

## 5. Reproduction

```bash
cd scripts && ./run_all.sh && ../../.venv/bin/python analyze_all.py   # ~45 min
```
`run_all.sh` builds, records the environment, runs `run_1`..`run_7`, records the environment again.
Raw files are never overwritten (`new_raw` refuses). `results/raw/run_log.txt` is the campaign log.

## 6. AI-use disclosure

Claude (Anthropic, via Claude Code) wrote the code, ran the campaign and drafted this document
and the report; see the report's "Honest AI Usage" section. The bugs listed above were caught by
the self-test's FPR-vs-model checks before any experiment ran.
