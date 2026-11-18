#!/usr/bin/env python3
"""Refresh the layout-XML style-property vocabulary from EEZ's own catalogue.

    python tools/refresh-layout-style-props.py [--dry-run]

`layout-xml.ts` accepts LVGL style property names and rejects unknown ones so a
typo ("text-colour") cannot look applied. That allowlist must not drift from
what the designer can actually store, or `get_layout_xml` would emit markup its
own parser refuses. The source of truth is
`eez-studio/packages/project-editor/lvgl/style-catalog.tsx`; this script unions
its `name: "..."` entries into `STYLE_PROPS` and keeps the literal sorted.

Geometry/text names that the markup treats as node attributes are excluded, and
nothing is ever removed (older LVGL 8 spellings stay valid for old designs).
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
CATALOG = ROOT / "eez-studio/packages/project-editor/lvgl/style-catalog.tsx"
TARGET = ROOT / "eez-studio/packages/mvp-bridge/layout-xml.ts"

# Handled as node attributes by the markup, so they must not be style entries.
NODE_ATTRIBUTES = {
    "x", "y", "w", "h", "width", "height", "text", "value", "min", "max",
    "mode", "rotation", "long_mode", "image", "src", "visible", "hidden",
    "clickable", "knob",
}


def main(argv: list[str]) -> int:
    dry_run = "--dry-run" in argv
    catalog = CATALOG.read_text(encoding="utf-8")
    names = sorted(set(re.findall(r'name: "([a-z0-9_]+)"', catalog)))
    wanted = [name for name in names if name not in NODE_ATTRIBUTES]

    text = TARGET.read_text(encoding="utf-8")
    match = re.search(r"export const STYLE_PROPS = new Set\(\[(.*?)\]\);", text, re.S)
    if not match:
        print("cannot find STYLE_PROPS in", TARGET, file=sys.stderr)
        return 1
    current = set(re.findall(r'"([a-z0-9_]+)"', match.group(1)))
    missing = sorted(set(wanted) - current)
    print(f"catalogue names: {len(names)}; style vocabulary: {len(current)}; missing: {len(missing)}")
    if missing:
        print("  " + ", ".join(missing))
    if dry_run or not missing:
        return 0

    merged = sorted(current | set(wanted))
    lines = []
    for i in range(0, len(merged), 8):
        chunk = ", ".join(f'"{name}"' for name in merged[i:i + 8])
        lines.append("    " + chunk + ("," if i + 8 < len(merged) else ""))
    replacement = "export const STYLE_PROPS = new Set([\n" + "\n".join(lines) + "\n]);"
    TARGET.write_text(text[:match.start()] + replacement + text[match.end():], encoding="utf-8")
    print(f"rewrote STYLE_PROPS with {len(merged)} names; rebuild the bridge to apply it")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))