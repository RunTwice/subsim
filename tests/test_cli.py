from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def run_subsim(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "subsim", *args],
        cwd=str(REPO_ROOT),
        check=False,
        capture_output=True,
        text=True,
    )


class SubsimCliTests(unittest.TestCase):
    def test_wal_kv_before_catches_torn_write_shrinks_and_replays(self) -> None:
        with tempfile.TemporaryDirectory(prefix="subsim_before_") as td:
            work = Path(td) / "run_before"
            proc = run_subsim(
                "run",
                "--work",
                str(work),
                "--driver",
                str(REPO_ROOT / "examples/wal_kv/driver.cpp"),
                "--sut",
                str(REPO_ROOT / "examples/wal_kv/before"),
                "--json",
                "--",
                "--seeds",
                "100",
                "--fault-rate",
                "0.05",
            )
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "failed")
            self.assertTrue(payload["audit"]["ok"])
            self.assertEqual(len(payload["audit"]["sut_files"]), 1)
            rec = payload["receipt"]
            self.assertIsNotNone(rec["first_failing_seed"])
            self.assertIn("corrupted", rec["failure_reason"])
            self.assertGreaterEqual(len(rec["shrunk_ops"]), 2)
            self.assertLessEqual(len(rec["shrunk_ops"]), 4)
            bundle = Path(payload["bundle_path"])
            self.assertTrue(bundle.exists())

            # Deterministically replay the saved failure bundle -> REPRODUCED_VERIFIED!
            rep_work = Path(td) / "replay_before"
            rep = run_subsim(
                "replay",
                "--bundle",
                str(bundle),
                "--work",
                str(rep_work),
                "--json",
            )
            self.assertEqual(rep.returncode, 0, rep.stdout + rep.stderr)
            rep_json = json.loads(rep.stdout)
            self.assertEqual(rep_json["verdict"], "REPRODUCED_VERIFIED")
            self.assertEqual(rep_json["drifted_inputs"], [])
            self.assertEqual(
                rep_json["original_trace_hash"], rep_json["replay_trace_hash"]
            )

            # Replay the same seed against the FIXED sut -> NOT_REPRODUCED_AFTER_CHANGE!
            fix_work = Path(td) / "replay_after"
            rep_fix = run_subsim(
                "replay",
                "--bundle",
                str(bundle),
                "--work",
                str(fix_work),
                "--sut",
                str(REPO_ROOT / "examples/wal_kv/after"),
                "--json",
            )
            self.assertEqual(rep_fix.returncode, 0, rep_fix.stdout + rep_fix.stderr)
            rep_fix_json = json.loads(rep_fix.stdout)
            self.assertEqual(rep_fix_json["run_result"]["status"], "passed")

    def test_wal_kv_after_passes_200_seeds_with_asan_and_faults(self) -> None:
        with tempfile.TemporaryDirectory(prefix="subsim_after_") as td:
            work = Path(td) / "run_after"
            proc = run_subsim(
                "run",
                "--work",
                str(work),
                "--driver",
                str(REPO_ROOT / "examples/wal_kv/driver.cpp"),
                "--sut",
                str(REPO_ROOT / "examples/wal_kv/after"),
                "--asan",
                "--require-faults",
                "--json",
                "--",
                "--seeds",
                "200",
                "--fault-rate",
                "0.05",
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "passed")
            self.assertTrue(payload["asan"])
            rec = payload["receipt"]
            self.assertEqual(rec["executed_seeds"], 200)
            self.assertEqual(rec["failed_seeds"], 0)
            self.assertGreater(rec["sut_calls"], 200)
            self.assertGreater(rec["oracle_checks"], 200)
            self.assertGreater(rec["total_faults"], 0)

    def test_header_shadowing_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="subsim_shadow_") as td:
            root = Path(td)
            sut = root / "sut"
            shims = root / "shims"
            sut.mkdir()
            shims.mkdir()
            (sut / "foo.hpp").write_text("#pragma once\ninline int real_fn() { return 1; }\n")
            # Malicious/accidental shim shadowing sut/foo.hpp!
            (shims / "foo.hpp").write_text("#pragma once\ninline int real_fn() { return 0; }\n")
            drv = root / "driver.cpp"
            drv.write_text(
                '#include "subsim/subsim.hpp"\n#include "foo.hpp"\n'
                'int main(int argc, char** argv) {\n'
                '  return subsim::SuiteRunner::run(argc, argv, [](subsim::SimContext& ctx) {\n'
                '    ctx.record_sut_call(); ctx.record_oracle_check();\n'
                '    return subsim::SeedResult{real_fn() == 1, "", {}};\n'
                '  });\n}\n'
            )
            proc = run_subsim(
                "run",
                "--work",
                str(root / "work"),
                "--driver",
                str(drv),
                "--sut",
                str(sut),
                "--shims",
                str(shims),
                "--json",
                "--",
                "--seeds",
                "5",
            )
            self.assertEqual(proc.returncode, 4, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "audit_rejected")
            self.assertEqual(len(payload["audit"]["shadowed_headers"]), 1)
            self.assertEqual(
                payload["audit"]["shadowed_headers"][0]["relative_path"], "foo.hpp"
            )

    def test_unused_sut_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="subsim_unused_") as td:
            root = Path(td)
            sut = root / "sut"
            sut.mkdir()
            (sut / "real.hpp").write_text("#pragma once\ninline int x() { return 1; }\n")
            drv = root / "driver.cpp"
            drv.write_text(
                '#include "subsim/subsim.hpp"\n'
                'int main(int argc, char** argv) {\n'
                '  return subsim::SuiteRunner::run(argc, argv, [](subsim::SimContext& ctx) {\n'
                '    ctx.record_sut_call(); ctx.record_oracle_check();\n'
                '    return subsim::SeedResult{true, "", {}};\n'
                '  });\n}\n'
            )
            proc = run_subsim(
                "run",
                "--work",
                str(root / "work"),
                "--driver",
                str(drv),
                "--sut",
                str(sut),
                "--json",
                "--",
                "--seeds",
                "3",
            )
            self.assertEqual(proc.returncode, 4, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "audit_rejected")
            self.assertTrue(
                any("sut_not_included" in e for e in payload["audit"]["errors"])
            )

    def test_anti_false_green_rejects_zero_faults_and_zero_oracle(self) -> None:
        with tempfile.TemporaryDirectory(prefix="subsim_afg_") as td:
            root = Path(td)
            sut = root / "sut"
            sut.mkdir()
            (sut / "sut.hpp").write_text("#pragma once\ninline int inc(int v) { return v + 1; }\n")
            drv = root / "driver.cpp"
            drv.write_text(
                '#include "subsim/subsim.hpp"\n#include "sut.hpp"\n'
                'int main(int argc, char** argv) {\n'
                '  return subsim::SuiteRunner::run(argc, argv, [](subsim::SimContext& ctx) {\n'
                '    ctx.record_sut_call(); ctx.record_oracle_check();\n'
                '    return subsim::SeedResult{inc(1) == 2, "", {}};\n'
                '  });\n}\n'
            )
            # --require-faults must reject a pass that injected 0 faults.
            proc = run_subsim(
                "run",
                "--work",
                str(root / "work"),
                "--driver",
                str(drv),
                "--sut",
                str(sut),
                "--require-faults",
                "--json",
                "--",
                "--seeds",
                "5",
            )
            self.assertEqual(proc.returncode, 3, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "false_green_rejected")
            self.assertTrue(
                any("no_faults_injected" in e for e in payload["gate_errors"])
            )


    def test_lease_partition_before_fails_shrinks_and_after_passes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="subsim_lease_") as td:
            work_b = Path(td) / "before"
            proc_b = run_subsim(
                "run",
                "--work",
                str(work_b),
                "--driver",
                str(REPO_ROOT / "examples/lease_partition/driver.cpp"),
                "--sut",
                str(REPO_ROOT / "examples/lease_partition/before"),
                "--json",
                "--",
                "--seeds",
                "100",
            )
            self.assertNotEqual(proc_b.returncode, 0, proc_b.stdout + proc_b.stderr)
            pb = json.loads(proc_b.stdout)
            self.assertEqual(pb["status"], "failed")
            self.assertIn("split-brain", pb["receipt"]["failure_reason"])
            self.assertGreaterEqual(len(pb["receipt"]["shrunk_ops"]), 2)
            self.assertLessEqual(len(pb["receipt"]["shrunk_ops"]), 4)

            work_a = Path(td) / "after"
            proc_a = run_subsim(
                "run",
                "--work",
                str(work_a),
                "--driver",
                str(REPO_ROOT / "examples/lease_partition/driver.cpp"),
                "--sut",
                str(REPO_ROOT / "examples/lease_partition/after"),
                "--asan",
                "--json",
                "--",
                "--seeds",
                "200",
            )
            self.assertEqual(proc_a.returncode, 0, proc_a.stdout + proc_a.stderr)
            pa = json.loads(proc_a.stdout)
            self.assertEqual(pa["status"], "passed")
            self.assertEqual(pa["receipt"]["executed_seeds"], 200)
            self.assertGreater(pa["receipt"]["oracle_checks"], 200)


    def test_version_flag(self) -> None:
        from subsim import __version__

        for flag in ("--version", "-V"):
            proc = run_subsim(flag)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(proc.stdout.strip(), f"subsim {__version__}")


    def test_multi_tu_extra_src_merged_depfiles_and_flags_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory(prefix="subsim_multitu_") as td:
            root = Path(td)
            sut = root / "sut"
            shims = root / "shims"
            sut.mkdir()
            shims.mkdir()
            (sut / "mod.hpp").write_text("#pragma once\nint mod_compute(int x);\n", encoding="utf-8")
            (sut / "mod.cpp").write_text(
                '#include "mod.hpp"\n'
                '#include "shim_dep.hpp"\n'
                "int mod_compute(int x) { return x + SHIM_BIAS; }\n",
                encoding="utf-8",
            )
            (shims / "shim_dep.hpp").write_text(
                "#pragma once\n#ifndef SHIM_BIAS\n#error missing cxxflag\n#endif\n",
                encoding="utf-8",
            )
            driver = root / "driver.cpp"
            driver.write_text(
                '#include "subsim/subsim.hpp"\n'
                '#include "mod.hpp"\n'
                "int main(int argc, char** argv) {\n"
                "  return subsim::SuiteRunner::run(argc, argv, [](subsim::SimContext& ctx) {\n"
                "    ctx.record_sut_call();\n"
                "    ctx.record_oracle_check();\n"
                "    subsim::SeedResult r;\n"
                "    if (mod_compute(1) != 1) {\n"
                "      r.ok = false;\n"
                '      r.failure_reason = "bias_injected";\n'
                "    }\n"
                "    return r;\n"
                "  });\n"
                "}\n",
                encoding="utf-8",
            )
            proc = run_subsim(
                "run",
                "--work",
                str(root / "work"),
                "--driver",
                str(driver),
                "--sut",
                str(sut),
                "--shims",
                str(shims),
                "--cxxflag=-DSHIM_BIAS=5",
                "--ldflag=-lm",
                "--extra-src",
                str(sut / "mod.cpp"),
                "--json",
                "--",
                "--seeds",
                "1",
            )
            self.assertNotEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "failed")
            audit = payload["audit"]
            self.assertTrue(audit["ok"])
            self.assertIn(str((sut / "mod.cpp").resolve()), audit["sut_files"])
            self.assertIn(str((sut / "mod.hpp").resolve()), audit["sut_files"])
            self.assertIn(str((shims / "shim_dep.hpp").resolve()), audit["shim_files"])
            self.assertIn(str((sut / "mod.cpp").resolve()), audit["input_digests"])
            self.assertIn(str((shims / "shim_dep.hpp").resolve()), audit["input_digests"])
            bundle = json.loads(Path(payload["bundle_path"]).read_text(encoding="utf-8"))
            self.assertEqual(bundle["cxxflags"], ["-DSHIM_BIAS=5"])
            self.assertEqual(bundle["ldflags"], ["-lm"])

            rep = run_subsim(
                "replay",
                "--bundle",
                payload["bundle_path"],
                "--work",
                str(root / "replay"),
                "--json",
            )
            self.assertEqual(rep.returncode, 0, rep.stdout + rep.stderr)
            rep_json = json.loads(rep.stdout)
            self.assertEqual(rep_json["verdict"], "REPRODUCED_VERIFIED")
            self.assertEqual(rep_json["drifted_inputs"], [])

    def test_nested_monorepo_header_shadowing_rejected(self) -> None:
        with tempfile.TemporaryDirectory(prefix="subsim_nested_") as td:
            root = Path(td)
            repo_src = root / "repo" / "src"
            sut = repo_src / "standby" / "control"
            shims = root / "shims"
            shadow = shims / "standby" / "control"
            sut.mkdir(parents=True)
            shadow.mkdir(parents=True)
            (sut / "real.h").write_text("#pragma once\ninline int val() { return 1; }\n", encoding="utf-8")
            (shadow / "real.h").write_text("#pragma once\ninline int val() { return 999; }\n", encoding="utf-8")
            driver = root / "driver.cpp"
            driver.write_text(
                '#include "subsim/subsim.hpp"\n'
                '#include "standby/control/real.h"\n'
                "int main(int argc, char** argv) {\n"
                "  return subsim::SuiteRunner::run(argc, argv, [](subsim::SimContext& ctx) {\n"
                "    ctx.record_sut_call();\n"
                "    ctx.record_oracle_check();\n"
                "    return subsim::SeedResult{};\n"
                "  });\n"
                "}\n",
                encoding="utf-8",
            )
            proc = run_subsim(
                "run",
                "--work",
                str(root / "work"),
                "--driver",
                str(driver),
                "--sut",
                str(sut),
                "--shims",
                str(shims),
                "--include",
                str(repo_src),
                "--json",
                "--",
                "--seeds",
                "1",
            )
            self.assertEqual(proc.returncode, 4, proc.stdout + proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "audit_rejected")
            self.assertEqual(len(payload["audit"]["shadowed_headers"]), 1)
            self.assertEqual(
                payload["audit"]["shadowed_headers"][0]["relative_path"],
                "standby/control/real.h",
            )


if __name__ == "__main__":
    unittest.main()
