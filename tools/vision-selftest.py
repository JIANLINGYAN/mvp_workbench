#!/usr/bin/env python3
"""Self-test for the standard-library vision layer.

Run it after touching :mod:`core.vision` (or on a fresh checkout):

    python tools/vision-selftest.py

It checks, without any third-party package:

1. PNG encode -> decode round-trip (including the filters Pillow writes).
2. The comparator on synthetic screens: identical, shifted block, colour
   change, missing widget, size mismatch.
3. The preview image is written and is readable again.
4. The native ``SNAP`` writer (when the simulator exists) produces a PNG whose
   pixels match its own header.

Exit code 0 means every check passed.
"""

from __future__ import annotations

import sys
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.vision.diff import Box, CompareOptions, compare_images, write_preview
from core.vision.png import Image, encode_png, decode_png, read_png, write_png

PASS: list[str] = []
FAIL: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    if ok:
        PASS.append(name)
        print(f"  ok   {name}")
    else:
        FAIL.append(f"{name}: {detail}")
        print(f"  FAIL {name}  {detail}")


def make_screen(fill=(10, 15, 22), blocks=()):
    """A fake LCD: one flat background plus solid rectangles."""
    img = Image.new(160, 120, (*fill, 255))
    for x, y, w, h, colour in blocks:
        img.fill_rect(x, y, w, h, (*colour, 255))
    return img


def test_png_roundtrip(tmp: Path) -> None:
    original = make_screen(blocks=[(8, 6, 40, 12, (0, 212, 255)), (20, 40, 24, 8, (245, 165, 36))])
    path = write_png(tmp / "roundtrip.png", original)
    loaded = read_png(path)
    check("png encode/decode round-trip", loaded.size() == original.size()
          and loaded.pixels == original.pixels,
          f"{loaded.size()} vs {original.size()}")

    # Pillow (when present) writes filtered scanlines; the decoder must handle
    # Sub/Up/Average/Paeth, which our own encoder never emits.
    try:
        from PIL import Image as PILImage  # noqa: F401

        pil = PILImage.new("RGB", (37, 21), (12, 34, 56))
        for i in range(37):
            pil.putpixel((i, i % 21), (200, 10, 10))
        filtered = tmp / "pillow.png"
        pil.save(filtered)
        decoded = read_png(filtered)
        expect = bytearray()
        for y in range(21):
            for x in range(37):
                r, g, b = pil.getpixel((x, y))
                expect += bytes((r, g, b, 255))
        check("png decoder handles Pillow filters", decoded.pixels == expect,
              "pixel mismatch against Pillow output")
    except ImportError:
        print("  skip png decoder filters (Pillow not installed)")


def test_comparator() -> None:
    base = make_screen(blocks=[(8, 6, 40, 12, (0, 212, 255)), (20, 40, 24, 8, (245, 165, 36))])

    same = compare_images(base, Image(base.width, base.height, bytearray(base.pixels)))
    check("identical frames report zero change",
          same["changed_pixels"] == 0 and same["pass"] and same["verdict"] == "identical",
          f"{same['changed_pixels']} px")

    # Same block, shifted 3 px right: must be found as a shift, not as noise.
    shifted = make_screen(blocks=[(11, 6, 40, 12, (0, 212, 255)), (20, 40, 24, 8, (245, 165, 36))])
    report = compare_images(base, shifted)
    regions = report.get("regions") or []
    best = next((r for r in regions if r.get("shift")), None)
    check("shifted block is reported as a shift",
          bool(best) and best["shift"]["dx"] == 3 and abs(best["shift"]["dy"]) == 0,
          str(best))

    # Colour-only change inside one block: the region hint must mention colour.
    recoloured = make_screen(blocks=[(8, 6, 40, 12, (255, 0, 0)), (20, 40, 24, 8, (245, 165, 36))])
    report = compare_images(base, recoloured)
    region = (report.get("regions") or [{}])[0]
    check("recolour is reported with colour delta",
          report["changed_pixels"] > 100 and region.get("color_delta", 0) > 50,
          str(region)[:160])

    # A widget that vanished: the whole box differs -> "missing/extra" hint.
    removed = make_screen(blocks=[(20, 40, 24, 8, (245, 165, 36))])
    box = [Box("lbl_clock", 8, 6, 40, 12, "label")]
    report = compare_images(base, removed, boxes=box)
    entry = (report.get("boxes") or [{}])[0]
    check("missing widget is attributed to its box",
          entry.get("id") == "lbl_clock" and entry.get("ratio") == 1.0
          and "whole box differs" in entry.get("hint", ""),
          str(entry)[:200])

    # Size mismatch must not silently succeed.
    small = Image.new(80, 60, (10, 15, 22, 255))
    report = compare_images(base, small)
    check("size mismatch fails the comparison", report["pass"] is False
          and "size mismatch" in report["failure_reasons"][0],
          str(report["failure_reasons"]))

    # Opt-in resize makes it comparable and reports that it did.
    report = compare_images(base, small, CompareOptions(resize_mismatched=True, max_ratio=1.0))
    check("opt-in resize is recorded", report["resized_for_comparison"] is True,
          str(report.get("failure_reasons")))


