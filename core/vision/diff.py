"""Pixel-level comparison for the workbench's visual loops.

Three comparison chains matter, and all three end in this module:

    reference (HTML render / supplied PNG)
            vs  editor canvas (EEZ Studio's LVGL render)
            vs  SDL frame     (the simulator's exact pixels)

A boolean "looks the same" is useless to an agent that has to fix the screen.
So the report answers the questions a fix needs:

* **how much** differs          -> changed_pixels, diff_ratio, mean/max abs diff
* **where** it differs          -> connected regions + per-widget boxes
* **how** it differs            -> per region: colour delta, best-fit shift,
                                   coverage ("the whole box is different" means a
                                   missing/extra widget, not a style tweak)

Everything is computed from raw RGBA; no image library is required.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from core.vision.png import Image, read_png, write_png

__all__ = [
    "CompareOptions",
    "Box",
    "compare_images",
    "compare_files",
    "write_preview",
    "diff_overlay",
]


@dataclass
class CompareOptions:
    """Knobs of the comparator. The defaults are tuned for a 160x128 LCD."""

    threshold: int = 16           # per-channel max delta that still counts as "same"
    ignore_alpha: bool = True     # LVGL screens are opaque; alpha noise is not real
    max_ratio: float = 0.005      # 0.5% of pixels may differ and still pass
    max_mean: float = 2.0         # mean |Δ| per channel must stay below this
    require_size_match: bool = True
    resize_mismatched: bool = False  # nearest-neighbour resize current -> reference
    shift_search: int = 6         # px radius of the best-fit shift probe (0 = off)
    region_min_pixels: int = 6    # ignore speckle smaller than this
    region_merge_gap: int = 2     # merge regions whose bboxes are this close
    top_regions: int = 12
    grid_tile: int = 20           # tile size of the coarse "where" map (0 = off)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "CompareOptions":
        opts = cls()
        for key, value in (data or {}).items():
            if hasattr(opts, key) and value is not None:
                setattr(opts, key, value)
        return opts


@dataclass
class Box:
    """A named rectangle the caller wants attributed (e.g. one IR widget)."""

    id: str
    x: int
    y: int
    w: int
    h: int
    kind: str = ""


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _clamp(v: int, lo: int, hi: int) -> int:
    return lo if v < lo else (hi if v > hi else v)


def _bbox_of(points: Iterable[tuple[int, int]], width: int) -> list[int] | None:
    minx = miny = 1 << 30
    maxx = maxy = -1
    for x, y in points:
        if x < minx:
            minx = x
        if y < miny:
            miny = y
        if x > maxx:
            maxx = x
        if y > maxy:
            maxy = y
    if maxx < 0:
        return None
    return [minx, miny, maxx - minx + 1, maxy - miny + 1]


def _dominant_color(image: Image) -> tuple[int, int, int, int]:
    """Most common colour sampled on a coarse grid (cheap background probe)."""
    counts: dict[tuple[int, int, int], int] = {}
    step = max(1, min(image.width, image.height) // 24)
    for y in range(0, image.height, step):
        for x in range(0, image.width, step):
            r, g, b, _ = image.pixel(x, y)
            key = (r, g, b)
            counts[key] = counts.get(key, 0) + 1
    best = max(counts.items(), key=lambda kv: kv[1])[0] if counts else (0, 0, 0)
    return (best[0], best[1], best[2], 255)


def _foreground(image: Image, bg: tuple[int, int, int, int], tol: int = 12) -> dict[str, Any]:
    br, bg_, bb, _ = bg
    minx = miny = 1 << 30
    maxx = maxy = -1
    count = 0
    px = image.pixels
    stride = image.width * 4
    for y in range(image.height):
        row = y * stride
        for x in range(image.width):
            i = row + x * 4
            if (
                abs(px[i] - br) > tol
                or abs(px[i + 1] - bg_) > tol
                or abs(px[i + 2] - bb) > tol
            ):
                count += 1
                if x < minx:
                    minx = x
                if x > maxx:
                    maxx = x
                if y < miny:
                    miny = y
                if y > maxy:
                    maxy = y
    if maxx < 0:
        return {"bbox": None, "center": None, "pixels": 0, "background": list(bg[:3])}
    return {
        "bbox": [minx, miny, maxx - minx + 1, maxy - miny + 1],
        "center": [round((minx + maxx + 1) / 2.0, 3), round((miny + maxy + 1) / 2.0, 3)],
        "pixels": count,
        "background": list(bg[:3]),
    }


def _components(mask: bytearray, width: int, height: int, min_pixels: int) -> list[dict[str, Any]]:
    """8-connected components of the change mask, filtered by size."""
    seen = bytearray(len(mask))
    out: list[dict[str, Any]] = []
    stack: list[int] = []
    for start in range(len(mask)):
        if not mask[start] or seen[start]:
            continue
        seen[start] = 1
        stack.append(start)
        minx = miny = 1 << 30
        maxx = maxy = -1
        count = 0
        while stack:
            idx = stack.pop()
            y, x = divmod(idx, width)
            count += 1
            if x < minx:
                minx = x
            if x > maxx:
                maxx = x
            if y < miny:
                miny = y
            if y > maxy:
                maxy = y
            x0 = x - 1 if x > 0 else 0
            x1 = x + 1 if x + 1 < width else width - 1
            for ny in (y - 1, y, y + 1):
                if ny < 0 or ny >= height:
                    continue
                base = ny * width
                for nx in range(x0, x1 + 1):
                    ni = base + nx
                    if mask[ni] and not seen[ni]:
                        seen[ni] = 1
                        stack.append(ni)
        if count >= min_pixels:
            out.append(
                {
                    "x": minx,
                    "y": miny,
                    "w": maxx - minx + 1,
                    "h": maxy - miny + 1,
                    "pixels": count,
                }
            )
    out.sort(key=lambda r: r["pixels"], reverse=True)
    return out


def _merge_regions(regions: list[dict[str, Any]], gap: int) -> list[dict[str, Any]]:
    """Merge boxes that are within ``gap`` px of each other (glyph -> word)."""
    if gap <= 0 or not regions:
        return regions
    merged = True
    while merged:
        merged = False
        for i in range(len(regions)):
            for j in range(i + 1, len(regions)):
                a, b = regions[i], regions[j]
                if (
                    a["x"] - gap <= b["x"] + b["w"]
                    and b["x"] - gap <= a["x"] + a["w"]
                    and a["y"] - gap <= b["y"] + b["h"]
                    and b["y"] - gap <= a["y"] + a["h"]
                ):
                    nx = min(a["x"], b["x"])
                    ny = min(a["y"], b["y"])
                    regions[i] = {
                        "x": nx,
                        "y": ny,
                        "w": max(a["x"] + a["w"], b["x"] + b["w"]) - nx,
                        "h": max(a["y"] + a["h"], b["y"] + b["h"]) - ny,
                        "pixels": a["pixels"] + b["pixels"],
                    }
                    regions.pop(j)
                    merged = True
                    break
            if merged:
                break
    regions.sort(key=lambda r: r["pixels"], reverse=True)
    return regions


def _region_stats(
    ref: Image,
    cur: Image,
    box: tuple[int, int, int, int],
    threshold: int,
    ignore_alpha: bool,
) -> dict[str, Any]:
    x, y, w, h = box
    x = max(0, x)
    y = max(0, y)
    w = min(w, ref.width - x)
    h = min(h, ref.height - y)
    if w <= 0 or h <= 0:
        return {"pixels": 0, "total": 0, "ratio": 0.0}
    rp, cp = ref.pixels, cur.pixels
    stride = ref.width * 4
    changed = 0
    sr = sg = sb = cr = cg = cb = 0
    total_abs = 0
    for yy in range(y, y + h):
        base = yy * stride
        for xx in range(x, x + w):
            i = base + xx * 4
            r0, g0, b0 = rp[i], rp[i + 1], rp[i + 2]
            r1, g1, b1 = cp[i], cp[i + 1], cp[i + 2]
            sr += r0
            sg += g0
            sb += b0
            cr += r1
            cg += g1
            cb += b1
            d = abs(r0 - r1)
            dg = abs(g0 - g1)
            if dg > d:
                d = dg
            db = abs(b0 - b1)
            if db > d:
                d = db
            if not ignore_alpha:
                da = abs(rp[i + 3] - cp[i + 3])
                if da > d:
                    d = da
            total_abs += d
            if d > threshold:
                changed += 1
    n = w * h
    mean_ref = (sr / n, sg / n, sb / n)
    mean_cur = (cr / n, cg / n, cb / n)
    delta = math.dist(mean_ref, mean_cur)
    return {
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "total": n,
        "pixels": changed,
        "ratio": round(changed / n, 6) if n else 0.0,
        "mean_ref": [round(v, 2) for v in mean_ref],
        "mean_cur": [round(v, 2) for v in mean_cur],
        "color_delta": round(delta, 3),
        "mean_abs": round(total_abs / n, 3) if n else 0.0,
    }


def _best_shift(
    ref: Image,
    cur: Image,
    box: tuple[int, int, int, int],
    radius: int,
    threshold: int,
) -> dict[str, Any] | None:
    """Find (dx, dy) that makes `cur` line up with `ref` best inside the box.

    This is what turns "42 pixels differ" into "the block is 2 px to the right",
    which is an actionable instruction for the agent. A shift is only reported
    when it actually explains a good part of the difference: a 5%-better fit is
    noise from antialiasing, and telling the agent to move a widget because of
    it would be worse than saying nothing.
    """
    if radius <= 0:
        return None
    bx, by, bw, bh = box
    x0 = _clamp(bx, 0, ref.width - 1)
    y0 = _clamp(by, 0, ref.height - 1)
    x1 = _clamp(bx + bw, 1, ref.width)
    y1 = _clamp(by + bh, 1, ref.height)
    if x1 <= x0 or y1 <= y0:
        return None
    rp, cp = ref.pixels, cur.pixels
    w, h = ref.width, ref.height
    stride = w * 4
    baseline = 0
    best = None
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            sy0 = y0 + dy
            sy1 = y1 + dy
            sx0 = x0 + dx
            sx1 = x1 + dx
            if sy0 < 0 or sy1 > h or sx0 < 0 or sx1 > w:
                continue
            hits = 0
            total = 0
            for yy in range(y0, y1):
                rrow = yy * stride
                crow = (yy + dy) * stride
                for xx in range(x0, x1):
                    ri = rrow + xx * 4
                    ci = crow + (xx + dx) * 4
                    d = abs(rp[ri] - cp[ci])
                    dg = abs(rp[ri + 1] - cp[ci + 1])
                    if dg > d:
                        d = dg
                    db = abs(rp[ri + 2] - cp[ci + 2])
                    if db > d:
                        d = db
                    total += 1
                    if d <= threshold:
                        hits += 1
            if dx == 0 and dy == 0:
                baseline = total - hits
            if best is None or hits > best[0]:
                best = (hits, dx, dy)
    if best is None:
        return None
    hits, dx, dy = best
    if dx == 0 and dy == 0:
        return None
    if baseline <= 0:
        return None
    shifted_miss = (x1 - x0) * (y1 - y0) - hits
    improvement = (baseline - shifted_miss) / baseline
    if improvement < 0.35:
        return None
    return {"dx": dx, "dy": dy, "improvement": round(improvement, 4)}


def _hint(stats: dict[str, Any], shift: dict[str, Any] | None) -> str:
    ratio = float(stats.get("ratio", 0.0))
    delta = float(stats.get("color_delta", 0.0))
    if ratio >= 0.98:
        return "whole box differs: widget missing, extra, or fully recoloured"
    notes: list[str] = []
    if shift and (shift.get("dx") or shift.get("dy")):
        notes.append(f"content shifted ({shift['dx']:+d},{shift['dy']:+d}) px")
    if delta >= 25.0 and ratio >= 0.05:
        notes.append(f"colour changed (mean rgb delta {delta:.0f})")
    elif delta >= 12.0 and ratio >= 0.2:
        notes.append(f"colour delta {delta:.0f} with {ratio * 100:.0f}% of the box changed")
    if not notes:
        if ratio >= 0.6:
            notes.append("most of the box differs: wrong size, wrong content or occlusion")
        elif ratio >= 0.12:
            notes.append("diffuse differences: font rasterisation / antialiasing, not a layout error")
        else:
            notes.append("small local differences")
    return "; ".join(notes)


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------


def compare_images(
    ref: Image,
    cur: Image,
    options: CompareOptions | None = None,
    boxes: Sequence[Box] | None = None,
    reference_path: str = "",
    current_path: str = "",
) -> dict[str, Any]:
    """Compare two images and return a fix-oriented JSON report."""
    opts = options or CompareOptions()
    if ref.size() != cur.size():
        if opts.resize_mismatched:
            cur_cmp = cur.resize_nearest(ref.width, ref.height)
            resized = True
        else:
            cur_cmp = None
            resized = False
    else:
        cur_cmp = cur
        resized = False

    report: dict[str, Any] = {
        "reference": {"path": reference_path, "width": ref.width, "height": ref.height},
        "current": {"path": current_path, "width": cur.width, "height": cur.height},
        "size_match": ref.size() == cur.size(),
        "resized_for_comparison": resized,
        "threshold": opts.threshold,
        "thresholds": {
            "max_diff_ratio": opts.max_ratio,
            "max_mean_abs_diff": opts.max_mean,
            "require_size_match": opts.require_size_match,
            "pixel_diff_threshold": opts.threshold,
        },
    }
    if cur_cmp is None:
        report.update(
            {
                "changed_pixels": None,
                "total_pixels": ref.width * ref.height,
                "diff_ratio": None,
                "mean_abs_diff": None,
                "pass": False,
                "failure_reasons": [
                    f"size mismatch: reference {ref.size()} vs current {cur.size()}"
                    " (set resize_mismatched=true to compare anyway)"
                ],
            }
        )
        return report

    rp, cp = ref.pixels, cur_cmp.pixels
    n = ref.width * ref.height
    mask = bytearray(n)
    changed = 0
    total_abs = 0
    max_abs = 0
    sums = [0, 0, 0]
    minx = miny = 1 << 30
    maxx = maxy = -1
    for idx in range(n):
        i = idx * 4
        r0, g0, b0 = rp[i], rp[i + 1], rp[i + 2]
        r1, g1, b1 = cp[i], cp[i + 1], cp[i + 2]
        dr = abs(r0 - r1)
        dg = abs(g0 - g1)
        db = abs(b0 - b1)
        sums[0] += dr
        sums[1] += dg
        sums[2] += db
        d = dr if dr > dg else dg
        if db > d:
            d = db
        if not opts.ignore_alpha:
            da = abs(rp[i + 3] - cp[i + 3])
            if da > d:
                d = da
        total_abs += d
        if d > max_abs:
            max_abs = d
        if d > opts.threshold:
            changed += 1
            mask[idx] = 1
            x = idx % ref.width
            y = idx // ref.width
            if x < minx:
                minx = x
            if x > maxx:
                maxx = x
            if y < miny:
                miny = y
            if y > maxy:
                maxy = y
    mean_abs = total_abs / n if n else 0.0
    diff_ratio = changed / n if n else 0.0
    report.update(
        {
            "changed_pixels": changed,
            "total_pixels": n,
            "diff_ratio": round(diff_ratio, 6),
            "mean_abs_diff": round(mean_abs, 4),
            "max_abs_diff": max_abs,
            "mean_abs_by_channel": [round(s / n, 4) for s in sums],
            "diff_bbox": [minx, miny, maxx - minx + 1, maxy - miny + 1] if maxx >= 0 else None,
        }
    )

    # --- regions -----------------------------------------------------------
    regions: list[dict[str, Any]] = []
    if 0 < changed < n * 0.6:
        regions = _components(mask, ref.width, ref.height, opts.region_min_pixels)
        regions = _merge_regions(regions, opts.region_merge_gap)
        detailed: list[dict[str, Any]] = []
        for region in regions[: max(1, opts.top_regions)]:
            stats = _region_stats(
                ref, cur_cmp, (region["x"], region["y"], region["w"], region["h"]),
                opts.threshold, opts.ignore_alpha,
            )
            shift = _best_shift(
                ref, cur_cmp, (region["x"], region["y"], region["w"], region["h"]),
                opts.shift_search, opts.threshold,
            )
            if shift:
                stats["shift"] = shift
            stats["hint"] = _hint(stats, shift)
            detailed.append(stats)
        regions = detailed
    elif changed:
        report["global_mismatch"] = True
        report["global_hint"] = "almost every pixel differs: wrong screen, wrong theme or no render at all"
    report["region_count"] = len(regions)
    report["regions"] = regions

    # --- coarse grid -------------------------------------------------------
    # Connected regions collapse into one blob as soon as a full-width bar
    # differs (everything touches it). A tile map keeps spatial locality even
    # inside such a blob: "tiles (2,0) and (6,5) are the bad ones".
    if opts.grid_tile > 0 and changed:
        cells: list[dict[str, Any]] = []
        tile = max(4, int(opts.grid_tile))
        for ty in range(0, ref.height, tile):
            for tx in range(0, ref.width, tile):
                tw = min(tile, ref.width - tx)
                th = min(tile, ref.height - ty)
                pixels = 0
                for yy in range(ty, ty + th):
                    base = yy * ref.width
                    for xx in range(tx, tx + tw):
                        if mask[base + xx]:
                            pixels += 1
                if pixels:
                    cells.append(
                        {
                            "col": tx // tile,
                            "row": ty // tile,
                            "x": tx,
                            "y": ty,
                            "w": tw,
                            "h": th,
                            "pixels": pixels,
                            "ratio": round(pixels / (tw * th), 4),
                        }
                    )
        cells.sort(key=lambda c: c["ratio"], reverse=True)
        report["grid"] = {"tile": tile, "cells": cells[:16], "cells_total": len(cells)}

    # --- per-widget attribution -------------------------------------------
    if boxes:
        box_reports: list[dict[str, Any]] = []
        for box in boxes:
            stats = _region_stats(
                ref, cur_cmp, (box.x, box.y, box.w, box.h),
                opts.threshold, opts.ignore_alpha,
            )
            shift = _best_shift(
                ref, cur_cmp, (box.x, box.y, box.w, box.h),
                opts.shift_search, opts.threshold,
            )
            if shift:
                stats["shift"] = shift
            stats["id"] = box.id
            stats["kind"] = box.kind
            stats["hint"] = _hint(stats, shift)
            if stats.get("pixels"):
                box_reports.append(stats)
        box_reports.sort(key=lambda b: b.get("pixels", 0), reverse=True)
        report["boxes"] = box_reports

    # --- foreground (coarse layout sanity) --------------------------------
    ref_bg = _dominant_color(ref)
    cur_bg = _dominant_color(cur_cmp)
    ref_fg = _foreground(ref, ref_bg)
    cur_fg = _foreground(cur_cmp, cur_bg)
    bg_delta = math.dist(ref_bg[:3], cur_bg[:3])
    report["background"] = {
        "reference": list(ref_bg[:3]),
        "current": list(cur_bg[:3]),
        "delta": round(bg_delta, 2),
    }
    report["foreground"] = {
        "reference": ref_fg,
        "current": cur_fg,
        "center_offset": (
            [round(cur_fg["center"][0] - ref_fg["center"][0], 3),
             round(cur_fg["center"][1] - ref_fg["center"][1], 3)]
            if ref_fg["center"] and cur_fg["center"] else None
        ),
    }
    notes: list[str] = []
    if bg_delta >= 12.0 and diff_ratio >= 0.02:
        notes.append(
            "dominant background differs: "
            f"#{ref_bg[0]:02x}{ref_bg[1]:02x}{ref_bg[2]:02x} vs "
            f"#{cur_bg[0]:02x}{cur_bg[1]:02x}{cur_bg[2]:02x} "
            f"(delta {bg_delta:.0f}); a systematic theme/background difference, "
            "not a widget-layout error"
        )
    report["notes"] = notes

    reasons: list[str] = []
    if report["size_match"] is False and opts.require_size_match and not resized:
        reasons.append("size mismatch")
    if diff_ratio > opts.max_ratio:
        reasons.append(
            f"diff_ratio {diff_ratio:.4f} > {opts.max_ratio} ({changed} px of {n})"
        )
    if mean_abs > opts.max_mean:
        reasons.append(f"mean_abs_diff {mean_abs:.3f} > {opts.max_mean}")
    report["pass"] = not reasons
    report["failure_reasons"] = reasons
    report["verdict"] = "identical" if changed == 0 else ("pass" if report["pass"] else "different")
    worst_box = None
    if report.get("boxes"):
        worst_box = report["boxes"][0]
    report["summary"] = (
        f"{changed}/{n} px ({diff_ratio * 100:.2f}%) differ, mean |delta| {mean_abs:.2f}"
        + (f"; worst widget '{worst_box['id']}' {worst_box['ratio'] * 100:.0f}% of its box"
           if worst_box else "")
        + (f"; {len(regions)} regions" if regions else "")
    )
    return report


def compare_files(
    reference: str | Path,
    current: str | Path,
    options: CompareOptions | None = None,
    boxes: Sequence[Box] | None = None,
) -> dict[str, Any]:
    ref = read_png(reference)
    cur = read_png(current)
    return compare_images(
        ref, cur, options, boxes,
        reference_path=str(reference), current_path=str(current),
    )


# ---------------------------------------------------------------------------
# images
# ---------------------------------------------------------------------------


def diff_overlay(current: Image, reference: Image, threshold: int = 16) -> Image:
    """The current frame with changed pixels painted red and the rest dimmed.

    A raw heat map hides what you are fixing; this keeps the screen readable
    while pointing at every pixel that is wrong.
    """
    out = Image(current.width, current.height, bytearray(current.pixels))
    if current.size() != reference.size():
        return out
    op, rp = out.pixels, reference.pixels
    for idx in range(current.width * current.height):
        i = idx * 4
        d = abs(op[i] - rp[i])
        dg = abs(op[i + 1] - rp[i + 1])
        if dg > d:
            d = dg
        db = abs(op[i + 2] - rp[i + 2])
        if db > d:
            d = db
        if d > threshold:
            op[i] = 255
            op[i + 1] = 32
            op[i + 2] = 48
            op[i + 3] = 255
        else:
            op[i] = op[i] // 2 + 32
            op[i + 1] = op[i + 1] // 2 + 32
            op[i + 2] = op[i + 2] // 2 + 32
            op[i + 3] = 255
    return out


def write_preview(
    path: str | Path,
    reference: Image,
    current: Image,
    threshold: int = 16,
    scale: int = 1,
    gap: int = 8,
) -> Path:
    """Write ``[reference | current | diff overlay]`` side by side."""
    overlay = diff_overlay(current, reference, threshold)
    panels = [reference, current, overlay]
    if scale > 1:
        panels = [p.resize_nearest(p.width * scale, p.height * scale) for p in panels]
    width = sum(p.width for p in panels) + gap * (len(panels) + 1)
    height = panels[0].height + gap * 2
    canvas = Image.new(width, height, (32, 32, 36, 255))
    x = gap
    for panel in panels:
        canvas.paste(panel, x, gap)
        x += panel.width + gap
    return write_png(path, canvas)


def boxes_from_ir(ir: dict[str, Any], screen: str) -> list[Box]:
    """Flatten one IR screen's widget tree into absolutes boxes for attribution.

    The IR stores child coordinates relative to their parent; the pixels on
    screen are absolute, so the tree is walked with an offset.
    """
    by_parent: dict[str, list[dict[str, Any]]] = {}
    for widget in ir.get("screens", []):
        if widget.get("id") != screen:
            continue
        for w in widget.get("widgets", []):
            by_parent.setdefault(str(w.get("parent") or "root"), []).append(w)
    out: list[Box] = []

    def walk(parent: str, ox: int, oy: int, depth: int) -> None:
        if depth > 16:
            return
        for w in by_parent.get(parent, []):
            props = w.get("props") or {}
            x = int(props.get("x", 0) or 0)
            y = int(props.get("y", 0) or 0)
            cw = int(props.get("w", 0) or 0)
            ch = int(props.get("h", 0) or 0)
            out.append(Box(str(w.get("id")), ox + x, oy + y, cw, ch, str(w.get("type", ""))))
            walk(str(w.get("id")), ox + x, oy + y, depth + 1)

    walk("root", 0, 0, 0)
    return out


def write_report(path: str | Path, report: dict[str, Any]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target