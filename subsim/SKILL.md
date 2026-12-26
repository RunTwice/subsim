---
name: subsim
description: Run clean-room C++17 submodule deterministic simulation tests (DST) with virtual clock, split PRNGs, crash-consistent SimDisk, delta-debugging shrinker, reachability gates, and anti-shadowing build audit.
---

# subsim

Use `subsim` to test C++ storage, WAL, cache, consensus, or state-machine modules deterministically under simulated crashes, torn writes, network partitions, and I/O faults—without booting a full distributed cluster.

## Core Workflow

1. **Write a C++17 driver** including `"subsim/subsim.hpp"` and the **real** SUT headers (`--sut` or explicit `--sut-file` for flat monorepo dirs). Keep minimal environment stubs in a separate `--shims` directory that NEVER duplicates a real SUT path.
2. **Compile, audit, and run** (always pass `--timeout` to guard against accidental hangs):
   ```bash
   python3 -m subsim run --work .subsim-work --driver driver.cpp \
     --sut path/to/real/sut --shims path/to/shims --asan \
     --require-faults --require-reached recovery_entered --timeout 60 --json \
     -- --seeds 200 --fault-rate 0.05
   ```
3. **Replay saved failure bundles deterministically**:
   ```bash
   python3 -m subsim replay --bundle .subsim-work/failure_bundle.json --work .subsim-replay --timeout 60 --json
   ```

## Anti-False-Green Rules

- Always pass `--sut` or `--sut-file` so `-MMD` auditing proves real SUT files were compiled and not shadowed by `--shims`.
- Call `ctx.record_sut_call()`, `ctx.record_oracle_check()`, and `ctx.mark_reached("tag")` / `ctx.sometimes("tag", cond)` so shallow tests that never enter critical error/recovery paths are rejected (`--require-reached`, exit `3`).
- Use `--require-faults` when testing fault paths, and `subsim::shrink_sequence()` on failures to collapse long random histories into 2–4 op reproducers.
