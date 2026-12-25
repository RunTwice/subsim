#pragma once

#include <cstdint>
#include <map>
#include <sstream>
#include <string>
#include <utility>
#include <vector>

namespace subsim {

/// Tracks resource handles to detect leaks, double-releases, and invalid releases.
class ResourceTracker {
 public:
  void acquire(const std::string& kind, uint64_t id, const std::string& label = "") {
    Key k{kind, id};
    if (live_.count(k) != 0) {
      std::ostringstream oss;
      oss << "duplicate acquire of " << kind << "#" << id
          << (label.empty() ? "" : (" (" + label + ")"));
      violations_.push_back(oss.str());
      return;
    }
    live_.emplace(k, label);
    ++total_acquired_;
  }

  void release(const std::string& kind, uint64_t id) {
    Key k{kind, id};
    auto it = live_.find(k);
    if (it == live_.end()) {
      std::ostringstream oss;
      if (released_.count(k) != 0) {
        oss << "double release of " << kind << "#" << id;
      } else {
        oss << "invalid release of unknown " << kind << "#" << id;
      }
      violations_.push_back(oss.str());
      return;
    }
    live_.erase(it);
    released_.emplace(k, true);
    ++total_released_;
  }

  size_t live_count() const { return live_.size(); }
  uint64_t total_acquired() const { return total_acquired_; }
  uint64_t total_released() const { return total_released_; }
  bool has_violations() const { return !violations_.empty(); }
  const std::vector<std::string>& violations() const { return violations_; }

  std::vector<std::string> leaks() const {
    std::vector<std::string> out;
    for (const auto& kv : live_) {
      std::ostringstream oss;
      oss << "leaked " << kv.first.first << "#" << kv.first.second;
      if (!kv.second.empty()) oss << " (" << kv.second << ")";
      out.push_back(oss.str());
    }
    return out;
  }

  bool ok_after_shutdown() const {
    return violations_.empty() && live_.empty();
  }

  void reset_live_on_crash() {
    // On simulated process crash, OS reclaims handles without user-space close().
    live_.clear();
  }

 private:
  using Key = std::pair<std::string, uint64_t>;
  std::map<Key, std::string> live_;
  std::map<Key, bool> released_;
  std::vector<std::string> violations_;
  uint64_t total_acquired_ = 0;
  uint64_t total_released_ = 0;
};

}  // namespace subsim
