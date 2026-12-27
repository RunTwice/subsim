---
name: subsim
description: Run clean-room C++17 submodule deterministic simulation tests (DST) with virtual clock, split PRNGs, crash-consistent SimDisk, delta-debugging shrinker, reachability gates, and anti-shadowing build audit.
---

# subsim

**Version check.** The development branch adds `--sut-file`, `--timeout`, `--cxxflag`, `--ldflag` and `--require-reached`. The workflow below targets this branch. For v0.1.2 use `--sut` and the tagged instructions. Check `subsim run --help` for supported flags. [Instructions for v0.1.2](https://github.com/RunTwice/subsim/blob/v0.1.2/skills/subsim/SKILL.md).

Use `subsim` to test C++ storage, WAL, cache, consensus, or state-machine modules deterministically under simulated crashes, torn writes, network partitions, and I/O faults—without booting a full distributed cluster.

## Core Workflow

1. **Write a C++17 driver** including `"subsim/subsim.hpp"` and the **real** SUT headers (`--sut` or explicit `--sut-file` for flat monorepo dirs). Keep minimal environment stubs in a separate `--shims` directory that NEVER duplicates a real SUT path. Compilable `--sut-file` sources (`.c`, `.cc`, `.cpp`, `.cxx`, `.c++`) are automatically compiled and audited without repeating them in `--extra-src`.
2. **Compile, audit, and run** (always pass `--timeout` to guard against accidental hangs; `--cxxflag` and `--ldflag` accept values starting with `-` such as `-pthread` or `-DFOO=1` directly):
   ```bash
   python3 -m subsim run --work .subsim-work --driver driver.cpp \
     --sut path/to/real/sut --shims path/to/shims --ldflag -pthread --asan \
     --require-faults --require-reached recovery_entered --timeout 60 --json \
     -- --seeds 200 --fault-rate 0.05
   ```
3. **Replay saved failure bundles deterministically**:
   ```bash
   python3 -m subsim replay --bundle .subsim-work/failure_bundle.json --work .subsim-replay --timeout 60 --json
   ```

## C++ Driver Quick Reference

- `subsim::SuiteRunner::run(argc, argv, [](subsim::SimContext& ctx) { ... return subsim::SeedResult{}; })`
- `ctx.rng.workload`, `ctx.rng.fault`, `ctx.rng.schedule` (isolated `SplitRng` streams)
- `ctx.faults.should_fail(const std::string& site, double override_rate = -1.0)`
- `ctx.record_sut_call()`, `ctx.record_oracle_check()`
- `ctx.mark_reached(const std::string& tag)`, `ctx.sometimes(const std::string& tag, bool cond)`

## Anti-False-Green Rules

- Always pass `--sut` or `--sut-file` so `-MMD` auditing proves real SUT files were compiled and not shadowed by `--shims`.
- Call `ctx.record_sut_call()`, `ctx.record_oracle_check()`, and `ctx.mark_reached("tag")` / `ctx.sometimes("tag", cond)` so shallow tests that never enter critical error/recovery paths are rejected (`--require-reached`, exit `3`).
- Use `--require-faults` when testing fault paths, and `subsim::shrink_sequence()` on failures to reduce a failing history. The WAL example tests for 2–4 operations. Other histories can be longer.
