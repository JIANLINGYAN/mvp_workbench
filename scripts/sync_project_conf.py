#!/usr/bin/env python3
"""Sync engine/lv_conf.h LV_COLOR_DEPTH to the ACTIVE UI project.

Called by scripts/build.ps1 before cmake configure, so switching projects
via .active_project never leaves a color-depth mismatch (AIDOGUI exports
put an #error guard in ui.c).

The active project's UI tree always lives at ``projects/<name>/ui``.
"""
import json
import re
from pathlib import Path

here = Path(__file__).resolve().parent


def sync_depth(proj: Path, engine: Path) -> None:
    ui_c = proj / "ui.c"
    if not ui_c.is_file():
        return
    wanted = re.search(r"#if\s*LV_COLOR_DEPTH\s*!=\s*(\d+)",
                       ui_c.read_text(encoding="utf-8", errors="replace"))
    if not wanted:
        return
    target = wanted.group(1)
    conf = engine / "lv_conf.h"
    if not conf.is_file():
        return
    text = conf.read_text(encoding="utf-8", errors="replace")
    current = re.search(r"#define\s+LV_COLOR_DEPTH\s+(\d+)", text)
    if not current or current.group(1) == target:
        return
    conf.write_text(
        text[:current.start()] + f"#define LV_COLOR_DEPTH {target}" + text[current.end():],
        encoding="utf-8")
    print(f"[sync] lv_conf: LV_COLOR_DEPTH {current.group(1)} -> {target} "
          f"(from {proj.name}) - next build recompiles LVGL")


def sync_fonts(project_root: Path, engine: Path) -> None:
    """Enable the LVGL fonts the design actually uses.

    EEZ's built-in fonts ARE LVGL's built-in Montserrat sizes, so a design
    that asks for MONTSERRAT_20 only needs LV_FONT_MONTSERRAT_20 enabled in
    lv_conf.h - no font conversion, no extra flash.
    """
    ir_file = project_root / "project.json"
    if not ir_file.is_file():
        return
    try:
        ir = json.loads(ir_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return

    wanted = set()
    for font in ir.get("fonts", []) or []:
        if font.get("kind") != "builtin":
            continue
        name = str(font.get("name", "")).upper()
        if name.startswith("MONTSERRAT_"):
            wanted.add(name)

    conf = engine / "lv_conf.h"
    if not conf.is_file() or not wanted:
        return
    text = conf.read_text(encoding="utf-8", errors="replace")
    changed = []
    for name in sorted(wanted):
        pattern = re.compile(
            r"#define\s+LV_FONT_" + re.escape(name) + r"\s+(\d+)")
        match = pattern.search(text)
        if not match or match.group(1) == "1":
            continue
        text = (text[:match.start()]
                + f"#define LV_FONT_{name} 1"
                + text[match.end():])
        changed.append(name)
    if changed:
        conf.write_text(text, encoding="utf-8")
        print(f"[sync] lv_conf: enabled fonts {', '.join(changed)} - "
              "next build recompiles LVGL")


def main() -> int:
    engine = here.parent / "engine"
    active_file = engine / "ui_import" / ".active_project"
    if not active_file.is_file():
        return 0
    name = active_file.read_text(encoding="utf-8", errors="replace").strip()
    if not name:
        return 0

    project_root = here.parent / "projects" / name
    proj = project_root / "ui"
    if not proj.is_dir():
        print(f"[sync] WARN: active project '{name}' has no UI tree")
        return 0
    print(f"[sync] active project: {name} -> {proj}")

    sync_depth(proj, engine)
    sync_fonts(project_root, engine)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
