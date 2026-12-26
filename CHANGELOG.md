# Changelog

All notable changes to `subsim` are documented in this file.

## [0.1.2] - 2026-12-26
### Fixed
- Bundle `include/subsim/*.hpp` inside built wheels and sdists via single-source `setup.py` `build_py` hook and `MANIFEST.in` so `subsim run` works outside a git checkout.
- Guard `ASAN_OPTIONS=detect_leaks=1` to Linux so `--asan` works cleanly on macOS Apple Clang.

### Added
- `subsim --version` / `-V` flag matching `runtwice` and `racepin`.
- CMake `install()` and `find_package(subsim CONFIG REQUIRED)` export rules (`cmake/subsimConfig.cmake.in`).
- Explicit `Limitations` section in `README.md`, `.github/release.yml`, and grouped Dependabot config.
- CI upgrades: `ruff check`, GCC + Clang `-Wpedantic`, macOS job, installed wheel/sdist E2E verification outside the repo, SHA-pinned Actions v7, and `ci-gate`.

## [0.1.1] - 2026-12-25
### Added
- Root `CMakeLists.txt` exporting `INTERFACE` target `subsim::subsim` plus `examples/cmake_fetch/` and CI CMake verification.
- Second showcase example `examples/lease_partition/` demonstrating `SimNet` + `VirtualClock` split-brain detection and delta-debugging shrinking (`before` vs `after`).
- Dark/light SVG logos, terminal demo SVG (`assets/demo.svg`), `llms.txt` agent spec, `.github/dependabot.yml`, comparison table, and FAQ in `README.md`.

## [0.1.0] - 2026-12-25
### Added
- Initial public release of the 8-header C++17 DST kernel (`SplitRng`, `VirtualClock`, `FaultInjector`, `ResourceTracker`, `SimDisk`, `SimNet`, `shrink_sequence`, `SuiteRunner`).
- Zero-dependency Python 3.10+ CLI (`run`, `replay`, `audit`) with `-MMD` anti-shadowing build auditing and anti-false-green receipts.
- `examples/wal_kv/` torn-write showcase (2-op shrink, SHA-256 replay, 500-seed ASan/UBSan pass in 98 ms).
