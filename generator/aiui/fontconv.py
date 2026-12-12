"""Convert the prototype's fonts to LVGL C fonts.

The prototype and the generated simulator must use the same outlines.  We ship
a TTF/OTF and call ``lv_font_conv`` (Node) once per theme font.  If the tool is
not available we return a built-in Montserrat fallback instead of failing the
build; the caller records a warning in the generation manifest.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from .errors import AIUIError
from .paths import COMPONENT_ROOT, Project

#: LVGL built-in Montserrat sizes (lv_conf.h enables a subset; the codegen
#: fallback maps to the nearest one).
BUILTIN_SIZES = [14, 16, 18, 20, 22, 24, 28, 30, 32, 36, 40, 44, 48]


def _tool() -> str | None:
    env = os.environ.get("AIUI_LV_FONT_CONV")
    if env and Path(env).is_file():
        return env
    candidates = [
        COMPONENT_ROOT / ".tools" / "npm" / "node_modules" / ".bin" / "lv_font_conv",
        COMPONENT_ROOT / "tools" / "toolchain" / "node_modules" / ".bin" / "lv_font_conv",
    ]
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return shutil.which("lv_font_conv")


def _nearest_builtin(size: int) -> int:
    return min(BUILTIN_SIZES, key=lambda s: abs(s - size))


def _collect_chars(spec: dict[str, Any]) -> str:
    chars = set(chr(c) for c in range(0x20, 0x7F))
    chars.update("°%−·→←↑↓✓✕")
    for subject in spec.get("subjects") or []:
        init = subject.get("init")
        if isinstance(init, str):
            chars.update(init)
        for value in subject.get("values") or []:
            if isinstance(value, str):
                chars.update(value)
    for screen in spec.get("screens") or []:
        stack = [screen.get("root")]
        while stack:
            node = stack.pop()
            if not isinstance(node, dict):
                continue
            props = node.get("props") or {}
            for key in ("text", "options"):
                value = props.get(key)
                if isinstance(value, str):
                    chars.update(value)
                elif isinstance(value, list):
                    for item in value:
                        if isinstance(item, str):
                            chars.update(item)
            bind = node.get("bind")
            for b in (bind if isinstance(bind, list) else [bind] if bind else []):
                if isinstance(b, dict):
                    for value in b.get("values") or []:
                        if isinstance(value, str):
                            chars.update(value)
                    if isinstance(b.get("fmt"), str):
                        chars.update(b["fmt"])
            for child in node.get("children") or []:
                stack.append(child)
    chars.discard("\n")
    chars.discard("\r")
    return "".join(sorted(chars))


def _resolve_ttf(project: Project, rel: str) -> Path:
    path = (project.design_dir / rel).resolve()
    if path.suffix.lower() in (".woff2", ".woff"):
        for candidate in (path.with_suffix(".ttf"), path.with_suffix(".otf")):
            if candidate.is_file():
                return candidate
    if not path.is_file():
        raise AIUIError("E_FONT", f"font file not found: {path}", "fix theme.fonts[].file")
    return path


def convert_fonts(project: Project, spec: dict[str, Any]) -> dict[str, Any]:
    """Return {files, header, map, warnings, converted}."""
    theme = spec.get("theme") or {}
    fonts = theme.get("fonts") or {}
    tool = _tool()
    chars = _collect_chars(spec)
    files: dict[str, str] = {}
    declarations: list[str] = []
    mapping: dict[str, dict[str, Any]] = {}
    warnings: list[str] = []
    converted = 0

    for name, desc in fonts.items():
        size = int(desc.get("size", 16))
        fallback = f"&lv_font_montserrat_{_nearest_builtin(size)}"
        if tool and desc.get("file"):
            try:
                ttf = _resolve_ttf(project, desc["file"])
                with tempfile.TemporaryDirectory(prefix="aiui-font-") as tmp:
                    out = Path(tmp) / f"aiui_font_{name}.c"
                    cmd = [
                        tool,
                        "--font", str(ttf),
                        "--size", str(size),
                        "--bpp", "4",
                        "--format", "lvgl",
                        "--lv-include", "lvgl.h",
                        "--range", "0x20-0x7E",
                        "--symbols", chars,
                        "--no-compress",
                        "--force-fast-kern-format",
                        "-o", str(out),
                    ]
                    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                    if proc.returncode != 0 or not out.is_file():
                        raise RuntimeError((proc.stderr or proc.stdout).strip()[-400:])
                    text = out.read_text(encoding="utf-8")
                    # lv_font_conv embeds the absolute command line (including a
                    # temp path) in a comment; keep generated sources portable.
                    text = re.sub(r"^ \* Opts:.*\n", "", text, flags=re.M)
                    text = re.sub(r"/tmp/aiui-font-[^\s]*", "<tmp>", text)
                    text = text.replace(str(project.root), "<project>")
                    files[f"ui/src/aiui_font_{name}.c"] = text
                    declarations.append(f"LV_FONT_DECLARE(aiui_font_{name});")
                    m = re.search(r"\.line_height\s*=\s*(\d+)", text)
                    line_height = int(m.group(1)) if m else int(round(size * 1.2))
                    mapping[name] = {
                        "symbol": f"&aiui_font_{name}",
                        "file": str(ttf),
                        "fallback": False,
                        "line_height": line_height,
                    }
                    converted += 1
                    continue
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"font {name!r}: conversion failed ({exc}); using {fallback}")
        elif desc.get("builtin"):
            fallback_name = str(desc["builtin"])
            if re.match(r"^(lv_font_)?montserrat_?\d+", fallback_name):
                fallback = f"&{fallback_name}" if fallback_name.startswith("lv_font_") else f"&{fallback_name}"
        if not desc.get("file"):
            warnings.append(f"font {name!r}: no file, using {fallback}")
        mapping[name] = {
            "symbol": fallback,
            "file": None,
            "fallback": True,
            "line_height": int(round(size * 1.2)),
        }

    header = (
        "#ifndef AIUI_FONTS_GEN_H\n#define AIUI_FONTS_GEN_H\n\n"
        '#include "lvgl.h"\n\n'
        + ("\n".join(declarations) + "\n\n" if declarations else "")
        + "#endif /* AIUI_FONTS_GEN_H */\n"
    )
    return {
        "files": files,
        "header": header,
        "map": mapping,
        "warnings": warnings,
        "converted": converted,
    }
