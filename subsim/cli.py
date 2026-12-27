from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

from . import __version__

COMPILABLE_SOURCE_EXTS = {".c", ".cc", ".cpp", ".cxx", ".c++"}

_KNOWN_SUBSIM_FLAGS = {
    "--work",
    "--driver",
    "--sut",
    "--sut-file",
    "--shims",
    "--subsim-include",
    "--include",
    "--extra-src",
    "--cxxflag",
    "--ldflag",
    "--cxx",
    "--asan",
    "--require-faults",
    "--require-reached",
    "--timeout",
    "--compile-timeout",
    "--json",
    "--bundle",
    "--depfile",
    "-h",
    "--help",
    "-V",
    "--version",
}


def _normalize_flag_argv(argv: list[str]) -> list[str]:
    """Allow space-separated `--cxxflag -D...` / `--ldflag -pthread` before `--`."""
    out: list[str] = []
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == "--":
            out.extend(argv[i:])
            break
        if tok in ("--cxxflag", "--ldflag") and i + 1 < len(argv):
            nxt = argv[i + 1]
            if (
                nxt.startswith("-")
                and nxt != "--"
                and nxt.split("=", 1)[0] not in _KNOWN_SUBSIM_FLAGS
            ):
                out.append(f"{tok}={nxt}")
                i += 2
                continue
        out.append(tok)
        i += 1
    return out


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
    joined = raw.replace("\\\n", " ")
    if ":" in joined:
        _, rhs = joined.split(":", 1)
    else:
        rhs = joined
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


def merge_depfiles(dep_paths: list[Path]) -> list[Path]:
    """Parse and union multiple GCC/Clang -MMD depfiles into sorted resolved paths."""
    seen: set[Path] = set()
    out: list[Path] = []
    for dp in dep_paths:
        if not dp.exists():
            continue
        for p in parse_depfile(dp):
            if p not in seen:
                seen.add(p)
                out.append(p)
    out.sort()
    return out


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _iter_files(root: Path) -> list[Path]:
    root_res = root.resolve()
    return sorted(p for p in root_res.rglob("*") if p.is_file())


