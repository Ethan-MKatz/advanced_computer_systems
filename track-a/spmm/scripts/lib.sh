# Shared helpers for the run_*.sh scripts (sourced, not executed).
BUILD="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/build"
RAW="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/results/raw"
mkdir -p "$RAW"
# Thread placement: 1 = one P-core; 2 = two P-cores; 4 = + their SMT siblings;
# 6 = + the two low-power E-cores (the only CPUs this shell may use: 0-3, 12, 13).
export OMP_PLACES="{0},{2},{1},{3},{12},{13}"
export OMP_PROC_BIND=close
export OMP_DYNAMIC=false
HDR="kernel,build,M,N,K,density,structure,nnz,actual_density,threads,tile,time_med_s,time_min_s,reps,gflops_useful,gflops_dense_equiv,max_err,conv_csr_s,conv_csc_s,conv_layout_s,cpus,mhz_cpu0"
ac_online() { cat /sys/class/power_supply/AC/online 2>/dev/null || echo NA; }
stamp() { date -Iseconds; }
check_power() {
    local ac cap
    ac=$(ac_online); cap=$(cat /sys/class/power_supply/BAT0/capacity 2>/dev/null || echo 100)
    if [[ "$ac" == "0" && "$cap" -lt 12 ]]; then echo "battery at ${cap}% and not on AC; stopping" >&2; exit 2; fi
}
new_raw() {  # refuse to overwrite raw data
    local f="$RAW/$1"
    if [[ -e "$f" ]]; then echo "refusing to overwrite existing raw file $f" >&2; exit 3; fi
    echo "$2" > "$f"; echo "$f"
}
# run <outfile> <tag> <build> <args...>: one benchmark row + experiment tag, trial, power, time
run() {
    local out=$1 tag=$2 b=$3; shift 3
    check_power
    local row
    row=$("$BUILD/spmm_$b" "$@") || { echo "FAILED ($?): spmm_$b $*" >&2; exit 4; }
    echo "$row,$tag,$TRIAL,$(ac_online),$(stamp)" >> "$out"
    echo "t$TRIAL $tag $row"
}
