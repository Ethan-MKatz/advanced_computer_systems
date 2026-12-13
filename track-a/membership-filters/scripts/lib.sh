# Shared helpers for the run_*.sh scripts (sourced, not executed).
ROOTDIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="$ROOTDIR/build/amf"
RAW="$ROOTDIR/results/raw"
mkdir -p "$RAW"
# Thread placement: 1 = one P-core; 2 = two P-cores; 4 = + their SMT siblings;
# 6 = + the two low-power E-cores (the only CPUs this shell may use: 0-3, 12, 13).
export OMP_PLACES="{0},{2},{1},{3},{12},{13}"
export OMP_PROC_BIND=close
export OMP_DYNAMIC=false
HDR_SPACE="filter,n,param,k,target_fpr,bytes,bpe,fpr,negatives,fp_count,fpr_model,build_s,build_mkeys_s,attempts_or_kicks,load_or_fill,inserted,failed,false_negatives,thp"
HDR_LOOKUP="filter,n,param,k,target_fpr,bytes,bpe,threads,neg_share,queries,ns_per_op_med,ns_per_op_min,mops_med,reps,fpr_queries,lat_p50_ns,lat_p95_ns,lat_p99_ns,lat_p999_ns,lat_mean_ns,lat_pos_p99_ns,lat_neg_p99_ns,timer_overhead_ns,build_s,attempts_or_kicks,thp,anon_huge_kib,cpus,mhz_after,lat_mhz,variant"
HDR_DYN="filter,n,param,seed,phase,load,window_ops,ns_per_op,kicks_per_op,lookup_pos_ns,lookup_neg_ns,fpr,fpr_model,status"
HDR_PIT="pitfall,variant,n,seed,metric,value"
TAIL="trial,ac_online,battery_pct,time"
ac_online() { cat /sys/class/power_supply/AC/online 2>/dev/null || echo NA; }
battery() { cat /sys/class/power_supply/BAT0/capacity 2>/dev/null || echo NA; }
stamp() { date -Iseconds; }
check_power() {
    local ac cap
    ac=$(ac_online); cap=$(battery)
    if [[ "$ac" == "0" && "$cap" != NA && "$cap" -lt 12 ]]; then echo "battery at ${cap}% and not on AC; stopping" >&2; exit 2; fi
}
new_raw() {  # refuse to overwrite raw data
    local f="$RAW/$1"
    if [[ -e "$f" ]]; then echo "refusing to overwrite existing raw file $f" >&2; exit 3; fi
    echo "$2,$TAIL" > "$f"; echo "$f"
}
# run <outfile> <amf args...>: every CSV row printed gets trial, power state and a timestamp.
run() {
    local out=$1; shift
    check_power
    local rows
    rows=$("$BIN" "$@") || { echo "FAILED ($?): amf $*" >&2; exit 4; }
    local tail_="$TRIAL,$(ac_online),$(battery),$(stamp)"
    while IFS= read -r line; do echo "$line,$tail_" >> "$out"; done <<< "$rows"
    echo "t$TRIAL $* -> $(wc -l <<< "$rows") rows"
}
