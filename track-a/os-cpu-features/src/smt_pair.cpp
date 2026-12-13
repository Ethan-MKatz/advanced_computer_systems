// SMT / co-runner interference benchmark (experiments 1, 2a, 3, 4).
//
// A VICTIM thread runs a fixed amount of work on one CPU and is timed. An
// optional AGGRESSOR thread runs a second kernel continuously on another CPU
// (hyperthread sibling, other physical core, or unpinned) for the whole
// timed window and counts how much work it completes in that window. The main
// thread sits on a third CPU (default 13, a low-power E-core) and samples
// cpufreq's scaling_cur_freq for the victim and aggressor CPUs.
//
// Kernels (identical code whether used as victim or aggressor):
//   alu                     8 independent integer add/xor/shift chains, no
//                           memory traffic; throughput-bound on ALU ports.
//                           Unit = one iteration (8 chain steps).
//   chase:<pages>:<lpp>:<thp>
//                           dependent pointer chase over pages*lpp cache lines:
//                           lpp random distinct lines in each of `pages`
//                           consecutive 4 KiB slots, one random cycle.
//                           lpp=64 -> dense chase over pages*4 KiB;
//                           lpp=1  -> one line per page (translation-heavy,
//                           cache-light). thp=1 requests 2 MiB pages.
//                           Unit = one dependent load.
//   stream:<KiB>:<thp>      sequential read of one 8-byte word per 64 B line
//                           over KiB, wrapping; independent loads, prefetchable.
//                           Unit = one line.
//   none                    (aggressor only) no co-runner.
//
// Usage: smt_pair <victim> <aggressor> <victim_cpu> <aggressor_cpu|-1>
//                 <victim_units_millions> <seed> [monitor_cpu=13]
//   aggressor_cpu = -1 leaves the aggressor thread unpinned (inherited mask).
//
// Output: one CSV row, no header (the run scripts add the header):
//   victim,aggressor,victim_cpu,aggressor_cpu,victim_units,victim_s,
//   victim_ns_per_unit,agg_units,agg_s,agg_ns_per_unit,victim_huge_KiB,
//   agg_huge_KiB,victim_span_KiB,agg_span_KiB,victim_nivcsw,agg_nivcsw,
//   victim_mhz,agg_mhz,freq_samples,victim_cpu_seen,agg_cpus,checksum
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <iomanip>
#include <numeric>
#include <random>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "common.hpp"

namespace {

struct Workload {
    std::string text, kind;
    std::size_t pages = 0, lpp = 0, kib = 0, lines = 0, span = 0;
    bool thp = false;
    std::uint64_t* buf = nullptr;
    std::size_t words = 0;
    std::uint64_t pos = 0, acc = 0;
    std::uint64_t r[8] = {1, 2, 3, 4, 5, 6, 7, 8};
    long huge_kib = 0;

    bool parse(const std::string& s) {
        text = s;
        std::vector<std::string> f;
        std::stringstream ss(s);
        for (std::string t; std::getline(ss, t, ':');) f.push_back(t);
        kind = f.empty() ? "" : f[0];
        if (kind == "none" || kind == "alu") return f.size() == 1;
        if (kind == "chase" && f.size() == 4) {
            pages = std::stoull(f[1]);
            lpp = std::stoull(f[2]);
            thp = f[3] == "1";
            return pages > 0 && lpp > 0 && lpp <= 64;
        }
        if (kind == "stream" && f.size() == 3) {
            kib = std::stoull(f[1]);
            thp = f[2] == "1";
            return kib >= 4;
        }
        return false;
    }

