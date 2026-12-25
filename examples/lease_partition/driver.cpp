#include <cstdint>
#include <sstream>
#include <string>
#include <vector>

#include "lease_cluster.hpp"
#include "subsim/subsim.hpp"

namespace {

struct Op {
  enum class Kind { Heartbeat, Partition, Heal, Advance, CheckWrite };
  Kind kind;
  int64_t advance_us = 0;

  std::string describe() const {
    std::ostringstream oss;
    switch (kind) {
      case Kind::Heartbeat: oss << "Heartbeat()"; break;
      case Kind::Partition: oss << "Partition(A,B)"; break;
      case Kind::Heal: oss << "Heal(A,B)"; break;
      case Kind::Advance: oss << "Advance(" << advance_us << "us)"; break;
      case Kind::CheckWrite: oss << "CheckWrite()"; break;
    }
    return oss.str();
  }
};

struct EvalResult {
  bool ok = true;
  std::string reason;
  uint64_t sut_calls = 0;
  uint64_t oracle_checks = 0;
};

EvalResult execute(const std::vector<Op>& ops, uint64_t sched_seed, subsim::SimContext* trace_ctx) {
  EvalResult out;
  subsim::Rng sched_rng(sched_seed);
  subsim::VirtualClock clk;
  subsim::SimNet net(clk, sched_rng);
  net.set_latency_us(100, 1200);
  lease_demo::LeaseCluster cluster(clk, net);

  for (const auto& op : ops) {
    if (trace_ctx) trace_ctx->trace_event(op.describe());
    switch (op.kind) {
      case Op::Kind::Heartbeat:
        ++out.sut_calls;
        cluster.send_heartbeat();
        break;
      case Op::Kind::Partition:
        ++out.sut_calls;
        net.partition("A", "B");
        break;
      case Op::Kind::Heal:
        ++out.sut_calls;
        net.heal("A", "B");
        break;
      case Op::Kind::Advance:
        ++out.sut_calls;
        clk.advance_by(op.advance_us);
        cluster.tick_election();
        break;
      case Op::Kind::CheckWrite:
        ++out.sut_calls;
        ++out.oracle_checks;
        if (cluster.is_split_brain()) {
          out.ok = false;
          out.reason = "split-brain: both A and B accepted writes at t=" +
                       std::to_string(clk.now_us()) + "us";
          return out;
        }
        break;
    }
  }
  return out;
}

}  // namespace

int main(int argc, char** argv) {
  return subsim::SuiteRunner::run(argc, argv, [](subsim::SimContext& ctx) -> subsim::SeedResult {
    size_t n = static_cast<size_t>(ctx.rng.workload.range_inclusive(12, 24));
    std::vector<Op> ops;
    ops.reserve(n);
    for (size_t i = 0; i < n; ++i) {
      int pick = static_cast<int>(ctx.rng.workload.range_inclusive(0, 9));
      if (pick <= 1) {
        ops.push_back(Op{Op::Kind::Heartbeat, 0});
      } else if (pick == 2) {
        ops.push_back(Op{Op::Kind::Partition, 0});
      } else if (pick == 3) {
        ops.push_back(Op{Op::Kind::Heal, 0});
      } else if (pick <= 6) {
        int64_t dt = ctx.rng.workload.range_inclusive(3000, 12000);
        ops.push_back(Op{Op::Kind::Advance, dt});
      } else {
        ops.push_back(Op{Op::Kind::CheckWrite, 0});
      }
    }

    uint64_t sched_seed = ctx.rng.schedule.next_u64();
    EvalResult ev = execute(ops, sched_seed, &ctx);
    ctx.record_sut_call(ev.sut_calls);
    ctx.record_oracle_check(ev.oracle_checks);

    subsim::SeedResult res;
    if (!ev.ok) {
      res.ok = false;
      res.failure_reason = ev.reason;
      auto shrunk = subsim::shrink_sequence(ops, [sched_seed](const std::vector<Op>& cand) {
        return !execute(cand, sched_seed, nullptr).ok;
      });
      for (const auto& op : shrunk.minimal) res.shrunk_ops.push_back(op.describe());
    }
    return res;
  });
}
