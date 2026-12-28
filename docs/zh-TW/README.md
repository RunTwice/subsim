<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="../../assets/logo-dark.svg">
    <img alt="subsim" src="../../assets/logo-light.svg" width="184">
  </picture>
</p>

<p align="center">
  <a href="../../README.md">English</a> ·
  <a href="../zh-CN/README.md">简体中文</a> ·
  <strong>繁體中文</strong> ·
  <a href="../ja/README.md">日本語</a> ·
  <a href="../ko/README.md">한국어</a> ·
  <a href="../es/README.md">Español</a> ·
  <a href="../fr/README.md">Français</a> ·
  <a href="../de/README.md">Deutsch</a> ·
  <a href="../pt-BR/README.md">Português (Brasil)</a>
</p>

# subsim — 面向 C++17 模組的確定性模擬測試（DST）

`subsim` 讓你用虛擬時鐘、磁碟與網路測試單一 C++17 模組在當機、撕裂寫與網路分割下的表現，並保存失敗種子以在修復後精準重播。

[快速開始](https://runtwice.github.io/subsim/zh-TW/) · [版本 v0.1.2](https://github.com/RunTwice/subsim/releases/tag/v0.1.2) · [CI](https://github.com/RunTwice/subsim/actions/workflows/ci.yml) · [MIT](../../LICENSE) · [Agent 指南](../../llms.txt) · [執行範例](#quick-start)

## 復原邏輯會回傳從未寫入的值嗎？

[WAL 範例](../../examples/wal_kv/README.md) 模擬寫入中途當機：舊讀取器接受損壞資料，修復後驗證 CRC32 並丟棄殘缺尾部：

| 實驗 | [v0.1.2 測試](https://github.com/RunTwice/subsim/blob/v0.1.2/tests/test_cli.py) 驗證內容 |
| --- | --- |
| 原始讀取器 | 違反模型不變量，自動縮減至 2–4 個操作。 |
| 相同輸入重播 | `REPRODUCED_VERIFIED`，輸入未漂移且 trace 雜湊相符。 |
| 修復後重播 | 先前失敗的種子通過。 |
| 修復後全新執行 | 200 個種子在 ASan/UBSan、獨立檢查與至少一次故障注入下通過。 |

<a id="quick-start"></a>

## 執行範例測試

在具備 Git、Python 3.10+ 與 C++17/ASan/UBSan g++ 的 Linux 環境執行：

```sh
git clone --depth 1 --branch v0.1.2 https://github.com/RunTwice/subsim.git
cd subsim
python3 -B -m unittest discover -s tests -p test_cli.py -k wal_kv -v
```

## CMake 整合

將 `subsim::subsim` 連結至測試驅動：

```cmake
include(FetchContent)
FetchContent_Declare(subsim
  GIT_REPOSITORY https://github.com/RunTwice/subsim.git
  GIT_TAG v0.1.2)
FetchContent_MakeAvailable(subsim)
target_link_libraries(my_dst_driver PRIVATE subsim::subsim)
```

## 安裝零相依 Python CLI

```sh
uv tool install git+https://github.com/RunTwice/subsim.git@v0.1.2
# Or: pip install git+https://github.com/RunTwice/subsim.git@v0.1.2
subsim --version
subsim run --help
```

- `subsim run`：編譯驅動並記錄首個失敗種子；`--sut` 核驗實際編譯模組，`--require-faults` 要求至少注入一次故障。
- `subsim replay`：重跑已保存種子並核對判定與雜湊。
- `subsim audit`：檢查 `-MMD` 相依檔是否有遺漏或被遮蔽的標頭檔。

## 可執行範例

- **[`examples/wal_kv/`](../../examples/wal_kv/README.md)** — WAL 撕裂寫偵測與重播。
- **[`examples/lease_partition/`](../../examples/lease_partition/driver.cpp)** — 網路分割腦裂。

## 純標頭檔 C++17 核心（`include/subsim/`）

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

## 常見問題

### 如何不重寫整體系統就做 DST？
從單一模組切入，接上虛擬時鐘與模擬服務，並撰寫獨立不變量斷言。

### 如何防止假綠？
透過 `-MMD` 審查標頭遮蔽，並檢查種子數、SUT 呼叫數、獨立檢查數與 `--require-faults`。

## 限制

單程序協作式模擬；不涵蓋任意 OS 執行緒排程及目錄 `rename()`/`fsync_dir()`/符號與硬連結。

## 相關專案

[RunTwice](https://github.com/RunTwice) 協助驗證風險行為。

- [runtwice](https://github.com/RunTwice/runtwice)：驗證測試是否能抓住指定回歸。
- [racepin](https://github.com/RunTwice/racepin)：重現既有 Linux x86_64 二進位檔的疑似競態。

## 授權

MIT · [LICENSE](../../LICENSE).
