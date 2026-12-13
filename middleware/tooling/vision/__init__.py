"""Visual verification, standard library only.

* :mod:`middleware.tooling.vision.png`    PNG decode/encode (no Pillow, no zlib headers)
* :mod:`middleware.tooling.vision.diff`   pixel comparison with regions, shift probe, attribution
* :mod:`middleware.tooling.vision.render` HTML prototype -> reference PNG via headless Chrome/Edge
"""

from middleware.tooling.vision.heatmap import HeatmapOptions, create_heatmap, heatmap_from_images
from middleware.tooling.vision.diff import (
    Box,
    CompareOptions,
    compare_files,
    compare_images,
    diff_overlay,
    write_preview,
    write_report,
)
from middleware.tooling.vision.png import Image, PngError, read_png, write_png
from middleware.tooling.vision.render import find_browser, render_html, render_html_many

__all__ = [
    "Box",
    "HeatmapOptions",
    "create_heatmap",
    "heatmap_from_images",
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
