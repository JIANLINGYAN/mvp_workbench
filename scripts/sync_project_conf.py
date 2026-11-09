#!/usr/bin/env python3
"""Sync engine/lv_conf.h LV_COLOR_DEPTH to the ACTIVE UI project.

Called by scripts/build.ps1 before cmake configure, so switching projects
via .active_project never leaves a color-depth mismatch (AIDOGUI exports
put an #error guard in ui.c).

Supports both legacy ``engine/ui_import/<name>`` trees and owned projects
``projects/<name>/ui`` created by ``core.cli import``. The legacy scanner's
find_engine_root() walks *up from the UI tree*, which cannot reach engine/
for owned projects, so the depth sync is implemented locally here.
"""
import re
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import gen_mvp  # noqa: E402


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


def main() -> int:
    engine = here.parent / "engine"
    active_file = engine / "ui_import" / ".active_project"
    if not active_file.is_file():
        return 0
    name = active_file.read_text(encoding="utf-8", errors="replace").strip()
    if not name:
        return 0

    proj = engine / "ui_import" / name
    owned = here.parent / "projects" / name / "ui"
    if owned.is_dir():
        proj = owned
    if not proj.is_dir():
        print(f"[sync] WARN: active project '{name}' has no UI tree")
        return 0
    print(f"[sync] active project: {name} -> {proj}")

    sync_depth(proj, engine)
    # Version auto-switch only works for legacy trees (its engine-root lookup
    # is path based). Owned projects pin the LVGL version in project.json /
    # the exported bundle manifest instead.
    legacy = engine / "ui_import" / name
    if legacy.is_dir():
        gen_mvp.ensure_lvgl_version(legacy)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
