"""Static architecture guard: enforce the strict one-way dependency rule.

Run via ``python -m core.cli check`` or in CI. Any layer violation fails the
build of the workbench itself, before a C compiler is ever invoked.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "engine" / "app" / "runtime"

PURE_C = ("mvp_domain.h", "mvp_domain.c", "app_nav_api.h", "mvp_view_api.h",
          "app_presenter.h", "mvp_presenter.c")
FORBIDDEN = ("lvgl.h", "ui.h", "aidogui_objects.h", "lv_obj_t",
             "lv_obj_", "lv_label_", "mvp_view.h", "io_view.h")


def check_runtime(root: Path | None = None) -> list[str]:
    """Return architecture violations found in the pure-C runtime layers."""
    base = (root or ROOT) / "engine" / "app" / "runtime"
    errors: list[str] = []
    for name in PURE_C:
        p = base / name
        if not p.is_file():
            errors.append(f"missing runtime file: {p}")
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        for i, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith(("*", "/*", "//")):
                continue
            for token in FORBIDDEN:
                if token in stripped:
                    errors.append(
                        f"{name}:{i}: pure-C layer references '{token}': {stripped[:90]}")
                    break
    return errors


def check_generated(mvp_dir: Path) -> list[str]:
    """Generated model/edge sources must stay LVGL-free."""
    errors: list[str] = []
    for name in ("app_model.h", "app_model.c", "app_cmd.h", "app_cmd.c", "app_edges.c"):
        p = Path(mvp_dir) / name
        if not p.is_file():
            continue
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith(("*", "/*", "//")):
                continue
            if "lvgl.h" in stripped or "lv_obj_t" in stripped:
                errors.append(f"{name}:{i}: generated model layer references LVGL")
    return errors
