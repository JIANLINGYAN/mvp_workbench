"""Owned project files (L2 persistence) and project lifecycle.

A new import always creates a NEW project. Everything the user fine-tunes
lives in ``projects/<name>/project.json``. The imported source tree is copied
to ``projects/<name>/ui/`` and treated as read-only; generated C goes to
``projects/<name>/mvp/``.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.adapters.base import adapter_for, detect_tool
from core.generator import Generator
from core.io_generator import merge_io_contract
from core.ir.model import IRProject
from core.layout import relpath

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = ROOT / "projects"
UI_IMPORT = ROOT / "engine" / "ui_import"
ACTIVE_FILE = UI_IMPORT / ".active_project"
# `mvp/` in an old export is a previously generated skeleton, not source UI.
# Owned projects regenerate into projects/<name>/mvp from project.json.
_IGNORE = shutil.ignore_patterns(".git", "build", "mvp", "*.pyc", "__pycache__", ".codebuddy")
_NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]*$")


class ProjectError(RuntimeError):
    pass


@dataclass(frozen=True)
class Project:
    name: str
    root: Path

    @property
    def ir_path(self) -> Path:
        return self.root / "project.json"

    @property
    def io_path(self) -> Path:
        return self.root / "io.json"

    @property
    def ui_dir(self) -> Path:
        return self.root / "ui"

    @property
    def mvp_dir(self) -> Path:
        return self.root / "mvp"

    @property
    def user_dir(self) -> Path:
        return self.root / "user"

    @property
    def build_dir(self) -> Path:
        return self.root / "build"

    def load_ir(self) -> IRProject:
        return IRProject.load(self.ir_path)

    def save_ir(self, ir: IRProject) -> None:
        if ir.project != self.name:
            raise ProjectError(f"IR project name '{ir.project}' != '{self.name}'")
        ir.save(self.ir_path)

    def summary(self) -> dict[str, Any]:
        ir = self.load_ir()
        return {
            "name": self.name,
            "root": str(self.root),
            "tool": ir.source.tool,
            "lvgl_version": ir.source.lvgl_version,
            "color_depth": ir.display.get("color_depth"),
            "display": f"{ir.display.get('width')}x{ir.display.get('height')}",
            "screens": len(ir.screens),
            "widgets": sum(len(s.widgets) for s in ir.screens),
            "commands": len(ir.commands),
            "flows": len(ir.flows),
            "fields": len(ir.fields),
            "overrides": len(ir.all_overrides()),
            "generated": ((self.mvp_dir / relpath("app_model.h")).is_file()
                          or (self.mvp_dir / "app_model.h").is_file()),
        }


def load(name: str) -> Project:
    p = Project(name, PROJECTS / name)
    if not p.ir_path.is_file():
        raise ProjectError(f"no owned project '{name}' (missing {p.ir_path})")
    return p


def list_projects() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if PROJECTS.is_dir():
        for d in sorted(PROJECTS.iterdir()):
            if d.is_dir() and (d / "project.json").is_file():
                try:
                    out.append(load(d.name).summary())
                except (ValueError, OSError, ProjectError):
                    out.append({"name": d.name, "error": "invalid project.json"})
    legacy = [p.name for p in sorted(UI_IMPORT.iterdir())
              if p.is_dir() and (p / "ui.h").is_file()
              and not (PROJECTS / p.name / "project.json").is_file()]
    if legacy:
        out.append({"name": "(legacy)", "legacy_only": legacy,
                    "hint": "import these to create owned projects"})
    return out


def active() -> str | None:
    if ACTIVE_FILE.is_file():
        name = ACTIVE_FILE.read_text(encoding="utf-8", errors="replace").strip()
        return name or None
    return None


def set_active(name: str) -> None:
    ACTIVE_FILE.parent.mkdir(parents=True, exist_ok=True)
    ACTIVE_FILE.write_text(name, encoding="utf-8")


def create(name: str, source_dir: str | Path, tool: str | None = None) -> Project:
    """Import a source export as a NEW owned project. Never merges/overwrites."""
    if not _NAME_RE.match(name):
        raise ProjectError(f"invalid project name '{name}'")
    src = Path(source_dir).resolve()
    if not src.is_dir():
        raise ProjectError(f"source directory not found: {src}")
    detected = tool or detect_tool(src)
    if not detected:
        raise ProjectError(f"unknown UI source tool at {src}")

    ir = adapter_for(detected)().convert_checked(src, name)

    root = PROJECTS / name
    if (root / "project.json").is_file() or (root / "ui").exists():
        raise ProjectError(
            f"project '{name}' already exists. A new import is a NEW project; "
            f"choose another --name.")

    legacy_io = root / "io.json"
    if legacy_io.is_file():
        try:
            merge_io_contract(ir, json.loads(legacy_io.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass

    root.mkdir(parents=True, exist_ok=True)
    (root / "user").mkdir(exist_ok=True)
    (root / "build").mkdir(exist_ok=True)
    shutil.copytree(src, root / "ui", ignore=_IGNORE)
    ir.source.path = str(root / "ui")

    errors = ir.validate()
    if errors:
        raise ProjectError("import produced invalid IR:\n  - " + "\n  - ".join(errors))
    ir.save(root / "project.json")
    (root / "io.json").write_text(
        json.dumps(ir.to_io_contract(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    set_active(name)
    return load(name)


def generate(project: Project, *, force_user: bool = False) -> dict[str, Any]:
    """IR -> C skeleton + io.json projection. IR stays the only source of truth."""
    ir = project.load_ir()
    errors = ir.validate()
    if errors:
        raise ProjectError("cannot generate from invalid IR:\n  - " + "\n  - ".join(errors))
    # Projects without an imported UI tree (e.g. EEZ Studio designs delivered
    # as JSON) get a View-layer LVGL C tree generated from the same IR.
    from core.ui_tree_generator import ensure_ui_tree
    ui_files = ensure_ui_tree(ir, project.ui_dir)

    result = Generator(ir).generate(
        project.mvp_dir, ui_tree=project.ui_dir, force_user=force_user,
        io_data=ir.to_io_contract(), user_dir=project.root / "user")
    project.io_path.write_text(
        json.dumps(ir.to_io_contract(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    set_active(project.name)
    data = result.as_dict()
    if ui_files:
        data["ui_tree"] = ui_files
    return data
