// Experiment 2b/2c: costs of transparent huge pages that the steady-state
// TLB benefit does not show.
//
// A fresh anonymous region of <size_MiB> (2 MiB aligned; MADV_HUGEPAGE or
// MADV_NOHUGEPAGE) is first-touched by writing one byte every <stride_KiB>.
// Every touch is timed individually, so the cost of page faults (kernel
// allocation + zeroing of 4 KiB or 2 MiB) appears as the per-touch latency
// distribution. stride 4 KiB touches every 4 KiB page ("dense"); larger strides
// model a sparsely used allocation, where the resident set (Rss) shows the
// memory bloat of 2 MiB pages.
//
// Measured: wall time of the touch loop, minor faults (getrusage), Rss and
// AnonHugePages growth (/proc/self/smaps_rollup), per-touch latency
// percentiles. No privileges needed.
//
// Usage: thp_tradeoff <size_MiB> <thp 0|1> <stride_KiB>
// Output CSV (no header): size_MiB,thp,stride_KiB,touches,total_ms,
//   us_per_MiB_touched_span,minor_faults,rss_delta_KiB,anon_huge_delta_KiB,
//   p50_ns,p99_ns,p999_ns,max_ns,touches_over_10us,cpu
#include <algorithm>
#include <chrono>
#include <cstdint>
#include <iomanip>
#include <iostream>
#include <string>
#include <vector>

#include "common.hpp"

int main(int argc, char** argv) {
    if (argc != 4) {
        std::cerr << "Usage: " << argv[0] << " <size_MiB> <thp 0|1> <stride_KiB>\n";
        return 1;
    }
    const std::size_t mib = std::stoull(argv[1]);
    const bool thp = std::stoi(argv[2]) != 0;
    const std::size_t stride = std::stoull(argv[3]) * 1024;
    if (mib == 0 || stride < 4096 || stride % 4096) {
        std::cerr << "size must be > 0 and stride a multiple of 4 KiB\n";
        return 1;
    }
    const std::size_t bytes = mib << 20;
    const std::size_t touches = bytes / stride;
    std::vector<std::uint32_t> lat(touches);

    bench::spin_warmup(100);
    const long rss0 = bench::rollup_kib("Rss");
    const long huge0 = bench::anon_huge_kib();
    auto* p = static_cast<volatile char*>(bench::map_region(bytes, thp));
    const long f0 = bench::minor_faults();

    using clk = std::chrono::steady_clock;
    const auto start = clk::now();
    auto prev = start;
    for (std::size_t i = 0; i < touches; ++i) {
        p[i * stride] = 1;
        const auto t = clk::now();
        lat[i] = static_cast<std::uint32_t>(
            std::min<long long>(std::chrono::duration_cast<std::chrono::nanoseconds>(t - prev).count(),
                                UINT32_MAX));
        prev = t;
    }
    const double total = std::chrono::duration<double>(prev - start).count();
    const long faults = bench::minor_faults() - f0;
    const long rss = bench::rollup_kib("Rss") - rss0;
    const long huge = bench::anon_huge_kib() - huge0;

    std::vector<std::uint32_t> s(lat);
    std::sort(s.begin(), s.end());
    auto pct = [&](double q) { return s[std::min(s.size() - 1, static_cast<std::size_t>(q * s.size()))]; };
    const auto slow = std::count_if(lat.begin(), lat.end(), [](std::uint32_t v) { return v > 10000; });

    std::cout << mib << ',' << thp << ',' << stride / 1024 << ',' << touches << ',' << std::fixed
              << std::setprecision(3) << total * 1e3 << ',' << std::setprecision(2)
              << total * 1e6 / mib << ',' << faults << ',' << rss << ',' << huge << ','
              << pct(0.50) << ',' << pct(0.99) << ',' << pct(0.999) << ',' << s.back() << ','
              << slow << ',' << bench::current_cpu() << '\n';
    return 0;
}
