#!/usr/bin/env python3
"""Exact text width of an LVGL built-in font (Montserrat N).

A menu row often puts its value in a right-aligned column and lets the label
take whatever is left.  To lay that out in LVGL (which has no flexbox) the
widths have to be known at design time - guessing them is what makes a long
caption disappear behind the value.

So this parses the very font tables LVGL uses (adv_w + the kerning classes)
and reproduces ``lv_font_get_glyph_width`` exactly.

    python scripts/lv_text_width.py 14 "Phantom Power"
    python scripts/lv_text_width.py 14 "Phantom Power" "OFF" "+3 dB"
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_ACTIVE_FILE = ROOT / "engine" / "vendor" / "lvgl_active.txt"
_ACTIVE_VERSION = _ACTIVE_FILE.read_text(encoding="utf-8").strip() if _ACTIVE_FILE.exists() else "9.3.0"
FONT_DIR = ROOT / "engine" / "vendor" / "lvgl_versions" / _ACTIVE_VERSION / "src" / "font"


def _block(text: str, name: str) -> str:
    """Body of a C array initialiser: ``static const T name[] = { ... };``"""
    match = re.search(re.escape(name) + r"\[\]\s*=\s*\{(.*?)\n\};", text, re.S)
    if not match:
        raise KeyError(name)
    return match.group(1)


def _ints(body: str) -> list[int]:
    body = re.sub(r"/\*.*?\*/", "", body, flags=re.S)
    body = re.sub(r"\{[^{}]*\}", "", body)          # drop struct members
    return [int(v) for v in re.findall(r"-?\d+", body)]


class Font:
    def __init__(self, size: int):
        path = FONT_DIR / f"lv_font_montserrat_{size}.c"
        text = path.read_text(encoding="utf-8")

        # glyph metrics: .adv_w is in 1/16 px
        dsc = _block(text, "glyph_dsc")
        self.adv_w: list[int] = []
        for entry in re.finditer(r"\.adv_w\s*=\s*(\d+)", dsc):
            self.adv_w.append(int(entry.group(1)))

        # cmap: range 32..126 maps 1:1 to the glyph ids we need
        self.range_start = int(re.search(r"\.range_start\s*=\s*(\d+)", text).group(1))
        self.range_length = int(re.search(r"\.range_length\s*=\s*(\d+)", text).group(1))
        self.glyph_id_start = int(re.search(r"\.glyph_id_start\s*=\s*(\d+)", text).group(1))

        # kerning (LVGL 9 "fast kern" class format)
        self.left_class = _ints(_block(text, "kern_left_class_mapping"))
        self.right_class = _ints(_block(text, "kern_right_class_mapping"))
        self.class_pairs = _ints(_block(text, "kern_class_values"))
        self.right_class_cnt = int(re.search(r"\.right_class_cnt\s*=\s*(\d+)", text).group(1))
        self.kern_scale = int(re.search(r"\.kern_scale\s*=\s*(\d+)", text).group(1))

    def glyph_id(self, ch: str) -> int:
        code = ord(ch)
        if self.range_start <= code < self.range_start + self.range_length:
            return self.glyph_id_start + (code - self.range_start)
        return 0

    def width(self, text: str) -> int:
        """Width in whole pixels, exactly as LVGL measures a label.

        LVGL rounds every glyph up: ``adv_w = (adv_w + kern + 8) >> 4``
        (lv_font_fmt_txt.c).  Truncating instead of rounding makes the
        measurement ~0.5 px per character too small, which is enough to
        clip a value column.
        """
        ids = [self.glyph_id(c) for c in text]
        total = 0
        for index, gid in enumerate(ids):
            if gid >= len(self.adv_w):
                continue
            adv = self.adv_w[gid]
            kern = 0
            if index + 1 < len(ids):
                nxt = ids[index + 1]
                if gid < len(self.left_class) and nxt < len(self.right_class):
                    lc = self.left_class[gid]
                    rc = self.right_class[nxt]
                    if lc > 0 and rc > 0:
                        kern = self.class_pairs[(lc - 1) * self.right_class_cnt + (rc - 1)]
            total += (adv + kern + (1 << 3)) >> 4
        return total


_CACHE: dict[int, Font] = {}


def font(size: int) -> Font:
    if size not in _CACHE:
        _CACHE[size] = Font(size)
    return _CACHE[size]


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 1
    size = int(argv[1])
    f = font(size)
    for text in argv[2:]:
        print(f"{f.width(text):4d}  {text!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
