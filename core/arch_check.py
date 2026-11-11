"""Static architecture guard: enforce the strict one-way dependency rule.

Run via ``python -m core.cli check`` or in CI. Any layer violation fails the
build of the workbench itself, before a C compiler is ever invoked.
"""

from __future__ import annotations

from pathlib import Path

from core.layout import LAYER_OF

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = ROOT / "engine" / "app" / "runtime"

PURE_C = ("mvp_domain.h", "mvp_domain.c", "app_nav_api.h", "mvp_view_api.h",
          "app_presenter.h", "mvp_presenter.c")
#: The physical layout IS the architecture: everything in these directories
#: must be pure C. ``core.layout`` is the single source of the file -> layer map.
PURE_LAYERS = ("domain", "model", "presenter")
#: A project generated before the layer split has the same files flat in
#: ``mvp/``; check those names too until it is regenerated.
FLAT_PURE_NAMES = tuple(sorted(name for name, layer in LAYER_OF.items()
                               if layer in PURE_LAYERS))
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
    """Generated domain/model/presenter sources must stay LVGL-free.

    The pure-C layers are identified by DIRECTORY, not by a hard-coded file
    list, so a new generated file cannot silently escape the check. Projects
    from before the layer split are still covered through the flat-name
    fallback. The project's own model hook (user/app_model_hooks.c) belongs
    to the model layer and is checked too.
    """
    errors: list[str] = []
    base = Path(mvp_dir)
    targets: list[Path] = []
    for layer in PURE_LAYERS:
        directory = base / layer
        if directory.is_dir():
            targets.extend(sorted(p for p in directory.rglob("*")
                                  if p.is_file() and p.suffix in {".c", ".h"}))
    layered_names = {p.name for p in targets}
    for name in FLAT_PURE_NAMES:
        if name not in layered_names and (base / name).is_file():
            targets.append(base / name)
    if user_dir is not None:
        # The MODEL hook is part of the pure-C model layer; the VIEW hook is
        # view layer and may use LVGL like the rest of the view.
        targets.extend(sorted(Path(user_dir).glob("app_model_hooks.*")))
    for p in targets:
        if not p.is_file():
            continue
        name = p.relative_to(base).as_posix() if p.is_relative_to(base) else p.name
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith(("*", "/*", "//")):
                continue
            for token in FORBIDDEN:
                if token in stripped:
                    errors.append(
                        f"{name}:{i}: pure-C layer references '{token}': {stripped[:90]}")
                    break
    return errors
