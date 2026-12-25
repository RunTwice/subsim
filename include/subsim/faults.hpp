#pragma once

#include <cstdint>
#include <map>
#include <string>

#include "rng.hpp"

namespace subsim {

struct FaultSiteStats {
  uint64_t checks = 0;
  uint64_t injected = 0;
};

/// Named deterministic fault injector driven by an isolated Rng stream.
class FaultInjector {
 public:
  explicit FaultInjector(Rng& fault_rng, double default_rate = 0.0)
      : rng_(fault_rng), default_rate_(default_rate) {}

  void set_default_rate(double rate) { default_rate_ = rate; }
  double default_rate() const { return default_rate_; }

  void set_rate(const std::string& site, double rate) {
    site_rates_[site] = rate;
  }

  void force_next(const std::string& site, uint64_t count = 1) {
    forced_[site] += count;
  }

  bool should_fail(const std::string& site, double override_rate = -1.0) {
    auto& st = stats_[site];
    ++st.checks;
    ++total_checks_;

    auto fit = forced_.find(site);
    if (fit != forced_.end() && fit->second > 0) {
      --fit->second;
      ++st.injected;
      ++total_injected_;
      return true;
    }

    double rate = override_rate;
    if (rate < 0.0) {
      auto rit = site_rates_.find(site);
      rate = (rit != site_rates_.end()) ? rit->second : default_rate_;
    }
    if (rng_.chance(rate)) {
      ++st.injected;
      ++total_injected_;
      return true;
    }
    return false;
  }

  uint64_t total_checks() const { return total_checks_; }
  uint64_t total_injected() const { return total_injected_; }
  const std::map<std::string, FaultSiteStats>& stats() const { return stats_; }

 private:
  Rng& rng_;
  double default_rate_;
  std::map<std::string, double> site_rates_;
  std::map<std::string, uint64_t> forced_;
  std::map<std::string, FaultSiteStats> stats_;
  uint64_t total_checks_ = 0;
  uint64_t total_injected_ = 0;
};

}  // namespace subsim