def audit_includes(
    deps: list[Path],
    driver_path: Path | None = None,
    sut_dir: Path | None = None,
    sut_files_explicit: list[Path] | None = None,
    shims_dir: Path | None = None,
    subsim_inc: Path | None = None,
    includes: list[Path] | None = None,
    extra_srcs: list[Path] | None = None,
) -> dict[str, Any]:
    """Audit compiled dependency graph for header shadowing and unused SUT."""
    sut_res = sut_dir.resolve() if sut_dir else None
    sut_explicit_res = [p.resolve() for p in (sut_files_explicit or [])]
    sut_explicit_set = set(sut_explicit_res)
    shims_res = shims_dir.resolve() if shims_dir else None
    subsim_res = subsim_inc.resolve() if subsim_inc else None
    inc_res = [p.resolve() for p in (includes or [])]

    # Ensure driver + extra_srcs are always classified and digest-sealed even if omitted from depfiles.
    all_paths: list[Path] = []
    seen_paths: set[Path] = set()
    for p in deps:
        rp = p.resolve()
        if rp not in seen_paths:
            seen_paths.add(rp)
            all_paths.append(rp)
    for src in ([driver_path] if driver_path else []) + list(extra_srcs or []):
        if src and src.exists():
            rp = src.resolve()
            if rp not in seen_paths:
                seen_paths.add(rp)
                all_paths.append(rp)
    all_paths.sort()

    sut_files: list[str] = []
    shim_files: list[str] = []
    subsim_files: list[str] = []
    other_files: list[str] = []

    for d in all_paths:
        if d in sut_explicit_set or (sut_res and _is_within(d, sut_res)):
            sut_files.append(str(d))
        elif shims_res and _is_within(d, shims_res):
            shim_files.append(str(d))
        elif subsim_res and _is_within(d, subsim_res):
            subsim_files.append(str(d))
        else:
            other_files.append(str(d))

    errors: list[str] = []
    shadowed_headers: list[dict[str, str]] = []
    seen_collisions: set[tuple[str, str]] = set()

    # Rule 1: Reject any file path collision between --shims and --sut,
    # both directly under --sut and via any --include root containing --sut
    # (e.g. --include repo/src --sut repo/src/pkg catching shims/pkg/foo.h).
    # Iterating shims keeps this O(|shims|) even on large monorepo --sut trees.
    if sut_res and shims_res:
        sut_prefixes: list[str] = []
        for inc in inc_res:
            try:
                rel_sut = sut_res.relative_to(inc).as_posix()
                if rel_sut and rel_sut != ".":
                    sut_prefixes.append(rel_sut + "/")
            except ValueError:
                continue

        for sp in _iter_files(shims_res):
            rel = sp.relative_to(shims_res).as_posix()
            candidates: list[tuple[str, Path]] = []
            direct = sut_res / rel
            if direct.is_file():
                candidates.append((rel, direct.resolve()))
            for pref in sut_prefixes:
                if rel.startswith(pref):
                    inner_rel = rel[len(pref):]
                    nested = sut_res / inner_rel
                    if nested.is_file():
                        candidates.append((rel, nested.resolve()))
            for match_rel, sut_match in candidates:
                key = (str(sp), str(sut_match))
                if key not in seen_collisions:
                    seen_collisions.add(key)
                    shadowed_headers.append(
                        {
                            "relative_path": match_rel,
                            "sut_path": str(sut_match),
                            "shim_path": str(sp),
                        }
                    )
        if shadowed_headers:
            errors.append(
                f"header_shadowing: {len(shadowed_headers)} path(s) in --shims shadow real files in --sut"
            )

    # Rule 1b: Explicit --sut-file anti-shadowing check against --shims (by basename and --include-relative path).
    if sut_explicit_res and shims_res:
        shim_list = _iter_files(shims_res)
        for sf in sut_explicit_res:
            sf_rels: set[str] = {sf.name}
            for inc in inc_res:
                try:
                    sf_rels.add(sf.relative_to(inc).as_posix())
                except ValueError:
                    continue
            if sut_res:
                try:
                    sf_rels.add(sf.relative_to(sut_res).as_posix())
                except ValueError:
                    pass
            for sp in shim_list:
                srel = sp.relative_to(shims_res).as_posix()
                if srel in sf_rels or (srel == sf.name and sf.parent in inc_res):
                    key = (str(sp), str(sf))
                    if key not in seen_collisions:
                        seen_collisions.add(key)
                        shadowed_headers.append(
                            {"relative_path": srel, "sut_path": str(sf), "shim_path": str(sp)}
                        )
        if shadowed_headers and not any(e.startswith("header_shadowing:") for e in errors):
            errors.append(
                f"header_shadowing: {len(shadowed_headers)} path(s) in --shims shadow real files in --sut/--sut-file"
            )

    # Rule 2: If --sut or --sut-file was provided, real files must appear in compiler dependencies.
    if sut_res and not sut_files:
        errors.append(
            f"sut_not_included: --sut ({sut_res}) was provided but 0 files under it appeared in compiler dependencies"
        )
    all_path_set = set(all_paths)
    for sf in sut_explicit_res:
        if sf not in all_path_set:
            errors.append(
                f"sut_file_not_included: --sut-file ({sf}) did not appear in compiler dependencies"
            )

    digests: dict[str, str] = {}
    digest_paths: list[str] = []
    if driver_path and driver_path.exists():
        digest_paths.append(str(driver_path.resolve()))
    for s in extra_srcs or []:
        if s.exists():
            digest_paths.append(str(s.resolve()))
    digest_paths.extend(sut_files)
    digest_paths.extend(shim_files)
    for p_str in sorted(set(digest_paths)):
        p = Path(p_str)
        if p.exists():
            digests[p_str] = _sha256_file(p)

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "shadowed_headers": shadowed_headers,
        "sut_dir": str(sut_res) if sut_res else None,
        "sut_files_explicit": [str(p) for p in sut_explicit_res],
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



