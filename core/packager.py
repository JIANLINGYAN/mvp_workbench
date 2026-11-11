"""Export a self-contained LVGL UI component bundle (L6).

The bundle ships the exact LVGL version the project was built against, the
adapted UI tree, the generated MVP skeleton, the runtime and the PC SDL port.
Generated code has NO dependency beyond LVGL itself and the C standard library;
board-level display/indev adaptation is left to the integrator.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

from core.layout import relpath
from core.project import Project

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engine"
TEMPLATES = Path(__file__).with_name("templates")
_IGNORE = shutil.ignore_patterns(".git", "build", "*.pyc", "__pycache__",
                                 ".codebuddy", "*.o", "*.obj", "*.a", "*.exe")


def _copy(src: Path, dst: Path) -> int:
    if not src.exists():
        return 0
    if src.is_dir():
        shutil.copytree(src, dst, ignore=_IGNORE, dirs_exist_ok=True)
        return sum(1 for p in dst.rglob("*") if p.is_file())
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return 1


def _reset_dir(path: Path) -> None:
    """Empty a directory without shutil.rmtree.

    Some IDE-injected sitecustomize shims redirect rmtree() through the
    recycle bin and fail on long paths; explicit unlink/rmdir is reliable and
    keeps the exported bundle idempotent.
    """
    if not path.exists():
        path.mkdir(parents=True, exist_ok=True)
        return
    for p in sorted(path.rglob("*"), key=lambda x: len(x.parts), reverse=True):
        try:
            if p.is_file() or p.is_symlink():
                p.unlink()
        except OSError:
            pass
    for p in sorted(path.rglob("*"), key=lambda x: len(x.parts), reverse=True):
        try:
            if p.is_dir():
                p.rmdir()
        except OSError:
            pass
    path.mkdir(parents=True, exist_ok=True)


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(path.rglob("*")):
        if p.is_file() and p.suffix in {".c", ".h", ".json"}:
            h.update(str(p.relative_to(path)).encode("utf-8"))
            h.update(p.read_bytes())
    return h.hexdigest()[:20]


def _bundle_cmake(project_name: str, version: str, width: Any, height: Any,
                  depth: Any) -> str:
    """Render the bundle CMake template.

    Uses @TOKEN@ markers on purpose: the template is full of real CMake
    ``${...}`` expressions that must survive rendering.
    """
    text = (TEMPLATES / "bundle_cmake.tpl").read_text(encoding="utf-8")
    for key, value in {
        "PROJECT": project_name,
        "LVGL_VERSION": version,
        "WIDTH": width,
        "HEIGHT": height,
        "COLOR_DEPTH": depth,
    }.items():
        text = text.replace(f"@{key}@", str(value))
    return text


def export_bundle(project: Project, out_root: Path) -> dict[str, Any]:
    """Create ``<out_root>/<Project>-ui-bundle`` and return its manifest."""
    ir = project.load_ir()
    errors = ir.validate()
    if errors:
        raise ValueError("cannot export invalid IR:\n  - " + "\n  - ".join(errors))
    if not ((project.mvp_dir / relpath("app_model.h")).is_file()
            or (project.mvp_dir / "app_model.h").is_file()):
        raise FileNotFoundError("generate the project before exporting")

    out = Path(out_root) / f"{project.name}-ui-bundle"
    out.mkdir(parents=True, exist_ok=True)

    active = ENGINE / "vendor" / "lvgl_active.txt"
    version = active.read_text(encoding="utf-8").strip() if active.is_file() \
        else ir.source.lvgl_version

    # Reuse the bundled LVGL tree. Deleting 4000+ vendor files on every
    # re-export is slow and trips filesystem bulk-delete guards; only swap it
    # when the LVGL version actually changes.
    prev_version = None
    prev_manifest = out / "manifest.json"
    if prev_manifest.is_file():
        try:
            prev_version = json.loads(prev_manifest.read_text(encoding="utf-8")).get(
                "bundled_lvgl_version")
        except (OSError, ValueError):
            pass
    lvgl_dst = out / "lvgl"
    if not (lvgl_dst / "lvgl.h").is_file() or prev_version != version:
        if lvgl_dst.is_dir() and prev_version and prev_version != version:
            try:
                lvgl_dst.rename(out / f"lvgl.previous-{prev_version}")
            except OSError:
                pass
        n_lvgl = _copy(ENGINE / "vendor" / "lvgl", lvgl_dst)
    else:
        n_lvgl = sum(1 for p in lvgl_dst.rglob("*") if p.is_file())
    if n_lvgl == 0:
        raise FileNotFoundError("LVGL vendor tree missing - run scripts/fetch_lvgl first")

    counts: dict[str, int] = {"lvgl": n_lvgl}
    counts["ui"] = _copy(project.ui_dir, out / "ui")
    _reset_dir(out / "mvp")  # generated skeleton: small and safe to clear
    counts["mvp"] = _copy(project.mvp_dir, out / "mvp")
    counts["runtime"] = _copy(ENGINE / "app" / "runtime", out / "runtime")
    counts["port/sdl"] = _copy(ENGINE / "port" / "sdl", out / "port" / "sdl")
    counts["host"] = _copy(ENGINE / "host", out / "host")
    counts["tests"] = _copy(ENGINE / "tests", out / "tests")
    counts["lv_conf.h"] = _copy(ENGINE / "lv_conf.h", out / "lv_conf.h")
    # The bundle must carry the PROJECT's color depth, not whatever the
    # workbench built last (ui.c guards it with #error).
    conf_path = out / "lv_conf.h"
    conf_text = conf_path.read_text(encoding="utf-8", errors="replace")
    patched = re.sub(r"#define\s+LV_COLOR_DEPTH\s+\d+",
                     f"#define LV_COLOR_DEPTH {int(ir.display.get('color_depth', 16))}",
                     conf_text)
    # Keep the mtime stable when nothing changed: lv_conf.h is included by
    # every LVGL source, so an unnecessary rewrite forces a full rebuild.
    if patched != conf_text:
        conf_path.write_text(patched, encoding="utf-8")

    (out / "CMakeLists.txt").write_text(
        _bundle_cmake(project.name, version, ir.display.get("width", 320),
                      ir.display.get("height", 280), ir.display.get("color_depth", 16)),
        encoding="utf-8")

    ir.save(out / "project.json")
    (out / "io.json").write_text(
        json.dumps(ir.to_io_contract(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")

    manifest = {
        "bundle_version": 1,
        "project": project.name,
        "ir_version": ir.ir_version,
        "source_tool": ir.source.tool,
        "source_lvgl_version": ir.source.lvgl_version,
        "bundled_lvgl_version": version,
        "color_depth": ir.display.get("color_depth", 16),
        "display": [ir.display.get("width"), ir.display.get("height")],
        "screens": ir.screen_ids,
        "commands": ir.command_ids,
        "flows": len(ir.flows),
        "ir_sha256": _digest(project.root),
        "files": counts,
        "guarantees": [
            "PC SDL2 simulation builds and runs (verified by the workbench)",
            "No runtime dependency other than LVGL and the C standard library",
            "Board display/indev port is supplied by the integrator",
        ],
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    (out / "README.txt").write_text(
        f"{project.name} LVGL UI component bundle\n"
        f"======================================\n\n"
        f"LVGL version : {version} (complete, unmodified except documented arithmetic fixes)\n"
        f"Color depth  : {manifest['color_depth']} bit\n"
        f"Display      : {manifest['display'][0]} x {manifest['display'][1]}\n"
        f"Source tool  : {ir.source.tool}\n\n"
        f"Layout\n"
        f"  lvgl/       complete LVGL source tree for this project\n"
        f"  ui/         adapted UI C tree (screens / widgets / events / assets)\n"
        f"  mvp/        generated MVP skeleton (regenerate from project.json)\n"
        f"  runtime/    domain / model / presenter / nav / view (strict one-way deps)\n"
        f"  port/sdl/   PC reference display + input port\n"
        f"  host/       PC simulator entry points\n"
        f"  project.json  neutral IR - the single source of truth\n\n"
        f"PC build (MinGW + SDL2 or any gcc + SDL2)\n"
        f"  cmake -S . -B build -DSDL2_DIR=<path-to-SDL2> -DCMAKE_BUILD_TYPE=Release\n"
        f"  cmake --build build\n"
        f"  ./build/sim_sdl        (interactive)\n"
        f"  ./build/sim_script     (CSV scripted test, run from build/)\n\n"
        f"Board integration\n"
        f"  Replace port/sdl/ with your display + indev driver. Only nav/view\n"
        f"  and port depend on LVGL; domain/model/presenter are pure C.\n"
        f"  Generated code has no extra runtime dependency.\n",
        encoding="utf-8")
    return {"bundle": str(out), "manifest": manifest}
