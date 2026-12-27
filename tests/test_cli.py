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



    def test_require_reached_gate_and_driver_timeout(self) -> None:
        with tempfile.TemporaryDirectory(prefix="subsim_gate_") as td:
            root = Path(td)
            sut = root / "sut"
            sut.mkdir()
            (sut / "m.hpp").write_text("#pragma once\ninline int step(int x) { return x + 1; }\n", encoding="utf-8")
            driver = root / "driver.cpp"
            driver.write_text(
                '#include "subsim/subsim.hpp"\n'
                '#include "m.hpp"\n'
                "int main(int argc, char** argv) {\n"
                "  return subsim::SuiteRunner::run(argc, argv, [](subsim::SimContext& ctx) {\n"
                "    ctx.record_sut_call();\n"
                "    ctx.record_oracle_check();\n"
                "    int v = step(1);\n"
                '    ctx.sometimes("saw_two", v == 2);\n'
                '    ctx.mark_reached("hit_path");\n'
                "    return subsim::SeedResult{};\n"
                "  });\n"
                "}\n",
                encoding="utf-8",
            )
            p_miss = run_subsim(
                "run", "--work", str(root / "w1"), "--driver", str(driver),
                "--sut", str(sut), "--require-reached", "never_hit", "--json", "--", "--seeds", "2",
            )
            self.assertEqual(p_miss.returncode, 3, p_miss.stdout + p_miss.stderr)
            j_miss = json.loads(p_miss.stdout)
            self.assertEqual(j_miss["status"], "false_green_rejected")
            self.assertIn("never_hit", j_miss["receipt"]["missing_required_tags"])

            p_ok = run_subsim(
                "run", "--work", str(root / "w2"), "--driver", str(driver),
                "--sut", str(sut), "--require-reached", "hit_path", "--require-reached", "saw_two",
                "--json", "--", "--seeds", "2",
            )
            self.assertEqual(p_ok.returncode, 0, p_ok.stdout + p_ok.stderr)
            j_ok = json.loads(p_ok.stdout)
            self.assertEqual(j_ok["status"], "passed")
            self.assertEqual(j_ok["receipt"]["sometimes"]["saw_two"]["hits"], 2)

            hang_drv = root / "hang.cpp"
            hang_drv.write_text(
                '#include "subsim/subsim.hpp"\n'
                "#include <thread>\n"
                "#include <chrono>\n"
                "int main(int argc, char** argv) {\n"
                "  return subsim::SuiteRunner::run(argc, argv, [](subsim::SimContext& ctx) {\n"
                "    ctx.record_sut_call();\n"
                "    while (true) std::this_thread::sleep_for(std::chrono::milliseconds(50));\n"
                "    return subsim::SeedResult{};\n"
                "  });\n"
                "}\n",
                encoding="utf-8",
            )
            p_to = run_subsim(
                "run", "--work", str(root / "w3"), "--driver", str(hang_drv),
                "--timeout", "1", "--json", "--", "--seeds", "1",
            )
            self.assertEqual(p_to.returncode, 5, p_to.stdout + p_to.stderr)
            self.assertEqual(json.loads(p_to.stdout)["status"], "timeout")

    def test_sut_file_flat_monorepo_and_shadow_check(self) -> None:
        with tempfile.TemporaryDirectory(prefix="subsim_sf_") as td:
            root = Path(td)
            flat = root / "flat"
            shims = root / "shims"
            flat.mkdir()
            shims.mkdir()
            target_h = flat / "target.h"
            target_h.write_text('#pragma once\n#include <sib.h>\ninline int run_t() { return sib_val() + 1; }\n', encoding="utf-8")
            (flat / "sib.h").write_text("#pragma once\ninline int sib_val() { return 0; }\n", encoding="utf-8")
            (flat / "unused.h").write_text("#pragma once\ninline int u() { return 0; }\n", encoding="utf-8")
            (shims / "sib.h").write_text("#pragma once\ninline int sib_val() { return 41; }\n", encoding="utf-8")
            driver = root / "driver.cpp"
            driver.write_text(
                '#include "subsim/subsim.hpp"\n'
                '#include "target.h"\n'
                "int main(int argc, char** argv) {\n"
                "  return subsim::SuiteRunner::run(argc, argv, [](subsim::SimContext& ctx) {\n"
                "    ctx.record_sut_call();\n"
                "    ctx.record_oracle_check();\n"
                "    subsim::SeedResult r;\n"
                '    if (run_t() != 42) { r.ok = false; r.failure_reason = "wrong"; }\n'
                "    return r;\n"
                "  });\n"
                "}\n",
                encoding="utf-8",
            )
            p_ok = run_subsim(
                "run", "--work", str(root / "w1"), "--driver", str(driver),
                "--sut-file", str(target_h), "--shims", str(shims), "--include", str(flat),
                "--json", "--", "--seeds", "2",
            )
            self.assertEqual(p_ok.returncode, 0, p_ok.stdout + p_ok.stderr)
            j_ok = json.loads(p_ok.stdout)
            self.assertEqual(j_ok["status"], "passed")
            self.assertIn(str(target_h.resolve()), j_ok["audit"]["sut_files"])

            p_miss = run_subsim(
                "run", "--work", str(root / "w2"), "--driver", str(driver),
                "--sut-file", str(target_h), "--sut-file", str(flat / "unused.h"),
                "--shims", str(shims), "--include", str(flat),
                "--json", "--", "--seeds", "1",
            )
            self.assertEqual(p_miss.returncode, 4, p_miss.stdout + p_miss.stderr)
            self.assertEqual(json.loads(p_miss.stdout)["status"], "audit_rejected")

            (shims / "target.h").write_text("#pragma once\ninline int run_t() { return 42; }\n", encoding="utf-8")
            p_sh = run_subsim(
                "run", "--work", str(root / "w3"), "--driver", str(driver),
                "--sut-file", str(target_h), "--shims", str(shims), "--include", str(flat),
                "--json", "--", "--seeds", "1",
            )
            self.assertEqual(p_sh.returncode, 4, p_sh.stdout + p_sh.stderr)
            self.assertEqual(json.loads(p_sh.stdout)["status"], "audit_rejected")


    def test_replay_persists_extra_suite_args_and_catches_trace_divergence(self) -> None:
        with tempfile.TemporaryDirectory(prefix="subsim_rep_p0_") as td:
            root = Path(td)
            sut = root / "sut"
            sut.mkdir()
            (sut / "mod.hpp").write_text("#pragma once\ninline int check_mode(int m) { return m; }\n", encoding="utf-8")
            driver = root / "driver.cpp"
            driver.write_text(
                '#include "subsim/subsim.hpp"\n'
                '#include "mod.hpp"\n'
                "#include <string>\n"
                "int main(int argc, char** argv) {\n"
                "  std::string mode = \"default\";\n"
                "  for (int i = 1; i + 1 < argc; ++i) {\n"
                "    if (std::string(argv[i]) == \"--mode\") mode = argv[i + 1];\n"
                "  }\n"
                "  return subsim::SuiteRunner::run(argc, argv, [&](subsim::SimContext& ctx) {\n"
                "    ctx.record_sut_call();\n"
                "    ctx.record_oracle_check();\n"
                "    ctx.trace_event(mode);\n"
                "    subsim::SeedResult r;\n"
                "    if (check_mode(mode == \"alt\" ? 1 : 0) == 1 || mode == \"default\") {\n"
                "      r.ok = false;\n"
                "      r.failure_reason = \"fail_\" + mode;\n"
                "    }\n"
                "    return r;\n"
                "  });\n"
                "}\n",
                encoding="utf-8",
            )
            p_run = run_subsim(
                "run", "--work", str(root / "w1"), "--driver", str(driver),
                "--sut", str(sut), "--timeout", "30", "--json", "--",
                "--seeds", "1", "--mode", "alt",
            )
            self.assertNotEqual(p_run.returncode, 0, p_run.stdout + p_run.stderr)
            j_run = json.loads(p_run.stdout)
            bundle_path = Path(j_run["bundle_path"])
            bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
            self.assertEqual(bundle["extra_suite_args"], ["--mode", "alt"])

            # Clean replay preserves --mode alt and matches trace hash
            p_rep = run_subsim(
                "replay", "--bundle", str(bundle_path), "--work", str(root / "r1"),
                "--timeout", "30", "--json",
            )
            self.assertEqual(p_rep.returncode, 0, p_rep.stdout + p_rep.stderr)
            j_rep = json.loads(p_rep.stdout)
            self.assertEqual(j_rep["verdict"], "REPRODUCED_VERIFIED")

            # Tamper bundle extra_suite_args -> fails with DIFFERENT trace hash -> must NOT return REPRODUCED_VERIFIED!
            bad_bundle = root / "bad_bundle.json"
            bundle["extra_suite_args"] = []
            bad_bundle.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8")
            p_div = run_subsim(
                "replay", "--bundle", str(bad_bundle), "--work", str(root / "r2"),
                "--timeout", "30", "--json",
            )
            self.assertEqual(p_div.returncode, 2, p_div.stdout + p_div.stderr)
            j_div = json.loads(p_div.stdout)
            self.assertEqual(j_div["verdict"], "REPRODUCED_TRACE_DIVERGED")
            self.assertNotEqual(j_div["original_trace_hash"], j_div["replay_trace_hash"])

    def test_sut_file_auto_compiles_dedups_and_replays_override(self) -> None:
        with tempfile.TemporaryDirectory(prefix="subsim_sf_auto_") as td:
            root = Path(td)
            v1 = root / "v1"
            v2 = root / "v2"
            v1.mkdir()
            v2.mkdir()
            (v1 / "calc.h").write_text("#pragma once\nint calc_val(int x);\n", encoding="utf-8")
            (v1 / "calc.cc").write_text('#include "calc.h"\nint calc_val(int x) { return x - 1; }\n', encoding="utf-8")
            (v2 / "calc.h").write_text("#pragma once\nint calc_val(int x);\n", encoding="utf-8")
            (v2 / "calc.cc").write_text('#include "calc.h"\nint calc_val(int x) { return x; }\n', encoding="utf-8")
            driver = root / "driver.cpp"
            driver.write_text(
                '#include "subsim/subsim.hpp"\n'
                '#include "calc.h"\n'
                "int main(int argc, char** argv) {\n"
                "  return subsim::SuiteRunner::run(argc, argv, [](subsim::SimContext& ctx) {\n"
                "    ctx.record_sut_call();\n"
                "    ctx.record_oracle_check();\n"
                "    subsim::SeedResult r;\n"
                '    if (calc_val(7) != 7) { r.ok = false; r.failure_reason = "off_by_one"; }\n'
                "    return r;\n"
                "  });\n"
                "}\n",
                encoding="utf-8",
            )
            # (a) --sut-file calc.cc compiles & audits WITHOUT --extra-src
            p_auto = run_subsim(
                "run", "--work", str(root / "w_auto"), "--driver", str(driver),
                "--sut-file", str(v1 / "calc.h"), "--sut-file", str(v1 / "calc.cc"),
                "--include", str(v1), "--timeout", "30", "--json", "--", "--seeds", "1",
            )
            self.assertEqual(p_auto.returncode, 1, p_auto.stdout + p_auto.stderr)
            j_auto = json.loads(p_auto.stdout)
            self.assertEqual(j_auto["status"], "failed")
            self.assertTrue(j_auto["audit"]["ok"])
            self.assertIn(str((v1 / "calc.cc").resolve()), j_auto["audit"]["sut_files"])
            self.assertIn(str((v1 / "calc.cc").resolve()), j_auto["audit"]["input_digests"])

            # (b) Deduplicates cleanly if also passed in --extra-src (no duplicate symbol link error)
            p_dup = run_subsim(
                "run", "--work", str(root / "w_dup"), "--driver", str(driver),
                "--sut-file", str(v1 / "calc.h"), "--sut-file", str(v1 / "calc.cc"),
                "--extra-src", str(v1 / "calc.cc"),
                "--include", str(v1), "--timeout", "30", "--json", "--", "--seeds", "1",
            )
            self.assertEqual(p_dup.returncode, 1, p_dup.stdout + p_dup.stderr)
            self.assertEqual(json.loads(p_dup.stdout)["status"], "failed")

            # (c) Replay with --sut-file override swaps out v1/calc.cc cleanly without duplicate symbol error
            bundle_path = j_auto["bundle_path"]
            p_rep = run_subsim(
                "replay", "--bundle", bundle_path, "--work", str(root / "w_rep"),
                "--sut-file", str(v2 / "calc.h"), "--sut-file", str(v2 / "calc.cc"),
                "--timeout", "30", "--json",
            )
            self.assertEqual(p_rep.returncode, 0, p_rep.stdout + p_rep.stderr)
            j_rep = json.loads(p_rep.stdout)
            self.assertEqual(j_rep["verdict"], "NOT_REPRODUCED_AFTER_CHANGE")

    def test_space_separated_cxxflag_and_ldflag(self) -> None:
        with tempfile.TemporaryDirectory(prefix="subsim_flags_") as td:
            root = Path(td)
            sut = root / "sut"
            sut.mkdir()
            (sut / "val.h").write_text("#pragma once\ninline int get_v() { return TEST_VAL; }\n", encoding="utf-8")
            driver = root / "driver.cpp"
            driver.write_text(
                '#include "subsim/subsim.hpp"\n'
                '#include "val.h"\n'
                "#include <thread>\n"
                "int main(int argc, char** argv) {\n"
                "  return subsim::SuiteRunner::run(argc, argv, [](subsim::SimContext& ctx) {\n"
                "    ctx.record_sut_call();\n"
                "    ctx.record_oracle_check();\n"
                "    int got = 0;\n"
                "    std::thread t([&]() { got = get_v(); });\n"
                "    t.join();\n"
                "    subsim::SeedResult r;\n"
                '    if (got != 42) { r.ok = false; r.failure_reason = "bad_val"; }\n'
                "    return r;\n"
                "  });\n"
                "}\n",
                encoding="utf-8",
            )
            p_ok = run_subsim(
                "run", "--work", str(root / "w1"), "--driver", str(driver),
                "--sut", str(sut),
                "--cxxflag", "-DTEST_VAL=42", "--ldflag", "-pthread",
                "--timeout", "30", "--json", "--", "--seeds", "1",
            )
            self.assertEqual(p_ok.returncode, 0, p_ok.stdout + p_ok.stderr)
            self.assertEqual(json.loads(p_ok.stdout)["status"], "passed")

            p_bad = run_subsim(
                "run", "--work", str(root / "w2"), "--driver", str(driver),
                "--sut", str(sut), "--ldflag", "--json", "--", "--seeds", "1",
            )
            self.assertNotEqual(p_bad.returncode, 0)
            self.assertIn("expected one argument", p_bad.stderr)

if __name__ == "__main__":
    unittest.main()
