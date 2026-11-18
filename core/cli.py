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

    if cmd == "pixel-diff":
        from core.vision.diff import Box, CompareOptions, compare_files, write_preview, write_report

        opts = CompareOptions.from_dict({
            "threshold": args.threshold,
            "max_ratio": args.max_ratio,
            "max_mean": args.max_mean,
            "shift_search": args.shift,
            "resize_mismatched": args.resize,
        })
        boxes: list[Box] = []
        if args.boxes:
            raw = Path(args.boxes).read_text(encoding="utf-8")
            for item in json.loads(raw):
                boxes.append(Box(str(item["id"]), int(item["x"]), int(item["y"]),
                                 int(item["w"]), int(item["h"]), str(item.get("kind", ""))))
        report = compare_files(args.a, args.b, opts, boxes)
        prefix = Path(args.diff) if args.diff else None
        if prefix is not None:
            from core.vision.png import read_png as _read
            preview = write_preview(prefix, _read(args.a), _read(args.b), opts.threshold)
            report["preview"] = str(preview)
        report_path = Path(args.report) if args.report else (
            Path(args.diff).with_suffix(".json") if args.diff else
            ROOT / "engine" / "build" / "shots" / "pixel-diff.json"
        )
        write_report(report_path, report)
        report["report"] = str(report_path)
        return _json_ok(report)

    if cmd == "frames":
        from core.vision.render import FrameRequest, capture_frames

        p = pm.load(args.name)
        ir = p.load_ir().to_dict()
        all_screens = [str(s.get("id")) for s in ir.get("screens", [])]
        screens = [s.strip() for s in args.screens.split(",") if s.strip()] if args.screens else all_screens
        out_dir = Path(args.out) if args.out else p.root / "shots" / "sdl"
        out_dir = out_dir if out_dir.is_absolute() else ROOT / out_dir
        lines = list(args.line or [])
        # A frame is only truthful when the binary belongs to THIS project and
        # matches its generated sources: a stale sim silently renders another
        # project's screens (GOTO <name> then just fails, or worse succeeds).
        build: dict[str, Any] | None = None
        if not args.no_build and not _build_is_current(p):
            pm.set_active(p.name)
            build = _run(_build_script(), stream=not args.quiet)
            if build.get("returncode") != 0:
                return _json_err(
                    "simulator build failed: "
                    + (build.get("stderr_tail") or build.get("stdout_tail") or "")
                )
            _mark_build_current(p)
        requests = [FrameRequest(screen=s, out=out_dir / f"{s}.png", lines=lines) for s in screens]
        result = capture_frames(requests, include_state=args.state)
        if build is not None:
            result["build"] = {"rebuilt": True, "returncode": build.get("returncode")}
        return _json_ok(result)

    if cmd == "pixel-compare":
        from core.vision.diff import CompareOptions, boxes_from_ir
        from core.vision.render import compare_project

        p = pm.load(args.name)
        ir = p.load_ir().to_dict()
        all_screens = [str(s.get("id")) for s in ir.get("screens", [])]
        screens = [s.strip() for s in args.screens.split(",") if s.strip()] if args.screens else all_screens
        opts = CompareOptions.from_dict({
            "threshold": args.threshold,
            "max_ratio": args.max_ratio,
            "max_mean": args.max_mean,
            "shift_search": args.shift,
        })
        return _json_ok(compare_project(
            p.root, screens, source=args.source,
            reference_dir=Path(args.reference) if args.reference else None,
            options=opts,
            boxes_by_screen={s: boxes_from_ir(ir, s) for s in screens},
            preview_scale=args.scale,
        ))

    if cmd == "font-import":
        from core.fonts import import_font

        p = pm.load(args.name)
        sizes = [int(s.strip()) for s in args.sizes.split(",") if s.strip()]
        return _json_ok(import_font(
            p.root, args.ttf, family=args.family, sizes=sizes,
            ranges=args.ranges, bpp=args.bpp, timeout=float(args.timeout),
        ))

    if cmd == "editor-canvas":
        from core.vision.editor import export_editor_canvas

        p = pm.load(args.name)
        out = Path(args.out) if args.out else None
        pages = [s.strip() for s in args.pages.split(",") if s.strip()] if args.pages else None
        result = export_editor_canvas(
            p.root, out_dir=out, timeout=float(args.timeout), pages=pages
        )
        if result["ok"]:
            return _json_ok(result)
        return {
            "ok": False,
            "errors": result["errors"] or ["editor canvas export failed"],
            "data": result,
        }

    if cmd == "pixel-reference":
        from core.vision.render import render_html, render_html_many

        if args.queries:
            queries = [q.strip() for q in args.queries.split(",") if q.strip()]
            return _json_ok(render_html_many(
                args.html, queries, args.out, args.width, args.height,
                browser=args.browser,
            ))
        return _json_ok(render_html(
            args.html, args.out, args.width, args.height,
            browser=args.browser, query=args.query,
        ))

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

    # ---- visual verification -------------------------------------------
    pix = sub.add_parser("pixel-diff", help="diff two PNGs (reference vs frame)")
    pix.add_argument("--a", required=True, help="reference PNG")
    pix.add_argument("--b", required=True, help="current PNG")
    pix.add_argument("--diff", default=None, help="preview PNG (reference|current|overlay)")
    pix.add_argument("--report", default=None, help="report JSON path")
    pix.add_argument("--boxes", default=None, help="JSON file: [{id,x,y,w,h,kind}]")
    pix.add_argument("--threshold", type=int, default=16)
    pix.add_argument("--max-ratio", type=float, default=0.005)
    pix.add_argument("--max-mean", type=float, default=2.0)
    pix.add_argument("--shift", type=int, default=6, help="best-fit shift search radius")
    pix.add_argument("--resize", action="store_true",
                     help="resize the current frame to the reference size when they differ")

    frm = sub.add_parser("frames", help="render exact-pixel PNG frames from the simulator")
    frm.add_argument("name")
    frm.add_argument("--screens", default=None, help="comma separated; default: every IR screen")
    frm.add_argument("--out", default=None, help="output dir (default projects/<name>/shots/sdl)")
    frm.add_argument("--line", action="append", metavar="PIPE",
                     help="pipe line sent before each shot (CMD SET ...); repeatable")
    frm.add_argument("--no-build", action="store_true",
                     help="do not rebuild a stale simulator (frames can then be from the wrong project)")
    frm.add_argument("--quiet", action="store_true", help="do not stream the build log to stderr")
    frm.add_argument("--state", action="store_true",
                     help="include the model state in every frame entry (large payload)")

    cmp = sub.add_parser("pixel-compare", help="diff shots/reference against rendered frames")
    cmp.add_argument("name")
    cmp.add_argument("--screens", default=None)
    cmp.add_argument("--source", default="sdl", choices=["sdl", "canvas"],
                     help="which shot dir holds the frames under test")
    cmp.add_argument("--reference", default=None, help="reference dir (default projects/<name>/shots/reference)")
    cmp.add_argument("--threshold", type=int, default=16)
    cmp.add_argument("--max-ratio", type=float, default=0.005)
    cmp.add_argument("--max-mean", type=float, default=2.0)
    cmp.add_argument("--shift", type=int, default=6)
    cmp.add_argument("--scale", type=int, default=1, help="preview upscale factor")

    ref = sub.add_parser("pixel-reference", help="render an HTML prototype to a reference PNG")
    ref.add_argument("--html", required=True)
    ref.add_argument("--out", required=True)
    ref.add_argument("--width", type=int, required=True)
    ref.add_argument("--height", type=int, required=True)
    ref.add_argument("--browser", default=None, help="path to msedge/chrome (auto-detected)")
    ref.add_argument("--query", default=None,
                     help="query string for the page (e.g. \"page=mainMenu&focus=1\")")
    ref.add_argument("--queries", default=None,
                     help="comma separated queries: render one PNG per page into the --out folder")

    ed = sub.add_parser("editor-canvas", help="export 1:1 editor canvas PNGs (editor pixels)")
    ed.add_argument("name")
    ed.add_argument("--out", default=None, help="output dir (default projects/<name>/shots/canvas)")
    ed.add_argument("--pages", default=None, help="comma separated pages (default: all)")
    ed.add_argument("--timeout", type=int, default=240)

    fnt = sub.add_parser("font-import", help="convert a TTF into LVGL C fonts for a project")
    fnt.add_argument("name")
    fnt.add_argument("--ttf", required=True, help="TTF file (absolute or workbench-relative)")
    fnt.add_argument("--family", default=None, help="font family name (default: TTF file stem)")
    fnt.add_argument("--sizes", default="12", help="comma separated px sizes, e.g. 10,12,14,16,24")
    fnt.add_argument("--ranges", default="0x20-0x7E,0xB0,0x2014,0x2022",
                     help="lv_font_conv Unicode ranges")
    fnt.add_argument("--bpp", type=int, default=4, choices=[1, 2, 4, 8])
    fnt.add_argument("--timeout", type=int, default=180)
    return ap


def main(argv: list[str] | None = None) -> int:
    # The JSON contract must survive a non-UTF-8 console (Windows GBK): build
    # logs contain characters that cannot be encoded there, and a crash while
    # printing the result would hide a successful build.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass
    args = build_parser().parse_args(argv)
    try:
        result = dispatch(args)
    except Exception as exc:  # keep the JSON contract even on failure
        result = _json_err(f"{type(exc).__name__}: {exc}")
    try:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except UnicodeEncodeError:
        print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
