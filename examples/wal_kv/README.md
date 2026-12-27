# How do you replay a torn write in a C++ write-ahead log?

A crash can leave a partly written record at the end of a write-ahead log (WAL). The [original reader](before/wal_kv.hpp) can return a value that was never written. The [corrected reader](after/wal_kv.hpp) verifies each record's CRC32 before accepting it and truncates an invalid tail.

The [driver](driver.cpp) tracks the last durable value and the set of complete values allowed for each key. After a simulated crash it checks recovered values against that model. This independent check is how the example detects corruption.

## Reproduce and shrink the failure

Use a [subsim v0.1.2 checkout](../../README.md#run-the-example-tests) on Linux with Python 3.10+, g++ and sanitizer support. Run the commands below from the repository root in the same shell.

```sh
work=$(mktemp -d)
python3 -m subsim run --work "$work/before" --driver examples/wal_kv/driver.cpp \
  --sut examples/wal_kv/before --json -- --seeds 100 --fault-rate 0.05
```

The original simulation should exit 1. If your shell stops on nonzero exits, run this first command interactively. Check for `status: failed`, a corruption reason, a failing seed and a saved `failure_bundle.json`. The [regression test](https://github.com/RunTwice/subsim/blob/v0.1.2/tests/test_cli.py#L24-L124) expects the reduced history to contain two to four operations. If compilation failed, resolve that before replay.

## Replay the original and the fix

```sh
python3 -m subsim replay --bundle "$work/before/failure_bundle.json" \
  --work "$work/replay" --json
python3 -m subsim replay --bundle "$work/before/failure_bundle.json" \
  --work "$work/fix" --sut examples/wal_kv/after --json
```

On unchanged input, check for `REPRODUCED_VERIFIED`, an empty `drifted_inputs` list and equal original and replay trace hashes. With the corrected reader, verify that `run_result.status` is `passed`. An input change alone cannot tell you that the fix worked.

## Exercise more seeds

```sh
python3 -m subsim run --work "$work/after" --driver examples/wal_kv/driver.cpp \
  --sut examples/wal_kv/after --asan --require-faults --json \
  -- --seeds 200 --fault-rate 0.05
```

The regression test expects `executed_seeds == 200`, `failed_seeds == 0`, `oracle_checks > 200` and `total_faults > 0`. These checks cover this WAL model and the explored runs. Other crash behaviors need separate tests.

[Back to subsim](../../README.md)
