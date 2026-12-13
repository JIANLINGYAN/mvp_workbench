"""Pixel heatmaps for the visual iteration loop.

The comparator answers "how much / where"; a heatmap answers "show me".  It is
still standard-library only: every pixel is computed from the decoded RGBA.

Modes:
* ``diff``          dark canvas, heat colours only (best for "what moved")
* ``overlay``        dimmed reference + heat (best for "which widget")
* ``side-by-side``   reference | current (best for human review)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from middleware.tooling.vision.png import Image, read_png, write_png

__all__ = ["HeatmapOptions", "heatmap_from_images", "create_heatmap"]


@dataclass
class HeatmapOptions:
    threshold: int = 16
    scale: int = 1
    mode: str = "diff"  # diff | overlay | side-by-side

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "HeatmapOptions":
        opts = cls()
        for key, value in (data or {}).items():
            if hasattr(opts, key) and value is not None:
                setattr(opts, key, value)
        return opts


#: dark -> blue -> cyan -> green -> yellow -> red
_STOPS = [
    (0.00, (18, 20, 26)),
    (0.18, (26, 74, 140)),
    (0.38, (20, 160, 200)),
    (0.58, (70, 195, 110)),
    (0.78, (240, 200, 60)),
    (1.00, (225, 55, 45)),
]


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return lo if v < lo else (hi if v > hi else v)


def _heat(t: float) -> tuple[int, int, int]:
    t = _clamp(t)
    for i in range(1, len(_STOPS)):
        t0, c0 = _STOPS[i - 1]
        t1, c1 = _STOPS[i]
        if t <= t1:
            k = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
            return tuple(int(c0[j] + (c1[j] - c0[j]) * k) for j in range(3))  # type: ignore[return-value]
    return _STOPS[-1][1]


def _delta(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> int:
    # Ignore a fully transparent pixel matching another transparent pixel.
    if a[3] == 0 and b[3] == 0:
        return 0
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2]), abs(a[3] - b[3]))


def heatmap_from_images(
    reference: Image,
    current: Image,
    options: HeatmapOptions | None = None,
) -> tuple[Image, dict[str, Any]]:
    opts = options or HeatmapOptions()
    if reference.size() != current.size():
        raise ValueError(f"size mismatch: {reference.size()} vs {current.size()}")
    scale = max(1, int(opts.scale))
    width, height = reference.size()
    out_w, out_h = width * scale, height * scale
    threshold = int(opts.threshold)

    if opts.mode == "side-by-side":
        gap = 4
        out = Image.new(width * 2 + gap, height, (12, 13, 16, 255))
        out.paste(reference, 0, 0)
        out.paste(current, width + gap, 0)
        if scale > 1:
            out = out.resize_nearest((width * 2 + gap) * scale, out_h)
        return out, {"mode": "side-by-side", "changed_pixels": 0, "diff_ratio": 0.0, "max_delta": 0}

    out = Image.new(out_w, out_h, (0, 0, 0, 255))
    changed = 0
    total = width * height
    max_delta = 0
    peak = 0
    for y in range(height):
        for x in range(width):
            ref = reference.pixel(x, y)
            cur = current.pixel(x, y)
            delta = _delta(ref, cur)
            if delta > max_delta:
                max_delta = delta
            if delta > threshold:
                changed += 1
            t = 0.0 if delta <= threshold else _clamp((delta - threshold) / max(1, 255 - threshold))
            if delta > peak:
                peak = delta
            if opts.mode == "overlay":
                heat = _heat(t)
                base = (int(ref[0] * 0.38), int(ref[1] * 0.38), int(ref[2] * 0.38))
                color = (
                    int(base[0] + (heat[0] - base[0]) * (0.35 + 0.65 * t)),
                    int(base[1] + (heat[1] - base[1]) * (0.35 + 0.65 * t)),
                    int(base[2] + (heat[2] - base[2]) * (0.35 + 0.65 * t)),
                    255,
                )
            else:
                color = (*_heat(t), 255)
            for sy in range(scale):
                for sx in range(scale):
                    out.set_pixel(x * scale + sx, y * scale + sy, color)
    stats = {
        "mode": opts.mode,
        "width": out_w,
        "height": out_h,
        "changed_pixels": changed,
        "diff_ratio": (changed / total) if total else 0.0,
        "max_delta": max_delta,
        "threshold": threshold,
        "scale": scale,
    }
    return out, stats


def create_heatmap(
    reference: str | Path,
    current: str | Path,
    out: str | Path,
    *,
    options: HeatmapOptions | None = None,
) -> dict[str, Any]:
    opts = options or HeatmapOptions()
    ref = read_png(reference)
    cur = read_png(current)
    image, stats = heatmap_from_images(ref, cur, opts)
    target = write_png(out, image)
    stats.update({"ok": True, "out": str(target), "reference": str(reference), "current": str(current)})
    return stats
