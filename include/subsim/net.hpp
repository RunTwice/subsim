#pragma once

#include <cstdint>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include "clock.hpp"
#include "rng.hpp"

namespace subsim {

struct Packet {
  std::string from;
  std::string to;
  std::string tag;
  std::vector<uint8_t> payload;
  int64_t sent_at_us = 0;
  int64_t delivered_at_us = 0;
};

/// Discrete-event packet network on VirtualClock with partitions, jitter, drops, and duplicates.
class SimNet {
 public:
  using Handler = std::function<void(const Packet&)>;

  SimNet(VirtualClock& clock, Rng& schedule_rng)
      : clock_(clock), rng_(schedule_rng) {}

  void set_latency_us(int64_t min_us, int64_t max_us) {
    min_delay_us_ = min_us;
    max_delay_us_ = (max_us < min_us) ? min_us : max_us;
  }

  void set_drop_rate(double p) { drop_rate_ = p; }
  void set_dup_rate(double p) { dup_rate_ = p; }

  void register_node(const std::string& node_id, Handler h) {
    handlers_[node_id] = std::move(h);
  }

  void partition(const std::string& a, const std::string& b, bool symmetric = true) {
    blocked_.insert({a, b});
    if (symmetric) blocked_.insert({b, a});
  }

  void heal(const std::string& a, const std::string& b, bool symmetric = true) {
    blocked_.erase({a, b});
    if (symmetric) blocked_.erase({b, a});
  }

  void heal_all() { blocked_.clear(); }

  bool is_partitioned(const std::string& from, const std::string& to) const {
    return blocked_.count({from, to}) != 0;
  }

  void send(const std::string& from,
            const std::string& to,
            std::vector<uint8_t> payload,
            const std::string& tag = "") {
    ++sent_count_;
    if (is_partitioned(from, to) || rng_.chance(drop_rate_)) {
      ++dropped_count_;
      return;
    }
    schedule_delivery(from, to, payload, tag);
    if (rng_.chance(dup_rate_)) {
      ++duplicated_count_;
      schedule_delivery(from, to, std::move(payload), tag);
    }
  }

  uint64_t sent_count() const { return sent_count_; }
  uint64_t delivered_count() const { return delivered_count_; }
  uint64_t dropped_count() const { return dropped_count_; }
  uint64_t duplicated_count() const { return duplicated_count_; }

 private:
  void schedule_delivery(const std::string& from,
                         const std::string& to,
                         std::vector<uint8_t> payload,
                         const std::string& tag) {
    int64_t delay = rng_.range_inclusive(min_delay_us_, max_delay_us_);
    int64_t sent_at = clock_.now_us();
    clock_.schedule_after(delay, [this, from, to, payload = std::move(payload), tag, sent_at]() {
      if (is_partitioned(from, to)) {
        ++dropped_count_;
        return;
      }
      auto it = handlers_.find(to);
      if (it == handlers_.end()) {
        ++dropped_count_;
        return;
      }
      Packet pkt;
      pkt.from = from;
      pkt.to = to;
      pkt.tag = tag;
      pkt.payload = payload;
      pkt.sent_at_us = sent_at;
      pkt.delivered_at_us = clock_.now_us();
      ++delivered_count_;
      it->second(pkt);
    });
  }

  VirtualClock& clock_;
  Rng& rng_;
  int64_t min_delay_us_ = 1000;
  int64_t max_delay_us_ = 5000;
  double drop_rate_ = 0.0;
  double dup_rate_ = 0.0;
  std::map<std::string, Handler> handlers_;
  std::set<std::pair<std::string, std::string>> blocked_;
  uint64_t sent_count_ = 0;
  uint64_t delivered_count_ = 0;
  uint64_t dropped_count_ = 0;
  uint64_t duplicated_count_ = 0;
};

}  // namespace subsim
