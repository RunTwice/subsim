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
  <strong>한국어</strong> ·
  <a href="../es/README.md">Español</a> ·
  <a href="../fr/README.md">Français</a> ·
  <a href="../de/README.md">Deutsch</a> ·
  <a href="../pt-BR/README.md">Português (Brasil)</a>
</p>

# subsim — C++17 모듈용 결정론적 시뮬레이션 테스트(DST)

`subsim`은 가상 시계·디스크·네트워크로 C++17 모듈의 크래시, torn write, 네트워크 분단을 시험하고 실패 시드를 저장해 수정 후 재현합니다.

[빠른 시작](https://runtwice.github.io/subsim/ko/) · [v0.1.2](https://github.com/RunTwice/subsim/releases/tag/v0.1.2) · [CI](https://github.com/RunTwice/subsim/actions/workflows/ci.yml) · [MIT](../../LICENSE) · [Agent 가이드](../../llms.txt) · [예제 실행](#quick-start)

## 쓰지 않은 값이 복구될 수 있을까?

[WAL 예제](../../examples/wal_kv/README.md)는 쓰기 도중 크래시를 모사합니다. 수정 전에는 손상된 값을 반환하지만 수정 후에는 CRC32로 잘린 꼬리를 버립니다:

| 실험 | [v0.1.2 테스트](https://github.com/RunTwice/subsim/blob/v0.1.2/tests/test_cli.py) |
| --- | --- |
| 원본 리더 | 불변량 위반 후 2–4개 연산으로 자동 축소. |
| 동일 입력 리플레이 | `REPRODUCED_VERIFIED` 및 해시 일치. |
| 수정본 리플레이 | 기존 실패 시드 통과. |
| 수정본 신규 실행 | ASan/UBSan + 장애 주입 하에 200 시드 통과. |

<a id="quick-start"></a>

## 예제 테스트 실행

Git, Python 3.10+, g++(C++17/ASan/UBSan) 환경에서 실행:

```sh
git clone --depth 1 --branch v0.1.2 https://github.com/RunTwice/subsim.git
cd subsim
python3 -B -m unittest discover -s tests -p test_cli.py -k wal_kv -v
```

## CMake 연동

테스트 드라이버에 `subsim::subsim`을 링크하세요:

```cmake
include(FetchContent)
FetchContent_Declare(subsim
  GIT_REPOSITORY https://github.com/RunTwice/subsim.git
  GIT_TAG v0.1.2)
FetchContent_MakeAvailable(subsim)
target_link_libraries(my_dst_driver PRIVATE subsim::subsim)
```

## 무의존성 Python CLI 설치

```sh
uv tool install git+https://github.com/RunTwice/subsim.git@v0.1.2
# Or: pip install git+https://github.com/RunTwice/subsim.git@v0.1.2
subsim --version
subsim run --help
```

- `subsim run`: 드라이버 빌드 및 실패 번들 저장 (`--sut`, `--require-faults`).
- `subsim replay`: 저장된 시드 재실행 및 해시 검증.
- `subsim audit`: `-MMD` 의존성 파일로 헤더 섀도잉 검출.

## 실행 예제

- **[`examples/wal_kv/`](../../examples/wal_kv/README.md)** — WAL torn write.
- **[`examples/lease_partition/`](../../examples/lease_partition/driver.cpp)** — 네트워크 분단 split-brain.

## 헤더 전용 C++17 커널 (`include/subsim/`)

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

### 전체를 다시 쓰지 않고 DST를 적용하려면?
모듈 하나에서 시작해 가상 시계와 시뮬레이션 서비스를 연결하고 독립 불변량을 작성하세요.

### 가짜 통과를 어떻게 막나요?
`-MMD` 의존성 감사로 스텁 섀도잉을 차단하고 호출 수·검증 수·장애 주입 수를 검사합니다.

## 제한 사항

단일 프로세스 협력형 시뮬레이션이며 OS 스레드 스케줄과 디렉터리 `rename()`/`fsync_dir()`은 범위 밖입니다.

## 관련 프로젝트

[RunTwice](https://github.com/RunTwice)는 위험 동작을 실제로 시험하는 검증 도구를 제공합니다.

- [runtwice](https://github.com/RunTwice/runtwice): 지정한 회귀를 테스트가 잡는지 검증.
- [racepin](https://github.com/RunTwice/racepin): 기존 Linux x86_64 바이너리의 레이스 재현.

## 라이선스

MIT · [LICENSE](../../LICENSE).
