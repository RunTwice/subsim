#pragma once

#include <cstddef>
#include <cstdint>
#include <functional>
#include <map>
#include <unordered_map>
#include <utility>

namespace subsim {

/// Deterministic virtual microsecond clock with strict (deadline, id) ordering.
class VirtualClock {
 public:
  using Callback = std::function<void()>;

  int64_t now_us() const { return now_us_; }
  int64_t now_ms() const { return now_us_ / 1000; }

  uint64_t schedule_at(int64_t deadline_us, Callback cb) {
    if (deadline_us < now_us_) deadline_us = now_us_;
    uint64_t id = ++next_id_;
    Key k{deadline_us, id};
    queue_.emplace(k, std::move(cb));
    id_to_deadline_.emplace(id, deadline_us);
    return id;
  }

  uint64_t schedule_after(int64_t delay_us, Callback cb) {
    if (delay_us < 0) delay_us = 0;
    return schedule_at(now_us_ + delay_us, std::move(cb));
  }

  bool cancel(uint64_t id) {
    auto it = id_to_deadline_.find(id);
    if (it == id_to_deadline_.end()) return false;
    queue_.erase(Key{it->second, id});
    id_to_deadline_.erase(it);
    return true;
  }

  bool run_next() {
    if (queue_.empty()) return false;
    auto it = queue_.begin();
    Key k = it->first;
    Callback cb = std::move(it->second);
    queue_.erase(it);
    id_to_deadline_.erase(k.second);
    if (k.first > now_us_) now_us_ = k.first;
    ++executed_;
    if (cb) cb();
    return true;
  }

  size_t run_until(int64_t limit_us, size_t max_steps = 1000000) {
    size_t ran = 0;
    while (!queue_.empty() && ran < max_steps) {
      if (queue_.begin()->first.first > limit_us) break;
      run_next();
      ++ran;
    }
    if (limit_us > now_us_) now_us_ = limit_us;
    return ran;
  }

  size_t run_all(size_t max_steps = 1000000) {
    size_t ran = 0;
    while (!queue_.empty() && ran < max_steps) {
      run_next();
      ++ran;
    }
    return ran;
  }

  void advance_by(int64_t delta_us) {
    if (delta_us > 0) run_until(now_us_ + delta_us);
  }

  void advance_to(int64_t target_us) {
    if (target_us > now_us_) run_until(target_us);
  }

  size_t pending_count() const { return queue_.size(); }
  uint64_t executed_count() const { return executed_; }

 private:
  using Key = std::pair<int64_t, uint64_t>;
  int64_t now_us_ = 0;
  uint64_t next_id_ = 0;
  uint64_t executed_ = 0;
  std::map<Key, Callback> queue_;
  std::unordered_map<uint64_t, int64_t> id_to_deadline_;
};

}  // namespace subsim
