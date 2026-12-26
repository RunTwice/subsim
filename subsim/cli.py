from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import __version__


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def parse_depfile(dep_path: Path) -> list[Path]:
    """Parse a GCC/Clang -MMD Makefile dependency file into resolved file paths."""
    raw = dep_path.read_text(encoding="utf-8", errors="replace")
    # Join backslash-newline continuations.
    joined = raw.replace("\\\n", " ")
    if ":" in joined:
        _, rhs = joined.split(":", 1)
    else:
        rhs = joined
    # Unescape makefile escaped spaces (`\ `) using a placeholder.
    placeholder = "\x00SPACE\x00"
    rhs = rhs.replace("\\ ", placeholder)
    deps: list[Path] = []
    seen: set[Path] = set()
    for tok in rhs.split():
        cleaned = tok.replace(placeholder, " ").strip()
        if not cleaned:
            continue
        p = Path(cleaned)
        if p.exists():
            rp = p.resolve()
            if rp not in seen:
                seen.add(rp)
                deps.append(rp)
    deps.sort()
    return deps


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _rel_tree(root: Path) -> dict[str, Path]:
    out: dict[str, Path] = {}
    root_res = root.resolve()
    for p in root_res.rglob("*"):
        if p.is_file():
            rel = p.relative_to(root_res).as_posix()
            out[rel] = p
    return out


def audit_includes(
    deps: list[Path],
    driver_path: Path | None = None,
    sut_dir: Path | None = None,
    shims_dir: Path | None = None,
    subsim_inc: Path | None = None,
) -> dict[str, Any]:
    """Audit compiled dependency graph for header shadowing and unused SUT."""
    sut_res = sut_dir.resolve() if sut_dir else None
    shims_res = shims_dir.resolve() if shims_dir else None
    subsim_res = subsim_inc.resolve() if subsim_inc else None

    sut_files: list[str] = []
    shim_files: list[str] = []
    subsim_files: list[str] = []
    other_files: list[str] = []

    for d in deps:
        if sut_res and _is_within(d, sut_res):
            sut_files.append(str(d))
        elif shims_res and _is_within(d, shims_res):
            shim_files.append(str(d))
        elif subsim_res and _is_within(d, subsim_res):
            subsim_files.append(str(d))
        else:
            other_files.append(str(d))

    errors: list[str] = []
    shadowed_headers: list[dict[str, str]] = []

    # Rule 1: Reject any header path collision between --shims and --sut.
    if sut_res and shims_res:
        sut_tree = _rel_tree(sut_res)
        shim_tree = _rel_tree(shims_res)
        for rel in sorted(set(sut_tree.keys()) & set(shim_tree.keys())):
            shadowed_headers.append(
                {
                    "relative_path": rel,
                    "sut_path": str(sut_tree[rel]),
                    "shim_path": str(shim_tree[rel]),
                }
            )
        if shadowed_headers:
            errors.append(
                f"header_shadowing: {len(shadowed_headers)} path(s) in --shims shadow real files in --sut"
            )

    # Rule 2: If --sut was provided, at least one real file inside --sut must be compiled/included.
    if sut_res and not sut_files:
        errors.append(
            f"sut_not_included: --sut ({sut_res}) was provided but 0 files under it appeared in compiler dependencies"
        )

    digests: dict[str, str] = {}
    if driver_path and driver_path.exists():
        digests[str(driver_path.resolve())] = _sha256_file(driver_path.resolve())
    for p_str in sut_files + shim_files:
        p = Path(p_str)
        if p.exists():
            digests[p_str] = _sha256_file(p)

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "shadowed_headers": shadowed_headers,
        "sut_dir": str(sut_res) if sut_res else None,
        "shims_dir": str(shims_res) if shims_res else None,
        "sut_files": sut_files,
        "shim_files": shim_files,
        "subsim_files": subsim_files,
        "other_file_count": len(other_files),
        "input_digests": digests,
    }


def _find_subsim_include(explicit: str | None) -> Path:
    if explicit:
        p = Path(explicit).resolve()
        if not (p / "subsim" / "subsim.hpp").exists():
            raise FileNotFoundError(f"subsim/subsim.hpp not found under {p}")
        return p
    here = Path(__file__).resolve()
    candidates = [
        here.parent.parent / "include",
        here.parent / "include",
        Path.cwd() / "include",
    ]
    for c in candidates:
        if (c / "subsim" / "subsim.hpp").exists():
            return c.resolve()
    raise FileNotFoundError(
        "could not locate subsim/subsim.hpp (pass --subsim-include <DIR>)"
    )


