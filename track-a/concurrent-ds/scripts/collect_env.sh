#!/usr/bin/env bash
# Record the environment (no root needed) to results/raw/.
set -uo pipefail
source "$(dirname "$0")/lib.sh"
OUT="$RAW/environment_$(date +%Y%m%d_%H%M%S).txt"
{
    echo "# collected $(stamp)"
    lsb_release -d; uname -a; g++ --version | head -1; ldd --version | head -1
    echo "## CPU"; lscpu
    echo "## caches (cpu0)"; for i in /sys/devices/system/cpu/cpu0/cache/index*; do echo "L$(cat $i/level) $(cat $i/type) $(cat $i/size) shared_with=$(cat $i/shared_cpu_list)"; done
    echo "## SMT siblings"; for c in 0 1 2 3 12 13; do echo "cpu$c: $(cat /sys/devices/system/cpu/cpu$c/topology/thread_siblings_list)"; done
    echo "## affinity of this shell"; taskset -cp $$
    echo "## thread placement"; echo "worker i pinned to CPU i of $CPUS"
    echo "## frequency"; echo "governor=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor) epp=$(cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference) profile=$(cat /sys/firmware/acpi/platform_profile 2>/dev/null)"
    echo "## perf_event_paranoid (hardware counters need <= 2 or root)"; cat /proc/sys/kernel/perf_event_paranoid
    echo "## ASLR (TSan needs setarch -R with these settings)"; echo "randomize_va_space=$(cat /proc/sys/kernel/randomize_va_space) mmap_rnd_bits=$(cat /proc/sys/vm/mmap_rnd_bits 2>/dev/null)"
    echo "## valgrind"; which valgrind || echo "not installed"
    echo "## power"; echo "AC online=$(ac_online) battery=$(battery)%"
    echo "## memory"; free -h
    echo "## load"; uptime
} > "$OUT" 2>&1
echo "$OUT"
