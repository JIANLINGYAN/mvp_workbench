"""Boost the converted fonts' antialias coverage slightly.

lv_font_conv rasterises with opentype.js, Chrome rasterises with a hinting
engine: same glyph bounds, same advance, but Chromium's light-on-dark stems
carry ~25 % more ink at 12-14 px. A mild gamma on the 4 bpp alpha nibbles
closes most of that gap without changing any metric.

    python tools/tymphany-font-gamma.py [gamma]
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FONT_DIR = ROOT / "projects/TymphanyPA/ui/fonts"
GAMMA = float(sys.argv[1]) if len(sys.argv) > 1 else 0.75

lut = [round(15 * (v / 15.0) ** GAMMA) for v in range(16)]
print("lut", lut)

for path in sorted(FONT_DIR.glob("ui_font_TITILLIUM_*.c")):
    text = path.read_text(encoding="utf-8")
    m = re.search(r"glyph_bitmap\[\]\s*=\s*\{(.*?)\n\};", text, re.S)
    if not m:
        print("no bitmap:", path.name)
        continue
    body = m.group(1)

    def fix_byte(match: re.Match) -> str:
        raw = int(match.group(1), 16)
        hi, lo = (raw >> 4) & 0xF, raw & 0xF
        return "0x%02x" % ((lut[hi] << 4) | lut[lo])

    new_body = re.sub(r"0x([0-9a-fA-F]{2})", fix_byte, body)
    text = text[: m.start(1)] + new_body + text[m.end(1):]
    path.write_text(text, encoding="utf-8")
    print("gamma", GAMMA, "->", path.name)