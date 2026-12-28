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
  <a href="../de/README.md">Deutsch</a> ·
  <strong>Português (Brasil)</strong>
</p>

# subsim — Simulação determinística para módulos C++17

`subsim` testa como um módulo C++17 lida com falhas, escritas parciais e partições de rede, salvando a semente falhada para repetição após a correção.

[Início rápido](https://runtwice.github.io/subsim/pt-BR/) · [v0.1.2](https://github.com/RunTwice/subsim/releases/tag/v0.1.2) · [CI](https://github.com/RunTwice/subsim/actions/workflows/ci.yml) · [MIT](../../LICENSE) · [Guia agente](../../llms.txt) · [Rodar exemplo](#quick-start)

## A recuperação pode devolver um valor nunca escrito?

O [exemplo WAL](../../examples/wal_kv/README.md) simula uma queda durante a escrita; o leitor corrigido verifica CRC32:

| Experimento | [Testes v0.1.2](https://github.com/RunTwice/subsim/blob/v0.1.2/tests/test_cli.py) |
| --- | --- |
| Leitor original | Viola o modelo e reduz para 2–4 operações. |
| Replay idêntico | `REPRODUCED_VERIFIED` com hashes iguais. |
| Replay corrigido | A semente antes falhada passa. |
| Nova execução | 200 sementes passam com ASan/UBSan e falhas injetadas. |

<a id="quick-start"></a>

## Executar os testes de exemplo

No Linux com Git, Python 3.10+ e g++ (C++17, ASan, UBSan):

```sh
git clone --depth 1 --branch v0.1.2 https://github.com/RunTwice/subsim.git
cd subsim
python3 -B -m unittest discover -s tests -p test_cli.py -k wal_kv -v
```

## Integração CMake

Vincule `subsim::subsim` ao seu driver:

```cmake
include(FetchContent)
FetchContent_Declare(subsim
  GIT_REPOSITORY https://github.com/RunTwice/subsim.git
  GIT_TAG v0.1.2)
FetchContent_MakeAvailable(subsim)
target_link_libraries(my_dst_driver PRIVATE subsim::subsim)
```

## Instalar CLI Python sem dependências

```sh
uv tool install git+https://github.com/RunTwice/subsim.git@v0.1.2
# Or: pip install git+https://github.com/RunTwice/subsim.git@v0.1.2
subsim --version
subsim run --help
```

- `subsim run`: compila e salva a primeira falha (`--sut`, `--require-faults`).
- `subsim replay`: repete a semente e valida hashes.
- `subsim audit`: analisa `-MMD` contra sombreamento de headers.

## Exemplos executáveis

- **[`examples/wal_kv/`](../../examples/wal_kv/README.md)** — corrupção WAL.
- **[`examples/lease_partition/`](../../examples/lease_partition/driver.cpp)** — split-brain em partição.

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

### Como aplicar DST sem reescrever tudo?
Comece com um módulo, injete serviços simulados e escreva uma regra independente.

### Como evitar falsos verdes?
Auditoria `-MMD` e contadores de chamadas, verificações e falhas injetadas.

## Limitações

Simulação cooperativa em um processo; não cobre threads arbitrárias do SO nem `rename()`/`fsync_dir()` de diretórios.

## Projetos relacionados

[RunTwice](https://github.com/RunTwice) verifica mudanças com evidências reais.

- [runtwice](https://github.com/RunTwice/runtwice): verifica se seus testes pegam uma regressão.
- [racepin](https://github.com/RunTwice/racepin): reproduz corridas em binários Linux x86_64.

## Licença

MIT · [LICENSE](../../LICENSE).
