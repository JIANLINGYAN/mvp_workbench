#!/usr/bin/env python3
"""Crop a region of a PNG and blow it up, so a screenshot can be inspected.

    python scripts/zoom.py in.png out.png x y w h [scale]
"""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image


def main(argv: list[str]) -> int:
    src = Path(argv[1])
    dst = Path(argv[2])
    x, y, w, h = (int(v) for v in argv[3:7])
    scale = int(argv[7]) if len(argv) > 7 else 6
    im = Image.open(src).convert("RGB").crop((x, y, x + w, y + h))
    im = im.resize((w * scale, h * scale), Image.NEAREST)
    im.save(dst)
    print(f"{dst} ({im.width}x{im.height})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
