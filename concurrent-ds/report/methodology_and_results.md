# Project 7 (A4): Concurrent Data Structures and Memory Coherence: Methodology, Results, Limitations

A separate-chaining hash table with a coarse-grained baseline and lock striping, all in
`src/cht.cpp`. The full narrative with figures is the report PDF; this file is the technical record:
what was run, how it was checked, what the numbers are, and what they don't show.

## 1. Environment (`results/raw/environment_*.txt`)

- Intel Core Ultra 7 255U, Ubuntu 24.04, Linux 6.17, g++ 13.3 `-O3 -march=native -pthread`, glibc pthreads.
- CPUs available to the shell: 0-3 (two P-cores x SMT; 48 KiB L1D, 2 MiB L2 per core; 12 MiB L3
  shared with CPUs 0-11) and 12-13 (low-power E-cores, outside that L3). Worker i is pinned to the
  i-th CPU of `0,2,1,3,12,13`: 1 thread = one P-core, 2 = both P-cores, 4 = + SMT siblings,
  6 = + LP E-cores. 8 and 16 threads are not possible.
- Governor `powersave`, EPP `power`, platform profile `low-power`. The whole campaign ran on battery
  (AC 0, 74% down to 65%). Measured clock 1.8-1.9 GHz in every hash-table benchmark row (`mhz`). The
  counter microbenchmark's single post-run sysfs sample reads 540-1900 MHz (runs as short as 0.1 s),
  but its timings agree across runs (padded, two cores: 10.1-11.0 ns), so those samples look stale.
