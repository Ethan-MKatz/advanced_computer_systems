#!/usr/bin/env bash
# Record the environment (no root needed) to results/raw/.
set -uo pipefail
source "$(dirname "$0")/lib.sh"
OUT="$RAW/environment_$(date +%Y%m%d_%H%M%S).txt"
{
    echo "# collected $(stamp)"
    lsb_release -d; uname -a; g++ --version | head -1
    echo "## CPU"; lscpu
    echo "## SMT siblings"; for c in 0 1 2 3 12 13; do echo "cpu$c: $(cat /sys/devices/system/cpu/cpu$c/topology/thread_siblings_list)"; done
    echo "cpu_core (P): $(cat /sys/devices/cpu_core/cpus)  cpu_atom (E/LP-E): $(cat /sys/devices/cpu_atom/cpus)"
    echo "## affinity of this shell"; taskset -cp $$
    echo "## OpenMP placement"; echo "OMP_PLACES=$OMP_PLACES OMP_PROC_BIND=$OMP_PROC_BIND"
    echo "## frequency"; echo "governor=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor) epp=$(cat /sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference) profile=$(cat /sys/firmware/acpi/platform_profile 2>/dev/null)"
    echo "## power"; echo "AC online=$(ac_online) battery=$(cat /sys/class/power_supply/BAT0/capacity)%"
    echo "## memory"; free -h
    echo "## load"; uptime
    echo "## reference BLAS (context only)"; ../../../.venv/bin/python -c "import numpy; print('numpy', numpy.__version__); numpy.show_config()" 2>&1 | grep -i -E "numpy|openblas config" | head -3
} > "$OUT" 2>&1
echo "$OUT"
