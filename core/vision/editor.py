"""Editor-canvas PNG export (the "editor" side of the pixel diff).

The design canvas inside EEZ Studio is LVGL compiled to WASM, so its pixels are
directly comparable with the SDL simulator's frames and with a reference
mockup. This module drives that renderer without a human clicking:

    EEZ Studio.exe <design> --mvp-project <design> --mvp-canvas-shots <dir>

the main process opens the project, asks the renderer to export every page, and
prints one line

    MVP_CANVAS_SHOTS_DONE {"ok":true,"exported":76,...}

before quitting. The files land in ``projects/<name>/shots/canvas/<page>.png``
and ``compare_screens --source canvas`` picks them up.

No Electron API is used from Python: it is one process launch and one marker
line, which keeps this verifiable in CI and debuggable from a terminal.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Sequence

__all__ = ["EditorCanvasResult", "export_editor_canvas", "find_editor"]

ROOT = Path(__file__).resolve().parents[2]
MARKER = "MVP_CANVAS_SHOTS_DONE "


def find_editor(root: Path | None = None) -> Path:
    base = (root or ROOT) / "EEZ-Studio-MVP"
    for name in ("EEZ Studio.exe", "EEZ Studio", "eez-studio"):
        path = base / name
        if path.is_file():
            return path
    raise FileNotFoundError(
        f"portable EEZ Studio not found under {base} "
        "(the canvas export needs the Electron build)"
    )


class EditorCanvasResult(dict):
    """Plain dict with attribute access for convenience."""

    def __getattr__(self, name: str) -> Any:
        try:
            return self[name]
        except KeyError as exc:  # pragma: no cover - programmer error
            raise AttributeError(name) from exc


def _kill_tree(proc: subprocess.Popen) -> None:
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
            )
        else:
            proc.kill()
    except Exception:
        pass


def export_editor_canvas(
    project_root: Path,
    out_dir: Path | None = None,
    root: Path | None = None,
    timeout: float = 240.0,
    pages: Sequence[str] | None = None,
) -> EditorCanvasResult:
    """Render every page of ``project_root`` to ``shots/canvas``.

    ``pages`` limits the export (e.g. only the screen being inspected); it is
    passed to the renderer, which skips the other pages instead of rendering
    76 PNGs and throwing 75 away.
    """
    base = root or ROOT
    project_root = Path(project_root)
    name = project_root.name
    design = project_root / f"{name}.eez-project"
    if not design.is_file():
        raise FileNotFoundError(f"design file not found: {design}")
    exe = find_editor(base)
    target = Path(out_dir) if out_dir else project_root / "shots" / "canvas"
    if not target.is_absolute():
        target = base / target
    target.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ)
    env.setdefault("MVP_WORKBENCH_ROOT", str(base))
    # If the caller itself runs inside Electron (the workbench GUI, or an agent
    # harness), ELECTRON_RUN_AS_NODE=1 is inherited and turns the Studio into a
    # plain Node process that tries to execute the .eez-project as a script.
    env.pop("ELECTRON_RUN_AS_NODE", None)
    logdir = Path(tempfile.mkdtemp(prefix="mvp-editor-canvas-"))
    stdout_path = logdir / "stdout.log"
    stderr_path = logdir / "stderr.log"

    args = [
        str(exe),
        str(design),
        "--mvp-project", str(design),
        "--mvp-canvas-shots", str(target),
    ]
    if pages:
        args += ["--mvp-canvas-pages", ",".join(str(p) for p in pages)]
    with open(stdout_path, "w", encoding="utf-8", errors="replace") as out, \
         open(stderr_path, "w", encoding="utf-8", errors="replace") as err:
        proc = subprocess.Popen(args, cwd=str(base), env=env, stdout=out, stderr=err)

    marker: dict[str, Any] | None = None
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            try:
                text = stdout_path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                text = ""
            for line in text.splitlines():
                if line.startswith(MARKER):
                    try:
                        marker = json.loads(line[len(MARKER):])
                    except json.JSONDecodeError:
                        marker = {"ok": False, "errors": ["bad marker line: " + line[:200]]}
                    break
            if marker is not None:
                break
            if proc.poll() is not None:
                break
            time.sleep(0.3)
    finally:
        if proc.poll() is None:
            _kill_tree(proc)
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass

    out_log = ""
    err_log = ""
    try:
        out_log = stdout_path.read_text(encoding="utf-8", errors="replace")
        err_log = stderr_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        pass

    pngs = sorted(p.stem for p in target.glob("*.png"))
    result = EditorCanvasResult(
        ok=bool(marker and marker.get("ok")),
        dir=str(target),
        project=name,
        exported=int((marker or {}).get("exported") or len(pngs)),
        skipped=(marker or {}).get("skipped") or [],
        files=(marker or {}).get("files") or [],
        width=(marker or {}).get("width") or 0,
        height=(marker or {}).get("height") or 0,
        errors=list((marker or {}).get("errors") or []),
        pngs=pngs,
        stdout_tail="\n".join(out_log.splitlines()[-12:]),
        stderr_tail="\n".join(err_log.splitlines()[-12:]),
        timed_out=marker is None,
    )
    if marker is None:
        result["ok"] = False
        if not result["errors"]:
            result["errors"] = [
                "the editor did not report a result within "
                f"{int(timeout)}s (log tail: "
                + ((result["stderr_tail"] or result["stdout_tail"] or "empty")[-300:])
                + ")"
            ]
    if result["ok"] and not pngs:
        result["ok"] = False
        result["errors"].append("the editor reported success but wrote no PNG")
    return result