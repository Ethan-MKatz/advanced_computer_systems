// Approximate membership filters: blocked Bloom (baseline), XOR (static), cuckoo (dynamic).
//
// One binary, several modes (see usage()). Every mode prints CSV rows on stdout; diagnostics go
// to stderr. All three filters store their bits in 64-byte-aligned memory obtained with mmap, with
// transparent huge pages explicitly disabled unless --thp 1 is given.
//
// Keys: key(i) = splitmix64_finalizer(i + salt). The finalizer is a bijection on 64-bit integers,
// so keys built from distinct counters are guaranteed distinct, and negative (non-member) keys are
// built from a disjoint counter range (>= 2^40). That makes the negative set provably disjoint
// from the key set without sorting. The filters hash keys with a different mixer (murmur3 fmix64).
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

#include <omp.h>
#include <sched.h>
#include <sys/mman.h>
#include <x86intrin.h>

using u64 = uint64_t;
using u32 = uint32_t;
using Clock = std::chrono::steady_clock;

static double now_s() { return std::chrono::duration<double>(Clock::now().time_since_epoch()).count(); }
[[noreturn]] static void die(const char* m) { fprintf(stderr, "error: %s\n", m); exit(2); }

// ---------------------------------------------------------------- hashing and keys
static inline u64 splitmix_fin(u64 x) {  // bijective
    x ^= x >> 30; x *= 0xbf58476d1ce4e5b9ULL;
    x ^= x >> 27; x *= 0x94d049bb133111ebULL;
    x ^= x >> 31; return x;
}
static inline u64 fmix64(u64 k) {  // murmur3 finalizer
    k ^= k >> 33; k *= 0xff51afd7ed558ccdULL;
    k ^= k >> 33; k *= 0xc4ceb9fe1a85ec53ULL;
    k ^= k >> 33; return k;
}
static inline u64 hkey(u64 key, u64 seed) { return fmix64(key ^ (seed * 0x9E3779B97F4A7C15ULL + 0x632BE59BD9B4E019ULL)); }
static inline u64 fastrange(u64 h, u64 n) { return (u64)(((unsigned __int128)h * n) >> 64); }
static inline u64 rotl(u64 x, int r) { return (x << r) | (x >> (64 - r)); }

static const u64 NEG_BASE = 1ULL << 40;  // negative keys use counters >= NEG_BASE
static inline u64 key_of(u64 i, u64 salt) { return splitmix_fin(i + salt * 0x100000000000ULL); }

struct Rng {  // xorshift64*
    u64 s;
    explicit Rng(u64 seed) : s(splitmix_fin(seed) | 1) {}
    inline u64 next() { s ^= s >> 12; s ^= s << 25; s ^= s >> 27; return s * 2685821657736338717ULL; }
};

