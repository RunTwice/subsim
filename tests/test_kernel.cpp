#include <cassert>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>

#include "subsim/subsim.hpp"

void test_split_rng_isolation() {
  subsim::SplitRng a(12345);
  subsim::SplitRng b(12345);
  // Burn fault stream heavily on b; workload stream must remain bit-identical!
  for (int i = 0; i < 500; ++i) (void)b.fault.next_u64();
  for (int i = 0; i < 50; ++i) {
    assert(a.workload.next_u64() == b.workload.next_u64());
    assert(a.schedule.next_u64() == b.schedule.next_u64());
  }
}

void test_virtual_clock_ordering_and_cancel() {
  subsim::VirtualClock clk;
  std::vector<int> order;
  clk.schedule_at(200, [&]() { order.push_back(3); });
  uint64_t c_id = clk.schedule_at(150, [&]() { order.push_back(99); });
  clk.schedule_at(100, [&]() { order.push_back(1); });
  clk.schedule_at(100, [&]() { order.push_back(2); });  // same timestamp -> tie-break by id
  assert(clk.cancel(c_id));
  assert(!clk.cancel(c_id));
  assert(clk.run_all() == 3);
  assert((order == std::vector<int>{1, 2, 3}));
  assert(clk.now_us() == 200);
}

void test_fault_injector_and_resources() {
  subsim::SplitRng rng(7);
  subsim::FaultInjector fi(rng.fault, 0.0);
  fi.force_next("disk.fsync", 2);
  assert(fi.should_fail("disk.fsync"));
  assert(fi.should_fail("disk.fsync"));
  assert(!fi.should_fail("disk.fsync"));
  assert(fi.total_checks() == 3);
  assert(fi.total_injected() == 2);

  subsim::ResourceTracker rt;
  rt.acquire("fd", 3, "/tmp/a");
  assert(rt.live_count() == 1);
  assert(!rt.ok_after_shutdown());
  rt.release("fd", 3);
  assert(rt.ok_after_shutdown());
  rt.release("fd", 3);  // double release
  assert(rt.has_violations());
}

void test_sim_disk_crash_models() {
  subsim::SplitRng rng(99);
  subsim::ResourceTracker rt;
  subsim::SimDisk disk(nullptr, &rt);

  int fd = disk.open("/wal", true, false);
  assert(fd >= 0);
  const char* durable_msg = "DURABLE_DATA_123";
  assert(disk.pwrite(fd, durable_msg, 16, 0) == 16);
  assert(disk.fsync(fd) == 0);

  const char* extra_msg = "UNFLUSHED_PAYLOAD_XYZ_9876543210";
  assert(disk.pwrite(fd, extra_msg, 32, 16) == 32);

  // AtomicFsync drops unflushed writes cleanly.
  disk.crash_and_reboot(subsim::CrashModel::AtomicFsync, rng.fault);
  assert(disk.file_size("/wal") == 16);

  // TornWrite produces partial/zero-tailed write when unflushed write exists.
  int fd2 = disk.open("/wal", true, false);
  assert(disk.pwrite(fd2, extra_msg, 32, 16) == 32);
  disk.crash_and_reboot(subsim::CrashModel::TornWrite, rng.fault);
  int fd3 = disk.open("/wal", false, false);
  assert(fd3 >= 0);
  int64_t sz = disk.file_size("/wal");
  assert(sz > 16);
  std::vector<uint8_t> buf(static_cast<size_t>(sz));
  assert(disk.pread(fd3, buf.data(), buf.size(), 0) == sz);
  // First 16 bytes remain durable; bytes [16..sz) must NOT equal the full intact 32-byte extra_msg.
  assert(std::memcmp(buf.data(), durable_msg, 16) == 0);
  bool exact_intact = (sz == 48 && std::memcmp(buf.data() + 16, extra_msg, 32) == 0);
  assert(!exact_intact);
  assert(disk.close(fd3) == 0);
  assert(rt.ok_after_shutdown());
}

void test_sim_net_partition_and_delivery() {
  subsim::SplitRng rng(42);
  subsim::VirtualClock clk;
  subsim::SimNet net(clk, rng.schedule);
  net.set_latency_us(100, 500);

  std::vector<std::string> got_b;
  net.register_node("B", [&](const subsim::Packet& p) {
    got_b.emplace_back(p.payload.begin(), p.payload.end());
  });

  net.partition("A", "B");
  net.send("A", "B", {'n', 'o'});
  clk.run_all();
  assert(got_b.empty());
  assert(net.dropped_count() == 1);

  net.heal("A", "B");
  net.send("A", "B", {'o', 'k'});
  clk.run_all();
  assert(got_b.size() == 1 && got_b[0] == "ok");
  assert(net.delivered_count() == 1);
}

void test_delta_debug_shrink() {
  std::vector<int> ops;
  for (int i = 0; i < 40; ++i) ops.push_back(i);
  // Bug triggers iff sequence contains both 7 and 29 in order.
  auto res = subsim::shrink_sequence(ops, [](const std::vector<int>& cand) {
    bool saw7 = false;
    for (int x : cand) {
      if (x == 7) saw7 = true;
      if (saw7 && x == 29) return true;
    }
    return false;
  });
  assert((res.minimal == std::vector<int>{7, 29}));
  assert(res.trials > 0 && res.trials < 200);
}

int main() {
  test_split_rng_isolation();
  test_virtual_clock_ordering_and_cancel();
  test_fault_injector_and_resources();
  test_sim_disk_crash_models();
  test_sim_net_partition_and_delivery();
  test_delta_debug_shrink();
  // Verify reachability tags & sometimes stats on SimContext.
  {
    subsim::SimContext ctx(1, 0.0);
    ctx.mark_reached("enter");
    ctx.sometimes("rare", false);
    ctx.sometimes("rare", true);
    ctx.require_reached("rare");
    assert(ctx.reached_tags["enter"] == 1);
    assert(ctx.reached_tags["rare"] == 1);
    assert(ctx.sometimes_stats["rare"].checks == 2);
    assert(ctx.sometimes_stats["rare"].hits == 1);
    assert(ctx.required_tags.count("rare") == 1);
  }
  std::cout << "ALL_KERNEL_TESTS_PASSED\n";
  return 0;
}
