#!/usr/bin/env python3
"""Self-test for the standard-library vision layer.

    python -m middleware.tooling.vision.cli selftest
    python middleware/tooling/vision/selftest.py

No third-party packages. Checks PNG round-trip (including the filters other
encoders write), the comparator on synthetic screens, and the preview sheet.
Exit code 0 means every check passed.
"""

from __future__ import annotations

import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from middleware.tooling.vision import (  # noqa: E402
    CompareOptions,
    HeatmapOptions,
    Image,
    compare_images,
    create_heatmap,
    heatmap_from_images,
    read_png,
    write_png,
    write_preview,
)
from middleware.tooling.vision.png import decode_png, encode_png  # noqa: E402

FAILS = 0


def check(name: str, ok: bool, detail: str = "") -> None:
    global FAILS
    if ok:
        print(f"  ok   {name}")
    else:
        FAILS += 1
        print(f"  FAIL {name} {detail}")


def test_png_roundtrip(tmp: Path) -> None:
    img = Image.new(17, 9, (10, 20, 30, 255))
    img.fill_rect(3, 2, 5, 4, (200, 100, 50, 255))
    path = tmp / "roundtrip.png"
    write_png(path, img)
    back = read_png(path)
    check("png size survives", back.size() == img.size())
    check("png pixels survive", back.pixels == img.pixels)

    # A PNG using filter type 1 (Sub) must decode too: build one by hand.
    # Sub filtering is per byte with bpp=4 (RGBA8), not across channels.
    bpp = 4
    raw = bytearray()
    for y in range(img.height):
        raw.append(1)  # Sub filter
        row = bytes(img.pixels[y * img.width * 4:(y + 1) * img.width * 4])
        for i, byte in enumerate(row):
            left = row[i - bpp] if i >= bpp else 0
            raw.append((byte - left) & 0xFF)
    def chunk(tag: bytes, data: bytes) -> bytes:
        body = tag + data
        return (len(data).to_bytes(4, "big") + body +
                (zlib.crc32(body) & 0xFFFFFFFF).to_bytes(4, "big"))
    ihdr = (img.width.to_bytes(4, "big") + img.height.to_bytes(4, "big") +
            bytes([8, 6, 0, 0, 0]))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) +
           chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b""))
    decoded = decode_png(png)
    check("sub-filtered png decodes", decoded.pixels == img.pixels)


def test_comparator(tmp: Path) -> None:
    base = Image.new(64, 48, (12, 16, 20, 255))
    base.fill_rect(8, 8, 20, 12, (60, 160, 220, 255))
    base.fill_rect(36, 24, 16, 10, (220, 120, 40, 255))

    same = compare_images(base, base)
    check("identical passes", same["pass"] and same["changed_pixels"] == 0)

    moved = Image.new(64, 48, (12, 16, 20, 255))
    moved.fill_rect(10, 10, 20, 12, (60, 160, 220, 255))  # both blocks +2 px
    moved.fill_rect(38, 26, 16, 10, (220, 120, 40, 255))
    rep = compare_images(base, moved, CompareOptions(shift_search=6))
    check("shift is detected", not rep["pass"] and rep["changed_pixels"] > 0)
    shifts = [r["shift"] for r in rep.get("regions", []) if r.get("shift")]
    check("shift direction reported",
          any((s.get("dx"), s.get("dy")) == (2, 2) for s in shifts),
          f"regions={len(rep.get('regions', []))} shifts={shifts[:2]}")

    recolored = Image.new(64, 48, (12, 16, 20, 255))
    recolored.fill_rect(8, 8, 20, 12, (220, 60, 60, 255))
    recolored.fill_rect(36, 24, 16, 10, (220, 120, 40, 255))
    rep = compare_images(base, recolored)
    check("recolour fails", not rep["pass"])
    check("regions attributed", len(rep.get("regions", [])) >= 1)

    missing = Image.new(64, 48, (12, 16, 20, 255))
    missing.fill_rect(8, 8, 20, 12, (60, 160, 220, 255))
    rep = compare_images(base, missing)
    check("missing widget fails", not rep["pass"])

    big = Image.new(80, 60, (0, 0, 0, 255))
    rep = compare_images(base, big)
    check("size mismatch reported", rep["size_match"] is False)


def test_preview(tmp: Path) -> None:
    a = Image.new(32, 24, (0, 0, 0, 255))
    b = Image.new(32, 24, (0, 0, 0, 255))
    b.fill_rect(4, 4, 8, 8, (255, 0, 0, 255))
    out = tmp / "preview.png"
    write_preview(out, a, b, scale=2)
    check("preview written", out.is_file() and out.stat().st_size > 0)
    # 3 panels at scale 2, gap 8: width = 64*3 + 8*4, height = 48 + 8*2
    check("preview readable", read_png(out).size() == (64 * 3 + 32, 48 + 16))


def test_heatmap(tmp: Path) -> None:
    a = Image.new(32, 24, (0, 0, 0, 255))
    b = Image.new(32, 24, (0, 0, 0, 255))
    b.fill_rect(4, 4, 8, 8, (255, 0, 0, 255))
    image, stats = heatmap_from_images(a, b, HeatmapOptions(threshold=8, scale=2))
    check("heatmap size", image.size() == (64, 48))
    check("heatmap counts changes", stats["changed_pixels"] == 64, str(stats))
    out = tmp / "heatmap.png"
    path_a = tmp / "h_a.png"
    path_b = tmp / "h_b.png"
    write_png(path_a, a)
    write_png(path_b, b)
    info = create_heatmap(path_a, path_b, out, options=HeatmapOptions(threshold=8, scale=2))
    check("heatmap written", out.is_file() and info["width"] == 64 and info["height"] == 48)
    check("heatmap readable", read_png(out).size() == (64, 48))


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="aiui-vision-") as d:
        tmp = Path(d)
        print("png:")
        test_png_roundtrip(tmp)
        print("comparator:")
        test_comparator(tmp)
        print("preview:")
        test_preview(tmp)
        print("heatmap:")
        test_heatmap(tmp)
    print(f"\n{'PASS' if FAILS == 0 else 'FAIL'} ({FAILS} failure(s))")
    return 0 if FAILS == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