    // Allocate and initialise (called by the main thread before timing).
    // huge_kib = growth of the process's AnonHugePages while this buffer was
    // created: measured evidence of the page size actually used.
    void setup(unsigned seed) {
        if (kind == "chase") {
            span = pages * bench::kPage;
            lines = pages * lpp;
            const long h0 = bench::anon_huge_kib();
            buf = static_cast<std::uint64_t*>(bench::alloc_buffer(span, thp));
            huge_kib = bench::anon_huge_kib() - h0;
            std::mt19937_64 rng(seed);
            std::vector<std::uint64_t> w;
            w.reserve(lines);
            std::vector<std::size_t> slots(bench::kPage / bench::kLine);
            for (std::size_t p = 0; p < pages; ++p) {
                std::iota(slots.begin(), slots.end(), 0);
                std::shuffle(slots.begin(), slots.end(), rng);
                for (std::size_t j = 0; j < lpp; ++j)
                    w.push_back((p * bench::kPage + slots[j] * bench::kLine) / 8);
            }
            std::shuffle(w.begin(), w.end(), rng);
            for (std::size_t i = 0; i < lines; ++i) buf[w[i]] = w[(i + 1) % lines];
            pos = w[0];
        } else if (kind == "stream") {
            span = kib * 1024;
            lines = span / bench::kLine;
            const long h0 = bench::anon_huge_kib();
            buf = static_cast<std::uint64_t*>(bench::alloc_buffer(span, thp));
            huge_kib = bench::anon_huge_kib() - h0;
            words = span / 8;
            for (std::size_t i = 0; i < words; i += 8) buf[i] = i;
            pos = 0;
        }
    }

    // Units for one warm-up pass (touch everything at least twice).
    std::uint64_t warm_units() const {
        if (kind == "alu") return 2'000'000;
        return 2 * lines;
    }

    void run(std::uint64_t n) {
        if (kind == "chase") {
            std::uint64_t idx = pos;
            for (std::uint64_t i = 0; i < n; ++i) idx = buf[idx];
            pos = idx;
        } else if (kind == "stream") {
            std::uint64_t p = pos, s = acc;
            for (std::uint64_t i = 0; i < n; ++i) {
                s += buf[p];
                p += 8;
                if (p >= words) p = 0;
            }
            pos = p;
            acc = s;
        } else if (kind == "alu") {
            std::uint64_t a = r[0], b = r[1], c = r[2], d = r[3], e = r[4], f = r[5], g = r[6],
                          h = r[7];
            for (std::uint64_t i = 0; i < n; ++i) {
#define STEP(x, k) x = ((x + k) ^ (x >> 7))
                STEP(a, 0x9E37); STEP(b, 0x7F4A); STEP(c, 0x3C6E); STEP(d, 0xA54F);
                STEP(e, 0x510E); STEP(f, 0x9B05); STEP(g, 0x1F83); STEP(h, 0x5BE0);
#undef STEP
                // Keep the eight chains in scalar registers (no vectorization).
                asm volatile("" : "+r"(a), "+r"(b), "+r"(c), "+r"(d), "+r"(e), "+r"(f),
                             "+r"(g), "+r"(h));
            }
            r[0] = a; r[1] = b; r[2] = c; r[3] = d; r[4] = e; r[5] = f; r[6] = g; r[7] = h;
        }
    }

    std::uint64_t checksum() const {
        std::uint64_t s = pos ^ acc;
        for (auto v : r) s ^= v;
        return s;
    }
};

struct Shared {
    std::atomic<int> agg_ready{0}, go{0}, stop{0};
};

}  // namespace

