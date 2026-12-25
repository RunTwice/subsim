# subsim

**Clean-room C++17 header-only submodule Deterministic Simulation Testing (DST) kernel** paired with a zero-dependency Python CLI for **anti-shadowing `-MMD` build auditing**, **anti-false-green receipts**, and **verified seed replay**.

[![CI](https://github.com/RunTwice/subsim/actions/workflows/ci.yml/badge.svg)](https://github.com/RunTwice/subsim/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

## Why `subsim`?

Full-system deterministic simulation (FoundationDB, TigerBeetle) catches deep crash-recovery and distributed bugs, but rewriting an entire existing C++ codebase into a single simulation runtime is often impractical. **Submodule DST** extracts one critical module—a WAL, compaction planner, lock manager, replication state machine, or cache—and hammers it with hundreds of deterministic seeds, torn writes, reordered flushes, partitions, and ASan/UBSan in under a second.

When AI coding agents or engineers write submodule harnesses, three failure modes routinely produce **false greens**:
1. **Shim shadowing**: a stub header in `--shims` accidentally shadows a real header in `--sut`, testing a mock instead of real code.
2. **Unexercised fault paths**: fault injection is wired up, `--fault-rate` is set, yet `0` faults actually fired.
3. **Nondeterministic or unshrunk failures**: a 30-operation failing trace cannot be replayed reliably after edits.

`subsim` eliminates all three by design.

## What's Included

### Header-Only C++17 Kernel (`include/subsim/`)

| Header | Purpose |
| --- | --- |
| `rng.hpp` | `SplitMix64` PRNG + `SplitRng` with isolated `workload`, `fault`, and `schedule` streams (changing fault rate never perturbs workload generation). |
| `clock.hpp` | `VirtualClock` with deterministic `(deadline_us, id)` timer queue and cancellation. |
| `faults.hpp` | `FaultInjector` with named sites, per-site rates, `force_next()`, and checks/injected counters. |
| `resources.hpp` | `ResourceTracker` catching leaks, duplicate acquires, double-releases, and invalid releases. |
| `disk.hpp` | `SimDisk` (`open/pread/pwrite/ftruncate/fsync/close/unlink`) with 3 crash models: `AtomicFsync`, `ReorderedUnflushed`, and `TornWrite`. |
| `net.hpp` | `SimNet` discrete-event network on `VirtualClock` with symmetric/asymmetric partitions, drops, duplicates, and latency jitter. |
| `shrink.hpp` | Generic delta-debugging (`ddmin`) `shrink_sequence<Op>(ops, predicate)` to collapse failing histories into minimal reproducers. |
| `harness.hpp` | `SuiteRunner` CLI (`--seeds`, `--seed`, `--fault-rate`, `--receipt`, `--bundle-out`) with FNV-1a `trace_hash` and anti-false-green invariants (`sut_calls > 0`, `oracle_checks > 0`). |

### Zero-Dependency Python 3.10+ CLI (`subsim`)

- `subsim run`: compiles driver via `g++ -std=c++17 -MMD` (plus `-fsanitize=address,undefined` with `--asan`), parses `.d` dependency files into `include_audit.json`, **rejects header shadowing** between `--shims` and `--sut`, **rejects unused `--sut`**, enforces anti-false-green receipt invariants (`--require-faults`), and saves a SHA-256-sealed `failure_bundle.json` on failure.
- `subsim replay`: verifies SHA-256 digests of every compiled driver, SUT, and shim file, then replays the exact failing seed (`REPRODUCED_VERIFIED` vs `REPRODUCED_DRIFTED_INPUTS` vs `NOT_REPRODUCED_AFTER_CHANGE`).
- `subsim audit`: standalone `-MMD` depfile auditor.

## 30-Second Showcase: WAL Torn-Write Bug

`examples/wal_kv/` includes a realistic WAL-backed KV store (`before/wal_kv.hpp` vs `after/wal_kv.hpp`) that passes `AtomicFsync` 100% of the time, but fails under `CrashModel::TornWrite` because `before` skips CRC32 validation on full-length zero-tailed torn writes.

```bash
# 1. Catch the torn-write corruption on `before/`, auto-shrink to 2 ops, and save failure_bundle.json:
python3 -m subsim run --work /tmp/wal_before \
  --driver examples/wal_kv/driver.cpp \
  --sut examples/wal_kv/before \
  -- --seeds 100 --fault-rate 0.05

# 2. Deterministically replay the exact failure bundle with SHA-256 input verification:
python3 -m subsim replay --bundle /tmp/wal_before/failure_bundle.json --work /tmp/wal_replay

# 3. Verify the fix (`after/`) passes 500 seeds under TornWrite + I/O faults + ASan/UBSan:
python3 -m subsim run --work /tmp/wal_after \
  --driver examples/wal_kv/driver.cpp \
  --sut examples/wal_kv/after \
  --asan --require-faults \
  -- --seeds 500 --fault-rate 0.05
```

## Related Projects

Part of the [RunTwice](https://github.com/RunTwice) verification toolkit:

- [`RunTwice/runtwice`](https://github.com/RunTwice/runtwice) — White-box verification toolkit & playbooks for coding agents.
- [`RunTwice/racepin`](https://github.com/RunTwice/racepin) — Unprivileged, zero-recompile Linux x86_64 thread race window amplifier (`ptrace` + `DR0`–`DR3`).

## License

MIT — see [LICENSE](LICENSE).