def test_preview(tmp: Path) -> None:
    ref = make_screen(blocks=[(8, 6, 40, 12, (0, 212, 255))])
    cur = make_screen(blocks=[(11, 6, 40, 12, (0, 212, 255))])
    path = write_preview(tmp / "preview.png", ref, cur)
    preview = read_png(path)
    check("preview has three panels side by side",
          preview.height == ref.height + 16 and preview.width > ref.width * 3,
          f"{preview.width}x{preview.height}")


def test_native_snap(tmp: Path) -> None:
    """Decode a frame written by the simulator's C PNG writer."""
    sim = ROOT / "engine" / "build" / ("sim_sdl.exe")
    if not sim.is_file():
        print("  skip native SNAP (simulator not built)")
        return
    try:
        from core.vision.render import FrameRequest, capture_frames

        out = tmp / "snap.png"
        result = capture_frames([FrameRequest(out=out)])
    except Exception as exc:  # pragma: no cover - environment dependent
        check("native SNAP produces a PNG", False, str(exc))
        return
    if not result.get("ok"):
        check("native SNAP produces a PNG", False, str(result.get("errors"))[:200])
        return
    frame = result["frames"][0]
    image = read_png(frame["path"])
    header = Path(frame["path"]).read_bytes()
    check("native SNAP size matches the LCD",
          image.size() == (frame["width"], frame["height"]) and image.width > 0,
          str(image.size()))
    check("native SNAP declares RGBA 8-bit",
          header[24:26] == b"\x08\x06", str(header[24:26]))
    distinct = len({bytes(image.pixels[i:i + 3]) for i in range(0, len(image.pixels), 4)})
    check("native SNAP contains real pixels", distinct >= 2, f"{distinct} distinct colours")


def test_editor_canvas(project: str) -> None:
    """Opt-in: render the design with the portable Studio's own canvas.

    Needs a desktop session (Electron) and the portable app, so it is not part
    of the default run:  python tools/vision-selftest.py --editor KnobDash
    """
    project_root = ROOT / "projects" / project
    if not project_root.is_dir():
        check("editor canvas export", False, f"no project {project}")
        return
    try:
        from core.vision.editor import find_editor

        find_editor(ROOT)
    except Exception as exc:
        check("editor canvas export", False, str(exc))
        return
    try:
        from core.vision.editor import export_editor_canvas

        result = export_editor_canvas(project_root, timeout=240)
    except Exception as exc:  # pragma: no cover - environment dependent
        check("editor canvas export", False, str(exc))
        return
    check("editor canvas export", bool(result["ok"]) and result["exported"] > 0,
          str(result["errors"])[:300])
    if not result.get("files"):
        return
    first = result["files"][0]
    image = read_png(Path(result["dir"]) / first["file"])
    check("editor canvas is page-sized",
          image.size() == (int(first["width"]), int(first["height"])),
          f'{image.size()} vs {first["width"]}x{first["height"]}')
    distinct = len({bytes(image.pixels[i:i + 3]) for i in range(0, len(image.pixels), 4)})
    check("editor canvas contains real pixels", distinct >= 2, f"{distinct} colours")


def main(argv: list[str] | None = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    editor_project = ""
    if "--editor" in args:
        index = args.index("--editor")
        if index + 1 < len(args):
            editor_project = args[index + 1]
    print("vision self-test")
    with tempfile.TemporaryDirectory(prefix="mvp-vision-") as tmpdir:
        tmp = Path(tmpdir)
        test_png_roundtrip(tmp)
        test_comparator()
        test_preview(tmp)
        test_native_snap(tmp)
    if editor_project:
        test_editor_canvas(editor_project)
    else:
        print("  skip editor canvas (pass --editor <project> to exercise the headless Studio)")
    print(f"\n{len(PASS)} passed, {len(FAIL)} failed")
    for failure in FAIL:
        print("  - " + failure)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())