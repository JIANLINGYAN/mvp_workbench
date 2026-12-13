#!/usr/bin/env python3
"""Headless visual verification CLI.

    python -m middleware.tooling.vision.cli compare REF.png CUR.png [--out report.json] [--preview p.png]
    python -m middleware.tooling.vision.cli render --html ref.html --out ref.png --width 160 --height 120
    python -m middleware.tooling.vision.cli selftest

Every command prints one JSON object on stdout and exits:
    0 = pass / ok
    1 = compared but different
    2 = usage or I/O error
"""

from __future__ import annotations

import argparse
import json
import runpy
import sys
from pathlib import Path
from typing import Any

# Allow both:  python -m middleware.tooling.vision.cli   and   python middleware/tooling/vision/cli.py
_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from middleware.tooling.vision import (
    CompareOptions,
    HeatmapOptions,
    compare_files,
    create_heatmap,
    write_preview,
    write_report,
)
from middleware.tooling.vision.render import render_html, render_html_many


def _print(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_compare(args: argparse.Namespace) -> int:
    opts = CompareOptions(
        threshold=args.threshold,
        max_ratio=args.max_ratio,
        max_mean=args.max_mean,
        shift_search=args.shift_search,
    )
    try:
        report = compare_files(args.reference, args.current, opts)
    except (OSError, ValueError) as exc:
        _print({"ok": False, "error": str(exc)})
        return 2

    if args.out:
        write_report(args.out, report)
    if args.preview:
        from middleware.tooling.vision import diff_overlay, read_png

        ref = read_png(args.reference)
        cur = read_png(args.current)
        write_preview(args.preview, ref, cur, threshold=args.threshold, scale=args.scale)

    summary = {
        "ok": True,
        "pass": report.get("pass", False),
        "verdict": report.get("verdict", ""),
        "changed_pixels": report.get("changed_pixels"),
        "diff_ratio": report.get("diff_ratio"),
        "mean_abs_diff": report.get("mean_abs_diff"),
        "size_match": report.get("size_match"),
        "reasons": report.get("reasons", []),
        "hint": report.get("hint", ""),
        "report": str(args.out) if args.out else None,
        "preview": str(args.preview) if args.preview else None,
    }
    if args.verbose:
        summary["full"] = report
    _print(summary)
    return 0 if summary["pass"] else 1


def cmd_render(args: argparse.Namespace) -> int:
    try:
        info = render_html(
            args.html,
            args.out,
            args.width,
            args.height,
            browser=args.browser,
            query=args.query,
        )
    except (OSError, RuntimeError) as exc:
        _print({"ok": False, "error": str(exc)})
        return 2
    _print({"ok": True, **info})
    return 0


def cmd_heatmap(args: argparse.Namespace) -> int:
    opts = HeatmapOptions(threshold=args.threshold, scale=args.scale, mode=args.mode)
    try:
        stats = create_heatmap(args.reference, args.current, args.out, options=opts)
    except (OSError, ValueError) as exc:
        _print({"ok": False, "error": str(exc)})
        return 2
    _print(stats)
    return 0


def cmd_render_many(args: argparse.Namespace) -> int:
    queries = [q.strip() for q in args.queries.split(",") if q.strip()]
    try:
        info = render_html_many(
            args.html, args.out, args.width, args.height, queries,
            browser=args.browser,
        )
    except (OSError, RuntimeError) as exc:
        _print({"ok": False, "error": str(exc)})
        return 2
    _print({"ok": True, **info})
    return 0


def cmd_selftest(_args: argparse.Namespace) -> int:
    path = Path(__file__).resolve().parent / "selftest.py"
    if not path.is_file():
        _print({"ok": False, "error": f"selftest not found: {path}"})
        return 2
    sys.argv = [str(path)]
    try:
        runpy.run_path(str(path), run_name="__main__")
    except SystemExit as exc:
        return int(exc.code or 0)
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="middleware.tooling.vision.cli", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("compare", help="pixel-compare two PNGs")
    c.add_argument("reference")
    c.add_argument("current")
    c.add_argument("--out", help="write the full JSON report here")
    c.add_argument("--preview", help="write a reference|current|diff sheet here")
    c.add_argument("--scale", type=int, default=1, help="preview upscale factor")
    c.add_argument("--threshold", type=int, default=16)
    c.add_argument("--max-ratio", type=float, default=0.005)
    c.add_argument("--max-mean", type=float, default=2.0)
    c.add_argument("--shift-search", type=int, default=6)
    c.add_argument("--verbose", action="store_true", help="include the full report")
    c.set_defaults(func=cmd_compare)

    h = sub.add_parser("heatmap", help="write a diff/overlay/side-by-side heatmap PNG")
    h.add_argument("reference")
    h.add_argument("current")
    h.add_argument("--out", required=True)
    h.add_argument("--mode", choices=["diff", "overlay", "side-by-side"], default="diff")
    h.add_argument("--threshold", type=int, default=16)
    h.add_argument("--scale", type=int, default=1)
    h.set_defaults(func=cmd_heatmap)

    r = sub.add_parser("render", help="render an HTML prototype to a PNG")
    r.add_argument("--html", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--width", type=int, required=True)
    r.add_argument("--height", type=int, required=True)
    r.add_argument("--browser", default=None)
    r.add_argument("--query", default=None, help="e.g. 'page=main&focus=1'")
    r.set_defaults(func=cmd_render)

    rm = sub.add_parser("render-many", help="render one HTML at several queries")
    rm.add_argument("--html", required=True)
    rm.add_argument("--out", required=True, help="output directory")
    rm.add_argument("--width", type=int, required=True)
    rm.add_argument("--height", type=int, required=True)
    rm.add_argument("--queries", required=True, help="comma separated")
    rm.add_argument("--browser", default=None)
    rm.set_defaults(func=cmd_render_many)

    s = sub.add_parser("selftest", help="run tests/vision_selftest.py")
    s.set_defaults(func=cmd_selftest)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