def _run_compile_and_exec(
    *,
    work_dir: Path,
    driver: Path,
    sut: Path | None,
    shims: Path | None,
    subsim_inc: Path,
    includes: list[Path],
    extra_srcs: list[Path],
    cxx: str,
    asan: bool,
    require_faults: bool,
    suite_args: list[str],
) -> tuple[int, dict[str, Any]]:
    work_dir.mkdir(parents=True, exist_ok=True)
    dep_path = work_dir / "driver.d"
    bin_path = work_dir / "sim_driver"
    audit_path = work_dir / "include_audit.json"
    receipt_path = work_dir / "receipt.json"
    bundle_path = work_dir / "failure_bundle.json"

    for stale in (dep_path, receipt_path, bundle_path):
        if stale.exists():
            stale.unlink()

    cmd = [
        cxx,
        "-std=c++17",
        "-O1",
        "-g",
        "-Wall",
        "-Wextra",
        "-MMD",
        "-MF",
        str(dep_path),
        "-I",
        str(subsim_inc),
    ]
    if sut:
        cmd.extend(["-I", str(sut)])
    if shims:
        cmd.extend(["-I", str(shims)])
    for inc in includes:
        cmd.extend(["-I", str(inc)])
    if asan:
        cmd.extend(["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined"])

    cmd.append(str(driver))
    for s in extra_srcs:
        cmd.append(str(s))
    cmd.extend(["-o", str(bin_path)])

    comp = subprocess.run(cmd, check=False, capture_output=True, text=True)
    if comp.returncode != 0:
        return 2, {
            "status": "compile_error",
            "compile_cmd": cmd,
            "returncode": comp.returncode,
            "stdout": comp.stdout,
            "stderr": comp.stderr,
        }

    deps = parse_depfile(dep_path) if dep_path.exists() else []
    audit = audit_includes(
        deps,
        driver_path=driver,
        sut_dir=sut,
        shims_dir=shims,
        subsim_inc=subsim_inc,
    )
    audit_path.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")

    if not audit["ok"]:
        return 4, {
            "status": "audit_rejected",
            "audit": audit,
            "audit_path": str(audit_path),
        }

    run_cmd = [
        str(bin_path),
        "--receipt",
        str(receipt_path),
        "--bundle-out",
        str(bundle_path),
        *suite_args,
    ]
    env = os.environ.copy()
    if asan:
        default_asan = (
            "detect_leaks=1:abort_on_error=1"
            if sys.platform.startswith("linux")
            else "abort_on_error=1"
        )
        env.setdefault("ASAN_OPTIONS", default_asan)
        env.setdefault("UBSAN_OPTIONS", "print_stacktrace=1:halt_on_error=1")

    proc = subprocess.run(run_cmd, check=False, capture_output=True, text=True, env=env)
    receipt: dict[str, Any] | None = None
    if receipt_path.exists():
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))

    # Enrich failure bundle with build metadata & input SHA-256 digests for verified replay.
    bundle_enriched: dict[str, Any] | None = None
    if bundle_path.exists():
        bundle_enriched = json.loads(bundle_path.read_text(encoding="utf-8"))
        bundle_enriched["driver"] = str(driver.resolve())
        bundle_enriched["sut"] = str(sut.resolve()) if sut else None
        bundle_enriched["shims"] = str(shims.resolve()) if shims else None
        bundle_enriched["subsim_include"] = str(subsim_inc.resolve())
        bundle_enriched["includes"] = [str(p.resolve()) for p in includes]
        bundle_enriched["extra_srcs"] = [str(p.resolve()) for p in extra_srcs]
        bundle_enriched["cxx"] = cxx
        bundle_enriched["asan"] = asan
        bundle_enriched["input_digests"] = audit["input_digests"]
        bundle_path.write_text(
            json.dumps(bundle_enriched, indent=2) + "\n", encoding="utf-8"
        )

    # Anti-false-green checks when driver returned 0.
    gate_errors: list[str] = []
    if proc.returncode == 0:
        if receipt is None:
            gate_errors.append("missing receipt.json despite exit code 0")
        else:
            if receipt.get("executed_seeds", 0) <= 0:
                gate_errors.append("executed_seeds == 0")
            if receipt.get("sut_calls", 0) <= 0:
                gate_errors.append("sut_calls == 0")
            if receipt.get("oracle_checks", 0) <= 0:
                gate_errors.append("oracle_checks == 0")
            if receipt.get("anti_false_green_error"):
                gate_errors.append(str(receipt["anti_false_green_error"]))
            if require_faults and receipt.get("total_faults", 0) <= 0:
                gate_errors.append(
                    "no_faults_injected: --require-faults set but total_faults == 0"
                )

    if proc.returncode != 0:
        status = "failed"
        rc = proc.returncode
    elif gate_errors:
        status = "false_green_rejected"
        rc = 3
    else:
        status = "passed"
        rc = 0

    return rc, {
        "status": status,
        "returncode": proc.returncode,
        "asan": asan,
        "gate_errors": gate_errors,
        "audit": audit,
        "receipt": receipt,
        "bundle_path": str(bundle_path) if bundle_enriched else None,
        "receipt_path": str(receipt_path) if receipt else None,
        "audit_path": str(audit_path),
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }


