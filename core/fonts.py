"""Convert a TTF into LVGL C fonts with the lv_font_conv copy EEZ ships.

The design only names a font (``text_font: "TITILLIUM_12"``); the adapter turns
an unknown name into an IR ``kind: "file"`` font and the generator declares and
links ``ui/fonts/ui_font_TITILLIUM_12.c`` - but something has to produce that C
file. Previously that was a hand-written per-project script; this module makes
it one call for both the CLI and MCP.

Conventions (they are what the adapter already expects):

    family  "TITILLIUM"  ->  files ui/fonts/ui_font_TITILLIUM_<size>.c
    name    "TITILLIUM_12"  is what you put in styles / layout markup

Glyph coverage defaults to printable ASCII plus the few symbols an embedded LCD
usually needs (``°``, ``—``, ``•``).
"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Iterable, Sequence

__all__ = ["FontImportError", "find_converter", "import_font"]

ROOT = Path(__file__).resolve().parents[1]

#: Where EEZ keeps the converter it already uses for its own font pipeline.
CONVERTER_CANDIDATES = (
    "eez-studio/node_modules/lv_font_conv/lv_font_conv.js",
    "eez-studio/node_modules/.bin/lv_font_conv",
    "node_modules/lv_font_conv/lv_font_conv.js",
)

DEFAULT_RANGES = "0x20-0x7E,0xB0,0x2014,0x2022"


class FontImportError(RuntimeError):
    pass


def find_converter(root: Path | None = None) -> Path:
    base = root or ROOT
    for rel in CONVERTER_CANDIDATES:
        path = base / rel
        if path.is_file():
            return path
    raise FontImportError(
        "lv_font_conv not found; expected eez-studio/node_modules/lv_font_conv/"
        "lv_font_conv.js (run `npm install` in eez-studio)"
    )


def _family_from_ttf(ttf: Path) -> str:
    stem = re.sub(r"[^A-Za-z0-9]+", "_", ttf.stem).strip("_").upper()
    return stem or "FONT"


def _ensure_include_guard(source: str) -> str:
    """Make the generated file include ``lvgl.h`` from the engine's include root.

    lv_font_conv emits the LVGL-8 style ``LV_LVGL_H_INCLUDE_SIMPLE`` guard; the
    engine compiles with the LVGL folder itself as include root, so the file
    must also cope with a plain ``lvgl.h``. Same guard the image pipeline uses.
    """
    if "#ifdef __has_include" in source:
        return source
    return source.replace(
        "#ifdef LV_LVGL_H_INCLUDE_SIMPLE",
        '#ifdef __has_include\n    #if __has_include("lvgl.h")\n'
        "        #ifndef LV_LVGL_H_INCLUDE_SIMPLE\n"
        "            #define LV_LVGL_H_INCLUDE_SIMPLE\n"
        "        #endif\n    #endif\n#endif\n\n"
        "#ifdef LV_LVGL_H_INCLUDE_SIMPLE",
    )


def import_font(
    project_root: Path,
    ttf: str | Path,
    family: str | None = None,
    sizes: Sequence[int] = (12,),
    ranges: str = DEFAULT_RANGES,
    bpp: int = 4,
    root: Path | None = None,
    timeout: float = 180.0,
) -> dict:
    """Convert ``ttf`` at every size into ``ui/fonts`` of the project.

    Returns the font names to use in styles (``TITILLIUM_12``), the C files and
    the converter command, so a caller can report exactly what happened.
    """
    base = root or ROOT
    project_root = Path(project_root)
    ttf_path = Path(ttf)
    if not ttf_path.is_absolute():
        ttf_path = base / ttf_path
    if not ttf_path.is_file():
        raise FontImportError(f"ttf not found: {ttf_path}")
    family_name = (family or _family_from_ttf(ttf_path)).strip().upper()
    if not re.fullmatch(r"[A-Z0-9_]+", family_name):
        raise FontImportError(
            f"invalid font family '{family_name}': use A-Z, 0-9 and _ only"
        )
    size_list = sorted({int(size) for size in sizes})
    if not size_list or any(size < 4 or size > 96 for size in size_list):
        raise FontImportError("sizes must be between 4 and 96 px")
    if bpp not in (1, 2, 4, 8):
        raise FontImportError("bpp must be 1, 2, 4 or 8")

    converter = find_converter(base)
    out_dir = project_root / "ui" / "fonts"
    out_dir.mkdir(parents=True, exist_ok=True)

    fonts: list[dict] = []
    errors: list[str] = []
    for size in size_list:
        name = f"{family_name}_{size}"
        out = out_dir / f"ui_font_{name}.c"
        args = [
            "node", str(converter),
            "--font", str(ttf_path),
            "-r", str(ranges),
            "--size", str(size),
            "--bpp", str(bpp),
            "--format", "lvgl",
            "--no-compress",
            "--no-prefilter",
            "--no-kerning",
            "--lv-include", "lvgl.h",
            "-o", str(out),
        ]
        proc = subprocess.run(
            args, cwd=str(base), capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=timeout,
        )
        if proc.returncode != 0 or not out.is_file():
            errors.append(
                f"{name}: lv_font_conv failed ({proc.returncode}): "
                + ((proc.stderr or proc.stdout or "").strip()[-400:])
            )
            continue
        out.write_text(_ensure_include_guard(out.read_text(encoding="utf-8", errors="replace")),
                       encoding="utf-8")
        fonts.append(
            {
                "name": name,
                "size": size,
                "file": out.relative_to(base).as_posix(),
                "bytes": out.stat().st_size,
            }
        )

    if not fonts:
        raise FontImportError("no font was converted: " + "; ".join(errors))
    return {
        "family": family_name,
        "ttf": str(ttf_path),
        "fonts": fonts,
        "errors": errors,
        "bpp": bpp,
        "ranges": ranges,
        "converter": str(converter),
        "usage": (
            "Use the font names in styles or layout markup, e.g. "
            f"text_font: \"{fonts[0]['name']}\"; the export links the C file "
            "automatically."
        ),
    }