#!/usr/bin/env bash
# Exp 5: AI-resilience checkpoint. Check-then-act insert-if-absent (two individually locked calls)
# vs the atomic insert, under increasing contention (smaller key space = more collisions).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 5_racy_insert.csv "$HDR_STRESS")
for TRIAL in 1 2 3 4 5; do
  for keys in 64 512 4096 65536; do for T in 1 2 4 6; do
    run_expect_fail "$OUT" mutex stress --strategy racy --mode racy_insert --stripes 64 --threads $T --keys $keys --buckets 4096 --ops 100000 --seed $TRIAL
  done; done
done
