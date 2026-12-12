"""Visual verification, standard library only.

* :mod:`tools.vision.png`    PNG decode/encode (no Pillow, no zlib headers)
* :mod:`tools.vision.diff`   pixel comparison with regions, shift probe, attribution
* :mod:`tools.vision.render` HTML prototype -> reference PNG via headless Chrome/Edge
"""

from tools.vision.heatmap import HeatmapOptions, create_heatmap, heatmap_from_images
from tools.vision.diff import (
    Box,
    CompareOptions,
    compare_files,
    compare_images,
    diff_overlay,
    write_preview,
    write_report,
)
from tools.vision.png import Image, PngError, read_png, write_png
from tools.vision.render import find_browser, render_html, render_html_many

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
