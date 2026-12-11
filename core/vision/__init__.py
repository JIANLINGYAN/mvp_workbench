"""Visual verification, standard library only.

* :mod:`core.vision.png`    PNG decode/encode (no Pillow, no zlib headers)
* :mod:`core.vision.diff`   pixel comparison with regions, shift probe, attribution
* :mod:`core.vision.render` HTML prototype -> reference PNG via headless Chrome/Edge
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
from core.vision.png import Image, PngError, read_png, write_png
from core.vision.render import find_browser, render_html, render_html_many

__all__ = [
    "Box",
    "CompareOptions",
    "Image",
    "PngError",
    "compare_files",
    "compare_images",
    "diff_overlay",
    "find_browser",
    "read_png",
    "render_html",
    "render_html_many",
    "write_png",
    "write_preview",
    "write_report",
]
