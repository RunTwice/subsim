#pragma once

#include <cstddef>
#include <cstdint>
#include <vector>

namespace subsim {

/// Deterministic SplitMix64 PRNG (Sebastiano Vigna, public domain).
class Rng {
 public:
  explicit Rng(uint64_t seed = 0) : state_(seed) {}

  uint64_t next_u64() {
    uint64_t z = (state_ += 0x9e3779b97f4a7c15ULL);
    z = (z ^ (z >> 30)) * 0xbf58476d1ce4e5b9ULL;
    z = (z ^ (z >> 27)) * 0x94d049bb133111ebULL;
    return z ^ (z >> 31);
  }

  /// Uniform integer in [0, bound). Returns 0 if bound == 0.
  uint64_t next_below(uint64_t bound) {
    if (bound == 0) return 0;
    uint64_t threshold = (-bound) % bound;
    while (true) {
      uint64_t r = next_u64();
      if (r >= threshold) return r % bound;
    }
  }

  /// Uniform integer in [lo, hi] inclusive.
  int64_t range_inclusive(int64_t lo, int64_t hi) {
    if (hi <= lo) return lo;
    uint64_t span = static_cast<uint64_t>(hi - lo) + 1ULL;
    return lo + static_cast<int64_t>(next_below(span));
  }

  /// Uniform double in [0.0, 1.0).
  double next_double() {
    return static_cast<double>(next_u64() >> 11) * (1.0 / 9007199254740992.0);
  }

  bool chance(double p) {
    if (p <= 0.0) return false;
    if (p >= 1.0) return true;
    return next_double() < p;
  }

  std::vector<uint8_t> bytes(size_t n) {
    std::vector<uint8_t> out(n);
    for (size_t i = 0; i < n; ++i) {
      out[i] = static_cast<uint8_t>(next_u64() & 0xffU);
    }
    return out;
  }

  uint64_t state() const { return state_; }

 private:
  uint64_t state_;
};

/// Isolated PRNG streams derived from one master seed so fault injection
/// rates never perturb workload generation or scheduling order.
struct SplitRng {
  uint64_t master_seed;
  Rng workload;
  Rng fault;
  Rng schedule;

  explicit SplitRng(uint64_t seed)
      : master_seed(seed),
        workload(mix_seed(seed, 0xa11ce5eed0000001ULL)),
        fault(mix_seed(seed, 0xfa0175eed0000002ULL)),
        schedule(mix_seed(seed, 0x5c4ed5eed0000003ULL)) {}

 private:
  static uint64_t mix_seed(uint64_t seed, uint64_t salt) {
    Rng r(seed ^ salt);
    return r.next_u64();
  }
};

}  // namespace subsim
