#!/usr/bin/env bash
# Record the environment (no root needed) to results/raw/.
set -uo pipefail
source "$(dirname "$0")/lib.sh"
OUT="$RAW/environment_$(date +%Y%m%d_%H%M%S).txt"
{
    echo "# collected $(stamp)"
    lsb_release -d; uname -a; g++ --version | head -1
    echo "## CPU"; lscpu
    echo "## caches (cpu0)"; for i in /sys/devices/system/cpu/cpu0/cache/index*; do echo "L$(cat $i/level) $(cat $i/type) $(cat $i/size) shared_with=$(cat $i/shared_cpu_list)"; done
    echo "## SMT siblings"; for c in 0 1 2 3 12 13; do echo "cpu$c: $(cat /sys/devices/system/cpu/cpu$c/topology/thread_siblings_list)"; done
    echo "## affinity of this shell"; taskset -cp $$
    echo "## OpenMP placement"; echo "OMP_PLACES=$OMP_PLACES OMP_PROC_BIND=$OMP_PROC_BIND"
    echo "## frequency"; echo "governor=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor) epp=$(cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference) profile=$(cat /sys/firmware/acpi/platform_profile 2>/dev/null)"
    echo "## THP"; cat /sys/kernel/mm/transparent_hugepage/enabled /sys/kernel/mm/transparent_hugepage/defrag
    echo "## perf_event_paranoid"; cat /proc/sys/kernel/perf_event_paranoid
    echo "## power"; echo "AC online=$(ac_online) battery=$(battery)%"
    echo "## memory"; free -h
    echo "## load"; uptime
} > "$OUT" 2>&1
echo "$OUT"
