#pragma once

#include <cstdint>
#include <string>
#include <vector>

#include "subsim/net.hpp"

namespace lease_demo {

/// Two-node primary/standby lease cluster (BEFORE fix):
/// The standby promotes itself once `lease_duration_us` elapses without a heartbeat.
/// BUG: The old primary continues accepting writes during a network partition without
/// verifying its local lease deadline (`clock.now_us() < lease_expiry_us_`) and without
/// checking monotonic fencing tokens, causing split-brain dual writers!
class LeaseCluster {
 public:
  static constexpr int64_t kLeaseDurationUs = 10000;

  LeaseCluster(subsim::VirtualClock& clk, subsim::SimNet& net)
      : clock_(clk), net_(net) {
    net_.register_node("A", [this](const subsim::Packet& p) { on_packet("A", p); });
    net_.register_node("B", [this](const subsim::Packet& p) { on_packet("B", p); });
    primary_epoch_["A"] = 1;
    lease_expiry_a_ = clock_.now_us() + kLeaseDurationUs;
    last_hb_at_b_ = clock_.now_us();
    is_primary_a_ = true;
    is_primary_b_ = false;
  }

  void send_heartbeat() {
    if (is_primary_a_) {
      net_.send("A", "B", {'H', 'B'}, "hb");
    } else if (is_primary_b_) {
      net_.send("B", "A", {'H', 'B'}, "hb");
    }
  }

  void tick_election() {
    int64_t now = clock_.now_us();
    if (!is_primary_b_ && now >= last_hb_at_b_ + kLeaseDurationUs) {
      // Standby promotes itself after heartbeat timeout.
      is_primary_b_ = true;
      ++current_epoch_;
      primary_epoch_["B"] = current_epoch_;
    }
  }

  /// Returns true if the specified node accepts a client write.
  bool accept_write(const std::string& node) {
    if (node == "A") {
      // BUG: does NOT check `clock_.now_us() < lease_expiry_a_`!
      return is_primary_a_;
    }
    if (node == "B") {
      return is_primary_b_;
    }
    return false;
  }

  bool is_split_brain() {
    return accept_write("A") && accept_write("B");
  }

  uint64_t epoch_of(const std::string& node) const {
    auto it = primary_epoch_.find(node);
    return it == primary_epoch_.end() ? 0 : it->second;
  }

 private:
  void on_packet(const std::string& to, const subsim::Packet& pkt) {
    if (pkt.tag == "hb" && to == "B") {
      last_hb_at_b_ = clock_.now_us();
      net_.send("B", "A", {'A', 'K'}, "ack");
    } else if (pkt.tag == "ack" && to == "A") {
      lease_expiry_a_ = clock_.now_us() + kLeaseDurationUs;
    }
  }

  subsim::VirtualClock& clock_;
  subsim::SimNet& net_;
  bool is_primary_a_ = false;
  bool is_primary_b_ = false;
  int64_t lease_expiry_a_ = 0;
  int64_t last_hb_at_b_ = 0;
  uint64_t current_epoch_ = 1;
  std::map<std::string, uint64_t> primary_epoch_;
};

}  // namespace lease_demo
