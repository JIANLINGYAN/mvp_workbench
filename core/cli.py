#!/usr/bin/env python3
"""Headless kernel CLI — the single IPC surface for the Tauri workbench.

Every command prints ONE JSON object::

    {"ok": true,  "data": {...}}
    {"ok": false, "errors": ["..."]}

Tauri spawns ``python -m core.cli <command> ...`` and reads stdout. No HTTP
server, no Node backend, no GUI dependency in the kernel.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from core import project as pm
from core.arch_check import check_generated, check_runtime
from core.ir.model import IRProject, load_widget_registry
from core.packager import export_bundle, export_portable

ROOT = Path(__file__).resolve().parents[1]


def _json_ok(data: Any) -> dict[str, Any]:
    return {"ok": True, "data": data}


def _json_err(*errors: str) -> dict[str, Any]:
    return {"ok": False, "errors": list(errors)}


def _run(argv: list[str], timeout: int = 900, stream: bool = False) -> dict[str, Any]:
    """Run a build script.

    With ``stream=True`` the child's output is echoed to OUR stderr line by
    line while it runs, so the caller (Studio / MCP) can show real progress
    instead of a silent 20-second wait. stdout stays reserved for the single
    JSON object this CLI prints.
    """
    if not stream:
        r = subprocess.run(argv, cwd=ROOT, capture_output=True, text=True,
                           errors="replace", timeout=timeout)
        return {
            "returncode": r.returncode,
            "stdout_tail": "\n".join((r.stdout or "").splitlines()[-25:]),
            "stderr_tail": "\n".join((r.stderr or "").splitlines()[-25:]),
        }

    proc = subprocess.Popen(
        argv, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    tail: list[str] = []
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.rstrip()
        tail.append(line)
        if len(tail) > 25:
            tail.pop(0)
        sys.stderr.write(line + "\n")
        sys.stderr.flush()
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise
    return {
        "returncode": proc.returncode,
        "stdout_tail": "\n".join(tail),
        "stderr_tail": "",
    }


def _build_script() -> list[str]:
    if os.name == "nt":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", str(ROOT / "scripts" / "build.ps1")]
    return ["bash", str(ROOT / "scripts" / "build.sh")]


# --------------------------------------------------------------------------
# Build freshness: skip the whole compile when nothing changed.
#
# Starting the simulator must not cost 20 seconds when the design and the
# generated C are untouched since the last build.
# --------------------------------------------------------------------------
_BUILD_STAMP = ROOT / "engine" / "build" / ".mvp_build_stamp"


def _source_fingerprint(project: Any) -> str:
    import hashlib

    h = hashlib.sha256()
    h.update(project.name.encode("utf-8"))
    roots = [project.mvp_dir, project.ui_dir, ROOT / "engine" / "app" / "runtime"]
    for base in roots:
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            if not path.is_file() or path.suffix not in {".c", ".h"}:
                continue
            h.update(str(path.relative_to(base)).replace("\\", "/").encode())
            h.update(path.read_bytes())
    exe = ROOT / "engine" / "build" / "sim_sdl.exe"
    if not exe.is_file():
        exe = ROOT / "engine" / "build" / "sim_sdl"
    if exe.is_file():
        h.update(str(exe.stat().st_mtime_ns).encode())
    return h.hexdigest()


def _build_is_current(project: Any) -> bool:
    if not _BUILD_STAMP.is_file():
        return False
    try:
        wanted = _source_fingerprint(project)
        return _BUILD_STAMP.read_text(encoding="utf-8").strip() == wanted
    except OSError:
        return False


def _mark_build_current(project: Any) -> None:
    try:
        _BUILD_STAMP.parent.mkdir(parents=True, exist_ok=True)
        _BUILD_STAMP.write_text(_source_fingerprint(project), encoding="utf-8")
    except OSError:
        pass


def dispatch(args: argparse.Namespace) -> dict[str, Any]:
    cmd = args.cmd

    if cmd == "list":
        return _json_ok({"projects": pm.list_projects(), "active": pm.active()})

    if cmd == "import":
        p = pm.create(args.name, args.source, args.tool)
        gen = pm.generate(p)
        return _json_ok({"project": p.summary(), "generate": gen})

    if cmd == "ir":
        return _json_ok(pm.load(args.name).load_ir().to_dict())

    if cmd == "save-ir":
        raw = sys.stdin.read() if args.stdin else Path(args.file).read_text(encoding="utf-8")
        ir = IRProject.from_dict(json.loads(raw))
        errors = ir.validate()
        if errors:
            return _json_err(*errors)
        p = pm.load(args.name)
        p.save_ir(ir)
        data: dict[str, Any] = {"saved": str(p.ir_path)}
        if args.generate:
            data["generate"] = pm.generate(p)
        return _json_ok(data)

    if cmd == "inspect":
        return _json_ok(pm.load(args.name).summary())

    if cmd == "validate":
        ir = pm.load(args.name).load_ir()
        errors = ir.validate()
        return _json_ok({"valid": not errors, "errors": errors})

    if cmd == "layout":
        from core.layout import describe
        return _json_ok(describe(pm.load(args.name).load_ir()))

    if cmd == "generate":
        return _json_ok(pm.generate(pm.load(args.name), force_user=args.force_user))

    if cmd == "check":
        errors = check_runtime()
        if args.name:
            try:
                project = pm.load(args.name)
                errors += check_generated(project.mvp_dir, project.root / "user")
            except pm.ProjectError as exc:
                errors.append(str(exc))
        return _json_ok({"valid": not errors, "errors": errors})

    if cmd == "export":
        p = pm.load(args.name)
        pm.generate(p)
        out = Path(args.out).resolve() if args.out else ROOT / "dist"
        portable = bool(getattr(args, "portable", False))
        mode = getattr(args, "mode", None)
        if mode == "portable":
            portable = True
        elif mode == "full":
            portable = False
        if portable:
            return _json_ok(export_portable(p, out))
        return _json_ok(export_bundle(p, out))

    if cmd == "build":
        p = pm.load(args.name)
        pm.set_active(p.name)
        if args.if_stale and _build_is_current(p):
            return _json_ok({
                "returncode": 0,
                "skipped": True,
                "reason": "sources unchanged since the last build",
            })
        result = _run(_build_script(), stream=not args.quiet)
        if args.if_stale and result.get("returncode") == 0:
            _mark_build_current(p)
        return _json_ok(result)

    if cmd == "sim":
        p = pm.load(args.name)
        pm.set_active(p.name)
        exe = ROOT / "engine" / "build" / ("sim_sdl.exe" if args.mode == "sdl"
                                           else "sim_script.exe")
        if os.name != "nt":
            exe = exe.with_suffix("")
        if not exe.is_file():
            return _json_err(f"simulator not built: {exe}")
        work = ROOT / "engine" / "build"
        if args.mode == "sdl":
            proc = subprocess.Popen([str(exe)], cwd=work)
            return _json_ok({"started": True, "pid": proc.pid, "mode": "sdl"})
        return _json_ok(_run([str(exe)], timeout=args.timeout))

    if cmd == "widget-registry":
        return _json_ok(load_widget_registry())

    if cmd == "schema":
        return _json_ok(json.loads(
            (Path(__file__).parent / "ir" / "schema.json").read_text(encoding="utf-8")))

    return _json_err(f"unknown command: {cmd}")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="core.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("widget-registry")
    sub.add_parser("schema")

    imp = sub.add_parser("import")
    imp.add_argument("source")
    imp.add_argument("--name", required=True)
    imp.add_argument("--tool", default=None)

    for name in ("ir", "inspect", "validate"):
        sub.add_parser(name).add_argument("name")

    bld = sub.add_parser("build")
    bld.add_argument("name")
    bld.add_argument("--if-stale", action="store_true",
                     help="skip the compile when nothing changed")
    bld.add_argument("--quiet", action="store_true",
                     help="do not stream the build output to stderr")

    sav = sub.add_parser("save-ir")
    sav.add_argument("name")
    sav.add_argument("--file", default=None)
    sav.add_argument("--stdin", action="store_true")
    sav.add_argument("--generate", action="store_true")

    gen = sub.add_parser("generate")
    gen.add_argument("name")
    gen.add_argument("--force-user", action="store_true")

    lay = sub.add_parser("layout")
    lay.add_argument("name")

    chk = sub.add_parser("check")
    chk.add_argument("name", nargs="?")

    exp = sub.add_parser("export")
    exp.add_argument("name")
    exp.add_argument("--out", default=None)
    exp.add_argument("--portable", action="store_true",
                     help="export drop-in mvp/ (no lvgl/SDL/host); default is full PC bundle")
    exp.add_argument("--mode", choices=["full", "portable"], default=None,
                     help="export mode (overrides --portable when set to full)")

    sim = sub.add_parser("sim")
    sim.add_argument("name")
    sim.add_argument("--mode", choices=["sdl", "script"], default="sdl")
    sim.add_argument("--timeout", type=int, default=180)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = dispatch(args)
    except Exception as exc:  # keep the JSON contract even on failure
        result = _json_err(f"{type(exc).__name__}: {exc}")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
