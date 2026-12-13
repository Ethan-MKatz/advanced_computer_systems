#!/usr/bin/env bash
# Exp 3: lookup throughput and tail latency vs negative share (0/50/90%), 1% target FPR,
# n = 1M, 5M, 10M, 1 thread; fingerprint-width knob (8/12/16 bits) at 10M; cuckoo
# implementation variants (SWAR vs slot-by-slot probe, early exit) at 100K and 10M.
set -euo pipefail
source "$(dirname "$0")/lib.sh"
OUT=$(new_raw 3_lookup.csv "$HDR_LOOKUP")
for TRIAL in 1 2 3; do
    for n in 1000000 5000000 10000000; do
        for f in bloom xor cuckoo; do run "$OUT" lookup --filter $f --target_fpr 0.01 --n $n --neg_shares 0,0.5,0.9 --threads 1 --seed $TRIAL; done
    done
done
OUT=$(new_raw 3_lookup_fbits.csv "$HDR_LOOKUP")
for TRIAL in 1 2 3; do
    for fb in 8 12 16; do
        for f in xor cuckoo; do run "$OUT" lookup --filter $f --fbits $fb --n 10000000 --neg_shares 0.5 --threads 1 --seed $TRIAL --latency_samples 200000; done
    done
done
OUT=$(new_raw 3_lookup_cuckoo_variants.csv "$HDR_LOOKUP")
for TRIAL in 1 2 3; do
    for n in 100000 10000000; do
        for v in "--swar 1 --early_exit 0" "--swar 1 --early_exit 1" "--swar 0 --early_exit 0" "--swar 0 --early_exit 1"; do
            run "$OUT" lookup --filter cuckoo --target_fpr 0.01 --n $n --neg_shares 0,0.5,0.9 --threads 1 --seed $TRIAL --latency_samples 0 $v
        done
    done
done
