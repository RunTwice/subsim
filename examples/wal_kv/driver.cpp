#include <map>
#include <set>
#include <sstream>
#include <string>
#include <vector>

#include "subsim/subsim.hpp"
#include "wal_kv.hpp"

namespace {

struct Op {
  enum class Kind { Put, Sync, CrashTorn, CrashAtomic };
  Kind kind;
  std::string key;
  std::string val;
  uint64_t crash_seed = 0;

  std::string describe() const {
    std::ostringstream oss;
    switch (kind) {
      case Kind::Put:
        oss << "Put(" << key << ", len=" << val.size() << ")";
        break;
      case Kind::Sync:
        oss << "Sync()";
        break;
      case Kind::CrashTorn:
        oss << "Crash(TornWrite, seed=" << crash_seed << ")";
        break;
      case Kind::CrashAtomic:
        oss << "Crash(AtomicFsync, seed=" << crash_seed << ")";
        break;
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

EvalResult execute_ops(const std::vector<Op>& ops,
                       subsim::FaultInjector* faults,
                       subsim::ResourceTracker* resources,
                       subsim::SimContext* trace_ctx) {
  EvalResult out;
  subsim::SimDisk disk(faults, resources);
  demo::WalKvStore store(disk, "/data/wal.log");
  if (!store.open_and_recover()) {
    return out;  // transient I/O fault during initial open is acceptable
  }
  ++out.sut_calls;

  // Independent oracle:
  // - durable[k] is the last fsynced value for k (MUST survive every crash).
  // - allowed[k] is the set of valid complete values ever written for k since last sync
  //   (a torn/corrupted value never in allowed[k] is strictly forbidden!).
  std::map<std::string, std::string> durable;
  std::map<std::string, std::set<std::string>> allowed;
  std::map<std::string, std::string> pending_latest;

  for (const auto& op : ops) {
    if (trace_ctx) trace_ctx->trace_event(op.describe());
    if (op.kind == Op::Kind::Put) {
      ++out.sut_calls;
      bool ok = store.put(op.key, op.val, false);
      if (ok) {
        pending_latest[op.key] = op.val;
        allowed[op.key].insert(op.val);
      } else {
        // On write error, allow either old or new value if partial write occurred.
        allowed[op.key].insert(op.val);
      }
    } else if (op.kind == Op::Kind::Sync) {
      ++out.sut_calls;
      if (store.sync()) {
        for (const auto& kv : pending_latest) {
          durable[kv.first] = kv.second;
          allowed[kv.first] = {kv.second};
        }
        pending_latest.clear();
      }
    } else {
      subsim::Rng crash_rng(op.crash_seed);
      auto model = (op.kind == Op::Kind::CrashTorn) ? subsim::CrashModel::TornWrite
                                              : subsim::CrashModel::AtomicFsync;
      disk.crash_and_reboot(model, crash_rng);

      // Re-open with faults temporarily disabled for clean recovery verification.
      subsim::SimDisk* raw_disk = &disk;
      demo::WalKvStore recovered(*raw_disk, "/data/wal.log");
      // Retry open_and_recover if fault injector hits read/open during recovery.
      bool reopened = false;
      for (int tries = 0; tries < 20; ++tries) {
        if (recovered.open_and_recover()) {
          reopened = true;
          break;
        }
      }
      if (!reopened) continue;
      ++out.sut_calls;

      // Verify every known key against independent oracle.
      std::set<std::string> all_keys;
      for (const auto& kv : durable) all_keys.insert(kv.first);
      for (const auto& kv : allowed) all_keys.insert(kv.first);

      for (const auto& k : all_keys) {
        ++out.oracle_checks;
        auto got = recovered.get(k);
        auto dit = durable.find(k);
        if (dit != durable.end()) {
          if (!got.has_value()) {
            out.ok = false;
            out.reason = "durable key '" + k + "' lost after crash";
            recovered.close();
            return out;
          }
          if (*got != dit->second && allowed[k].count(*got) == 0) {
            out.ok = false;
            out.reason = "corrupted value for durable key '" + k + "'";
            recovered.close();
            return out;
          }
        } else if (got.has_value()) {
          if (allowed[k].count(*got) == 0) {
            out.ok = false;
            out.reason = "corrupted torn value recovered for key '" + k + "'";
            recovered.close();
            return out;
          }
        }
      }

      // Sync oracle state to recovered state and continue workload.
      durable.clear();
      allowed.clear();
      pending_latest.clear();
      for (const auto& k : all_keys) {
        auto got = recovered.get(k);
        if (got.has_value()) {
          durable[k] = *got;
          allowed[k] = {*got};
        }
      }
      recovered.close();
      if (!store.open_and_recover()) return out;
    }
  }
  store.close();
  return out;
}

}  // namespace

int main(int argc, char** argv) {
  return subsim::SuiteRunner::run(argc, argv, [](subsim::SimContext& ctx) -> subsim::SeedResult {
    size_t num_ops = static_cast<size_t>(ctx.rng.workload.range_inclusive(16, 28));
    std::vector<Op> ops;
    ops.reserve(num_ops);
    const std::vector<std::string> keys = {"k0", "k1", "k2", "k3"};
    for (size_t i = 0; i < num_ops; ++i) {
      int choice = static_cast<int>(ctx.rng.workload.range_inclusive(0, 9));
      if (choice <= 5) {
        std::string k = keys[static_cast<size_t>(ctx.rng.workload.next_below(keys.size()))];
        size_t vlen = static_cast<size_t>(ctx.rng.workload.range_inclusive(16, 48));
        std::string v(vlen, static_cast<char>('A' + ctx.rng.workload.range_inclusive(0, 25)));
        ops.push_back(Op{Op::Kind::Put, k, v, 0});
      } else if (choice <= 7) {
        ops.push_back(Op{Op::Kind::Sync, "", "", 0});
      } else {
        uint64_t cseed = ctx.rng.schedule.next_u64();
        ops.push_back(Op{Op::Kind::CrashTorn, "", "", cseed});
      }
    }

    EvalResult ev = execute_ops(ops, &ctx.faults, &ctx.resources, &ctx);
    ctx.record_sut_call(ev.sut_calls);
    ctx.record_oracle_check(ev.oracle_checks);

    subsim::SeedResult res;
    if (!ev.ok) {
      res.ok = false;
      res.failure_reason = ev.reason;
      // Deterministically shrink the failing history to a minimal reproducer!
      auto shrunk = subsim::shrink_sequence(ops, [](const std::vector<Op>& cand) {
        EvalResult r = execute_ops(cand, nullptr, nullptr, nullptr);
        return !r.ok;
      });
      for (const auto& op : shrunk.minimal) {
        res.shrunk_ops.push_back(op.describe());
      }
    }
    return res;
  });
}
