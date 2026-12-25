#include <cassert>
#include <iostream>
#include "subsim/subsim.hpp"

int main() {
  subsim::SplitRng rng(1);
  subsim::VirtualClock clk;
  bool fired = false;
  clk.schedule_after(500, [&]() { fired = true; });
  clk.run_all();
  assert(fired && clk.now_us() == 500);
  (void)rng;
  std::cout << "CMAKE_DEMO_OK\n";
  return 0;
}