def _extract_extra_suite_args(suite_args: list[str]) -> list[str]:
    """Keep custom driver flags after `--` except runner-controlled seed/output flags."""
    skip_with_val = {"--seed", "--seeds", "--start-seed", "--fault-rate", "--receipt", "--bundle-out"}
    extra: list[str] = []
    i = 0
    while i < len(suite_args):
        tok = suite_args[i]
        if tok in skip_with_val:
            i += 2
            continue
        if any(tok.startswith(f"{flag}=") for flag in skip_with_val):
            i += 1
            continue
        extra.append(tok)
        i += 1
    return extra


def _run_with_timeout(cmd: list[str], timeout_s: float, env: dict[str, str] | None = None) -> tuple[bool, int, str, str]:
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env,
        start_new_session=True,
    )
    try:
        out, err = proc.communicate(timeout=timeout_s)
        return False, proc.returncode, out, err
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        out, err = proc.communicate()
        return True, -9, out or "", err or ""


def _run_compile_and_exec(
    *,
    work_dir: Path,
    driver: Path,
    sut: Path | None,
    sut_files_explicit: list[Path],
    shims: Path | None,
    subsim_inc: Path,
    includes: list[Path],
    extra_srcs: list[Path],
    cxxflags: list[str],
    ldflags: list[str],
    cxx: str,
    asan: bool,
    require_faults: bool,
    require_reached: list[str],
    timeout_s: float,
    compile_timeout_s: float,
    suite_args: list[str],
) -> tuple[int, dict[str, Any]]:
    work_dir.mkdir(parents=True, exist_ok=True)
    bin_path = work_dir / "sim_driver"
    audit_path = work_dir / "include_audit.json"
    receipt_path = work_dir / "receipt.json"
    bundle_path = work_dir / "failure_bundle.json"

    for stale in (receipt_path, bundle_path):
        if stale.exists():
            stale.unlink()
    for stale_tu in list(work_dir.glob("tu_*.d")) + list(work_dir.glob("tu_*.o")):
        stale_tu.unlink()

    base_flags = [
        "-std=c++17",
        "-O1",
        "-g",
        "-Wall",
        "-Wextra",
        "-I",
        str(subsim_inc),
    ]
    if sut:
        base_flags.extend(["-I", str(sut)])
    if shims:
        base_flags.extend(["-I", str(shims)])
    for inc in includes:
        base_flags.extend(["-I", str(inc)])
    if asan:
        base_flags.extend(["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined"])
    base_flags.extend(cxxflags)

    # Compile each translation unit separately so -MMD emits complete deps for every TU.
    # Auto-include compilable --sut-file entries (deduplicated) so callers do not have to repeat them in --extra-src.
    compile_sources: list[Path] = []
    seen_src: set[Path] = set()
    for cand in [driver, *extra_srcs, *(sf for sf in sut_files_explicit if sf.suffix.lower() in COMPILABLE_SOURCE_EXTS)]:
        rcand = cand.resolve()
        if rcand not in seen_src:
            seen_src.add(rcand)
            compile_sources.append(rcand)

    obj_paths: list[Path] = []
    dep_paths: list[Path] = []
    compile_cmds: list[list[str]] = []

    for idx, src in enumerate(compile_sources):
        obj_path = work_dir / f"tu_{idx}.o"
        dep_path = work_dir / f"tu_{idx}.d"
        obj_paths.append(obj_path)
        dep_paths.append(dep_path)
        cmd = [
            cxx,
            *base_flags,
            "-MMD",
            "-MF",
            str(dep_path),
            "-c",
            str(src),
            "-o",
            str(obj_path),
        ]
        compile_cmds.append(cmd)
        timed_out, comp_rc, comp_out, comp_err = _run_with_timeout(cmd, compile_timeout_s)
        if timed_out:
            return 2, {
                "status": "compile_timeout",
                "timeout_seconds": compile_timeout_s,
                "compile_cmd": cmd,
                "compile_cmds": compile_cmds,
                "returncode": comp_rc,
                "stdout": comp_out,
                "stderr": comp_err,
            }
        if comp_rc != 0:
            return 2, {
                "status": "compile_error",
                "compile_cmd": cmd,
                "compile_cmds": compile_cmds,
                "returncode": comp_rc,
                "stdout": comp_out,
                "stderr": comp_err,
            }

    link_cmd = [cxx]
    if asan:
        link_cmd.extend(["-fsanitize=address,undefined", "-fno-sanitize-recover=undefined"])
    link_cmd.extend(str(o) for o in obj_paths)
    link_cmd.extend(ldflags)
    link_cmd.extend(["-o", str(bin_path)])
    compile_cmds.append(link_cmd)
    l_timed_out, l_rc, l_out, l_err = _run_with_timeout(link_cmd, compile_timeout_s)
    if l_timed_out:
        return 2, {
            "status": "compile_timeout",
            "timeout_seconds": compile_timeout_s,
            "compile_cmd": link_cmd,
            "compile_cmds": compile_cmds,
            "returncode": l_rc,
            "stdout": l_out,
            "stderr": l_err,
        }
    if l_rc != 0:
        return 2, {
            "status": "compile_error",
            "compile_cmd": link_cmd,
            "compile_cmds": compile_cmds,
            "returncode": l_rc,
            "stdout": l_out,
            "stderr": l_err,
        }

    deps = merge_depfiles(dep_paths)
    audit = audit_includes(
        deps,
        driver_path=driver,
        sut_dir=sut,
        sut_files_explicit=sut_files_explicit,
        shims_dir=shims,
        subsim_inc=subsim_inc,
        includes=includes,
        extra_srcs=compile_sources[1:],
    )
    audit_path.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")

    if not audit["ok"]:
        return 4, {
            "status": "audit_rejected",
            "audit": audit,
            "audit_path": str(audit_path),
        }

    req_flags: list[str] = []
    for tag in require_reached:
        req_flags.extend(["--require-reached", tag])
    run_cmd = [
        str(bin_path),
        "--receipt",
        str(receipt_path),
        "--bundle-out",
        str(bundle_path),
        *req_flags,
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

    run_timed_out, run_rc, run_out, run_err = _run_with_timeout(run_cmd, timeout_s, env=env)
    receipt: dict[str, Any] | None = None
    if receipt_path.exists():
        try:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            receipt = None
    if run_timed_out:
        return 5, {
            "status": "timeout",
            "returncode": run_rc,
            "timeout_seconds": timeout_s,
            "asan": asan,
            "gate_errors": [f"driver timed out after {timeout_s:.2f}s"],
            "audit": audit,
            "receipt": receipt,
            "bundle_path": None,
            "receipt_path": str(receipt_path) if receipt else None,
            "audit_path": str(audit_path),
            "stdout": run_out,
            "stderr": run_err,
        }

    # Enrich failure bundle with build metadata & input SHA-256 digests for verified replay.
    bundle_enriched: dict[str, Any] | None = None
    if bundle_path.exists():
        bundle_enriched = json.loads(bundle_path.read_text(encoding="utf-8"))
        bundle_enriched["driver"] = str(driver.resolve())
        bundle_enriched["sut"] = str(sut.resolve()) if sut else None
        bundle_enriched["sut_files_explicit"] = [str(p.resolve()) for p in sut_files_explicit]
        bundle_enriched["require_reached"] = list(require_reached)
        bundle_enriched["extra_suite_args"] = _extract_extra_suite_args(suite_args)
        bundle_enriched["shims"] = str(shims.resolve()) if shims else None
        bundle_enriched["subsim_include"] = str(subsim_inc.resolve())
        bundle_enriched["includes"] = [str(p.resolve()) for p in includes]
        bundle_enriched["extra_srcs"] = [str(p.resolve()) for p in extra_srcs]
        bundle_enriched["cxxflags"] = list(cxxflags)
        bundle_enriched["ldflags"] = list(ldflags)
        bundle_enriched["cxx"] = cxx
        bundle_enriched["asan"] = asan
        bundle_enriched["input_digests"] = audit["input_digests"]
        bundle_path.write_text(
            json.dumps(bundle_enriched, indent=2) + "\n", encoding="utf-8"
        )

    # Anti-false-green checks when driver returned 0.
    gate_errors: list[str] = []
    if run_rc == 0:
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
            reached = receipt.get("reached_tags") or {}
            miss_tags = list(receipt.get("missing_required_tags") or [])
            for tag in require_reached:
                if reached.get(tag, 0) <= 0 and tag not in miss_tags:
                    miss_tags.append(tag)
            if miss_tags:
                gate_errors.append(
                    "missing_required_tags: " + ", ".join(miss_tags)
                )

    if run_rc == 3 and receipt and receipt.get("anti_false_green_error"):
        gate_errors.append(str(receipt["anti_false_green_error"]))
        status = "false_green_rejected"
        rc = 3
    elif run_rc != 0:
        status = "failed"
        rc = run_rc
    elif gate_errors:
        status = "false_green_rejected"
        rc = 3
    else:
        status = "passed"
        rc = 0

    return rc, {
        "status": status,
        "returncode": run_rc,
        "asan": asan,
        "gate_errors": gate_errors,
        "audit": audit,
        "receipt": receipt,
        "bundle_path": str(bundle_path) if bundle_enriched else None,
        "receipt_path": str(receipt_path) if receipt else None,
        "audit_path": str(audit_path),
        "stdout": run_out,
        "stderr": run_err,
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
        sut_files_explicit=[Path(p).resolve() for p in args.sut_file],
        shims=Path(args.shims).resolve() if args.shims else None,
        subsim_inc=subsim_inc,
        includes=[Path(p).resolve() for p in args.include],
        extra_srcs=[Path(p).resolve() for p in args.extra_src],
        cxxflags=list(args.cxxflag),
        ldflags=list(args.ldflag),
        cxx=args.cxx,
        asan=args.asan,
        require_faults=args.require_faults,
        require_reached=list(args.require_reached),
        timeout_s=float(args.timeout),
        compile_timeout_s=float(args.compile_timeout),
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
        elif status == "timeout":
            print(f"subsim run: TIMEOUT after {result.get('timeout_seconds')}s", file=sys.stderr)
        elif status == "compile_timeout":
            print(f"subsim run: COMPILE TIMEOUT after {result.get('timeout_seconds')}s", file=sys.stderr)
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
    sut_files_explicit = (
        [Path(p).resolve() for p in args.sut_file]
        if args.sut_file
        else [Path(p).resolve() for p in bundle.get("sut_files_explicit", [])]
    )
    shims = Path(args.shims).resolve() if args.shims else (Path(bundle["shims"]).resolve() if bundle.get("shims") else None)
    subsim_inc = _find_subsim_include(args.subsim_include or bundle.get("subsim_include"))
    includes = [Path(p) for p in bundle.get("includes", [])]
    extra_srcs = [Path(p) for p in bundle.get("extra_srcs", [])]
    cxxflags = list(bundle.get("cxxflags", []))
    ldflags = list(bundle.get("ldflags", []))
    cxx = bundle.get("cxx", "g++")
    asan = bool(args.asan or bundle.get("asan", False))

    __rc, result = _run_compile_and_exec(
        work_dir=Path(args.work).resolve(),
        driver=driver,
        sut=sut,
        sut_files_explicit=sut_files_explicit,
        shims=shims,
        subsim_inc=subsim_inc,
        includes=includes,
        extra_srcs=extra_srcs,
        cxxflags=cxxflags,
        ldflags=ldflags,
        cxx=cxx,
        asan=asan,
        require_faults=False,
        require_reached=[],
        timeout_s=float(args.timeout),
        compile_timeout_s=float(args.compile_timeout),
        suite_args=["--seed", str(seed), "--fault-rate", str(fault_rate), *list(bundle.get("extra_suite_args") or [])],
    )

    replay_digests = (result.get("audit") or {}).get("input_digests") or {}
    orig_digests = bundle.get("input_digests") or {}
    if replay_digests and replay_digests != orig_digests:
        for k, v in replay_digests.items():
            if orig_digests.get(k) != v:
                drifted.append({"path": k, "reason": "input_set_or_override_changed"})

    orig_trace_hash = bundle.get("trace_hash")
    replay_trace_hash = (result.get("receipt") or {}).get("failure_trace_hash")
    trace_diverged = bool(orig_trace_hash and replay_trace_hash and orig_trace_hash != replay_trace_hash)

    reproduced = result["status"] == "failed"
    if reproduced and not drifted and trace_diverged:
        verdict = "REPRODUCED_TRACE_DIVERGED"
        exit_code = 2
    elif reproduced and not drifted:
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
        sut_files_explicit=[Path(p).resolve() for p in args.sut_file],
        shims_dir=Path(args.shims).resolve() if args.shims else None,
        includes=[Path(p).resolve() for p in args.include],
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
    p_run.add_argument("--sut-file", action="append", default=[], help="Explicit real SUT file path (repeatable; useful for flat monorepo dirs)")
    p_run.add_argument("--shims", help="Directory containing isolated stub/shim headers (must not shadow --sut)")
    p_run.add_argument("--subsim-include", help="Path to directory containing subsim/subsim.hpp")
    p_run.add_argument("--include", action="append", default=[], help="Extra -I include directory")
    p_run.add_argument("--extra-src", action="append", default=[], help="Extra C++ source file to link")
    p_run.add_argument("--cxxflag", action="append", default=[], help="Extra compiler flag (repeatable)")
    p_run.add_argument("--ldflag", action="append", default=[], help="Extra linker flag (repeatable)")
    p_run.add_argument("--cxx", default="g++", help="C++17 compiler (default: g++)")
    p_run.add_argument("--asan", action="store_true", help="Build with -fsanitize=address,undefined")
    p_run.add_argument("--require-faults", action="store_true", help="Reject passing run if total_faults == 0")
    p_run.add_argument("--require-reached", action="append", default=[], help="Reject passing run unless tag is reached (repeatable)")
    p_run.add_argument("--timeout", type=float, default=120.0, help="Driver wall-clock timeout in seconds (default: 120)")
    p_run.add_argument("--compile-timeout", type=float, default=120.0, help="Per-TU compile/link timeout in seconds (default: 120)")
    p_run.add_argument("--json", action="store_true", help="Emit JSON output")
    p_run.add_argument("suite_args", nargs=argparse.REMAINDER, help="Arguments passed to the compiled driver after `--`")
    p_run.set_defaults(func=cmd_run)

    p_rep = sub.add_parser("replay", help="Verify input digests and deterministically replay a saved failure bundle.")
    p_rep.add_argument("--bundle", required=True, help="Path to failure_bundle.json")
    p_rep.add_argument("--work", required=True, help="Work directory for replay build")
    p_rep.add_argument("--driver", help="Override driver path")
    p_rep.add_argument("--sut", help="Override SUT directory (e.g. to verify a fix)")
    p_rep.add_argument("--sut-file", action="append", default=[], help="Override explicit SUT file path(s)")
    p_rep.add_argument("--timeout", type=float, default=120.0, help="Driver wall-clock timeout in seconds")
    p_rep.add_argument("--compile-timeout", type=float, default=120.0, help="Per-TU compile/link timeout in seconds")
    p_rep.add_argument("--shims", help="Override shims directory")
    p_rep.add_argument("--subsim-include", help="Override subsim include directory")
    p_rep.add_argument("--asan", action="store_true", help="Force ASan+UBSan on replay")
    p_rep.add_argument("--json", action="store_true", help="Emit JSON output")
    p_rep.set_defaults(func=cmd_replay)

    p_aud = sub.add_parser("audit", help="Audit an existing GCC/Clang -MMD .d depfile for header shadowing.")
    p_aud.add_argument("--depfile", required=True, help="Path to .d depfile")
    p_aud.add_argument("--sut", help="SUT directory")
    p_aud.add_argument("--sut-file", action="append", default=[], help="Explicit SUT file path (repeatable)")
    p_aud.add_argument("--shims", help="Shims directory")
    p_aud.add_argument("--include", action="append", default=[], help="Extra -I root used when resolving nested --sut paths")
    p_aud.add_argument("--json", action="store_true", help="Emit JSON output")
    p_aud.set_defaults(func=cmd_audit)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(_normalize_flag_argv(raw_argv))
    return int(args.func(args))
