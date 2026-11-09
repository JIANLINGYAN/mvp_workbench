#!/usr/bin/env python3
"""Apply project-supplied LVGL source fixes to the active vendor tree.

Why this exists
---------------
Some AIDOGUI exports (notably WATCH) ship ``lvgl-chart-arithmetic.patch``:
chart series with large integer values overflow ``int32_t`` intermediate
coordinates, LVGL then draws at a wild coordinate and the SDL simulator dies
with 0xC0000005 (which Windows reports as a hung/unresponsive window).
``fetch_lvgl.ps1`` re-clones the vendor tree, so the fix must be re-applied
on every build. This script is idempotent and safe to run repeatedly.

It only widens intermediate arithmetic to int64_t; no data structures or
public APIs change, and the generated C bundle keeps the same LVGL version.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR = ROOT / "engine" / "vendor" / "lvgl"


def fix_math(text: str) -> tuple[str, int]:
    n = 0
    pairs = [
        ("int32_t delta_in = max_in - min_in;",
         "int64_t delta_in = (int64_t)max_in - min_in;"),
        ("int32_t delta_out = max_out - min_out;",
         "int64_t delta_out = (int64_t)max_out - min_out;"),
        ("return ((x - min_in) * delta_out) / delta_in + min_out;",
         "return (((int64_t)x - min_in) * delta_out) / delta_in + min_out;"),
    ]
    for old, new in pairs:
        if old in text:
            text = text.replace(old, new)
            n += 1
    return text, n


def fix_chart(text: str) -> tuple[str, int]:
    n = 0
    out = []
    for line in text.split("\n"):
        stripped = line.strip()
        if stripped in ("int32_t temp_y = 0;", "int32_t y_tmp;",
                        "int32_t y_tmp = 0;"):
            line = line.replace("int32_t", "int64_t")
            n += 1
        if "ser->y_points[" in line and "(int32_t)((int32_t)" in line:
            line = line.replace("(int32_t)((int32_t)", "(int64_t)((int64_t)")
            line = line.replace("int32_t y_tmp =", "int64_t y_tmp =")
            n += 1
        out.append(line)
    return "\n".join(out), n


def main() -> int:
    targets = [
        (VENDOR / "src" / "misc" / "lv_math.c", fix_math),
        (VENDOR / "src" / "widgets" / "chart" / "lv_chart.c", fix_chart),
    ]
    missing = [str(p) for p, _ in targets if not p.is_file()]
    if missing:
        print("[lvgl-patch] SKIP (vendor LVGL not fetched): " + ", ".join(missing))
        return 0

    changed = 0
    for path, fix in targets:
        raw = path.read_bytes()
        newline = "\r\n" if b"\r\n" in raw else "\n"
        text = raw.decode("utf-8")
        text = text.replace("\r\n", "\n")
        patched, count = fix(text)
        if count:
            data = patched.replace("\n", newline).encode("utf-8")
            path.write_bytes(data)
            changed += 1
            print(f"[lvgl-patch] applied {count} arithmetic fixes -> {path.name}")
    if not changed:
        print("[lvgl-patch] already up to date (int64 chart arithmetic present)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
