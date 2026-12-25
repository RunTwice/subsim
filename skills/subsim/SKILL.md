---
name: subsim
description: Run clean-room C++17 submodule deterministic simulation tests (DST) with virtual clock, split PRNGs, crash-consistent SimDisk, delta-debugging shrinker, and anti-shadowing build audit.
---

# subsim

Use `subsim` to test C++ storage, WAL, cache, consensus, or state-machine modules deterministically under simulated crashes, torn writes, network partitions, and I/O faults—without booting a full distributed cluster.

## Core Workflow

1. **Write a C++17 driver** including `"subsim/subsim.hpp"` and the **real** SUT headers (`--sut`). Keep any minimal environment stubs in a separate `--shims` directory that NEVER duplicates a relative path in `--sut`.
2. **Compile, audit, and run**:
   ```bash
   python3 -m subsim run --work .subsim-work --driver driver.cpp \
     --sut path/to/real/sut --shims path/to/shims --asan --require-faults --json \
     -- --seeds 200 --fault-rate 0.05
   ```
3. **Replay saved failure bundles deterministically**:
   ```bash
   python3 -m subsim replay --bundle .subsim-work/failure_bundle.json --work .subsim-replay --json
   ```

## Anti-False-Green Rules

- Always pass `--sut` so `-MMD` auditing proves real SUT headers were compiled and not shadowed by `--shims`.
- Always call `ctx.record_sut_call()` and `ctx.record_oracle_check()` in the driver, and use `--require-faults` when testing fault paths.
- Use `subsim::shrink_sequence()` on failures to collapse long random histories into 2–4 op reproducers.
