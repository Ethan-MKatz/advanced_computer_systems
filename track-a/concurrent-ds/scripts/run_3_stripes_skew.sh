#!/usr/bin/env bash
# Exp 3: (a) stripe-count sweep (1 = coarse) for each lock type; (b) key skew (Zipf 0.99) vs uniform.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 3_stripes.csv "$HDR_BENCH")
for TRIAL in 1 2 3; do
  for lock in mutex spin rw; do for S in 1 4 16 64 256 1024 4096; do for T in 4 6; do
    run "$OUT" $lock bench --strategy "stripes_$lock" --stripes $S --workload mixed --n 100000 --threads $T --seed $TRIAL
  done; done; done
done
OUT=$(new_raw 3_skew.csv "$HDR_BENCH")
for TRIAL in 1 2 3; do
  for z in 0 0.99; do for T in 1 4 6; do
    run "$OUT" mutex bench --strategy coarse       --stripes 1   --workload mixed --n 100000 --threads $T --zipf $z --seed $TRIAL
    run "$OUT" mutex bench --strategy striped      --stripes 256 --workload mixed --n 100000 --threads $T --zipf $z --seed $TRIAL
    run "$OUT" spin  bench --strategy striped_spin --stripes 256 --workload mixed --n 100000 --threads $T --zipf $z --seed $TRIAL
    run "$OUT" rw    bench --strategy striped_rw   --stripes 256 --workload mixed --n 100000 --threads $T --zipf $z --seed $TRIAL
  done; done
done
