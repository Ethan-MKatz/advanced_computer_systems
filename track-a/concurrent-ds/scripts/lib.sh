# Shared helpers for the run_*.sh scripts (sourced, not executed).
ROOTDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="$ROOTDIR/build/cht"
TSAN="$ROOTDIR/build/cht_tsan"
RAW="$ROOTDIR/results/raw"
mkdir -p "$RAW"
# Thread placement (worker i is pinned to the i-th CPU): 1 = one P-core; 2 = two P-cores;
# 4 = + their SMT siblings; 6 = + the two low-power E-cores (CPUs 0-3, 12, 13 are all we have).
CPUS="0,2,1,3,12,13"
HDR_BENCH="strategy,stripes,padded,global_count,workload,zipf,n,threads,cpus,elapsed_s,ops,mops,ns_per_op_per_thread,lat_p50_ns,lat_p95_ns,lat_p99_ns,lat_p999_ns,prefill,ins_ok,era_ok,final_size,valid,mhz"
HDR_STRESS="strategy,mode,threads,stripes,buckets,keys,ops,seed,elapsed_s,return_mismatches,state_mismatches,duplicates,final_size,ok"
HDR_FS="layout,threads,cpus,iters,max_s,ns_per_op,mops_total,ok,mhz"
TAIL="lock,trial,ac_online,battery_pct,time"
ac_online() { cat /sys/class/power_supply/AC/online 2>/dev/null || echo NA; }
battery() { cat /sys/class/power_supply/BAT0/capacity 2>/dev/null || echo NA; }
stamp() { date -Iseconds; }
check_power() {
    local ac cap; ac=$(ac_online); cap=$(battery)
    if [[ "$ac" == "0" && "$cap" != NA && "$cap" -lt 12 ]]; then echo "battery at ${cap}% and not on AC; stopping" >&2; exit 2; fi
}
new_raw() {  # refuse to overwrite raw data
    local f="$RAW/$1"
    if [[ -e "$f" ]]; then echo "refusing to overwrite existing raw file $f" >&2; exit 3; fi
    echo "$2,$TAIL" > "$f"; echo "$f"
}
# run <outfile> <lock> <cht args...>: fails the campaign on any non-zero exit.
run() {
    local out=$1 lock=$2; shift 2
    check_power
    local row; row=$("$BIN" "$@" --lock "$lock" --cpus "$CPUS") || { echo "FAILED ($?): cht $* --lock $lock" >&2; exit 4; }
    echo "$row,$lock,$TRIAL,$(ac_online),$(battery),$(stamp)" >> "$out"
    echo "t$TRIAL $lock $* -> ${row:0:90}"
}
# run_expect_fail: pitfall runs that are supposed to fail validation (exit 3); records the row.
run_expect_fail() {
    local out=$1 lock=$2; shift 2
    local row rc; row=$("$BIN" "$@" --lock "$lock" --cpus "$CPUS") && rc=0 || rc=$?
    if [[ $rc -ne 0 && $rc -ne 3 ]]; then echo "FAILED ($rc): cht $*" >&2; exit 4; fi
    echo "$row,$lock,$TRIAL,$(ac_online),$(battery),$(stamp)" >> "$out"
    echo "t$TRIAL $lock $* (rc=$rc) -> ${row:0:90}"
}
