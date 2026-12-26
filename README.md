<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img alt="subsim" src="assets/logo-light.svg" width="240">
  </picture>
</p>

<p align="center">
  <strong>Clean-room C++17 header-only submodule Deterministic Simulation Testing (DST) kernel</strong><br>
  paired with a zero-dependency Python CLI for <strong>anti-shadowing <code>-MMD</code> build auditing</strong>, <strong>anti-false-green receipts</strong>, and <strong>verified seed replay</strong>.
</p>

<p align="center">
  <a href="https://github.com/RunTwice/subsim/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/RunTwice/subsim/actions/workflows/ci.yml/badge.svg"></a>
  <a href="https://github.com/RunTwice/subsim/releases"><img alt="Release" src="https://img.shields.io/github/v/release/RunTwice/subsim"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-blue.svg"></a>
  <img alt="C++17 Header-Only" src="https://img.shields.io/badge/C%2B%2B-17%20header--only-0284c7">
</p>

<p align="center">
  <img src="assets/demo.svg" alt="subsim demo: catching a WAL torn-write bug, shrinking to 2 ops, replaying with SHA-256 verification, and passing 500 seeds with ASan/UBSan in 98 ms" width="800">
</p>

> Using an AI coding agent? Point it at [`llms.txt`](llms.txt) or [`skills/subsim/SKILL.md`](skills/subsim/SKILL.md) for the exact header API, CLI flags, and exit codes.

## Why `subsim` instead of ...?

| Approach | Drop into an existing C++ module? | Torn writes & partitions? | Auto-shrink + SHA-256 replay? | Prevents shim-shadowing false greens? |
| --- | --- | --- | --- | --- |
| **`subsim`** | **Yes** (8 C++17 headers) | **Yes** (`SimDisk` + `SimNet`) | **Yes** (`ddmin` + `replay`) | **Yes** (`-MMD` dependency audit) |
| GoogleTest / Catch2 + mocks | Yes | Manual | No | No |
| Full-system DST (FDB / TigerBeetle) | No (whole-system rewrite) | Yes | Custom | N/A |
| Rust `madsim` / `turmoil` | Rust Tokio only | Yes | Seed only | Pair with `runtwice audit` |
| Go `testing/synctest` | Go stdlib only | Virtual clock + bubbles | Seed only | Pair with `runtwice audit` |
| Java `OpenDST` / `Tickloom` / `Fray` | JVM only | Agent / tick loop | Varies | Pair with `runtwice audit` |
| Python `detloop` / TS `Chronos` | Asyncio / Node only | Virtual loop + faults | Seed / shrink | Pair with `runtwice audit` |
| `Shadow` / `SimGrid` / `Antithesis` | Whole-process / cluster | Network / hypervisor | Heavy setup | External |
| Docker/Chaos integration tests | Slow (seconds–minutes/run) | Hard to shrink | Often flaky | No |

## What's Included

### Header-Only C++17 Kernel (`include/subsim/`)

| Header | Purpose |
| --- | --- |
| `rng.hpp` | `SplitMix64` PRNG + `SplitRng` with isolated `workload`, `fault`, and `schedule` streams. |
| `clock.hpp` | `VirtualClock` with deterministic `(deadline_us, id)` timer queue and cancellation. |
| `faults.hpp` | `FaultInjector` with named sites, per-site rates, `force_next()`, and checks/injected counters. |
| `resources.hpp` | `ResourceTracker` catching leaks, duplicate acquires, double-releases, and invalid releases. |
| `disk.hpp` | `SimDisk` with 3 crash models: `AtomicFsync`, `ReorderedUnflushed`, and `TornWrite`. |
| `net.hpp` | `SimNet` discrete-event network on `VirtualClock` with partitions, drops, duplicates, and jitter. |
| `shrink.hpp` | Generic delta-debugging (`ddmin`) `shrink_sequence<Op>(ops, predicate)`. |
| `harness.hpp` | `SuiteRunner` CLI (`--seeds`, `--seed`, `--fault-rate`, `--receipt`, `--bundle-out`) with FNV-1a `trace_hash`. |

### Zero-Dependency Python 3.10+ CLI (`subsim`)

- `subsim run`: compiles via `g++ -std=c++17 -MMD` (plus ASan/UBSan with `--asan`), parses `.d` depfiles, **rejects header shadowing** between `--shims` and `--sut`, **rejects unused `--sut`**, enforces `--require-faults`, and saves a SHA-256-sealed `failure_bundle.json`.
- `subsim replay`: verifies SHA-256 digests of every compiled input and replays the exact failing seed (`REPRODUCED_VERIFIED` vs `REPRODUCED_DRIFTED_INPUTS` vs `NOT_REPRODUCED_AFTER_CHANGE`).
- `subsim audit`: standalone `-MMD` depfile auditor.

## Install Python CLI

The wheel and sdist bundle `include/subsim/*.hpp` (single source of truth in git), so `subsim run` works anywhere outside a git checkout:

