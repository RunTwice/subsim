#pragma once

#include <chrono>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <functional>
#include <iomanip>
#include <iostream>
#include <map>
#include <set>
#include <sstream>
#include <string>
#include <vector>

#include "clock.hpp"
#include "faults.hpp"
#include "resources.hpp"
#include "rng.hpp"

namespace subsim {

namespace detail {

inline std::string json_escape(const std::string& s) {
  std::ostringstream oss;
  for (unsigned char c : s) {
    switch (c) {
      case '"': oss << "\\\""; break;
      case '\\': oss << "\\\\"; break;
      case '\b': oss << "\\b"; break;
      case '\f': oss << "\\f"; break;
      case '\n': oss << "\\n"; break;
      case '\r': oss << "\\r"; break;
      case '\t': oss << "\\t"; break;
      default:
        if (c < 0x20) {
          oss << "\\u" << std::hex << std::setw(4) << std::setfill('0')
              << static_cast<int>(c) << std::dec;
        } else {
          oss << static_cast<char>(c);
        }
    }
  }
  return oss.str();
}

inline std::string hex_u64(uint64_t v) {
  std::ostringstream oss;
  oss << "0x" << std::hex << std::setw(16) << std::setfill('0') << v;
  return oss.str();
}

}  // namespace detail

struct SeedResult {
  bool ok = true;
  std::string failure_reason;
  std::vector<std::string> shrunk_ops;
};

struct SimContext {
  uint64_t seed;
  SplitRng rng;
  VirtualClock clock;
  FaultInjector faults;
  ResourceTracker resources;

  struct SometimesStats {
    uint64_t checks = 0;
    uint64_t hits = 0;
  };

  uint64_t sut_calls = 0;
  uint64_t oracle_checks = 0;
  uint64_t trace_hash = 14695981039346656037ULL;  // FNV-1a 64-bit offset basis
  std::map<std::string, uint64_t> reached_tags;
  std::map<std::string, SometimesStats> sometimes_stats;
  std::set<std::string> required_tags;

  SimContext(uint64_t s, double fault_rate)
      : seed(s), rng(s), faults(rng.fault, fault_rate) {}

  void record_sut_call(uint64_t n = 1) { sut_calls += n; }
  void record_oracle_check(uint64_t n = 1) { oracle_checks += n; }
  void mark_reached(const std::string& tag) { reached_tags[tag] += 1; }
  void require_reached(const std::string& tag) { required_tags.insert(tag); }
  void sometimes(const std::string& tag, bool cond) {
    auto& st = sometimes_stats[tag];
    st.checks += 1;
    if (cond) {
      st.hits += 1;
      reached_tags[tag] += 1;
    }
  }

  void trace_event(const std::string& ev) {
    for (unsigned char c : ev) {
      trace_hash ^= static_cast<uint64_t>(c);
      trace_hash *= 1099511628211ULL;
    }
    trace_hash ^= 0xffULL;
    trace_hash *= 1099511628211ULL;
  }
};

struct SuiteConfig {
  uint64_t start_seed = 1;
  uint64_t seeds = 100;
  bool single_seed = false;
  double fault_rate = 0.05;
  std::string receipt_path;
  std::string bundle_out_path;
  std::vector<std::string> required_tags;
  bool quiet = false;
};

class SuiteRunner {
 public:
  static SuiteConfig parse_args(int argc, char** argv) {
    SuiteConfig cfg;
    for (int i = 1; i < argc; ++i) {
      std::string a = argv[i];
      if (a == "--seeds" && i + 1 < argc) {
        cfg.seeds = std::strtoull(argv[++i], nullptr, 10);
      } else if (a == "--seed" && i + 1 < argc) {
        cfg.start_seed = std::strtoull(argv[++i], nullptr, 10);
        cfg.seeds = 1;
        cfg.single_seed = true;
      } else if (a == "--start-seed" && i + 1 < argc) {
        cfg.start_seed = std::strtoull(argv[++i], nullptr, 10);
      } else if (a == "--fault-rate" && i + 1 < argc) {
        cfg.fault_rate = std::strtod(argv[++i], nullptr);
      } else if (a == "--receipt" && i + 1 < argc) {
        cfg.receipt_path = argv[++i];
      } else if (a == "--bundle-out" && i + 1 < argc) {
        cfg.bundle_out_path = argv[++i];
      } else if (a == "--require-reached" && i + 1 < argc) {
        cfg.required_tags.emplace_back(argv[++i]);
      } else if (a == "--quiet") {
        cfg.quiet = true;
      }
    }
    return cfg;
  }

