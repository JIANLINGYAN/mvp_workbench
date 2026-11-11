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


def check_generated(mvp_dir: Path, user_dir: Path | None = None) -> list[str]:
    """Generated model/edge sources must stay LVGL-free.

    The project's own model hook (projects/<name>/user/app_model_hooks.c) is
    checked as well: it is part of the pure-C model layer, so it may not
    reach into LVGL. Use the generated display bindings for that.
    """
    errors: list[str] = []
    targets = [Path(mvp_dir) / name
               for name in ("app_model.h", "app_model.c", "app_cmd.h",
                            "app_cmd.c", "app_edges.c")]
    if user_dir is not None:
        # The MODEL hook is part of the pure-C model layer; the VIEW hook is
        # view layer and may use LVGL like the rest of the view.
        targets.extend(sorted(Path(user_dir).glob("app_model_hooks.*")))
    for p in targets:
        if not p.is_file():
            continue
        name = p.name
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith(("*", "/*", "//")):
                continue
            if "lvgl.h" in stripped or "lv_obj_t" in stripped:
                errors.append(f"{name}:{i}: model layer references LVGL")
    return errors
