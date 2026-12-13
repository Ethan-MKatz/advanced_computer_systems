#!/usr/bin/env bash
# Exp 2: throughput and latency of each strategy x workload x dataset size x thread count.
# Strategies: coarse (one std::mutex), coarse_rw (one shared_mutex), striped (256 padded mutexes),
# striped_spin (256 padded spinlocks), striped_rw (256 padded shared_mutexes).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 2_scaling.csv "$HDR_BENCH")
for TRIAL in 1 2 3; do
  for n in 10000 100000 1000000; do for w in lookup insert update mixed; do for T in 1 2 4 6; do
    run "$OUT" mutex bench --strategy coarse       --stripes 1   --workload $w --n $n --threads $T --seed $TRIAL
    run "$OUT" rw    bench --strategy coarse_rw    --stripes 1   --workload $w --n $n --threads $T --seed $TRIAL
    run "$OUT" mutex bench --strategy striped      --stripes 256 --workload $w --n $n --threads $T --seed $TRIAL
    run "$OUT" spin  bench --strategy striped_spin --stripes 256 --workload $w --n $n --threads $T --seed $TRIAL
    run "$OUT" rw    bench --strategy striped_rw   --stripes 256 --workload $w --n $n --threads $T --seed $TRIAL
  done; done; done
done
