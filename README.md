<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/logo-dark.svg">
    <img alt="subsim" src="assets/logo-light.svg" width="184">
  </picture>
</p>

<p align="center">
  <strong>English</strong> ·
  <a href="docs/zh-CN/README.md">简体中文</a> ·
  <a href="docs/zh-TW/README.md">繁體中文</a> ·
  <a href="docs/ja/README.md">日本語</a> ·
  <a href="docs/ko/README.md">한국어</a> ·
  <a href="docs/es/README.md">Español</a> ·
  <a href="docs/fr/README.md">Français</a> ·
  <a href="docs/de/README.md">Deutsch</a> ·
  <a href="docs/pt-BR/README.md">Português (Brasil)</a>
</p>

# subsim — Deterministic simulation testing for C++17 modules

`subsim` lets you test how a C++ module handles a crash, a torn write or a network partition. Use a simulated clock, disk and network in a test driver. Save a failing seed and replay it against your fix.

The simulator is a header-only C++17 library. The Python 3.10+ CLI builds the driver, checks which headers it used and records results for replay.

[Quickstart](https://runtwice.github.io/subsim/) · [Release v0.1.2](https://github.com/RunTwice/subsim/releases/tag/v0.1.2) · [CI](https://github.com/RunTwice/subsim/actions/workflows/ci.yml) · [MIT](LICENSE) · [Agent guide](llms.txt) · [Run the example](#run-the-example-tests)

## Can recovery return a value that was never written?

The [write-ahead log example](examples/wal_kv/README.md) simulates a crash partway through a write. The original reader accepts a corrupted value. The corrected reader checks each record's CRC32 and discards the torn tail.

| Experiment | What the [v0.1.2 tests](https://github.com/RunTwice/subsim/blob/v0.1.2/tests/test_cli.py) check |
| --- | --- |
| Original reader | Recovery violates the model. The reduced sequence contains 2–4 operations. |
| Seed replay against the same inputs | `REPRODUCED_VERIFIED`, unchanged inputs and matching trace hashes. |
| Replay against the corrected reader | The run passes for the previously failing seed. |
| Fresh run against the corrected reader | 200 seeds pass with sanitizers, independent checks and at least one injected fault. |

When a coding agent proposes a recovery fix, ask for the failing seed, the result after the change and the number of actual faults. Together they show which behavior the test exercised.

## Run the example tests

On Linux with Git, Python 3.10+ and g++ with C++17, ASan and UBSan support, run the two bundled tests from a checkout. These tests handle the expected initial failure.

```sh
git clone --depth 1 --branch v0.1.2 https://github.com/RunTwice/subsim.git
cd subsim
python3 -B -m unittest discover -s tests -p test_cli.py -k wal_kv -v
```

[Run the individual steps and inspect the bundle](examples/wal_kv/README.md) or [read the two-node lease example](examples/lease_partition/driver.cpp) to see how a partition affects writes.

<a id="cmake-integration-5-lines"></a>

## CMake Integration

Link `subsim::subsim` to your test driver. Adapt the module so the driver can supply simulated services in place of the real clock, disk or network.

```cmake
include(FetchContent)
FetchContent_Declare(subsim
  GIT_REPOSITORY https://github.com/RunTwice/subsim.git
  GIT_TAG v0.1.2)
FetchContent_MakeAvailable(subsim)
target_link_libraries(my_dst_driver PRIVATE subsim::subsim)
```

[Local CMake example using `add_subdirectory`](examples/cmake_fetch/CMakeLists.txt) · [Umbrella header](include/subsim/subsim.hpp)

## Install Python CLI

```sh
uv tool install git+https://github.com/RunTwice/subsim.git@v0.1.2
# Or use pip install git+https://github.com/RunTwice/subsim.git@v0.1.2
subsim --version
subsim run --help
```

### Zero-Dependency Python 3.10+ CLI (`subsim`)

- `subsim run` compiles a driver and records the first failing seed in a failure bundle. Supply `--sut` to check that the build included files from the intended module. Use `--require-faults` when the test must exercise a fault.
- `subsim replay` reruns a saved seed. Inspect the verdict, the input changes and the run result. Compare the trace hashes when you expect an identical replay.
- `subsim audit` reads compiler dependency files to check for missing or shadowed module headers.

Use the [v0.1.2 agent guide](https://github.com/RunTwice/subsim/blob/v0.1.2/skills/subsim/SKILL.md) with the tagged install. The [development guide](skills/subsim/SKILL.md) uses newer flags such as `--sut-file` and `--timeout`. [Compare versions](https://github.com/RunTwice/subsim/compare/v0.1.2...main).

## Runnable Showcase Examples

### 1. [`examples/wal_kv/`](examples/wal_kv/README.md) — WAL Torn-Write Crash Corruption

The [walkthrough](examples/wal_kv/README.md) shows how to capture a failing seed with `subsim run`, inspect `failure_bundle.json` and use `subsim replay` on both versions. On v0.1.2, compare the original and replay trace hashes yourself. A replay can exit 0 when the original bug is reproduced.

### 2. [`examples/lease_partition/`](examples/lease_partition/driver.cpp) — Network Partition Split-Brain

Can both nodes in a lease cluster accept writes during a partition? The [driver](examples/lease_partition/driver.cpp) uses `SimNet` and `VirtualClock` to exercise the [original](examples/lease_partition/before/lease_cluster.hpp) and [corrected](examples/lease_partition/after/lease_cluster.hpp) lease implementations. The bundled regression test checks that the original fails and that the corrected implementation passes 200 seeds. Run it from the same checkout.

```sh
python3 -B -m unittest discover -s tests -p test_cli.py -k lease_partition -v
```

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

## Why `subsim` instead of ...?

Use a unit test with a mock for a known case with a fixed sequence of events. Use `subsim` when the order of writes, timeouts or partitions matters and you want to explore many sequences, reduce a failure and repeat it after a change.

## FAQ

### How do I run deterministic simulation testing (DST) in C++17 without rewriting the whole system?

Start with one module. Give its driver a virtual clock and the simulated services the module needs. Write an independent rule for the result. The [WAL driver](examples/wal_kv/driver.cpp), for example, checks that each recovered value belongs to the set of values the application wrote.

### How does `subsim` prevent AI coding agents from writing false-green harnesses?

With `--sut`, the CLI inspects GCC or Clang `-MMD` dependency files for code from the system under test. It checks for collisions with `--shims`. The run also checks counters for executed seeds, calls to the module and independent comparisons. Add `--require-faults` to reject a passing run that injected no faults. The quality of those comparisons still depends on the driver.

## Limitations

The simulation runs cooperatively in one process. It models operations supplied by your driver. It cannot exercise arbitrary OS thread schedules or run an unmodified cluster. A successful run covers the seeds, failure models and invariants you chose.

The v0.1.2 disk model covers file operations and three crash models. Directory renames, directory fsync, symbolic links and hard links are outside its scope.

### When to use another DST engine

Use a process or cluster simulator if the test must run unmodified services. For other languages, choose a simulator that fits the runtime. A compatible test runner can send its execution counts to [`runtwice audit`](https://github.com/RunTwice/runtwice/blob/main/docs/audit.md) for review.

## Related Projects

[RunTwice](https://github.com/RunTwice) helps developers and coding agents verify code changes with tests that exercise the behavior at risk.

- [runtwice](https://github.com/RunTwice/runtwice) checks whether a test suite catches a regression you specify.
- [racepin](https://github.com/RunTwice/racepin) helps reproduce a suspected thread race in an existing Linux x86_64 binary.

## License

MIT · [License text](LICENSE).
