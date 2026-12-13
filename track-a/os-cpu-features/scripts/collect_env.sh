#!/usr/bin/env bash
# Record the hardware/software environment (no root needed) to results/raw/.
set -uo pipefail
source "$(dirname "$0")/lib.sh"
OUT="$RAW/environment_$(date +%Y%m%d_%H%M%S).txt"
{
    echo "# collected $(stamp)"
    echo "## OS / kernel"; lsb_release -d; uname -a
    echo "## compiler"; g++ --version | head -1
    echo "## CPU"; lscpu
    echo "## SMT topology (sysfs thread_siblings_list) and core types"
    echo "smt control=$(cat /sys/devices/system/cpu/smt/control) active=$(cat /sys/devices/system/cpu/smt/active)"
    for c in /sys/devices/system/cpu/cpu[0-9]*; do echo "${c##*/}: siblings=$(cat $c/topology/thread_siblings_list) core_id=$(cat $c/topology/core_id)"; done
    echo "cpu_core (P): $(cat /sys/devices/cpu_core/cpus)"; echo "cpu_atom (E/LP-E): $(cat /sys/devices/cpu_atom/cpus)"
    echo "victim=$VICTIM_CPU sibling=$SIBLING_CPU other_core=$OTHER_CORE_CPU monitor=$MONITOR_CPU"
    echo "## per-CPU caches (sysfs)"
    for c in /sys/devices/system/cpu/cpu[0-9]*; do
        n=${c##*cpu}; line="cpu$n:"
        for i in $c/cache/index*; do line="$line L$(cat $i/level)$(cut -c1 $i/type)=$(cat $i/size)[$(cat $i/shared_cpu_list)]"; done
        echo "$line"
    done
    echo "## affinity of this shell"; taskset -cp $$
    echo "## scheduler"; cat /proc/sys/kernel/sched_autogroup_enabled 2>/dev/null; ls /sys/fs/cgroup/ | head -0; cat /sys/fs/cgroup/cgroup.controllers
    echo "## frequency scaling"
    echo "driver=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_driver) governor=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor) epp=$(cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference) no_turbo=$(cat /sys/devices/system/cpu/intel_pstate/no_turbo 2>/dev/null) platform_profile=$(cat /sys/firmware/acpi/platform_profile 2>/dev/null)"
    for c in 0 2 12; do echo "cpu$c max=$(cat /sys/devices/system/cpu/cpu$c/cpufreq/cpuinfo_max_freq) kHz"; done
    echo "## power"; echo "AC online=$(ac_online) battery=$(cat /sys/class/power_supply/BAT0/capacity)% $(cat /sys/class/power_supply/BAT0/status)"
    echo "## memory"; free -h; grep -i -E "huge" /proc/meminfo
    echo "## transparent huge pages"
    for f in enabled defrag khugepaged/defrag shmem_enabled; do echo "$f: $(cat /sys/kernel/mm/transparent_hugepage/$f)"; done
    echo "## load"; uptime
    echo "## perf"; echo "perf_event_paranoid=$(cat /proc/sys/kernel/perf_event_paranoid)"; perf --version 2>&1 | head -2
    echo "## perf_event_open probe (build/counter_probe)"; "$BUILD/counter_probe"
} > "$OUT" 2>&1
"$BUILD/counter_probe" > "$RAW/counter_probe.csv"
echo "$OUT"