  static int run(int argc, char** argv, const std::function<SeedResult(SimContext&)>& test_fn) {
    SuiteConfig cfg = parse_args(argc, argv);
    auto t0 = std::chrono::steady_clock::now();

    uint64_t executed = 0;
    uint64_t passed = 0;
    uint64_t failed = 0;
    bool has_failing_seed = false;
    uint64_t first_failing_seed = 0;
    std::string failure_reason;
    uint64_t failure_trace_hash = 0;
    std::vector<std::string> shrunk_ops;

    uint64_t total_sut_calls = 0;
    uint64_t total_oracle_checks = 0;
    uint64_t total_fault_checks = 0;
    uint64_t total_faults = 0;
    std::map<std::string, FaultSiteStats> agg_sites;
    std::map<std::string, uint64_t> agg_reached;
    std::map<std::string, SimContext::SometimesStats> agg_sometimes;
    std::set<std::string> all_required(cfg.required_tags.begin(), cfg.required_tags.end());
    std::vector<std::pair<uint64_t, uint64_t>> sample_hashes;

    for (uint64_t i = 0; i < cfg.seeds; ++i) {
      uint64_t seed = cfg.start_seed + i;
      SimContext ctx(seed, cfg.fault_rate);
      SeedResult r = test_fn(ctx);
      ++executed;
      total_sut_calls += ctx.sut_calls;
      total_oracle_checks += ctx.oracle_checks;
      total_fault_checks += ctx.faults.total_checks();
      total_faults += ctx.faults.total_injected();
      for (const auto& kv : ctx.faults.stats()) {
        agg_sites[kv.first].checks += kv.second.checks;
        agg_sites[kv.first].injected += kv.second.injected;
      }
      for (const auto& kv : ctx.reached_tags) {
        agg_reached[kv.first] += kv.second;
      }
      for (const auto& kv : ctx.sometimes_stats) {
        agg_sometimes[kv.first].checks += kv.second.checks;
        agg_sometimes[kv.first].hits += kv.second.hits;
      }
      all_required.insert(ctx.required_tags.begin(), ctx.required_tags.end());
      if (sample_hashes.size() < 8) {
        sample_hashes.emplace_back(seed, ctx.trace_hash);
      }

      if (r.ok && ctx.resources.has_violations()) {
        r.ok = false;
        r.failure_reason = "resource violation: " + ctx.resources.violations().front();
      }
      if (r.ok) {
        ++passed;
      } else {
        ++failed;
        if (!has_failing_seed) {
          has_failing_seed = true;
          first_failing_seed = seed;
          failure_reason = r.failure_reason.empty() ? "invariant violated" : r.failure_reason;
          failure_trace_hash = ctx.trace_hash;
          shrunk_ops = r.shrunk_ops;
        }
        break;  // fail-fast on first failing seed so bundle & shrink are crisp
      }
    }

    auto elapsed_ms = std::chrono::duration_cast<std::chrono::milliseconds>(
                          std::chrono::steady_clock::now() - t0)
                          .count();

    std::vector<std::string> missing_required;
    for (const auto& tag : all_required) {
      auto it = agg_reached.find(tag);
      if (it == agg_reached.end() || it->second == 0) {
        missing_required.push_back(tag);
      }
    }

    std::string anti_false_green_err;
    if (executed == 0) {
      anti_false_green_err = "executed_seeds == 0";
    } else if (total_sut_calls == 0) {
      anti_false_green_err = "sut_calls == 0 (driver never recorded SUT execution)";
    } else if (total_oracle_checks == 0) {
      anti_false_green_err = "oracle_checks == 0 (driver never recorded oracle verification)";
    } else if (!has_failing_seed && !missing_required.empty()) {
      std::ostringstream miss;
      miss << "missing required reached tag(s): ";
      for (size_t i = 0; i < missing_required.size(); ++i) {
        if (i > 0) miss << ", ";
        miss << missing_required[i];
      }
      anti_false_green_err = miss.str();
    }

    // Build receipt JSON.
    std::ostringstream rec;
    rec << "{\n"
        << "  \"executed_seeds\": " << executed << ",\n"
        << "  \"passed_seeds\": " << passed << ",\n"
        << "  \"failed_seeds\": " << failed << ",\n"
        << "  \"fault_rate\": " << cfg.fault_rate << ",\n"
        << "  \"sut_calls\": " << total_sut_calls << ",\n"
        << "  \"oracle_checks\": " << total_oracle_checks << ",\n"
        << "  \"total_fault_checks\": " << total_fault_checks << ",\n"
        << "  \"total_faults\": " << total_faults << ",\n"
        << "  \"elapsed_ms\": " << elapsed_ms << ",\n";
    if (has_failing_seed) {
      rec << "  \"first_failing_seed\": " << first_failing_seed << ",\n"
          << "  \"failure_reason\": \"" << detail::json_escape(failure_reason) << "\",\n"
          << "  \"failure_trace_hash\": \"" << detail::hex_u64(failure_trace_hash) << "\",\n";
    } else {
      rec << "  \"first_failing_seed\": null,\n"
          << "  \"failure_reason\": null,\n"
          << "  \"failure_trace_hash\": null,\n";
    }
    rec << "  \"anti_false_green_error\": ";
    if (anti_false_green_err.empty()) {
      rec << "null,\n";
    } else {
      rec << "\"" << detail::json_escape(anti_false_green_err) << "\",\n";
    }
    rec << "  \"shrunk_ops\": [";
    for (size_t i = 0; i < shrunk_ops.size(); ++i) {
      if (i > 0) rec << ", ";
      rec << "\"" << detail::json_escape(shrunk_ops[i]) << "\"";
    }
    rec << "],\n";
    rec << "  \"trace_hashes\": {";
    for (size_t i = 0; i < sample_hashes.size(); ++i) {
      if (i > 0) rec << ", ";
      rec << "\"" << sample_hashes[i].first << "\": \""
          << detail::hex_u64(sample_hashes[i].second) << "\"";
    }
    rec << "},\n";
    rec << "  \"fault_sites\": {";
    size_t idx = 0;
    for (const auto& kv : agg_sites) {
      if (idx++ > 0) rec << ", ";
      rec << "\"" << detail::json_escape(kv.first) << "\": {\"checks\": "
          << kv.second.checks << ", \"injected\": " << kv.second.injected << "}";
    }
    rec << "},\n";
    rec << "  \"reached_tags\": {";
    idx = 0;
    for (const auto& kv : agg_reached) {
      if (idx++ > 0) rec << ", ";
      rec << "\"" << detail::json_escape(kv.first) << "\": " << kv.second;
    }
    rec << "},\n";
    rec << "  \"required_tags\": [";
    idx = 0;
    for (const auto& tag : all_required) {
      if (idx++ > 0) rec << ", ";
      rec << "\"" << detail::json_escape(tag) << "\"";
    }
    rec << "],\n";
    rec << "  \"missing_required_tags\": [";
    for (size_t i = 0; i < missing_required.size(); ++i) {
      if (i > 0) rec << ", ";
      rec << "\"" << detail::json_escape(missing_required[i]) << "\"";
    }
    rec << "],\n";
    rec << "  \"sometimes\": {";
    idx = 0;
    for (const auto& kv : agg_sometimes) {
      if (idx++ > 0) rec << ", ";
      rec << "\"" << detail::json_escape(kv.first) << "\": {\"checks\": "
          << kv.second.checks << ", \"hits\": " << kv.second.hits << "}";
    }
    rec << "}\n}\n";

    if (!cfg.receipt_path.empty()) {
      std::ofstream out(cfg.receipt_path);
      out << rec.str();
    }

    if (has_failing_seed && !cfg.bundle_out_path.empty()) {
      std::ostringstream bun;
      bun << "{\n"
          << "  \"seed\": " << first_failing_seed << ",\n"
          << "  \"fault_rate\": " << cfg.fault_rate << ",\n"
          << "  \"failure_reason\": \"" << detail::json_escape(failure_reason) << "\",\n"
          << "  \"trace_hash\": \"" << detail::hex_u64(failure_trace_hash) << "\",\n"
          << "  \"shrunk_ops\": [";
      for (size_t i = 0; i < shrunk_ops.size(); ++i) {
        if (i > 0) bun << ", ";
        bun << "\"" << detail::json_escape(shrunk_ops[i]) << "\"";
      }
      bun << "]\n}\n";
      std::ofstream bout(cfg.bundle_out_path);
      bout << bun.str();
    }

    if (!cfg.quiet) {
      if (has_failing_seed) {
        std::cerr << "subsim FAIL seed=" << first_failing_seed
                  << " reason=" << failure_reason
                  << " trace_hash=" << detail::hex_u64(failure_trace_hash)
                  << " shrunk_ops=" << shrunk_ops.size() << "\n";
      } else if (!anti_false_green_err.empty()) {
        std::cerr << "subsim INVALID_PASS: " << anti_false_green_err << "\n";
      } else {
        std::cout << "subsim PASS seeds=" << executed
                  << " sut_calls=" << total_sut_calls
                  << " oracle_checks=" << total_oracle_checks
                  << " faults=" << total_faults << "/" << total_fault_checks
                  << " (" << elapsed_ms << " ms)\n";
      }
    }

    if (has_failing_seed) return 1;
    if (!anti_false_green_err.empty()) return 3;
    return 0;
  }
};

}  // namespace subsim
