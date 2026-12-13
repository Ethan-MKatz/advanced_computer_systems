#!/usr/bin/env bash
# Exp 4: cache behaviour. Lookup cost vs filter size, 16K-32M keys (1% target, 50% negatives,
# 1 thread), then 4 KiB vs transparent huge pages at 1M, 10M, 32M keys.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 4_working_set.csv "$HDR_LOOKUP")
for TRIAL in 1 2 3; do
    for n in 16384 65536 262144 1000000 2000000 4000000 8000000 16000000 32000000; do
        for f in bloom xor cuckoo; do run "$OUT" lookup --filter $f --target_fpr 0.01 --n $n --neg_shares 0.5 --threads 1 --seed $TRIAL --latency_samples 200000; done
    done
done
OUT=$(new_raw 4_thp.csv "$HDR_LOOKUP")
for TRIAL in 1 2 3; do
    for n in 1000000 10000000 32000000; do
        for thp in 0 1; do
            for f in bloom xor cuckoo; do run "$OUT" lookup --filter $f --target_fpr 0.01 --n $n --neg_shares 0.5 --threads 1 --seed $TRIAL --latency_samples 200000 --thp $thp; done
        done
    done
done
