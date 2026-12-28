<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="../../assets/logo-dark.svg">
    <img alt="subsim" src="../../assets/logo-light.svg" width="184">
  </picture>
</p>

<p align="center">
  <a href="../../README.md">English</a> ·
  <a href="../zh-CN/README.md">简体中文</a> ·
  <a href="../zh-TW/README.md">繁體中文</a> ·
  <a href="../ja/README.md">日本語</a> ·
  <a href="../ko/README.md">한국어</a> ·
  <a href="../es/README.md">Español</a> ·
  <a href="../fr/README.md">Français</a> ·
  <strong>Deutsch</strong> ·
  <a href="../pt-BR/README.md">Português (Brasil)</a>
</p>

# subsim — Deterministische Simulation für C++17-Module

`subsim` testet C++17-Module gegen Abstürze, Torn Writes und Netzwerkpartitionen und speichert fehlgeschlagene Seeds zum exakten Replay nach dem Fix.

[Schnellstart](https://runtwice.github.io/subsim/de/) · [v0.1.2](https://github.com/RunTwice/subsim/releases/tag/v0.1.2) · [CI](https://github.com/RunTwice/subsim/actions/workflows/ci.yml) · [MIT](../../LICENSE) · [Agent-Leitfaden](../../llms.txt) · [Beispiel starten](#quick-start)

## Kann Recovery einen nie geschriebenen Wert liefern?

Das [WAL-Beispiel](../../examples/wal_kv/README.md) simuliert einen Absturz mitten im Schreibvorgang; die korrigierte Version prüft CRC32:

| Experiment | [v0.1.2-Tests](https://github.com/RunTwice/subsim/blob/v0.1.2/tests/test_cli.py) |
| --- | --- |
| Original-Reader | Verletzt Modell, schrumpft auf 2–4 Operationen. |
| Gleiches Replay | `REPRODUCED_VERIFIED` mit identischem Hash. |
| Replay mit Fix | Vorher fehlgeschlagener Seed besteht. |
| Neuer Lauf | 200 Seeds bestehen mit ASan/UBSan und Fault-Injection. |

<a id="quick-start"></a>

## Beispieltests ausführen

Unter Linux mit Git, Python 3.10+ und g++ (C++17, ASan, UBSan):

```sh
git clone --depth 1 --branch v0.1.2 https://github.com/RunTwice/subsim.git
cd subsim
python3 -B -m unittest discover -s tests -p test_cli.py -k wal_kv -v
```

## CMake-Integration

`subsim::subsim` mit dem Testtreiber verlinken:

```cmake
include(FetchContent)
FetchContent_Declare(subsim
  GIT_REPOSITORY https://github.com/RunTwice/subsim.git
  GIT_TAG v0.1.2)
FetchContent_MakeAvailable(subsim)
target_link_libraries(my_dst_driver PRIVATE subsim::subsim)
```

## Abhängigkeitsfreie Python-CLI installieren

```sh
uv tool install git+https://github.com/RunTwice/subsim.git@v0.1.2
# Or: pip install git+https://github.com/RunTwice/subsim.git@v0.1.2
subsim --version
subsim run --help
```

- `subsim run`: baut den Treiber und speichert den ersten Fehler (`--sut`, `--require-faults`).
- `subsim replay`: wiederholt den Seed und prüft Hashes.
- `subsim audit`: prüft `-MMD`-Dateien gegen Header-Shadowing.

## Ausführbare Beispiele

- **[`examples/wal_kv/`](../../examples/wal_kv/README.md)** — WAL-Torn-Write.
- **[`examples/lease_partition/`](../../examples/lease_partition/driver.cpp)** — Netzwerk-Split-Brain.

## Header-only C++17-Kernel (`include/subsim/`)

| Header | Purpose |
| --- | --- |
| `rng.hpp` | `SplitMix64` PRNG + `SplitRng` (`workload`, `fault`, `schedule`) |
| `clock.hpp` | `VirtualClock` deterministic `(deadline_us, id)` timer queue |
| `faults.hpp` | `FaultInjector` named sites, per-site rates, `force_next()` |
| `resources.hpp` | `ResourceTracker` leaks, duplicate acquires, invalid releases |
| `disk.hpp` | `SimDisk` (`AtomicFsync`, `ReorderedUnflushed`, `TornWrite`) |
| `net.hpp` | `SimNet` partitions, drops, duplicates, and jitter |
| `shrink.hpp` | Delta-debugging (`ddmin`) `shrink_sequence<Op>` |
| `harness.hpp` | `SuiteRunner` CLI with FNV-1a `trace_hash` and failure bundles |

## FAQ

### DST ohne Komplett-Umschreibung?
Mit einem Modul beginnen, simulierte Dienste und eine unabhängige Invariante nutzen.

### Schutz vor False Greens?
`-MMD`-Audit gegen Stub-Shadowing plus Zähler für Aufrufe, Checks und Faults.

## Einschränkungen

Kooperative Einzelprozess-Simulation; keine OS-Thread-Schedules oder Verzeichnis-`rename()`/`fsync_dir()`.

## Verwandte Projekte

[RunTwice](https://github.com/RunTwice) prüft Änderungen mit echten Nachweisen.

- [runtwice](https://github.com/RunTwice/runtwice): prüft, ob Tests eine Regression fangen.
- [racepin](https://github.com/RunTwice/racepin): reproduziert Races in Linux-x86_64-Binaries.

## Lizenz

MIT · [LICENSE](../../LICENSE).
