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
  <strong>日本語</strong> ·
  <a href="../ko/README.md">한국어</a> ·
  <a href="../es/README.md">Español</a> ·
  <a href="../fr/README.md">Français</a> ·
  <a href="../de/README.md">Deutsch</a> ·
  <a href="../pt-BR/README.md">Português (Brasil)</a>
</p>

# subsim — C++17 モジュール向け決定論的シミュレーションテスト

`subsim` は仮想クロック・ディスク・ネットワークで C++17 モジュールのクラッシュや torn write、ネットワーク分断を検証し、失敗シードを修正後に再実行できます。

[クイックスタート](https://runtwice.github.io/subsim/ja/) · [v0.1.2](https://github.com/RunTwice/subsim/releases/tag/v0.1.2) · [CI](https://github.com/RunTwice/subsim/actions/workflows/ci.yml) · [MIT](../../LICENSE) · [Agent ガイド](../../llms.txt) · [例を実行](#quick-start)

## 書いていない値がリカバリで返ることはあるか？

[WAL の例](../../examples/wal_kv/README.md) は書き込み途中のクラッシュを模擬します。修正前は壊れた値を返し、修正後は CRC32 で破損末尾を破棄します：

| 実験 | [v0.1.2 テスト](https://github.com/RunTwice/subsim/blob/v0.1.2/tests/test_cli.py) |
| --- | --- |
| 修正前 | モデル違反を検知し 2–4 操作へ縮小。 |
| 同一入力で再生 | `REPRODUCED_VERIFIED`（入力一致・trace ハッシュ一致）。 |
| 修正後で再生 | 以前失敗したシードがパス。 |
| 修正後の新規実行 | ASan/UBSan + 独立検証 + 障害注入ありで 200 シード通過。 |

<a id="quick-start"></a>

## サンプルテストの実行

Git・Python 3.10+・C++17/ASan/UBSan 対応 g++ がある Linux で実行：

```sh
git clone --depth 1 --branch v0.1.2 https://github.com/RunTwice/subsim.git
cd subsim
python3 -B -m unittest discover -s tests -p test_cli.py -k wal_kv -v
```

## CMake 連携

`subsim::subsim` をテストドライバにリンクします：

```cmake
include(FetchContent)
FetchContent_Declare(subsim
  GIT_REPOSITORY https://github.com/RunTwice/subsim.git
  GIT_TAG v0.1.2)
FetchContent_MakeAvailable(subsim)
target_link_libraries(my_dst_driver PRIVATE subsim::subsim)
```

## ゼロ依存 Python CLI のインストール

```sh
uv tool install git+https://github.com/RunTwice/subsim.git@v0.1.2
# Or: pip install git+https://github.com/RunTwice/subsim.git@v0.1.2
subsim --version
subsim run --help
```

- `subsim run`: ドライバをビルドし失敗バンドルを保存（`--sut`・`--require-faults` 対応）。
- `subsim replay`: 保存済みシードを再実行し判定とハッシュを確認。
- `subsim audit`: `-MMD` 依存ファイルでヘッダシャドーイングを検出。

## 実行例

- **[`examples/wal_kv/`](../../examples/wal_kv/README.md)** — WAL torn write。
- **[`examples/lease_partition/`](../../examples/lease_partition/driver.cpp)** — ネットワーク分断 split-brain。

## ヘッダーオンリー C++17 カーネル（`include/subsim/`）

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

### システム全体を書き直さずに DST を導入するには？
1 モジュールから始め、仮想時計とシミュレーションサービスを注入し、独立した不変条件を書きます。

### 偽グリーン防止の仕組みは？
`-MMD` 監査でスタブによるシャドーイングを弾き、呼び出し数・検証数・障害注入数を検査します。

## 制限事項

単一プロセス協調型シミュレーション。OS スレッド競合やディレクトリ `rename()`/`fsync_dir()` は対象外です。

## 関連プロジェクト

[RunTwice](https://github.com/RunTwice) は変更リスクに触れる検証を支援します。

- [runtwice](https://github.com/RunTwice/runtwice)：テストがリグレッションを検知できるか確認。
- [racepin](https://github.com/RunTwice/racepin)：既存 Linux x86_64 バイナリで競合を再現。

## ライセンス

MIT · [LICENSE](../../LICENSE).