```bash
uv tool install git+https://github.com/RunTwice/subsim
# or: pip install git+https://github.com/RunTwice/subsim
subsim --version
```

## CMake Integration (5 lines)

```cmake
include(FetchContent)
FetchContent_Declare(subsim
  GIT_REPOSITORY https://github.com/RunTwice/subsim.git
  GIT_TAG v0.1.2)
FetchContent_MakeAvailable(subsim)
target_link_libraries(my_dst_driver PRIVATE subsim::subsim)
```

See [`examples/cmake_fetch/`](examples/cmake_fetch/) for a working demo.

## Runnable Showcase Examples

### 1. [`examples/wal_kv/`](examples/wal_kv/) — WAL Torn-Write Crash Corruption
Passes `AtomicFsync` 100% of the time, fails under `CrashModel::TornWrite` at `seed=2`, auto-shrinks to **2 ops**, replays with identical `trace_hash`, and passes **500 seeds + ASan/UBSan + `--require-faults` in 98 ms** after adding CRC32 verification.

```bash
python3 -m subsim run --work /tmp/wal_before --driver examples/wal_kv/driver.cpp --sut examples/wal_kv/before -- --seeds 100 --fault-rate 0.05
python3 -m subsim replay --bundle /tmp/wal_before/failure_bundle.json --work /tmp/wal_replay
python3 -m subsim run --work /tmp/wal_after --driver examples/wal_kv/driver.cpp --sut examples/wal_kv/after --asan --require-faults -- --seeds 500 --fault-rate 0.05
```

### 2. [`examples/lease_partition/`](examples/lease_partition/) — Network Partition Split-Brain
Models a 2-node lease cluster over `SimNet` + `VirtualClock`. `before/` accepts dual writes during a partition and auto-shrinks to a minimal reproducer; `after/` enforces local lease deadlines and a safety guard margin to pass 200 seeds under ASan/UBSan.

```bash
python3 -m subsim run --work /tmp/lease_before --driver examples/lease_partition/driver.cpp --sut examples/lease_partition/before -- --seeds 100
python3 -m subsim run --work /tmp/lease_after --driver examples/lease_partition/driver.cpp --sut examples/lease_partition/after --asan -- --seeds 200
```

## FAQ

### How do I run deterministic simulation testing (DST) in C++17 without rewriting the whole system?
Extract a single coupled module (WAL, lease state machine, cache, scheduler) and link `subsim::subsim`. Replace wall time, disk, and network calls with `VirtualClock`, `SimDisk`, and `SimNet`, then run hundreds of seeds under ASan/UBSan in under a second.

### How does `subsim` prevent AI coding agents from writing false-green harnesses?
`subsim run` audits GCC/Clang `-MMD` depfiles so a stub header in `--shims` can never silently shadow a real header in `--sut`, rejects runs where 0 SUT files were included, rejects 0 `sut_calls` or 0 `oracle_checks`, and rejects `--require-faults` runs where 0 faults fired.

## Limitations

- **`SimDisk` scope (0.1.x)**: Models file `open`/`pwrite`/`pread`/`ftruncate`/`fsync`/`unlink` under `AtomicFsync`, `ReorderedUnflushed`, and `TornWrite`. It does **not** yet model directory-entry `rename()`/`fsync_dir()`, symlinks, or hard links.
- **Single-process cooperative simulation**: `VirtualClock` and `SimNet` simulate deterministic event ordering in one thread. For true multi-thread race interleavings on native binaries, use [`RunTwice/racepin`](https://github.com/RunTwice/racepin).
- **C++17 header-only kernel**: Requires a C++17 compiler (`g++` or `clang++`). Passing seeds prove invariants held for the explored schedules and fault plans—not exhaustive formal verification.

### When to use another DST engine

`subsim` intentionally stays focused on **C++17 submodule DST**. Do not wrap every language inside one C++ SDK—use each ecosystem's native simulator and enforce cross-language anti-false-green receipts with [`runtwice audit`](https://github.com/RunTwice/runtwice/blob/main/docs/audit.md) (which natively reads `subsim`'s `receipt.json`):

- **Whole-process / cluster C++**: `FoundationDB Flow` (in-house), `SimGrid`, `Shadow`, or commercial `Antithesis`.
- **Other languages**: Rust (`tokio-rs/turmoil`, `madsim-rs/madsim`), Go (`testing/synctest`), Java (`OpenDST`, `Tickloom`, `Fray`), Python (`detloop`), TypeScript (`Chronos`, `Determined`).

## Related Projects

Part of the [RunTwice](https://github.com/RunTwice) verification toolkit:

- [`RunTwice/runtwice`](https://github.com/RunTwice/runtwice) — White-box verification toolkit & 16-topic verification matrix for coding agents.
- [`RunTwice/racepin`](https://github.com/RunTwice/racepin) — Unprivileged, zero-recompile Linux x86_64 thread race window amplifier (`ptrace` + `DR0`–`DR3`).

## License

MIT — see [LICENSE](LICENSE).