- `perf_event_paranoid = 4`, no root: no hardware counters (LLC misses, cycles, coherence events).
- ThreadSanitizer only works under `setarch -R` (otherwise "FATAL: ThreadSanitizer: unexpected memory
  mapping", from the kernel's mmap randomization). Valgrind/Helgrind is not installed.
- Load average about 3.5 (desktop session in the background).

## 2. Implementation (`src/cht.cpp`)

| Part | Design |
|---|---|
| Table | buckets = next_pow2(2n) heads (load < 0.5), chains of 24-byte nodes {key, val, next}; bucket = fmix64(key) & mask; no resizing |
| Striping | bucket b -> lock b & (S-1); S = 1 is the coarse baseline. Locks padded to 64 B (default) or packed (sizeof(L) apart) |
| Locks | `MutexL` std::mutex (40 B); `SpinL` TTAS spinlock with `_mm_pause` (4 B); `RwL` std::shared_mutex (56 B), find takes it shared |
| Counts | per-stripe node count in a padded slot, updated under the stripe lock; optional global `std::atomic` size (`--global_count 1`, inside the critical section) |
| Nodes | per-thread pools; allocation before locking, recycling after unlocking; memory never freed while the table exists |
| Pitfalls | `insert_nocheck` (no duplicate scan) for check-then-act; `find_unlocked` (no lock) |

Invariants checked by `validate()` after every run: I1 every node is in its key's bucket; I2 no
duplicate keys; I3 per-stripe counts match; I4 prefill + successful inserts - successful erases ==
size (benchmark runs). A benchmark run that fails exits 3, which stops the campaign; none did.
Lock ordering: one stripe lock per operation, no other lock acquired while it is held, so there is no
deadlock. Memory safety: a node is unlinked under its lock and recycled after unlock, and every reader
holds that lock (`find_unlocked` breaks this).

Benchmark: prefill about n keys out of a key space of 2n; per-thread pregenerated op streams (2^18
ops); a barrier start; 0.4 s time-based runs; every 16th op timed with rdtsc. Workloads: lookup (100%
find), insert-only (rounds of clear + insert n fresh keys, only the inserts timed), update (50/50
insert/erase), mixed (70/15/15). Strategies: coarse (mutex, S=1), coarse_rw (rwlock, S=1), striped
(mutex, S=256), striped_spin (spin, S=256), striped_rw (rwlock, S=256).

## 3. Experiments (`scripts/run_*.sh`)

| Exp | Raw file | Configurations |
|---|---|---|
| 1 stress | 1_stress.csv | lock {mutex, spin, rw} x S {1, 4, 64} x mode {disjoint, shared} x T {2, 4, 6} x 3 seeds; 64 buckets, 512 keys, 200K ops/thread |
| 1 TSan | 1_tsan.csv, 1_tsan_logs/ | lock x S {1, 4} x mode {disjoint, shared, racy_insert, unlocked_find}, 4 threads, 20K ops |
| 2 scaling | 2_scaling.csv | 3 seeds x n {10^4, 10^5, 10^6} x 4 workloads x T {1, 2, 4, 6} x 5 strategies |
| 3 stripes | 3_stripes.csv | lock x S {1 ... 4096} x T {4, 6}, mixed, n = 10^5, 3 seeds |
| 3 skew | 3_skew.csv | Zipf {0, 0.99} x T {1, 4, 6} x {coarse, striped, striped_spin, striped_rw}, 3 seeds |
| 4 counters | 4_counters.csv | layout {padded, packed, shared} x cpus {0; 0,1; 0,2; 0,2,1,3; all 6}, 10M increments, 3 runs |
| 4 table | 4_table_fs.csv | {update, mixed} x T {1, 2, 4, 6} x lock {spin, mutex} x S {16, 256} x padded {1, 0}, + global counter at S = 256 |
| 5 pitfall | 5_racy_insert.csv | racy_insert x keys {64, 512, 4096, 65536} x T {1, 2, 4, 6} x 5 seeds, 64 stripes, 100K attempts/thread |

`results/raw/superseded/2_scaling_v1.csv` is the first scaling campaign. The insert-only benchmark
then returned all cleared nodes to thread 0's pool, so threads 1..T-1 page-faulted on fresh node
memory inside the timed region. After the fix (`Pool::reserve` takes recycled nodes first and
pre-touches them) the whole experiment was re-run. Only insert-only calls `reserve`. Between the
two campaigns, 167/180 unaffected configurations agree within 20%, and 10 of the 13 that don't
are 6-thread points.

## 4. Results

### Correctness

- Stress: 162/162 runs passed, 130M operations, 0 return mismatches, 0 final-state mismatches,
  0 duplicates. Every benchmark run also passed I1-I4.
- TSan: silent on disjoint and shared (12 runs). racy_insert: 0 warnings, validation failed 6/6
  (duplicates). unlocked_find: warnings in 6/6 runs (42 total, all find_unlocked reads racing with
  the writer's insert/node initialization), validation passed 6/6.
- Experiments 1 and 3-5 ran before the `Pool::reserve` change, which they don't execute; line numbers
  in `1_tsan_logs/` are 4 lower than in the current `cht.cpp` for code after `struct Pool`.

### Scaling, n = 10^5 (Mops/s at 1 / 2 / 4 / 6 threads)

| Strategy | Lookup | Insert | Update | Mixed |
|---|---|---|---|---|
| coarse | 14.5 / 5.1 / 4.7 / 1.7 | 19.7 / 6.2 / 4.7 / 2.0 | 13.1 / 4.3 / 3.7 / 1.6 | 14.0 / 4.6 / 4.0 / 1.9 |
| coarse_rw | 13.6 / 5.9 / 4.9 / 4.3 | 15.3 / 4.5 / 3.4 / 1.6 | 11.6 / 3.3 / 2.8 / 1.2 | 12.4 / 2.2 / 1.4 / 0.8 |
| striped | 13.4 / 22.2 / 35.2 / 17.3 | 17.7 / 17.9 / 17.4 / 7.8 | 13.5 / 19.8 / 19.4 / 11.8 | 13.9 / 20.3 / 26.9 / 14.6 |
| striped_spin | 19.3 / 39.1 / 57.9 / 17.8 | 28.7 / 27.0 / 24.4 / 8.9 | 18.3 / 28.0 / 28.7 / 17.8 | 19.4 / 33.7 / 38.6 / 19.5 |
| striped_rw | 14.3 / 26.4 / 36.4 / 26.7 | 14.2 / 14.2 / 16.4 / 7.7 | 11.7 / 17.8 / 19.1 / 8.4 | 11.1 / 17.8 / 20.7 / 12.5 |

- Amdahl f = 2/S2 - 1 (striped / spin / rw): lookup 0.21 / 0.00 / 0.08; update 0.37 / 0.30 / 0.31;
  mixed 0.36 / 0.15 / 0.24; insert about 1. Coarse: f = 1, S2 = 0.18-0.43. With 256 stripes lock
  collisions are under 1%, so f measures the per-op coherence cost (median latency +38-52% from 1
  to 2 threads), not serial code.
- Insert-only S2 depends on n: 0.70 (10^4), 1.01 (10^5), 1.33 (10^6; 1.77 at 4 threads).
- Coarse p99 (lookup): 0.38 / 2.8 / 10.1 / 25.3 us at 1 / 2 / 4 / 6 threads. coarse_rw mixed p99:
  47 us at 4 threads, 153 us at 6 (writers wait behind readers).
- 1 -> 4 threads gain for striped mutex grows with n: lookup 1.66 / 2.62 / 2.68, update 1.35 / 1.44
  / 2.6 for n = 10^4 / 10^5 / 10^6.

### Contention

- Stripes (mixed, 4 threads): mutex 4.1 -> 19.8 (S=64) -> 31.6 (S=4096); spin 6.2 -> 33.5 -> 44.2;
  rw 1.4 -> 16.5 -> 26.6. The spin S=256 point is bimodal (trials 11.0, 23.8, 40.0).
- Zipf 0.99 (mixed): striped 4T 27.2 -> 23.5 Mops, p99 522 -> 1205 ns; striped_rw 6T 15.4 -> 4.5
  Mops, p99 1.5 -> 12.6 us; striped_spin 4T 39.6 -> 38.9, p99 314 -> 385 ns.

### Coherence and false sharing

| ns / increment / thread | padded | packed | shared |
|---|---|---|---|
| 1 thread | 10.4 | 10.2 | 10.1 |
| SMT siblings (0,1) | 21.8 | 27.3 | 27.1 |
| two cores (0,2) | 10.8 | 85.5 | 83.8 |
| 4 threads | 22.1 | 166.6 | 150.8 |
| 6 threads | 21.7 | 207.0 | 202.9 |

- Table, spin S=16 mixed: padded 20.0 / 25.1 / 26.6 vs packed 19.9 / 11.0 / 12.1 (1 / 2 / 4 threads).
  Spin S=256 at 4T: 40.3 padded vs 29.6 packed. Mutex S=256: no difference (26.3 vs 26.8).
- Global atomic size counter, spin S=256 update: 28.7 -> 17.7 (2T), 29.2 -> 18.1 (4T), -38%; mixed
  -12 to -13%; mutex update -28 to -30%.

### Pitfall (check-then-act)

Median duplicates 0 at 1 thread always; at 6 threads 3-4; runs with >= 1 duplicate: 18/20 at 4
threads, 19/20 at 6. TSan: 0 warnings.

## 5. Limitations

- No hardware counters: coherence and cache effects are inferred from timing, layout and placement.
- Six CPUs of three kinds; no 8/16 threads; Amdahl only meaningful for the 1 -> 2 thread step.
- Battery and power-saver profile; 6-thread results are not reproducible within 20% (up to 2.9x
  between campaigns), so conclusions rest on 1-4 threads.
- Only TSan (no Helgrind). No resizing, no lock-free variant.
- Insert-only explanation (coherence on freshly written lines, warm 1-thread baseline) is
  consistent with latency and size dependence, but not confirmed by miss counts.
