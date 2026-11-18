"""Visual verification: pixel-exact frames, image diff and reference renders.

The kernel stays dependency-free, so everything here is standard library only:
PNG decode/encode (:mod:`core.vision.png`), the comparator
(:mod:`core.vision.diff`) and the frame capture that drives the simulator's
``SNAP`` pipe command (:mod:`core.vision.render`).
"""

from core.vision.diff import (
    Box,
    CompareOptions,
    compare_files,
    compare_images,
    diff_overlay,
    write_preview,
    write_report,
)
from core.vision.editor import export_editor_canvas, find_editor
from core.vision.png import Image, PngError, read_png, write_png

__all__ = [
    "Box",
    "CompareOptions",
    "Image",
    "PngError",
    "compare_files",
    "compare_images",
    "diff_overlay",
    "export_editor_canvas",
    "find_editor",
    "read_png",
    "write_png",
    "write_preview",
    "write_report",
]