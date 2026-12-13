// Shared helpers for the os-cpu-features benchmarks: buffer allocation with
// explicit page-size advice, thread pinning, and unprivileged OS statistics
// (CPU the thread ran on, page faults, context switches, AnonHugePages,
// Rss, scaling_cur_freq). Hardware counters are not available on this system
// (perf_event_paranoid = 4, no root), so nothing here uses perf_event_open.
#pragma once

#include <pthread.h>
#include <sched.h>
#include <sys/mman.h>
#include <sys/resource.h>

#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <string>

namespace bench {

constexpr std::size_t kHugePage = 2u << 20;
constexpr std::size_t kPage = 4096;
constexpr std::size_t kLine = 64;

// mmap an anonymous region of `bytes` (rounded up to 2 MiB) aligned to 2 MiB.
// With `thp`, request transparent huge pages (MADV_HUGEPAGE; allowed without
// privileges when THP "enabled" is "madvise"); otherwise MADV_NOHUGEPAGE so
// the 4 KiB baseline is explicit. Pages are NOT touched here.
inline void* map_region(std::size_t bytes, bool thp, std::size_t* rounded_out = nullptr) {
    const std::size_t rounded = (bytes + kHugePage - 1) / kHugePage * kHugePage;
    void* raw = mmap(nullptr, rounded + kHugePage, PROT_READ | PROT_WRITE,
                     MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (raw == MAP_FAILED) {
        std::cerr << "mmap of " << rounded << " bytes failed\n";
        std::exit(1);
    }
    // Trim to a 2 MiB-aligned window so huge pages can back the whole region.
    auto base = reinterpret_cast<std::uintptr_t>(raw);
    auto aligned = (base + kHugePage - 1) & ~(kHugePage - 1);
    if (aligned > base) munmap(raw, aligned - base);
    const std::uintptr_t end = base + rounded + kHugePage;
    if (end > aligned + rounded) munmap(reinterpret_cast<void*>(aligned + rounded), end - aligned - rounded);
    void* p = reinterpret_cast<void*>(aligned);
    madvise(p, rounded, thp ? MADV_HUGEPAGE : MADV_NOHUGEPAGE);
    if (rounded_out) *rounded_out = rounded;
    return p;
}

// map_region + write every byte once so all pages are faulted in before timing.
inline void* alloc_buffer(std::size_t bytes, bool thp) {
    std::size_t rounded = 0;
    void* p = map_region(bytes, thp, &rounded);
    std::memset(p, 0, rounded);
    return p;
}

inline rusage usage(int who) {
    rusage ru{};
    getrusage(who, &ru);
    return ru;
}
inline long minor_faults() { return usage(RUSAGE_SELF).ru_minflt; }

// A "Key:  value kB" field of /proc/self/smaps_rollup (AnonHugePages, Rss, ...).
inline long rollup_kib(const char* key) {
    std::ifstream f("/proc/self/smaps_rollup");
    std::string k;
    long value = -1;
    const std::string want = std::string(key) + ":";
    while (f >> k) {
        if (k == want) {
            f >> value;
            return value;
        }
    }
    return -1;
}
inline long anon_huge_kib() { return rollup_kib("AnonHugePages"); }

inline int current_cpu() { return sched_getcpu(); }

// Pin the calling thread to one CPU (cpu < 0: leave the inherited mask alone).
inline bool pin_self(int cpu) {
    if (cpu < 0) return true;
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(cpu, &set);
    return pthread_setaffinity_np(pthread_self(), sizeof(set), &set) == 0;
}

// Current frequency of `cpu` as reported by cpufreq (kHz), -1 if unreadable.
inline long cur_freq_khz(int cpu) {
    if (cpu < 0) return -1;
    std::ifstream f("/sys/devices/system/cpu/cpu" + std::to_string(cpu) +
                    "/cpufreq/scaling_cur_freq");
    long v = -1;
    f >> v;
    return v;
}

inline void clobber(const void* p) { asm volatile("" : : "r"(p) : "memory"); }

// Busy-wait so the core leaves idle/low-frequency states before timing.
inline void spin_warmup(int ms) {
    const auto end = std::chrono::steady_clock::now() + std::chrono::milliseconds(ms);
    volatile std::uint64_t sink = 0;
    while (std::chrono::steady_clock::now() < end) sink = sink + 1;
}

inline double now_s() {
    return std::chrono::duration<double>(std::chrono::steady_clock::now().time_since_epoch()).count();
}

}  // namespace bench
