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
  <strong>Français</strong> ·
  <a href="../de/README.md">Deutsch</a> ·
  <a href="../pt-BR/README.md">Português (Brasil)</a>
</p>

# subsim — Simulation déterministe pour modules C++17

`subsim` teste un module C++17 face aux crashs, écritures déchirées et partitions réseau, et enregistre la graine en échec pour la rejouer après correction.

[Démarrage rapide](https://runtwice.github.io/subsim/fr/) · [v0.1.2](https://github.com/RunTwice/subsim/releases/tag/v0.1.2) · [CI](https://github.com/RunTwice/subsim/actions/workflows/ci.yml) · [MIT](../../LICENSE) · [Guide agent](../../llms.txt) · [Lancer l'exemple](#quick-start)

## La reprise peut-elle renvoyer une valeur jamais écrite ?

L'[exemple WAL](../../examples/wal_kv/README.md) simule un crash pendant l'écriture ; le lecteur corrigé vérifie le CRC32 :

| Expérience | [Tests v0.1.2](https://github.com/RunTwice/subsim/blob/v0.1.2/tests/test_cli.py) |
| --- | --- |
| Lecteur initial | Violation réduite à 2–4 opérations. |
| Rejeu identique | `REPRODUCED_VERIFIED` et empreintes identiques. |
| Rejeu corrigé | Passe la graine précédemment en échec. |
| Nouvelle exécution | 200 graines passent sous ASan/UBSan avec fautes injectées. |

<a id="quick-start"></a>

## Lancer les tests d'exemple

Sous Linux avec Git, Python 3.10+ et g++ (C++17, ASan, UBSan) :

```sh
git clone --depth 1 --branch v0.1.2 https://github.com/RunTwice/subsim.git
cd subsim
python3 -B -m unittest discover -s tests -p test_cli.py -k wal_kv -v
```

## Intégration CMake

Liez `subsim::subsim` à votre driver :

```cmake
include(FetchContent)
FetchContent_Declare(subsim
  GIT_REPOSITORY https://github.com/RunTwice/subsim.git
  GIT_TAG v0.1.2)
FetchContent_MakeAvailable(subsim)
target_link_libraries(my_dst_driver PRIVATE subsim::subsim)
```

## Installer la CLI Python zéro dépendance

```sh
uv tool install git+https://github.com/RunTwice/subsim.git@v0.1.2
# Or: pip install git+https://github.com/RunTwice/subsim.git@v0.1.2
subsim --version
subsim run --help
```

- `subsim run` : compile et enregistre le premier échec (`--sut`, `--require-faults`).
- `subsim replay` : rejoue la graine et vérifie les empreintes.
- `subsim audit` : analyse `-MMD` contre le masquage d'en-têtes.

## Exemples exécutables

- **[`examples/wal_kv/`](../../examples/wal_kv/README.md)** — corruption WAL.
- **[`examples/lease_partition/`](../../examples/lease_partition/driver.cpp)** — split-brain réseau.

## Noyau C++17 header-only (`include/subsim/`)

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

### Adopter le DST sans tout réécrire ?
Commencez par un seul module avec des services simulés et un invariant indépendant.

### Comment éviter les faux verts ?
Audit `-MMD` et compteurs d'appels, de vérifications et de fautes injectées.

## Limites

Simulation coopérative mono-processus ; hors ordonnancement OS et `rename()`/`fsync_dir()` de répertoires.

## Projets liés

[RunTwice](https://github.com/RunTwice) vérifie vos changements avec des preuves concrètes.

- [runtwice](https://github.com/RunTwice/runtwice) : vérifie si vos tests attrapent une régression.
- [racepin](https://github.com/RunTwice/racepin) : reproduit des courses sur binaires Linux x86_64.

## Licence

MIT · [LICENSE](../../LICENSE).