// ---------------------------------------------------------------- memory
struct Buf {
    uint8_t* p = nullptr; size_t sz = 0; void* base = nullptr; size_t maplen = 0;
    Buf() = default;
    Buf(const Buf&) = delete; Buf& operator=(const Buf&) = delete;
    ~Buf() { release(); }
    void release() { if (base) munmap(base, maplen); base = nullptr; p = nullptr; sz = 0; }
    void alloc(size_t bytes, bool thp) {
        release();
        const size_t al = 2u << 20;
        sz = bytes;
        maplen = ((bytes + 64 + al - 1) / al) * al + al;
        base = mmap(nullptr, maplen, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (base == MAP_FAILED) die("mmap failed");
        uintptr_t a = ((uintptr_t)base + al - 1) & ~(uintptr_t)(al - 1);
        p = (uint8_t*)a;
        madvise(p, maplen - (a - (uintptr_t)base), thp ? MADV_HUGEPAGE : MADV_NOHUGEPAGE);
        memset(p, 0, bytes + 64);  // touch every page now so faults are not timed later
    }
};

static long rollup_kib(const char* field) {
    std::ifstream f("/proc/self/smaps_rollup");
    std::string line;
    size_t L = strlen(field);
    while (std::getline(f, line))
        if (line.compare(0, L, field) == 0) return atol(line.c_str() + L + 1);
    return -1;
}
static long cur_mhz(int cpu) {
    char path[128];
    snprintf(path, sizeof path, "/sys/devices/system/cpu/cpu%d/cpufreq/scaling_cur_freq", cpu);
    std::ifstream f(path); long k = 0; f >> k; return k / 1000;
}

// Bit-packed array of w-bit values (1 <= w <= 16). get/set read 8 bytes at the value's byte
// offset; the shift is at most 7 bits, so value + shift always fits in 64 bits.
struct Packed {
    Buf mem; size_t n = 0; int w = 8; u64 mask = 0xff;
    void init(size_t n_, int w_, bool thp) {
        if (w_ < 1 || w_ > 16) die("fingerprint width must be 1..16");
        n = n_; w = w_; mask = (1ULL << w) - 1;
        mem.alloc(bytes() + 8, thp);
    }
    size_t bytes() const { return (n * (size_t)w + 7) / 8; }
    inline u32 get(size_t i) const {
        size_t bit = i * (size_t)w; u64 v;
        memcpy(&v, mem.p + (bit >> 3), 8);
        return (u32)((v >> (bit & 7)) & mask);
    }
    inline void set(size_t i, u32 x) {
        size_t bit = i * (size_t)w; u64 v;
        memcpy(&v, mem.p + (bit >> 3), 8);
        int s = (int)(bit & 7);
        v = (v & ~(mask << s)) | ((u64)(x & mask) << s);
        memcpy(mem.p + (bit >> 3), &v, 8);
    }
};

// ---------------------------------------------------------------- blocked Bloom filter
// One 512-bit (cache-line) block per key; k bit positions inside the block, each taken from an
// independent 9-bit field of a hash stream (7 fields per 64-bit word). The double_hash variant
// (p_i = a + i*d mod 512, kept only for the pitfall experiment) inflates the FPR at high k: keys
// that share the step d set overlapping arithmetic progressions.
struct Bloom {
    Buf mem; u64 nblocks = 1; int k = 1; u64 seed = 1; double bpk = 0; bool double_hash = false;
    void init(size_t n, double bpk_, int k_, bool thp) {
        bpk = bpk_;
        nblocks = std::max<u64>(1, (u64)std::ceil((double)n * bpk / 512.0));
        k = k_ > 0 ? k_ : std::max(1, (int)std::lround(bpk * M_LN2));
        mem.alloc(nblocks * 64, thp);
    }
    size_t bytes() const { return nblocks * 64; }
    inline const u64* block(u64 h) const { return (const u64*)mem.p + fastrange(h, nblocks) * 8; }
    template <class Fn> inline bool for_bits(u64 h, Fn fn) const {
        u64 g = splitmix_fin(h);
        if (double_hash) {
            u32 a = (u32)g, d = (u32)(g >> 32) | 1;
            for (int i = 0; i < k; i++) if (!fn((a + (u32)i * d) & 511)) return false;
            return true;
        }
        for (int i = 0, left = 7; i < k; i++, left--) {
            if (left == 0) { g = splitmix_fin(h + 0x9E3779B97F4A7C15ULL * (u64)i); left = 7; }  // fresh word from h
            if (!fn((u32)(g & 511))) return false;
            g >>= 9;
        }
        return true;
    }
    inline void insert(u64 key) {
        u64 h = hkey(key, seed);
        u64* b = (u64*)block(h);
        for_bits(h, [b](u32 p) { b[p >> 6] |= 1ULL << (p & 63); return true; });
    }
    inline bool contains(u64 key) const {
        u64 h = hkey(key, seed);
        const u64* b = block(h);
        return for_bits(h, [b](u32 p) { return (bool)((b[p >> 6] >> (p & 63)) & 1); });
    }
    double fill() const {
        u64 ones = 0;
        for (u64 i = 0; i < nblocks * 8; i++) ones += __builtin_popcountll(((const u64*)mem.p)[i]);
        return (double)ones / (double)(nblocks * 512);
    }
};

// FPR model for a blocked Bloom filter: keys per block ~ Poisson(512/bpk); each of the j keys in a
// block sets k independent uniform bits, so a bit is clear with probability (1 - 1/512)^(jk), and
// a query tests k independent bits of one block.
static double bloom_model(double bpk, int k) {
    double lam = 512.0 / bpk, sum = 0, p = std::exp(-lam);
    int jmax = (int)(lam + 12 * std::sqrt(lam) + 40);
    for (int j = 0; j <= jmax; j++) {
        if (j > 0) p *= lam / j;
        sum += p * std::pow(1.0 - std::pow(1.0 - 1.0 / 512.0, (double)j * k), k);
    }
    return sum;
}
// Smallest bits-per-key (step 0.05) whose best k meets the target under the blocked model.
static std::pair<double, int> bloom_for_target(double target) {
    for (double b = 1.0; b < 64; b += 0.05) {
        int bestk = 1; double best = 1;
        for (int k = 1; k <= 24; k++) { double f = bloom_model(b, k); if (f < best) { best = f; bestk = k; } }
        if (best <= target) return {b, bestk};
    }
    die("no Bloom configuration meets target");
}

// ---------------------------------------------------------------- cuckoo filter
// 4 slots per bucket, f-bit fingerprints (0 = empty), partial-key cuckoo hashing with
// alt(i, fp) = (H(fp) - i) mod m, an involution for any m, so m need not be a power of two.
// When an insert runs out of kicks the last displaced fingerprint goes to a one-entry victim
// stash and the filter reports full; no stored fingerprint is ever lost (see drop_victim).
struct Cuckoo {
    static constexpr int B = 4;
    Packed t; u64 m = 1; int f = 8; u32 fmask = 0xff; u64 seed = 7;
    size_t count = 0; u64 kicks = 0; int max_kicks = 500;
    bool vic_used = false; u64 vic_i = 0; u32 vic_fp = 0;
    bool drop_victim = false;  // pitfall variant: discard the displaced fingerprint instead
    Rng rng{99};
    void init(u64 buckets, int f_, bool thp) {
        m = std::max<u64>(1, buckets); f = f_; fmask = (u32)((1ULL << f) - 1);
        t.init(m * B, f, thp);
        count = 0; kicks = 0; vic_used = false;
        lanes = 0; for (int s = 0; s < B; s++) lanes |= 1ULL << (s * f);
        highs = lanes << (f - 1);
        bmask = (B * f == 64) ? ~0ULL : ((1ULL << (B * f)) - 1);
    }
    size_t bytes() const { return t.bytes(); }
    double load() const { return (double)count / (double)(m * B); }
    inline void idx_fp(u64 key, u64& i1, u32& fp) const {
        u64 h = hkey(key, seed);
        i1 = fastrange(h, m);
        fp = (u32)h & fmask; if (!fp) fp = 1;
    }
    inline u64 alt(u64 i, u32 fp) const {
        u64 hf = fastrange(fmix64(fp * 0x5bd1e9955bd1e995ULL + seed), m);
        return hf >= i ? hf - i : hf + m - i;
    }
    // Probe a whole bucket with one 64-bit load: a bucket is 4f <= 64 bits and starts at bit
    // offset 0 or 4 within its first byte (4f*i is a multiple of 4), so offset + 4f <= 64 for
    // every f <= 16 (f = 16 is byte aligned). XOR with the broadcast fingerprint, then the exact
    // "some f-bit lane is zero" test; no branch depends on the loaded data.
    u64 lanes = 0, highs = 0, bmask = 0;
    bool swar = true;  // false: four separate slot reads (kept for comparison)
    inline bool has(u64 i, u32 fp) const {
        if (!swar) {
            size_t b = i * B;
            return (t.get(b) == fp) | (t.get(b + 1) == fp) | (t.get(b + 2) == fp) | (t.get(b + 3) == fp);
        }
        size_t bit = i * (size_t)(B * f); u64 v;
        memcpy(&v, t.mem.p + (bit >> 3), 8);
        u64 x = ((v >> (bit & 7)) & bmask) ^ (fp * lanes);
        return ((x - lanes) & ~x & highs) != 0;
    }
    inline bool put(u64 i, u32 fp) {
        for (int s = 0; s < B; s++) if (t.get(i * B + s) == 0) { t.set(i * B + s, fp); return true; }
        return false;
    }
    inline bool del(u64 i, u32 fp) {
        for (int s = 0; s < B; s++) if (t.get(i * B + s) == fp) { t.set(i * B + s, 0); return true; }
        return false;
    }
    // 0 = stored; 1 = stored, but the filter is now full (victim stashed); 2 = rejected.
    // drop_victim: 2 = "failed", and one previously stored fingerprint has been lost.
    int insert_fp(u64 i1, u32 fp) {
        if (vic_used) return 2;
        u64 i2 = alt(i1, fp);
        if (put(i1, fp) || put(i2, fp)) { count++; return 0; }
        u64 i = (rng.next() & 1) ? i1 : i2;
        for (int n = 0; n < max_kicks; n++) {
            int s = (int)(rng.next() >> 62);
            u32 old = t.get(i * B + s); t.set(i * B + s, fp); fp = old; kicks++;
            i = alt(i, fp);
            if (put(i, fp)) { count++; return 0; }
        }
        if (drop_victim) return 2;
        vic_used = true; vic_i = i; vic_fp = fp; count++;
        return 1;
    }
    int insert(u64 key) { u64 i1; u32 fp; idx_fp(key, i1, fp); return insert_fp(i1, fp); }
    // early_exit: skip the second bucket when the first one matches (the textbook form).
    // Default: always probe both buckets and combine without a branch.
    bool early_exit = false;
    inline bool contains(u64 key) const {
        u64 i1; u32 fp; idx_fp(key, i1, fp);
        if (early_exit) {
            if (has(i1, fp)) return true;
            u64 i2 = alt(i1, fp);
            if (has(i2, fp)) return true;
            return vic_used && vic_fp == fp && (vic_i == i1 || vic_i == i2);
        }
        u64 i2 = alt(i1, fp);
        bool r = has(i1, fp) | has(i2, fp);
        return r | (vic_used && vic_fp == fp && (vic_i == i1 || vic_i == i2));
    }
    bool remove(u64 key) {
        u64 i1; u32 fp; idx_fp(key, i1, fp);
        u64 i2 = alt(i1, fp);
        if (del(i1, fp) || del(i2, fp)) {
            count--;
            if (vic_used) { vic_used = false; count--; insert_fp(vic_i, vic_fp); }
            return true;
        }
        if (vic_used && vic_fp == fp && (vic_i == i1 || vic_i == i2)) { vic_used = false; count--; return true; }
        return false;
    }
    size_t occupied_slots() const { size_t c = 0; for (size_t s = 0; s < m * B; s++) c += t.get(s) != 0; return c; }
};
static double cuckoo_model(int f, double load) { return 1.0 - std::pow(1.0 - 1.0 / ((1ULL << f) - 1), 2.0 * Cuckoo::B * load); }
// Smallest fingerprint width that meets the target at the given load.
static int cuckoo_for_target(double target, double load) {
    for (int f = 2; f <= 16; f++) if (cuckoo_model(f, load) <= target) return f;
    die("no cuckoo width meets target");
}

// ---------------------------------------------------------------- XOR filter (3-wise)
// Static: built once from a key set by hypergraph peeling, then query-only. Table of
// cap = 3 * ceil((1.23 n + 32) / 3) f-bit slots in three segments; a key matches when
// fp(h) == T[h0] ^ T[h1] ^ T[h2]. Duplicate keys make peeling impossible (see pitfall).
struct XorF {
    Packed t; u64 seg = 1; int f = 8; u32 fmask = 0xff; u64 seed = 0; int attempts = 0;
    size_t bytes() const { return t.bytes(); }
    inline void pos(u64 h, u64& a, u64& b, u64& c) const {
        a = fastrange(h, seg); b = fastrange(rotl(h, 21), seg) + seg; c = fastrange(rotl(h, 42), seg) + 2 * seg;
    }
    inline u32 fp_of(u64 h) const { return (u32)(h ^ (h >> 32)) & fmask; }
    bool build(const u64* keys, size_t n, int f_, bool thp, int max_attempts = 50) {
        f = f_; fmask = (u32)((1ULL << f) - 1);
        seg = (32 + (size_t)std::ceil(1.23 * (double)n) + 2) / 3;
        size_t cap = 3 * seg;
        t.init(cap, f, thp);
        std::vector<uint8_t> cnt(cap); std::vector<u64> xh(cap), q;
        std::vector<std::pair<u64, u64>> st;
        q.reserve(cap); st.reserve(n);
        for (attempts = 1; attempts <= max_attempts; attempts++) {
            seed = splitmix_fin(0xA5A5 + (u64)attempts);
            std::fill(cnt.begin(), cnt.end(), 0); std::fill(xh.begin(), xh.end(), 0);
            for (size_t i = 0; i < n; i++) {
                u64 h = hkey(keys[i], seed), a, b, c; pos(h, a, b, c);
                cnt[a]++; cnt[b]++; cnt[c]++; xh[a] ^= h; xh[b] ^= h; xh[c] ^= h;
            }
            q.clear(); st.clear();
            for (size_t i = 0; i < cap; i++) if (cnt[i] == 1) q.push_back(i);
            while (!q.empty()) {
                u64 idx = q.back(); q.pop_back();
                if (cnt[idx] != 1) continue;
                u64 h = xh[idx], p[3]; st.push_back({idx, h});
                pos(h, p[0], p[1], p[2]);
                for (u64 x : p) { cnt[x]--; xh[x] ^= h; if (cnt[x] == 1) q.push_back(x); }
            }
            if (st.size() == n) break;
        }
        if (attempts > max_attempts) { attempts = max_attempts; return false; }
        for (size_t k = st.size(); k-- > 0;) {  // reverse peeling order; T[idx] is still 0 here
            u64 idx = st[k].first, h = st[k].second, a, b, c; pos(h, a, b, c);
            t.set(idx, fp_of(h) ^ t.get(a) ^ t.get(b) ^ t.get(c));
        }
        return true;
    }
    inline bool contains(u64 key) const {
        u64 h = hkey(key, seed), a, b, c; pos(h, a, b, c);
        return fp_of(h) == (t.get(a) ^ t.get(b) ^ t.get(c));
    }
};

// ---------------------------------------------------------------- options
struct Opts {
    std::map<std::string, std::string> kv;
    std::string s(const char* k, const char* d) const { auto it = kv.find(k); return it == kv.end() ? d : it->second; }
    double d(const char* k, double v) const { auto it = kv.find(k); return it == kv.end() ? v : atof(it->second.c_str()); }
    long l(const char* k, long v) const { auto it = kv.find(k); return it == kv.end() ? v : atol(it->second.c_str()); }
};
static std::vector<double> list_d(const std::string& s) {
    std::vector<double> v; std::stringstream ss(s); std::string x;
    while (std::getline(ss, x, ',')) v.push_back(atof(x.c_str()));
    return v;
}

// A configured filter of any kind, built from n keys (key_of(0..n-1, salt)).
struct AnyFilter {
    std::string kind; Bloom bl; XorF xf; Cuckoo ck;
    double param = 0;  // Bloom: bits/key; XOR/cuckoo: fingerprint bits
    int k = 0; double target = 0, load_target = 0.94, model = 0;
    double build_s = 0; long attempts = 0; size_t inserted = 0; bool failed = false;
    size_t bytes() const { return kind == "bloom" ? bl.bytes() : kind == "xor" ? xf.bytes() : ck.bytes(); }
    inline bool contains(u64 key) const {
        if (kind[0] == 'b') return bl.contains(key);
        if (kind[0] == 'x') return xf.contains(key);
        return ck.contains(key);
    }
};

// Configure from --filter, --target_fpr (sizes each filter by its own model) or explicit
// --bpk / --fbits, then build. Build time covers hashing + insertion/peeling only.
static void configure_and_build(AnyFilter& F, const Opts& o, size_t n, u64 salt, bool thp) {
    F.kind = o.s("filter", "bloom");
    F.target = o.d("target_fpr", 0);
    F.load_target = o.d("load", 0.94);
    std::vector<u64> keys(n);
    for (size_t i = 0; i < n; i++) keys[i] = key_of(i, salt);
    if (F.kind == "bloom") {
        double bpk = o.d("bpk", 0); int k = (int)o.l("k", 0);
        if (F.target > 0) { auto c = bloom_for_target(F.target); bpk = c.first; k = c.second; }
        if (bpk <= 0) die("bloom needs --bpk or --target_fpr");
        if (k <= 0) { double best = 1; for (int kk = 1; kk <= 24; kk++) { double fr = bloom_model(bpk, kk); if (fr < best) { best = fr; k = kk; } } }
        F.bl.init(n, bpk, k, thp);
        F.param = bpk; F.k = F.bl.k; F.model = bloom_model(bpk, F.bl.k);
        double t0 = now_s();
        for (size_t i = 0; i < n; i++) F.bl.insert(keys[i]);
        F.build_s = now_s() - t0; F.inserted = n;
    } else if (F.kind == "xor") {
        int fb = (int)o.l("fbits", 0);
        if (F.target > 0) fb = std::max(1, (int)std::ceil(-std::log2(F.target)));
        if (fb <= 0) die("xor needs --fbits or --target_fpr");
        double t0 = now_s();
        F.failed = !F.xf.build(keys.data(), n, fb, thp);
        F.build_s = now_s() - t0;
        F.param = fb; F.attempts = F.xf.attempts; F.model = std::ldexp(1.0, -fb); F.inserted = F.failed ? 0 : n;
    } else if (F.kind == "cuckoo") {
        int fb = (int)o.l("fbits", 0);
        if (F.target > 0) fb = cuckoo_for_target(F.target, F.load_target);
        if (fb <= 0) die("cuckoo needs --fbits or --target_fpr");
        u64 buckets = (u64)std::ceil((double)n / (Cuckoo::B * F.load_target));
        F.ck.early_exit = o.l("early_exit", 0);
        F.ck.swar = o.l("swar", 1);
        F.ck.init(buckets, fb, thp);
        double t0 = now_s();
        size_t i = 0;
        for (; i < n; i++) { int r = F.ck.insert(keys[i]); if (r == 1) { i++; F.failed = true; break; } if (r == 2) { F.failed = true; break; } }
        F.build_s = now_s() - t0;
        F.inserted = i; F.param = fb; F.attempts = (long)F.ck.kicks; F.model = cuckoo_model(fb, F.ck.load());
    } else die("unknown --filter (bloom|xor|cuckoo)");
}

// Count false positives over nneg fresh negatives (parallel; result does not depend on threads).
static u64 count_fp(const AnyFilter& F, u64 nneg, u64 salt) {
    u64 fp = 0;
#pragma omp parallel for reduction(+ : fp) schedule(static)
    for (u64 j = 0; j < nneg; j++) fp += F.contains(key_of(NEG_BASE + j, salt));
    return fp;
}
// Verify there are no false negatives among the inserted keys.
static u64 count_fn(const AnyFilter& F, size_t n, u64 salt) {
    u64 fn = 0;
#pragma omp parallel for reduction(+ : fn) schedule(static)
    for (size_t i = 0; i < n; i++) fn += !F.contains(key_of(i, salt));
    return fn;
}

static std::string cpus_of_team(int threads) {
    std::vector<int> c(threads, -1);
#pragma omp parallel num_threads(threads)
    c[omp_get_thread_num()] = sched_getcpu();
    std::string s;
    for (int i = 0; i < threads; i++) s += (i ? " " : "") + std::to_string(c[i]);
    return s;
}

// ---------------------------------------------------------------- mode: space
// Bits per entry and achieved FPR on an independent negative set, plus build cost.
static int mode_space(const Opts& o) {
    size_t n = (size_t)o.l("n", 1000000); u64 salt = (u64)o.l("seed", 1);
    u64 nneg = (u64)o.l("negatives", 10000000); bool thp = o.l("thp", 0);
    AnyFilter F; configure_and_build(F, o, n, salt, thp);
    u64 fn = count_fn(F, F.inserted, salt);
    u64 fp = count_fp(F, nneg, salt);
    double bpe = 8.0 * (double)F.bytes() / (double)n;
    printf("%s,%zu,%g,%d,%g,%zu,%.4f,%.7g,%llu,%llu,%.7g,%.6f,%.3f,%ld,%.4f,%zu,%d,%llu,%d\n",
           F.kind.c_str(), n, F.param, F.k, F.target, F.bytes(), bpe, (double)fp / nneg,
           (unsigned long long)nneg, (unsigned long long)fp, F.model, F.build_s,
           F.inserted / F.build_s / 1e6, F.attempts,
           F.kind == "cuckoo" ? F.ck.load() : F.kind == "xor" ? (double)n / (3.0 * F.xf.seg) : (double)F.bl.fill(),
           F.inserted, (int)F.failed, (unsigned long long)fn, (int)thp);
    if (fn) { fprintf(stderr, "FALSE NEGATIVES: %llu\n", (unsigned long long)fn); return 3; }
    return 0;
}

// ---------------------------------------------------------------- mode: lookup
// Throughput (independent lookups, so out-of-order execution overlaps cache misses) for each
// (threads, negative share), and single-thread per-lookup latency (each lookup fenced with
// lfence/rdtscp, so misses cannot overlap), with the timer's own median overhead subtracted.
static double tsc_per_ns() {
    double t0 = now_s(); u64 c0 = __rdtsc();
    while (now_s() - t0 < 0.2) {}
    double t1 = now_s(); u64 c1 = __rdtsc();
    return (double)(c1 - c0) / ((t1 - t0) * 1e9);
}
static double pct(std::vector<double>& v, double p) {
    if (v.empty()) return NAN;
    size_t i = std::min(v.size() - 1, (size_t)(p * (double)(v.size() - 1) + 0.5));
    std::nth_element(v.begin(), v.begin() + (long)i, v.end());
    return v[i];
}

static int mode_lookup(const Opts& o) {
    size_t n = (size_t)o.l("n", 1000000); u64 salt = (u64)o.l("seed", 1);
    size_t Q = (size_t)o.l("queries", 4000000); bool thp = o.l("thp", 0);
    double min_time = o.d("min_time", 1.0); long latency_samples = o.l("latency_samples", 1000000);
    auto shares = list_d(o.s("neg_shares", "0,0.5,0.9"));
    auto threads = list_d(o.s("threads", "1"));
    AnyFilter F; configure_and_build(F, o, n, salt, thp);
    if (F.failed) die("build failed (cuckoo full before n keys, or XOR peeling failed)");
    u64 fn_all = count_fn(F, n, salt);
    if (fn_all) die("false negatives after build");
    long huge = rollup_kib("AnonHugePages:");
    std::string variant = F.kind == "cuckoo" ? std::string("swar=") + (F.ck.swar ? "1" : "0") + ";early_exit=" + (F.ck.early_exit ? "1" : "0") : "-";
    double tpn = tsc_per_ns();
    // Timer overhead: an empty fenced interval.
    std::vector<double> ov(200000);
    for (auto& x : ov) { _mm_lfence(); u64 a = __rdtsc(); _mm_lfence(); unsigned aux; u64 b = __rdtscp(&aux); _mm_lfence(); x = (double)(b - a); }
    double overhead_ns = pct(ov, 0.5) / tpn;

    for (double share : shares) {
        // Query stream: share of negatives (fresh non-members), rest uniform over the key set,
        // shuffled together; is_neg kept only for validation and per-class latency.
        Rng r(salt * 7919 + (u64)(share * 1000));
        std::vector<u64> q(Q); std::vector<uint8_t> isneg(Q);
        size_t nneg = (size_t)std::llround(share * (double)Q);
        for (size_t i = 0; i < Q; i++) {
            isneg[i] = i < nneg;
            q[i] = isneg[i] ? key_of(NEG_BASE + (u64)(1ULL << 36) + i, salt) : key_of(r.next() % n, salt);
        }
        for (size_t i = Q - 1; i > 0; i--) { size_t j = r.next() % (i + 1); std::swap(q[i], q[j]); std::swap(isneg[i], isneg[j]); }
        u64 fp = 0, fn = 0, expect = 0;
        for (size_t i = 0; i < Q; i++) { bool c = F.contains(q[i]); expect += c; if (isneg[i]) fp += c; else fn += !c; }
        if (fn) die("false negative in query stream");

        // Latency (1 thread, this thread).
        double p50 = NAN, p95 = NAN, p99 = NAN, p999 = NAN, mean = NAN, pos99 = NAN, neg99 = NAN; long lat_mhz = -1;
        if (latency_samples > 0) {
            size_t L = std::min<size_t>(Q, (size_t)latency_samples);
            std::vector<double> lat(L), lp, ln;
            u64 sink = 0;
            for (size_t i = 0; i < L; i++) {
                _mm_lfence(); u64 a = __rdtsc(); _mm_lfence();
                bool c = F.contains(q[i]);
                asm volatile("" ::"r"(c));
                unsigned aux; u64 b = __rdtscp(&aux); _mm_lfence();
                sink += c;
                lat[i] = std::max(0.0, (double)(b - a) / tpn - overhead_ns);
                (isneg[i] ? ln : lp).push_back(lat[i]);
            }
            if (sink == 0xFFFFFFFFFFFFULL) fprintf(stderr, " ");
            lat_mhz = cur_mhz(sched_getcpu());
            double s = 0; for (double x : lat) s += x; mean = s / (double)L;
            p50 = pct(lat, 0.50); p95 = pct(lat, 0.95); p99 = pct(lat, 0.99); p999 = pct(lat, 0.999);
            pos99 = pct(lp, 0.99); neg99 = pct(ln, 0.99);
        }

        for (double td : threads) {
            int T = (int)td;
            std::string cpus = cpus_of_team(T);
            auto pass = [&]() {
                u64 h = 0;
#pragma omp parallel for num_threads(T) reduction(+ : h) schedule(static)
                for (size_t i = 0; i < Q; i++) h += F.contains(q[i]);
                return h;
            };
            if (pass() != expect) die("hit count mismatch");  // warm-up + check
            std::vector<double> ts; double total = 0;
            while (total < min_time || ts.size() < 3) {
                double t0 = now_s(); u64 h = pass(); double dt = now_s() - t0;
                if (h != expect) die("hit count mismatch");
                ts.push_back(dt); total += dt;
                if (ts.size() >= 200) break;
            }
            std::vector<double> sorted = ts; std::sort(sorted.begin(), sorted.end());
            double med = sorted[sorted.size() / 2], mn = sorted[0];
            printf("%s,%zu,%g,%d,%g,%zu,%.4f,%d,%g,%zu,%.4f,%.4f,%.3f,%zu,%.7g,%.4g,%.4g,%.4g,%.4g,%.4g,%.4g,%.4g,%.3f,%.4f,%ld,%d,%ld,%s,%ld,%ld,%s\n",
                   F.kind.c_str(), n, F.param, F.k, F.target, F.bytes(), 8.0 * (double)F.bytes() / (double)n,
                   T, share, Q, med / (double)Q * 1e9, mn / (double)Q * 1e9, (double)Q / med / 1e6, ts.size(),
                   nneg ? (double)fp / (double)nneg : 0.0,
                   T == 1 ? p50 : NAN, T == 1 ? p95 : NAN, T == 1 ? p99 : NAN, T == 1 ? p999 : NAN,
                   T == 1 ? mean : NAN, T == 1 ? pos99 : NAN, T == 1 ? neg99 : NAN,
                   overhead_ns, F.build_s, F.attempts, (int)thp, huge, cpus.c_str(), cur_mhz(0), T == 1 ? lat_mhz : -1L, variant.c_str());
            fflush(stdout);
        }
    }
    return 0;
}

// ---------------------------------------------------------------- mode: dynamic
// Cuckoo: insert fresh keys in windows of 1% of capacity until the filter reports full, then
// delete them all in random order, in windows. Every 5% of load the window also records
// lookup cost (all-positive and all-negative streams) and FPR. Bloom: insert in windows of 5% of
// the design size up to 2x, recording insert cost, bit fill and FPR (it never refuses).
static int mode_dynamic(const Opts& o) {
    std::string kind = o.s("filter", "cuckoo");
    size_t n = (size_t)o.l("n", 1000000); u64 salt = (u64)o.l("seed", 1); bool thp = o.l("thp", 0);
    size_t lq = (size_t)o.l("lookup_queries", 500000); size_t nneg = (size_t)o.l("negatives", 2000000);
    Rng r(salt * 31 + 5);
    bool do_probe = o.l("probe", 1);
    auto measure_lookup = [&](auto& filt, size_t have, bool neg) {
        std::vector<u64> q(lq);
        for (size_t i = 0; i < lq; i++) q[i] = neg ? key_of(NEG_BASE + (1ULL << 37) + r.next() % (1ULL << 30), salt) : key_of(r.next() % have, salt);
        u64 h = 0; for (u64 x : q) h += filt.contains(x);  // warm
        double best = 1e9;
        for (int rep = 0; rep < 3; rep++) {
            double t0 = now_s(); u64 hh = 0; for (u64 x : q) hh += filt.contains(x); double dt = now_s() - t0;
            if (hh != h) die("nondeterministic lookup");
            best = std::min(best, dt);
        }
        if (!neg && h != lq) die("false negative during dynamic run");
        return best / (double)lq * 1e9;
    };
    auto fpr_of = [&](auto& filt) {
        u64 fp = 0;
        for (size_t j = 0; j < nneg; j++) fp += filt.contains(key_of(NEG_BASE + j, salt));
        return (double)fp / (double)nneg;
    };
    // filter,n,param,seed,phase,load,window_ops,ns_per_op,kicks_per_op,lookup_pos_ns,lookup_neg_ns,fpr,model,status
    if (kind == "cuckoo") {
        int fb = (int)o.l("fbits", 12);
        Cuckoo c; c.seed = salt * 1000003 + 7; c.rng = Rng(salt + 17);
        c.max_kicks = (int)o.l("max_kicks", 500);
        c.init((n + Cuckoo::B - 1) / Cuckoo::B, fb, thp);
        size_t slots = c.m * Cuckoo::B, win = std::max<size_t>(1, slots / 100), ins = 0;
        bool full = false; size_t win_idx = 0;
        while (!full) {
            u64 k0 = c.kicks; size_t done = 0; double t0 = now_s();
            for (; done < win; done++) {
                int s = c.insert(key_of(ins, salt));
                if (s == 2) { full = true; break; }
                ins++;
                if (s == 1) { full = true; done++; break; }
            }
            double dt = now_s() - t0; win_idx++;
            bool probe = do_probe && ((win_idx % 5 == 0) || full);
            double lp = probe ? measure_lookup(c, ins, false) : NAN, ln = probe ? measure_lookup(c, ins, true) : NAN;
            double fr = probe ? fpr_of(c) : NAN;
            printf("cuckoo,%zu,%d,%llu,insert,%.4f,%zu,%.2f,%.3f,%.2f,%.2f,%.6g,%.6g,%s\n", n, fb, (unsigned long long)salt,
                   c.load(), done, done ? dt / (double)done * 1e9 : NAN, done ? (double)(c.kicks - k0) / (double)done : NAN,
                   lp, ln, fr, cuckoo_model(fb, c.load()), full ? "full" : "ok");
        }
        // No false negatives at the full load (all inserted keys, including the stashed victim).
        u64 fn = 0; for (size_t i = 0; i < ins; i++) fn += !c.contains(key_of(i, salt));
        printf("cuckoo,%zu,%d,%llu,summary,%.4f,%zu,NaN,%.3f,NaN,NaN,NaN,NaN,fn=%llu\n", n, fb, (unsigned long long)salt,
               c.load(), ins, (double)c.kicks / (double)ins, (unsigned long long)fn);
        if (fn) die("false negatives at full load");
        if (!o.l("delete", 1)) return 0;
        // Delete everything in random order.
        std::vector<u64> order(ins); for (size_t i = 0; i < ins; i++) order[i] = i;
        for (size_t i = ins - 1; i > 0; i--) std::swap(order[i], order[r.next() % (i + 1)]);
        size_t pos = 0; win_idx = 0;
        while (pos < ins) {
            size_t end = std::min(ins, pos + win); double t0 = now_s(); size_t bad = 0;
            for (size_t j = pos; j < end; j++) bad += !c.remove(key_of(order[j], salt));
            double dt = now_s() - t0; size_t done = end - pos; pos = end; win_idx++;
            if (bad) die("delete of an inserted key failed");
            bool probe = do_probe && (win_idx % 5 == 0) && pos < ins;
            double lp = NAN;
            if (probe) {  // positives must be keys that are still present
                std::vector<u64> q(lq);
                for (size_t i = 0; i < lq; i++) q[i] = key_of(order[pos + r.next() % (ins - pos)], salt);
                u64 h = 0; double best = 1e9;
                for (int rep = 0; rep < 4; rep++) { double t1 = now_s(); h = 0; for (u64 x : q) h += c.contains(x); double d = now_s() - t1; if (rep) best = std::min(best, d); }
                if (h != lq) die("false negative after deletes");
                lp = best / (double)lq * 1e9;
            }
            printf("cuckoo,%zu,%d,%llu,delete,%.4f,%zu,%.2f,NaN,%.2f,NaN,NaN,NaN,ok\n", n, fb, (unsigned long long)salt,
                   c.load(), done, dt / (double)done * 1e9, lp);
        }
        size_t left = c.occupied_slots();
        printf("cuckoo,%zu,%d,%llu,empty_check,%.4f,%zu,NaN,NaN,NaN,NaN,NaN,NaN,%s\n", n, fb, (unsigned long long)salt,
               c.load(), left, (left == 0 && c.count == 0 && !c.vic_used) ? "empty" : "NOT_EMPTY");
        if (left) die("table not empty after deleting every key");
    } else if (kind == "bloom") {
        double target = o.d("target_fpr", 0.01);
        auto cfg = bloom_for_target(target);
        Bloom b; b.seed = salt * 1000003 + 7; b.init(n, cfg.first, cfg.second, thp);
        size_t win = std::max<size_t>(1, n / 20), ins = 0;
        for (int w = 0; w < 40; w++) {
            double t0 = now_s();
            for (size_t j = 0; j < win; j++) b.insert(key_of(ins + j, salt));
            double dt = now_s() - t0; ins += win;
            double lp = measure_lookup(b, ins, false), ln = measure_lookup(b, ins, true);
            double model = bloom_model(cfg.first * (double)n / (double)ins, cfg.second);
            printf("bloom,%zu,%g,%llu,insert,%.4f,%zu,%.2f,NaN,%.2f,%.2f,%.6g,%.6g,fill=%.4f\n", n, cfg.first, (unsigned long long)salt,
                   (double)ins / (double)n, win, dt / (double)win * 1e9, lp, ln, fpr_of(b), model, b.fill());
        }
    } else die("dynamic mode supports cuckoo and bloom");
    return 0;
}

// ---------------------------------------------------------------- mode: pitfall
// Long-format rows: pitfall,variant,n,seed,metric,value
static int mode_pitfall(const Opts& o) {
    std::string which = o.s("which", "victim");
    size_t n = (size_t)o.l("n", 1000000); u64 salt = (u64)o.l("seed", 1);
    auto row = [&](const char* v, const char* metric, double val) {
        printf("%s,%s,%zu,%llu,%s,%.8g\n", which.c_str(), v, n, (unsigned long long)salt, metric, val);
    };
    if (which == "victim") {
        // Fill a 12-bit cuckoo filter until the first failed insert. Correct version: the last
        // displaced fingerprint is kept in a stash. Naive version: it is dropped, and the caller
        // is told only that the *new* key failed. Then count false negatives among every key
        // whose insert reported success. The naive variant keeps inserting until 20 failures.
        for (int naive = 0; naive < 2; naive++) {
            Cuckoo c; c.seed = salt * 1000003 + 7; c.rng = Rng(salt + 17); c.drop_victim = naive;
            c.init((n + 3) / 4, 12, false);
            std::vector<u64> ok; ok.reserve(n); size_t i = 0; int failures = 0; double first_fail_load = 0;
            while (failures < (naive ? 20 : 1) && i < 2 * n) {
                u64 k = key_of(i++, salt);
                int s = c.insert(k);
                if (s == 0) ok.push_back(k);
                else if (s == 1) { ok.push_back(k); if (!failures) first_fail_load = c.load(); failures++; }
                else { if (!failures) first_fail_load = c.load(); failures++; }
                if (!naive && c.vic_used) break;
            }
            u64 fn = 0; for (u64 k : ok) fn += !c.contains(k);
            const char* v = naive ? "drop_victim" : "victim_stash";
            row(v, "first_failure_load", first_fail_load);
            row(v, "failures", failures);
            row(v, "keys_reported_inserted", (double)ok.size());
            row(v, "false_negatives", (double)fn);
        }
    } else if (which == "delete_nonmember") {
        // Deleting a key that was never inserted can remove another key's fingerprint when the
        // non-member is a false positive. Measure how many members become false negatives.
        Cuckoo c; c.seed = salt * 1000003 + 7; c.rng = Rng(salt + 17);
        int fb = (int)o.l("fbits", 8);
        c.init((u64)std::ceil(n / (4 * 0.94)), fb, false);
        for (size_t i = 0; i < n; i++) if (c.insert(key_of(i, salt)) != 0) die("unexpected full");
        size_t tries = (size_t)o.l("tries", 1000000), removed = 0;
        for (size_t j = 0; j < tries; j++) removed += c.remove(key_of(NEG_BASE + j, salt));
        u64 fn = 0; for (size_t i = 0; i < n; i++) fn += !c.contains(key_of(i, salt));
        row("guarded_none", "nonmember_deletes_attempted", (double)tries);
        row("guarded_none", "nonmember_deletes_that_removed_something", (double)removed);
        row("guarded_none", "member_false_negatives", (double)fn);
        row("guarded_none", "fbits", fb);
    } else if (which == "key32") {
        // Keys drawn at random from a 32-bit universe (e.g. hashing IDs to uint32). Two effects:
        // (a) duplicates: XOR peeling can never succeed; (b) "negatives" drawn the same way are
        // not guaranteed to be non-members, so naive FPR measurement counts true members.
        Rng r(salt * 101 + 3);
        std::vector<u64> keys(n); for (auto& k : keys) k = r.next() >> 32;
        std::vector<u64> uniq = keys; std::sort(uniq.begin(), uniq.end());
        uniq.erase(std::unique(uniq.begin(), uniq.end()), uniq.end());
        row("data", "duplicate_keys", (double)(n - uniq.size()));
        int fb = (int)o.l("fbits", 10);
        {
            XorF x; double t0 = now_s(); bool ok = x.build(keys.data(), n, fb, false, (int)o.l("max_attempts", 10));
            row("xor_raw_keys", "build_ok", ok); row("xor_raw_keys", "attempts", x.attempts); row("xor_raw_keys", "build_s", now_s() - t0);
        }
        XorF x; double t0 = now_s(); bool ok = x.build(uniq.data(), uniq.size(), fb, false, 50);
        row("xor_dedup_keys", "build_ok", ok); row("xor_dedup_keys", "attempts", x.attempts); row("xor_dedup_keys", "build_s", now_s() - t0);
        if (!ok) die("dedup build failed");
        size_t nq = (size_t)o.l("negatives", 10000000);
        u64 hits = 0, true_members = 0, fp_true = 0;
        for (size_t j = 0; j < nq; j++) {
            u64 q = r.next() >> 32; bool c = x.contains(q);
            bool member = std::binary_search(uniq.begin(), uniq.end(), q);
            hits += c; true_members += member; fp_true += c && !member;
        }
        row("measure", "queries", (double)nq);
        row("measure", "naive_fpr_all_random_queries", (double)hits / (double)nq);
        row("measure", "queries_that_are_members", (double)true_members);
        row("measure", "true_fpr_nonmembers_only", (double)fp_true / (double)(nq - true_members));
        row("measure", "model_fpr", std::ldexp(1.0, -fb));
    } else if (which == "bloom_double_hash") {
        // Same blocked Bloom filter, same bits per key and k; positions from double hashing
        // inside the block vs independent 9-bit fields. FPR on 10M negatives.
        double bpk = o.d("bpk", 16);
        for (int dh = 0; dh < 2; dh++) {
            Bloom b; b.double_hash = dh; b.init(n, bpk, (int)o.l("k", 0), false);
            for (size_t i = 0; i < n; i++) b.insert(key_of(i, salt));
            u64 fn = 0; for (size_t i = 0; i < n; i++) fn += !b.contains(key_of(i, salt));
            size_t nq = (size_t)o.l("negatives", 10000000); u64 fp = 0;
            for (size_t j = 0; j < nq; j++) fp += b.contains(key_of(NEG_BASE + j, salt));
            const char* v = dh ? "double_hash" : "independent_bits";
            row(v, "bpk", bpk); row(v, "k", b.k); row(v, "fpr", (double)fp / (double)nq);
            row(v, "model_fpr", bloom_model(bpk, b.k)); row(v, "false_negatives", (double)fn);
        }
    } else die("unknown --which (victim|delete_nonmember|key32|bloom_double_hash)");
    return 0;
}

// ---------------------------------------------------------------- mode: selftest
static int mode_selftest() {
    int fails = 0, total = 0;
    auto report = [&](const std::string& name, bool ok, const std::string& detail) {
        total++; if (!ok) fails++;
        printf("%s,%s,%s\n", name.c_str(), ok ? "pass" : "FAIL", detail.c_str());
    };
    // Packed table round trip for every width: neighbours must be untouched.
    for (int w = 1; w <= 16; w++) {
        Packed p; p.init(5003, w, false); Rng r(w);
        std::vector<u32> ref(5003, 0); bool ok = true;
        for (int it = 0; it < 40000; it++) { size_t i = r.next() % 5003; u32 v = (u32)r.next() & ((1u << w) - 1); p.set(i, v); ref[i] = v; }
        for (size_t i = 0; i < 5003; i++) ok &= p.get(i) == ref[i];
        report("packed_w" + std::to_string(w), ok, "");
    }
    // No false negatives; FPR within tolerance of each model (n = 200k, 2M negatives).
    struct Cfg { const char* f; double param; };
    std::vector<Cfg> cfgs = {{"bloom", 6}, {"bloom", 10}, {"bloom", 16}, {"xor", 4}, {"xor", 8}, {"xor", 12}, {"xor", 16},
                             {"cuckoo", 6}, {"cuckoo", 8}, {"cuckoo", 12}, {"cuckoo", 16}};
    for (auto& c : cfgs) {
        for (size_t n : {(size_t)0, (size_t)1, (size_t)7, (size_t)1000, (size_t)200000}) {
            Opts o; o.kv["filter"] = c.f;
            o.kv[std::string(c.f) == "bloom" ? "bpk" : "fbits"] = std::to_string(c.param);
            AnyFilter F; configure_and_build(F, o, n, 5, false);
            u64 fn = count_fn(F, n, 5);
            bool ok = !F.failed && fn == 0 && F.inserted == n;
            std::string detail = "n=" + std::to_string(n);
            if (n == 200000) {
                u64 neg = 2000000, fp = count_fp(F, neg, 5); double meas = (double)fp / neg;
                double tol = 5 * std::sqrt(F.model / neg) + 0.12 * F.model + 2.0 / neg;
                ok &= std::fabs(meas - F.model) <= tol;
                char b[160]; snprintf(b, sizeof b, " fpr=%.3g model=%.3g", meas, F.model); detail += b;
            }
            report(std::string("nofn_fpr_") + c.f + "_" + std::to_string((int)c.param), ok, detail);
        }
    }
    // Target sizing meets each target under the filter's own model.
    for (double t : {0.05, 0.01, 0.001}) {
        auto b = bloom_for_target(t); int cf = cuckoo_for_target(t, 0.94); int xf = (int)std::ceil(-std::log2(t));
        bool ok = bloom_model(b.first, b.second) <= t && cuckoo_model(cf, 0.94) <= t && std::ldexp(1.0, -xf) <= t
                  && cuckoo_model(cf - 1, 0.94) > t && std::ldexp(1.0, -(xf - 1)) > t;
        char d[128]; snprintf(d, sizeof d, "bloom bpk=%.2f k=%d cuckoo f=%d xor f=%d", b.first, b.second, cf, xf);
        report("target_" + std::to_string(t), ok, d);
    }
    // Cuckoo: fill to full; everything (incl. stashed victim) present; delete all -> empty.
    for (int fb : {6, 8, 12, 16}) {
        Cuckoo c; c.init(1000, fb, false);
        std::vector<u64> in; int s = 0; size_t i = 0;
        while (s != 1 && s != 2) { s = c.insert(key_of(i, 9)); if (s != 2) in.push_back(key_of(i, 9)); i++; }
        bool ok = true; for (u64 k : in) ok &= c.contains(k);
        bool rej = c.insert(key_of(i + 1, 9)) == 2;
        for (u64 k : in) ok &= c.remove(k);
        ok &= c.count == 0 && c.occupied_slots() == 0 && !c.vic_used;
        char d[96]; snprintf(d, sizeof d, "full at load %.3f with %zu keys", (double)in.size() / 4000.0, in.size());
        report("cuckoo_full_then_empty_f" + std::to_string(fb), ok && rej, d);
    }
    // Cuckoo: random insert/delete sequence against a reference set.
    {
        Cuckoo c; c.init(4096, 12, false); Rng r(3); std::vector<u64> present; u64 next = 0; bool ok = true;
        for (int op = 0; op < 200000; op++) {
            if (present.empty() || (r.next() % 100 < 55 && c.load() < 0.9)) {
                u64 k = key_of(next++, 13); int s = c.insert(k); if (s == 0) present.push_back(k); else if (s == 1) { present.push_back(k); }
                if (c.vic_used) { size_t j = r.next() % present.size(); ok &= c.remove(present[j]); present[j] = present.back(); present.pop_back(); }
            } else {
                size_t j = r.next() % present.size(); ok &= c.remove(present[j]); present[j] = present.back(); present.pop_back();
            }
            if (op % 5000 == 0) for (u64 k : present) ok &= c.contains(k);
        }
        for (u64 k : present) ok &= c.contains(k);
        ok &= c.count == present.size();
        report("cuckoo_random_ops", ok, "200000 ops with " + std::to_string(present.size()) + " left");
    }
    // Cuckoo: SWAR bucket probe agrees with the slot-by-slot probe for every width.
    for (int fb = 2; fb <= 16; fb++) {
        Cuckoo c; c.init(3001, fb, false); Rng r(fb); bool ok = true;
        for (size_t s = 0; s < c.m * Cuckoo::B; s++) c.t.set(s, (u32)r.next() & c.fmask);
        for (int it = 0; it < 200000; it++) {
            u64 b = r.next() % c.m; u32 fp = 1 + (u32)(r.next() % c.fmask);
            c.swar = true; bool a = c.has(b, fp); c.swar = false; bool z = c.has(b, fp); ok &= a == z;
        }
        report("cuckoo_swar_matches_scalar_f" + std::to_string(fb), ok, "");
    }
    // XOR: duplicate keys must make the build fail (and not loop forever).
    {
        std::vector<u64> k = {1, 2, 3, 4, 5, 3}; XorF x;
        report("xor_rejects_duplicates", !x.build(k.data(), k.size(), 8, false, 5), "");
    }
    // Cuckoo alt() is an involution for arbitrary (non power of two) m.
    {
        Cuckoo c; c.init(12345, 8, false); bool ok = true; Rng r(4);
        for (int i = 0; i < 100000; i++) { u64 b = r.next() % c.m; u32 fp = 1 + (u32)(r.next() % 255); ok &= c.alt(c.alt(b, fp), fp) == b; }
        report("cuckoo_alt_involution", ok, "m=12345");
    }
    fprintf(stderr, "selftest: %d/%d passed\n", total - fails, total);
    return fails ? 1 : 0;
}

static void usage() {
    fprintf(stderr,
            "usage: amf <mode> [--key value ...]\n"
            "  selftest\n"
            "  space   --filter bloom|xor|cuckoo (--target_fpr p | --bpk b | --fbits f) --n N [--load 0.94] [--negatives 1e7]\n"
            "  lookup  same + --neg_shares 0,0.5,0.9 --threads 1,2,4 --queries 4e6 [--thp 0|1] [--latency_samples 1e6]\n"
            "  dynamic --filter cuckoo --fbits f --n slots | --filter bloom --target_fpr p --n design\n"
            "  pitfall --which victim|delete_nonmember|key32|bloom_double_hash --n N\n");
}

int main(int argc, char** argv) {
    if (argc < 2) { usage(); return 2; }
    std::string mode = argv[1];
    Opts o;
    for (int i = 2; i + 1 < argc; i += 2) {
        if (strncmp(argv[i], "--", 2)) { usage(); return 2; }
        o.kv[argv[i] + 2] = argv[i + 1];
    }
    if (mode == "selftest") return mode_selftest();
    if (mode == "space") return mode_space(o);
    if (mode == "lookup") return mode_lookup(o);
    if (mode == "dynamic") return mode_dynamic(o);
    if (mode == "pitfall") return mode_pitfall(o);
    usage(); return 2;
}