int main(int argc, char** argv) {
    if (argc != 7 && argc != 8) {
        std::cerr << "Usage: " << argv[0]
                  << " <victim> <aggressor|none> <victim_cpu> <aggressor_cpu|-1>"
                     " <victim_units_millions> <seed> [monitor_cpu=13]\n";
        return 1;
    }
    Workload vic, agg;
    if (!vic.parse(argv[1]) || vic.kind == "none" || !agg.parse(argv[2])) {
        std::cerr << "bad kernel spec\n";
        return 1;
    }
    const int vcpu = std::stoi(argv[3]);
    const int acpu = std::stoi(argv[4]);
    const std::uint64_t units = static_cast<std::uint64_t>(std::stod(argv[5]) * 1e6);
    const unsigned seed = static_cast<unsigned>(std::stoul(argv[6]));
    const int mcpu = argc == 8 ? std::stoi(argv[7]) : 13;
    const bool has_agg = agg.kind != "none";

    if (!bench::pin_self(mcpu)) {
        std::cerr << "cannot pin monitor thread to CPU " << mcpu << '\n';
        return 1;
    }
    vic.setup(seed);
    if (has_agg) agg.setup(seed + 7919);

    Shared sh;
    double v_s = 0, a_s = 0;
    std::uint64_t a_units = 0;
    long v_nivcsw = 0, a_nivcsw = 0;
    int v_cpu_seen = -1;
    std::vector<std::uint64_t> agg_cpu_hist(256, 0);
    bool pin_ok = true;

    std::thread at;
    if (has_agg) {
        at = std::thread([&] {
            if (!bench::pin_self(acpu)) pin_ok = false;
            const std::uint64_t chunk = 4096;
            const double warm_end = bench::now_s() + 0.15;
            agg.run(agg.warm_units());
            while (bench::now_s() < warm_end) agg.run(chunk);
            sh.agg_ready.store(1);
            while (!sh.go.load(std::memory_order_acquire)) agg.run(chunk);  // keep busy
            const rusage r0 = bench::usage(RUSAGE_THREAD);
            const double t0 = bench::now_s();
            std::uint64_t n = 0;
            while (!sh.stop.load(std::memory_order_relaxed)) {
                agg.run(chunk);
                n += chunk;
                const int c = bench::current_cpu();
                if (c >= 0 && c < 256) ++agg_cpu_hist[c];
            }
            a_s = bench::now_s() - t0;
            a_units = n;
            a_nivcsw = bench::usage(RUSAGE_THREAD).ru_nivcsw - r0.ru_nivcsw;
        });
    }

    std::thread vt([&] {
        if (!bench::pin_self(vcpu)) pin_ok = false;
        bench::spin_warmup(150);
        vic.run(vic.warm_units());
        while (has_agg && !sh.agg_ready.load()) {
        }
        const rusage r0 = bench::usage(RUSAGE_THREAD);
        sh.go.store(1, std::memory_order_release);
        const double t0 = bench::now_s();
        vic.run(units);
        v_s = bench::now_s() - t0;
        sh.stop.store(1);
        v_nivcsw = bench::usage(RUSAGE_THREAD).ru_nivcsw - r0.ru_nivcsw;
        v_cpu_seen = bench::current_cpu();
    });

    // Monitor: sample scaling_cur_freq every 10 ms during the timed window.
    while (!sh.go.load()) std::this_thread::yield();
    double vf = 0, af = 0;
    int ns = 0, nas = 0;
    while (!sh.stop.load()) {
        const long v = bench::cur_freq_khz(vcpu);
        const long a = has_agg ? bench::cur_freq_khz(acpu) : -1;
        if (v > 0) { vf += v; ++ns; }
        if (a > 0) { af += a; ++nas; }
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    vt.join();
    if (has_agg) at.join();
    if (!pin_ok) {
        std::cerr << "pthread_setaffinity_np failed (CPU not in allowed mask?)\n";
        return 1;
    }

    std::ostringstream cpus;
    std::uint64_t tot = std::accumulate(agg_cpu_hist.begin(), agg_cpu_hist.end(), 0ULL);
    for (int c = 0; c < 256; ++c)
        if (agg_cpu_hist[c])
            cpus << (cpus.tellp() > 0 ? "|" : "") << c << ':' << std::fixed << std::setprecision(3)
                 << double(agg_cpu_hist[c]) / tot;

    std::cout << vic.text << ',' << agg.text << ',' << vcpu << ',' << acpu << ',' << units << ','
              << std::fixed << std::setprecision(6) << v_s << ',' << std::setprecision(4)
              << v_s * 1e9 / units << ',' << a_units << ',' << std::setprecision(6) << a_s << ','
              << std::setprecision(4) << (a_units ? a_s * 1e9 / a_units : 0.0) << ','
              << vic.huge_kib << ',' << (has_agg ? agg.huge_kib : 0) << ',' << vic.span / 1024
              << ',' << agg.span / 1024 << ',' << v_nivcsw << ',' << a_nivcsw << ','
              << std::setprecision(0) << (ns ? vf / ns / 1000 : -1) << ','
              << (nas ? af / nas / 1000 : -1) << ',' << ns << ',' << v_cpu_seen << ','
              << (has_agg ? cpus.str() : "") << ',' << (vic.checksum() ^ agg.checksum()) << '\n';
    return 0;
}