def cmd_run(args: argparse.Namespace) -> int:
    suite_args = list(args.suite_args)
    if suite_args and suite_args[0] == "--":
        suite_args = suite_args[1:]

    subsim_inc = _find_subsim_include(args.subsim_include)
    rc, result = _run_compile_and_exec(
        work_dir=Path(args.work).resolve(),
        driver=Path(args.driver).resolve(),
        sut=Path(args.sut).resolve() if args.sut else None,
        shims=Path(args.shims).resolve() if args.shims else None,
        subsim_inc=subsim_inc,
        includes=[Path(p).resolve() for p in args.include],
        extra_srcs=[Path(p).resolve() for p in args.extra_src],
        cxx=args.cxx,
        asan=args.asan,
        require_faults=args.require_faults,
        suite_args=suite_args,
    )
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        status = result["status"]
        if status == "passed":
            rec = result["receipt"]
            print(
                f"subsim run: PASSED seeds={rec['executed_seeds']} "
                f"sut_calls={rec['sut_calls']} oracle_checks={rec['oracle_checks']} "
                f"faults={rec['total_faults']}/{rec['total_fault_checks']} "
                f"asan={result['asan']}"
            )
        elif status == "failed":
            rec = result.get("receipt") or {}
            print(
                f"subsim run: FAILED seed={rec.get('first_failing_seed')} "
                f"reason={rec.get('failure_reason')} bundle={result.get('bundle_path')}",
                file=sys.stderr,
            )
            if result.get("stderr"):
                print(result["stderr"].rstrip(), file=sys.stderr)
        elif status == "audit_rejected":
            print("subsim run: AUDIT REJECTED:", "; ".join(result["audit"]["errors"]), file=sys.stderr)
        elif status == "false_green_rejected":
            print("subsim run: FALSE-GREEN REJECTED:", "; ".join(result["gate_errors"]), file=sys.stderr)
        else:
            print("subsim run: COMPILE ERROR:", file=sys.stderr)
            print(result.get("stderr", ""), file=sys.stderr)
    return rc


def cmd_replay(args: argparse.Namespace) -> int:
    bundle_path = Path(args.bundle).resolve()
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))

    # Verify input file SHA-256 digests.
    drifted: list[dict[str, str]] = []
    for path_str, expected_sha in (bundle.get("input_digests") or {}).items():
        p = Path(path_str)
        if not p.exists():
            drifted.append({"path": path_str, "reason": "missing"})
        else:
            actual = _sha256_file(p)
            if actual != expected_sha:
                drifted.append(
                    {"path": path_str, "reason": "modified", "expected": expected_sha, "actual": actual}
                )

    seed = bundle["seed"]
    fault_rate = bundle.get("fault_rate", 0.05)
    driver = Path(args.driver).resolve() if args.driver else Path(bundle["driver"]).resolve()
    sut = Path(args.sut).resolve() if args.sut else (Path(bundle["sut"]).resolve() if bundle.get("sut") else None)
    shims = Path(args.shims).resolve() if args.shims else (Path(bundle["shims"]).resolve() if bundle.get("shims") else None)
    subsim_inc = _find_subsim_include(args.subsim_include or bundle.get("subsim_include"))
    includes = [Path(p) for p in bundle.get("includes", [])]
    extra_srcs = [Path(p) for p in bundle.get("extra_srcs", [])]
    cxx = bundle.get("cxx", "g++")
    asan = bool(args.asan or bundle.get("asan", False))

    __rc, result = _run_compile_and_exec(
        work_dir=Path(args.work).resolve(),
        driver=driver,
        sut=sut,
        shims=shims,
        subsim_inc=subsim_inc,
        includes=includes,
        extra_srcs=extra_srcs,
        cxx=cxx,
        asan=asan,
        require_faults=False,
        suite_args=["--seed", str(seed), "--fault-rate", str(fault_rate)],
    )

    replay_digests = (result.get("audit") or {}).get("input_digests") or {}
    orig_digests = bundle.get("input_digests") or {}
    if replay_digests and replay_digests != orig_digests:
        for k, v in replay_digests.items():
            if orig_digests.get(k) != v:
                drifted.append({"path": k, "reason": "input_set_or_override_changed"})

    reproduced = result["status"] == "failed"
    if reproduced and not drifted:
        verdict = "REPRODUCED_VERIFIED"
        exit_code = 0
    elif reproduced and drifted:
        verdict = "REPRODUCED_DRIFTED_INPUTS"
        exit_code = 0
    elif not reproduced and drifted:
        verdict = "NOT_REPRODUCED_AFTER_CHANGE"
        exit_code = 0
    else:
        verdict = "NOT_REPRODUCED_NONDETERMINISTIC"
        exit_code = 2

    payload = {
        "verdict": verdict,
        "seed": seed,
        "fault_rate": fault_rate,
        "original_trace_hash": bundle.get("trace_hash"),
        "replay_trace_hash": (result.get("receipt") or {}).get("failure_trace_hash"),
        "drifted_inputs": drifted,
        "run_result": result,
    }
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print(
            f"subsim replay: {verdict} seed={seed} drifted_inputs={len(drifted)} "
            f"orig_hash={payload['original_trace_hash']} replay_hash={payload['replay_trace_hash']}"
        )
    return exit_code


