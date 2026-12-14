#!/usr/bin/env python3
"""Generate the LVGL 9.5.0 API vocabulary manifest used by the aiui UI markup.

The manifest is a *reference* of what the pinned LVGL version actually offers.
The UI markup validator only exposes a curated subset of it, but every exposed
token must exist here.  Generating the manifest from the vendored LVGL source
keeps the subset honest: no hand-copied API lists, no 9.6/Pro-XML drift.

Usage:
    python3 middleware/tooling/scripts/gen_lvgl_vocab.py
    python3 middleware/tooling/scripts/gen_lvgl_vocab.py --check
    python3 middleware/tooling/scripts/gen_lvgl_vocab.py --lvgl-dir /path/to/lvgl

The output is deterministic: sorted lists, no timestamps, no absolute paths.
Requires only the Python standard library (3.10+).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SCHEMA = "aiui.lvgl_vocab/1"
PINNED_MAJOR = 9
PINNED_MINOR = 5
DEFAULT_SOURCE_LABEL = "tools/opt/lvgl-9.5.0"

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_OUT = ROOT / "middleware" / "generator" / "aiui" / "lvgl95_vocab.json"


def repo_root() -> Path:
    if not (ROOT / "middleware" / "generator" / "aiui").is_dir():
        raise SystemExit(f"cannot locate the aiui component root from {__file__}")
    return ROOT


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:  # noqa: BLE001
        raise SystemExit(f"cannot read {path}: {exc}") from None


def enum_names(text: str, type_name: str, prefix: str) -> list[str]:
    """Return the ``prefix`` names inside ``typedef enum { ... } type_name;``."""
    match = re.search(r"typedef\s+enum\s*\{(.*?)\}\s*" + re.escape(type_name) + r"\s*;", text, re.S)
    if not match:
        return []
    body = match.group(1)
    return sorted(set(re.findall(r"\b(" + re.escape(prefix) + r"[A-Z0-9_]+)\b", body)))


def all_names(text: str, prefix: str) -> list[str]:
    return sorted(set(re.findall(r"\b(" + re.escape(prefix) + r"[A-Z0-9_]+)\b", text)))


def parse_version(lvgl: Path) -> tuple[str, tuple[int, int, int]]:
    text = read(lvgl / "lv_version.h")
    values: dict[str, int] = {}
    for key in ("MAJOR", "MINOR", "PATCH"):
        match = re.search(r"#define\s+LVGL_VERSION_" + key + r"\s+(\d+)", text)
        if not match:
            raise SystemExit(f"lv_version.h is missing LVGL_VERSION_{key}")
        values[key] = int(match.group(1))
    version = f"{values['MAJOR']}.{values['MINOR']}.{values['PATCH']}"
    return version, (values["MAJOR"], values["MINOR"], values["PATCH"])


def parse_widgets(lvgl: Path) -> tuple[list[dict], list[Path]]:
    """Extract widget create/set/get functions from the 9.5 widget headers."""
    headers: list[Path] = []
    widgets: dict[str, dict] = {}

    candidates = sorted((lvgl / "src" / "widgets").glob("*/*.h"))
    candidates.append(lvgl / "src" / "core" / "lv_obj.h")
    for header in candidates:
        if not header.is_file():
            continue
        headers.append(header)
        text = read(header)
        rel = header.relative_to(lvgl).as_posix()
        for create in sorted(set(re.findall(r"\b(lv_([a-z0-9_]+)_create)\s*\(", text))):
            fn, name = create
            if fn in ("lv_3dtexture_create", "lv_draw_buf_create"):
                # 3dtexture/draw-buf are not UI tree widgets; keep them out of
                # the widget table but leave the raw names available to tests.
                continue
            setters = sorted(set(re.findall(r"\b(lv_" + re.escape(name) + r"_set_[a-z0-9_]+)\s*\(", text)))
            getters = sorted(set(re.findall(r"\b(lv_" + re.escape(name) + r"_get_[a-z0-9_]+)\s*\(", text)))
            existing = widgets.get(name)
            entry = {
                "name": name,
                "create": fn,
                "header": rel,
                "setters": sorted(set(setters) | set((existing or {}).get("setters", []))),
                "getters": sorted(set(getters) | set((existing or {}).get("getters", []))),
            }
            widgets[name] = entry
    return [widgets[name] for name in sorted(widgets)], sorted(headers)


def parse_style_props(lvgl: Path) -> tuple[list[dict], list[str], list[Path]]:
    path = lvgl / "src" / "core" / "lv_obj_style_gen.h"
    text = read(path)
    props: dict[str, dict] = {}
    for match in re.finditer(
        r"void\s+(lv_obj_set_style_([a-z0-9_]+))\s*\(([^;]*?)\)\s*;",
        text,
        re.S,
    ):
        setter, prop, params = match.group(1), match.group(2), " ".join(match.group(3).split())
        props[prop] = {
            "prop": prop,
            "setter": setter,
            "style": "LV_STYLE_" + prop.upper(),
            "params": params,
        }
    style_props = [props[key] for key in sorted(props)]
    style_text = read(lvgl / "src" / "misc" / "lv_style.h")
    # ``lv_style.h`` uses ``enum _lv_style_id_t { ... };`` (no typedef).
    style_enum = re.search(r"enum\s+_lv_style_id_t\s*\{(.*?)\n\};", style_text, re.S)
    style_constants = sorted(set(re.findall(r"\b(LV_STYLE_[A-Z0-9_]+)\b", style_enum.group(1)))) if style_enum else []
    return style_props, style_constants, [path, lvgl / "src" / "misc" / "lv_style.h"]


def parse_misc(lvgl: Path) -> tuple[dict, list[Path]]:
    event_h = lvgl / "src" / "misc" / "lv_event.h"
    style_h = lvgl / "src" / "core" / "lv_obj_style.h"
    area_h = lvgl / "src" / "misc" / "lv_area.h"
    flex_h = lvgl / "src" / "layouts" / "flex" / "lv_flex.h"
    obj_h = lvgl / "src" / "core" / "lv_obj.h"
    event_text = read(event_h)
    style_text = read(style_h)
    area_text = read(area_h)
    flex_text = read(flex_h)
    obj_text = read(obj_h)
    return (
        {
            "events": enum_names(event_text, "lv_event_code_t", "LV_EVENT_")
            or all_names(event_text, "LV_EVENT_"),
            "parts": enum_names(style_text, "lv_part_t", "LV_PART_"),
            "states": enum_names(style_text, "lv_state_t", "LV_STATE_"),
            "aligns": enum_names(area_text, "lv_align_t", "LV_ALIGN_"),
            "flex_flows": sorted(set(re.findall(r"\b(LV_FLEX_FLOW_[A-Z0-9_]+)\b", flex_text))),
            "flex_aligns": sorted(set(re.findall(r"\b(LV_FLEX_ALIGN_[A-Z0-9_]+)\b", flex_text))),
            "obj_flags": enum_names(obj_text, "lv_obj_flag_t", "LV_OBJ_FLAG_"),
        },
        [event_h, style_h, area_h, flex_h, obj_h],
    )


def source_digest(lvgl: Path, files: list[Path]) -> str:
    digest = hashlib.sha256()
    for path in sorted(set(files)):
        digest.update(path.relative_to(lvgl).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def build_manifest(lvgl: Path, source_label: str) -> dict:
    if not (lvgl / "lv_version.h").is_file():
        raise SystemExit(f"not an LVGL source tree: {lvgl}")
    version, (major, minor, patch) = parse_version(lvgl)
    if (major, minor) != (PINNED_MAJOR, PINNED_MINOR):
        raise SystemExit(
            f"expected LVGL {PINNED_MAJOR}.{PINNED_MINOR}.x, found {version}; "
            "the aiui UI markup is pinned to 9.5.0"
        )

    widgets, widget_files = parse_widgets(lvgl)
    style_props, style_constants, style_files = parse_style_props(lvgl)
    misc, misc_files = parse_misc(lvgl)
    files = widget_files + style_files + misc_files + [lvgl / "lv_version.h"]

    return {
        "schema": SCHEMA,
        "lvgl_version": version,
        "lvgl_version_tuple": [major, minor, patch],
        "source": source_label,
        "source_sha256": source_digest(lvgl, files),
        "counts": {
            "widgets": len(widgets),
            "style_props": len(style_props),
            "style_constants": len(style_constants),
            "events": len(misc["events"]),
            "parts": len(misc["parts"]),
            "states": len(misc["states"]),
            "aligns": len(misc["aligns"]),
            "flex_flows": len(misc["flex_flows"]),
            "flex_aligns": len(misc["flex_aligns"]),
            "obj_flags": len(misc["obj_flags"]),
        },
        "widgets": widgets,
        "style_props": style_props,
        "style_constants": style_constants,
        "events": misc["events"],
        "parts": misc["parts"],
        "states": misc["states"],
        "aligns": misc["aligns"],
        "flex_flows": misc["flex_flows"],
        "flex_aligns": misc["flex_aligns"],
        "obj_flags": misc["obj_flags"],
    }


def dump(manifest: dict) -> str:
    return json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    root = repo_root()
    parser = argparse.ArgumentParser(description="Generate the LVGL 9.5.0 API vocabulary manifest")
    parser.add_argument("--lvgl-dir", default=str(root / "tools" / "opt" / "lvgl-9.5.0"))
    parser.add_argument("--source-label", default=DEFAULT_SOURCE_LABEL)
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    parser.add_argument("--check", action="store_true", help="fail if the committed manifest is stale")
    parser.add_argument("--print", dest="print_only", action="store_true", help="print JSON, do not write")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args(argv)

    lvgl = Path(args.lvgl_dir).expanduser().resolve()
    if not lvgl.is_dir():
        raise SystemExit(
            f"LVGL source not found at {lvgl}; run middleware/tooling/scripts/bootstrap.sh "
            "or pass --lvgl-dir"
        )
    text = dump(build_manifest(lvgl, args.source_label))
    out = Path(args.out).expanduser().resolve()

    if args.print_only:
        sys.stdout.write(text)
        return 0

    if args.check:
        if not out.is_file():
            print(f"missing manifest: {out}", file=sys.stderr)
            return 1
        if out.read_text(encoding="utf-8") != text:
            print(f"manifest is stale: {out}", file=sys.stderr)
            print("run: python3 middleware/tooling/scripts/gen_lvgl_vocab.py", file=sys.stderr)
            return 1
        if not args.quiet:
            print(f"manifest is up to date: {out}")
        return 0

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    if not args.quiet:
        manifest = json.loads(text)
        counts = manifest["counts"]
        print(f"wrote {out}")
        print(
            "  LVGL {v}: {widgets} widgets, {style_props} style props, {events} events, "
            "{parts} parts, {states} states".format(v=manifest["lvgl_version"], **counts)
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
