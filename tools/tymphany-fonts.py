"""Convert the reference's embedded Titillium Web 600 into LVGL fonts.

The web prototype draws every string in Titillium Web 600 at 10 / 12 / 14 / 16 /
24 px. LVGL's built-in Montserrat is a different face: at the same size it is
wider, so every row width, nav offset and value column drifts. Converting the
prototype's own TTF (extracted by tools/tymphany-extract-fonts.py) removes that
whole class of diff.

Output: projects/TymphanyPA/ui/fonts/ui_font_TITILLIUM_<size>.c, which the
export links because the IR lists a kind=file font for every unknown text_font.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TTF = ROOT / "projects/TymphanyPA/assets/fonts/TitilliumWeb-600.ttf"
OUT = ROOT / "projects/TymphanyPA/ui/fonts"
CLI = ROOT / "eez-studio/node_modules/lv_font_conv/lv_font_conv.js"
SIZES = [10, 12, 14, 16, 24]
RANGES = "0x20-0x7E,0xB0,0x2014,0x2022"


def convert(size: int) -> Path:
    out = OUT / f"ui_font_TITILLIUM_{size}.c"
    args = [
        "node", str(CLI),
        "--font", str(TTF),
        "-r", RANGES,
        "--size", str(size),
        "--bpp", "4",
        "--format", "lvgl",
        "--no-compress",
        "--no-prefilter",
        "--no-kerning",
        "--lv-include", "lvgl.h",
        "-o", str(out),
    ]
    proc = subprocess.run(args, cwd=str(ROOT), capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"lv_font_conv {size}px failed:\n{proc.stdout}\n{proc.stderr}")
    source = out.read_text(encoding="utf-8")
    # Same guard the image pipeline installs: the engine's include root is the
    # LVGL folder itself, not its parent.
    if "#ifdef __has_include" not in source:
        source = source.replace(
            "#ifdef LV_LVGL_H_INCLUDE_SIMPLE",
            '#ifdef __has_include\n    #if __has_include("lvgl.h")\n'
            "        #ifndef LV_LVGL_H_INCLUDE_SIMPLE\n"
            "            #define LV_LVGL_H_INCLUDE_SIMPLE\n"
            "        #endif\n    #endif\n#endif\n\n"
            "#ifdef LV_LVGL_H_INCLUDE_SIMPLE",
        )
    out.write_text(source, encoding="utf-8")
    return out


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    made = []
    for size in SIZES:
        path = convert(size)
        made.append({"size": size, "file": str(path.relative_to(ROOT)),
                     "bytes": path.stat().st_size})
    print(json.dumps({"fonts": made}, indent=2))
    sys.exit(0)