def cmd_audit(args: argparse.Namespace) -> int:
    deps = parse_depfile(Path(args.depfile).resolve())
    audit = audit_includes(
        deps,
        sut_dir=Path(args.sut).resolve() if args.sut else None,
        shims_dir=Path(args.shims).resolve() if args.shims else None,
    )
    if args.json:
        print(json.dumps(audit, indent=2))
    else:
        print(f"subsim audit: ok={audit['ok']} sut_files={len(audit['sut_files'])} shim_files={len(audit['shim_files'])}")
        for err in audit["errors"]:
            print(f"  ERROR: {err}", file=sys.stderr)
    return 0 if audit["ok"] else 4


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="subsim",
        description="Clean-room C++17 submodule DST runner, anti-shadowing build auditor, and deterministic replayer.",
    )
    p.add_argument("-V", "--version", action="version", version=f"subsim {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run", help="Compile (-MMD), audit headers, run DST suite, and enforce anti-false-green receipt.")
    p_run.add_argument("--work", required=True, help="Build & receipt work directory")
    p_run.add_argument("--driver", required=True, help="C++17 DST driver source file")
    p_run.add_argument("--sut", help="Directory containing real System-Under-Test headers/sources")
    p_run.add_argument("--shims", help="Directory containing isolated stub/shim headers (must not shadow --sut)")
    p_run.add_argument("--subsim-include", help="Path to directory containing subsim/subsim.hpp")
    p_run.add_argument("--include", action="append", default=[], help="Extra -I include directory")
    p_run.add_argument("--extra-src", action="append", default=[], help="Extra C++ source file to link")
    p_run.add_argument("--cxx", default="g++", help="C++17 compiler (default: g++)")
    p_run.add_argument("--asan", action="store_true", help="Build with -fsanitize=address,undefined")
    p_run.add_argument("--require-faults", action="store_true", help="Reject passing run if total_faults == 0")
    p_run.add_argument("--json", action="store_true", help="Emit JSON output")
    p_run.add_argument("suite_args", nargs=argparse.REMAINDER, help="Arguments passed to the compiled driver after `--`")
    p_run.set_defaults(func=cmd_run)

    p_rep = sub.add_parser("replay", help="Verify input digests and deterministically replay a saved failure bundle.")
    p_rep.add_argument("--bundle", required=True, help="Path to failure_bundle.json")
    p_rep.add_argument("--work", required=True, help="Work directory for replay build")
    p_rep.add_argument("--driver", help="Override driver path")
    p_rep.add_argument("--sut", help="Override SUT directory (e.g. to verify a fix)")
    p_rep.add_argument("--shims", help="Override shims directory")
    p_rep.add_argument("--subsim-include", help="Override subsim include directory")
    p_rep.add_argument("--asan", action="store_true", help="Force ASan+UBSan on replay")
    p_rep.add_argument("--json", action="store_true", help="Emit JSON output")
    p_rep.set_defaults(func=cmd_replay)

    p_aud = sub.add_parser("audit", help="Audit an existing GCC/Clang -MMD .d depfile for header shadowing.")
    p_aud.add_argument("--depfile", required=True, help="Path to .d depfile")
    p_aud.add_argument("--sut", help="SUT directory")
    p_aud.add_argument("--shims", help="Shims directory")
    p_aud.add_argument("--json", action="store_true", help="Emit JSON output")
    p_aud.set_defaults(func=cmd_audit)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))
