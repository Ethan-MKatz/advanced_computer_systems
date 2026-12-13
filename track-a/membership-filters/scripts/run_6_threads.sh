#!/usr/bin/env bash
# Exp 6: read-only thread scaling (lookups only; filters are immutable while queried).
# Threads 1/2/4/6, 1% target, 50% negatives, n = 1M (cache-resident-ish) and 10M / 32M (DRAM).
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 6_threads.csv "$HDR_LOOKUP")
for TRIAL in 1 2 3; do
    for n in 1000000 10000000 32000000; do
        for f in bloom xor cuckoo; do run "$OUT" lookup --filter $f --target_fpr 0.01 --n $n --neg_shares 0.5 --threads 1,2,4,6 --seed $TRIAL --latency_samples 0; done
    done
done
