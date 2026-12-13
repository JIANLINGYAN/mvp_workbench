"""Distribute the component into a project and fetch pinned LVGL."""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from . import __version__, version_string
from .errors import AIUIError, EnvironmentError
from .jsonio import write_json
from .paths import COMPONENT_ROOT, Project

DEFAULT_LVGL = "9.5.0"
COPY_DIRS = ("middleware",)
COPY_FILES = ("README.md", "AGENTS.md")
TOOL_DOCS = ("README.md", "requirements.txt")


def _component_commit() -> str | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(COMPONENT_ROOT), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return proc.stdout.strip() or None
    except Exception:  # noqa: BLE001
        return None


def fetch_lvgl(project: Project, version: str = DEFAULT_LVGL) -> dict[str, Any]:
    target = project.root / ".aiui" / "vendor" / "lvgl" / version
    if (target / "lvgl.h").is_file():
        return {"ok": True, "skipped": True, "path": str(target), "version": version}
    url = f"https://codeload.github.com/lvgl/lvgl/zip/refs/tags/v{version}"
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(prefix="aiui-lvgl-") as tmp:
            archive = Path(tmp) / "lvgl.zip"
            with urllib.request.urlopen(url, timeout=180) as resp, archive.open("wb") as fh:
                shutil.copyfileobj(resp, fh)
            with zipfile.ZipFile(archive) as zf:
                zf.extractall(tmp)
            inner = next(Path(tmp).glob("lvgl-*"))
            shutil.move(str(inner), str(target))
    except Exception as exc:  # noqa: BLE001
        raise EnvironmentError(
            "ENV_LVGL",
            f"could not fetch LVGL {version}: {exc}",
            f"download {url} manually and unpack to {target}",
        ) from None
    return {"ok": True, "skipped": False, "path": str(target), "version": version}


def install(project: Project, *, force: bool = False, lvgl: str | None = None) -> dict[str, Any]:
    target = project.root / ".aiui" / "component"
    if target.exists():
        if not force:
            raise AIUIError(
                "E_EXISTS",
                f"component already installed: {target}",
                "pass --force to replace it",
            )
        shutil.rmtree(target)
    target.mkdir(parents=True)
    copied: list[str] = []
    for name in COPY_DIRS:
        src = COMPONENT_ROOT / name
        if not src.exists():
            continue
        shutil.copytree(
            src,
            target / name,
            ignore=shutil.ignore_patterns("__pycache__", "build", "vendor", "toolchain"),
        )
        copied.append(name)
    for name in COPY_FILES:
        src = COMPONENT_ROOT / name
        if src.is_file():
            shutil.copy2(src, target / name)
            copied.append(name)
    # The local tools directory is not versioned; ship only its documentation
    # so an installed component still explains what the host toolchain needs.
    tool_target = target / "tools"
    for name in TOOL_DOCS:
        src = COMPONENT_ROOT / "tools" / name
        if src.is_file():
            tool_target.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, tool_target / name)
            copied.append(f"tools/{name}")
    lock = {
        "component": {"version": __version__, "commit": _component_commit()},
        "lvgl": lvgl or DEFAULT_LVGL,
        "schemas": {"proto": 1, "ir": 1, "contract": 2},
        "installed_at": version_string(),
    }
    write_json(project.aiui_dir / "lock.json", lock)
    if lvgl:
        fetch_lvgl(project, lvgl)
    return {
        "ok": True,
        "target": str(target),
        "copied": copied,
        "lock": str(project.aiui_dir / "lock.json"),
        "next": [
            f"run {target / 'middleware' / 'bin' / 'aiui'} doctor",
            f"run {target / 'middleware' / 'bin' / 'aiui'} design new --project {project.root} --name ... --width ... --height ...",
        ],
    }
