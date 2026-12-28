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
  <strong>Español</strong> ·
  <a href="../fr/README.md">Français</a> ·
  <a href="../de/README.md">Deutsch</a> ·
  <a href="../pt-BR/README.md">Português (Brasil)</a>
</p>

# subsim — Pruebas de simulación determinista para módulos C++17

`subsim` prueba cómo responde un módulo C++17 ante caídas, escrituras parciales o particiones de red, y guarda la semilla fallida para repetirla tras el arreglo.

[Inicio rápido](https://runtwice.github.io/subsim/es/) · [v0.1.2](https://github.com/RunTwice/subsim/releases/tag/v0.1.2) · [CI](https://github.com/RunTwice/subsim/actions/workflows/ci.yml) · [MIT](../../LICENSE) · [Guía agente](../../llms.txt) · [Ejecutar ejemplo](#quick-start)

## ¿Puede la recuperación devolver un valor nunca escrito?

El [ejemplo WAL](../../examples/wal_kv/README.md) simula un corte a mitad de escritura. El lector original acepta corrupción; el corregido verifica CRC32:

| Experimento | [Pruebas v0.1.2](https://github.com/RunTwice/subsim/blob/v0.1.2/tests/test_cli.py) |
| --- | --- |
| Lector original | Viola el modelo y se reduce a 2–4 operaciones. |
| Replay idéntico | `REPRODUCED_VERIFIED` con hashes coincidentes. |
| Replay corregido | Pasa la semilla antes fallida. |
| Nueva ejecución | 200 semillas pasan con sanitizers y fallos inyectados. |

<a id="quick-start"></a>

## Ejecutar las pruebas de ejemplo

En Linux con Git, Python 3.10+ y g++ (C++17, ASan, UBSan):

```sh
git clone --depth 1 --branch v0.1.2 https://github.com/RunTwice/subsim.git
cd subsim
python3 -B -m unittest discover -s tests -p test_cli.py -k wal_kv -v
```

## Integración con CMake

Enlaza `subsim::subsim` a tu driver de pruebas:

```cmake
include(FetchContent)
FetchContent_Declare(subsim
  GIT_REPOSITORY https://github.com/RunTwice/subsim.git
  GIT_TAG v0.1.2)
FetchContent_MakeAvailable(subsim)
target_link_libraries(my_dst_driver PRIVATE subsim::subsim)
```

## Instalar CLI Python sin dependencias

```sh
uv tool install git+https://github.com/RunTwice/subsim.git@v0.1.2
# Or: pip install git+https://github.com/RunTwice/subsim.git@v0.1.2
subsim --version
subsim run --help
```

- `subsim run`: compila y guarda el primer fallo (`--sut`, `--require-faults`).
- `subsim replay`: repite la semilla y compara hashes.
- `subsim audit`: revisa archivos `-MMD` contra sombreado de cabeceras.

## Ejemplos ejecutables

- **[`examples/wal_kv/`](../../examples/wal_kv/README.md)** — corrupción WAL.
- **[`examples/lease_partition/`](../../examples/lease_partition/driver.cpp)** — split-brain en partición.

## Núcleo C++17 header-only (`include/subsim/`)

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

### ¿Cómo usar DST sin reescribir todo el sistema?
Empieza con un módulo, inyecta servicios simulados y comprueba una regla independiente.

### ¿Cómo evita falsos verdes?
Audita dependencias `-MMD` y exige llamadas, comprobaciones y fallos inyectados.

## Limitaciones

Simulación cooperativa en un solo proceso; no cubre hilos arbitrarios del SO ni `rename()`/`fsync_dir()` de directorios.

## Proyectos relacionados

[RunTwice](https://github.com/RunTwice) ayuda a verificar cambios con pruebas reales.

- [runtwice](https://github.com/RunTwice/runtwice): comprueba si tus pruebas detectan una regresión.
- [racepin](https://github.com/RunTwice/racepin): reproduce carreras en binarios Linux x86_64.

## Licencia

MIT · [LICENSE](../../LICENSE).
