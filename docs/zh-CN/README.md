<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="../../assets/logo-dark.svg">
    <img alt="subsim" src="../../assets/logo-light.svg" width="184">
  </picture>
</p>

<p align="center">
  <a href="../../README.md">English</a> ·
  <strong>简体中文</strong> ·
  <a href="../zh-TW/README.md">繁體中文</a> ·
  <a href="../ja/README.md">日本語</a> ·
  <a href="../ko/README.md">한국어</a> ·
  <a href="../es/README.md">Español</a> ·
  <a href="../fr/README.md">Français</a> ·
  <a href="../de/README.md">Deutsch</a> ·
  <a href="../pt-BR/README.md">Português (Brasil)</a>
</p>

# subsim — 面向 C++17 模块的确定性仿真测试（DST）

`subsim` 让你用虚拟时钟、磁盘和网络测试单个 C++17 模块在崩溃、撕裂写（torn write）与网络分区下的表现，并保存失败种子以在修复后精确重放。

[快速开始](https://runtwice.github.io/subsim/zh-CN/) · [版本 v0.1.2](https://github.com/RunTwice/subsim/releases/tag/v0.1.2) · [CI](https://github.com/RunTwice/subsim/actions/workflows/ci.yml) · [MIT](../../LICENSE) · [Agent 指南](../../llms.txt) · [运行示例](#quick-start)

## 恢复逻辑会返回从未写入过的值吗？

[WAL 示例](../../examples/wal_kv/README.md) 模拟写入中途崩溃：旧读取器会接受损坏数据，修复后的读取器校验 CRC32 并丢弃残缺尾部：

| 实验 | [v0.1.2 测试](https://github.com/RunTwice/subsim/blob/v0.1.2/tests/test_cli.py) 验证内容 |
| --- | --- |
| 原始读取器 | 违反模型不变量，自动缩减至 2–4 个操作。 |
| 相同输入重放种子 | `REPRODUCED_VERIFIED`，输入未漂移且 trace 哈希一致。 |
| 修复后读取器重放 | 此前失败的种子通过。 |
| 修复后全新运行 | 200 个种子在 ASan/UBSan、独立校验与至少一次故障注入下通过。 |

<a id="quick-start"></a>

## 运行示例测试

在安装 Git、Python 3.10+ 与支持 C++17/ASan/UBSan 的 g++ 的 Linux 环境中运行：

```sh
git clone --depth 1 --branch v0.1.2 https://github.com/RunTwice/subsim.git
cd subsim
python3 -B -m unittest discover -s tests -p test_cli.py -k wal_kv -v
```

## CMake 集成

将 `subsim::subsim` 链接到测试驱动，用仿真服务替代真实时钟、磁盘和网络：

```cmake
include(FetchContent)
FetchContent_Declare(subsim
  GIT_REPOSITORY https://github.com/RunTwice/subsim.git
  GIT_TAG v0.1.2)
FetchContent_MakeAvailable(subsim)
target_link_libraries(my_dst_driver PRIVATE subsim::subsim)
```

## 安装零依赖 Python CLI

```sh
uv tool install git+https://github.com/RunTwice/subsim.git@v0.1.2
# Or: pip install git+https://github.com/RunTwice/subsim.git@v0.1.2
subsim --version
subsim run --help
```

- `subsim run`：编译驱动并将首个失败种子保存到 failure bundle；传 `--sut` 核验实际编译了目标模块，`--require-faults` 强制至少注入一次故障。
- `subsim replay`：重跑已保存种子，核对判定、输入变更与 trace 哈希。
- `subsim audit`：读取编译器 `-MMD` 依赖文件，检查缺失或被遮蔽的模块头文件。

标签版本指南见 [v0.1.2 SKILL.md](https://github.com/RunTwice/subsim/blob/v0.1.2/skills/subsim/SKILL.md)；[开发分支](../../skills/subsim/SKILL.md) 另含 `--sut-file` 与 `--timeout`（[差异](https://github.com/RunTwice/subsim/compare/v0.1.2...main)）。

## 可运行示例

- **[`examples/wal_kv/`](../../examples/wal_kv/README.md)** — WAL 撕裂写损坏检测、缩减与修复重放。
- **[`examples/lease_partition/`](../../examples/lease_partition/driver.cpp)** — 网络分区脑裂（`python3 -B -m unittest discover -s tests -p test_cli.py -k lease_partition -v`）。

## 纯头文件 C++17 内核（`include/subsim/`）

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

## 常见问题

### 如何在不重写整个系统的前提下做 C++17 DST？
从单个模块开始，为时钟、磁盘或网络接入仿真服务，并编写独立不变量校验（如 WAL 检查恢复值必须属于曾写入的值集合）。

### `subsim` 如何防假绿？
启用 `--sut` 后会审查 GCC/Clang `-MMD` 依赖文件以防 `--shims` 遮蔽真实代码，并检查种子数、SUT 调用次数、独立断言次数以及 `--require-faults` 故障命中数。

## 限制

单进程协作式仿真，仅覆盖驱动提供的操作、种子与故障模型，不覆盖任意 OS 线程调度或目录级 `rename()`/`fsync_dir()`/软硬链接。

## 相关项目

[RunTwice](https://github.com/RunTwice) 帮助开发者与编程 Agent 用真正触达风险行为的测试验证改动。

- [runtwice](https://github.com/RunTwice/runtwice)：验证测试套是否能抓住你指定的回归。
- [racepin](https://github.com/RunTwice/racepin)：在已有 Linux x86_64 二进制上复现疑似线程竞态。

## 许可证

MIT · [LICENSE](../../LICENSE).
