"""Curated UI-markup vocabulary mapped onto the pinned LVGL 9.5.0 API.

``lvgl95_vocab.json`` is the machine-generated reference of what the vendored
LVGL 9.5.0 actually offers.  This module defines the *curated subset* the aiui
markup exposes, and proves that every exposed widget/style/event/flex token has
a real 9.5.0 counterpart.  The compiler and validator use the same tables, so
docs, validator and generated C cannot drift apart.

The markup is our own vocabulary (not LVGL Pro's licensed XML spec); the mapping
targets are plain LVGL 9.5.0 API symbols taken from the source tree.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

MANIFEST_PATH = Path(__file__).with_name("lvgl95_vocab.json")
PINNED_VERSION = (9, 5, 0)
MARKUP_VERSION = 1

#: Markup element -> canonical IR node type (``prototype.spec.json`` v1).
NODE_TAGS: dict[str, str] = {
    "obj": "obj",
    "col": "obj",
    "row": "obj",
    "abs": "obj",
    "label": "label",
    "button": "button",
    "image": "image",
    "slider": "slider",
    "arc": "arc",
    "bar": "bar",
    "switch": "switch",
    "checkbox": "checkbox",
    "dropdown": "dropdown",
    "roller": "roller",
    "led": "led",
    "line": "line",
}

#: Canonical IR node type -> LVGL 9.5.0 create function.
NODE_CREATE: dict[str, str] = {
    "obj": "lv_obj_create",
    "label": "lv_label_create",
    "button": "lv_button_create",
    "image": "lv_image_create",
    "slider": "lv_slider_create",
    "arc": "lv_arc_create",
    "bar": "lv_bar_create",
    "switch": "lv_switch_create",
    "checkbox": "lv_checkbox_create",
    "dropdown": "lv_dropdown_create",
    "roller": "lv_roller_create",
    "led": "lv_led_create",
    "line": "lv_line_create",
}

#: Spec style key -> physical LVGL style property names (manifest ``prop`` values).
#: Convenience keys (``pad_all``/``pad_x``/``pad_y``) expand to physical edges.
SPEC_STYLE_PROPS: dict[str, tuple[str, ...]] = {
    "bg_color": ("bg_color",),
    "bg_opa": ("bg_opa",),
    "text_color": ("text_color",),
    "text_opa": ("text_opa",),
    "border_color": ("border_color",),
    "border_width": ("border_width",),
    "border_opa": ("border_opa",),
    "radius": ("radius",),
    "pad_all": ("pad_top", "pad_bottom", "pad_left", "pad_right"),
    "pad_x": ("pad_left", "pad_right"),
    "pad_y": ("pad_top", "pad_bottom"),
    "opa": ("opa",),
    "font": ("text_font",),
    "text_align": ("text_align",),
    "letter_space": ("text_letter_space",),
    "line_space": ("text_line_space",),
    "shadow_width": ("shadow_width",),
    "shadow_color": ("shadow_color",),
    "shadow_opa": ("shadow_opa",),
}

#: Markup attribute -> spec style key(s).  Kebab-case keeps the XML readable;
#: the compiler normalises to the canonical IR.
STYLE_ATTRS: dict[str, tuple[str, ...]] = {
    "bg": ("bg_color",),
    "bg-opacity": ("bg_opa",),
    "text-color": ("text_color",),
    "text-opacity": ("text_opa",),
    "border-color": ("border_color",),
    "border-width": ("border_width",),
    "border-opacity": ("border_opa",),
    "radius": ("radius",),
    "pad": ("pad_all",),
    "pad-x": ("pad_x",),
    "pad-y": ("pad_y",),
    "opacity": ("opa",),
    "font": ("font",),
    "text-align": ("text_align",),
    "letter-space": ("letter_space",),
    "line-space": ("line_space",),
    "shadow-width": ("shadow_width",),
    "shadow-color": ("shadow_color",),
    "shadow-opacity": ("shadow_opa",),
}

#: Markup event attribute -> LVGL 9.5.0 event name.
EVENT_ATTRS: dict[str, str] = {
    "click": "LV_EVENT_CLICKED",
    "long-press": "LV_EVENT_LONG_PRESSED",
    "value-changed": "LV_EVENT_VALUE_CHANGED",
    "checked": "LV_EVENT_VALUE_CHANGED",
}

#: Canonical IR event name (prototype.spec.json) -> markup event attribute.
SPEC_EVENT_TO_ATTR: dict[str, str] = {
    "click": "click",
    "long_press": "long-press",
    "value_changed": "value-changed",
    "checked": "checked",
}

FLEX_DIRS: dict[str, str] = {
    "row": "LV_FLEX_FLOW_ROW",
    "column": "LV_FLEX_FLOW_COLUMN",
}

FLEX_MAIN: dict[str, str] = {
    "start": "LV_FLEX_ALIGN_START",
    "center": "LV_FLEX_ALIGN_CENTER",
    "end": "LV_FLEX_ALIGN_END",
    "space-between": "LV_FLEX_ALIGN_SPACE_BETWEEN",
    "space-around": "LV_FLEX_ALIGN_SPACE_AROUND",
    "space-evenly": "LV_FLEX_ALIGN_SPACE_EVENLY",
}

FLEX_CROSS: dict[str, str] = {
    "start": "LV_FLEX_ALIGN_START",
    "center": "LV_FLEX_ALIGN_CENTER",
    "end": "LV_FLEX_ALIGN_END",
    "stretch": "LV_FLEX_ALIGN_START",  # stretch is a size rule, not a flex align
}

#: Allowed subject types / binding props (mirrors prototype.spec.json).
SUBJECT_TYPES = ("int", "bool", "string")
BIND_PROPS: dict[str, set[str]] = {
    "obj": {"hidden", "disabled"},
    "label": {"text", "hidden", "disabled"},
    "button": {"hidden", "disabled"},
    "image": {"hidden", "disabled"},
    "slider": {"value", "hidden", "disabled"},
    "arc": {"value", "hidden", "disabled"},
    "bar": {"value", "hidden", "disabled"},
    "switch": {"checked", "hidden", "disabled"},
    "checkbox": {"checked", "hidden", "disabled"},
    "dropdown": {"selected", "hidden", "disabled"},
    "roller": {"selected", "hidden", "disabled"},
    "led": {"hidden", "disabled"},
    "line": {"hidden", "disabled"},
}

#: Error codes owned by the markup frontend (P0 contract).
ERROR_CODES: dict[str, str] = {
    "UI001": "malformed XML",
    "UI002": "unknown element",
    "UI003": "unknown attribute",
    "UI004": "missing required attribute",
    "UI005": "invalid attribute value",
    "UI006": "duplicate id",
    "UI007": "unknown reference",
    "UI008": "capability not available in LVGL 9.5.0",
    "UI009": "conflicting layout",
    "UI010": "markup/LVGL version mismatch",
    "UI011": "unsupported widget capability",
    "UI012": "duplicate component/attribute",
}


@lru_cache(maxsize=1)
def manifest() -> dict[str, Any]:
    data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if data.get("schema") != "aiui.lvgl_vocab/1":
        raise ValueError(f"unexpected manifest schema: {data.get('schema')!r}")
    version = tuple(data.get("lvgl_version_tuple") or ())
    if version[:2] != PINNED_VERSION[:2]:
        raise ValueError(f"manifest is LVGL {data.get('lvgl_version')}, expected {PINNED_VERSION}")
    return data


def manifest_version() -> str:
    return str(manifest()["lvgl_version"])


def _widget_creates() -> dict[str, dict[str, Any]]:
    return {w["create"]: w for w in manifest()["widgets"]}


def _style_props() -> set[str]:
    return {p["prop"] for p in manifest()["style_props"]}


def _style_constants() -> set[str]:
    return set(manifest()["style_constants"])


@lru_cache(maxsize=1)
def mapping_issues() -> tuple[dict[str, str], ...]:
    """Return curated-vocabulary tokens that do not exist in LVGL 9.5.0."""
    issues: list[dict[str, str]] = []
    creates = _widget_creates()
    props = _style_props()
    constants = _style_constants()
    events = set(manifest()["events"])
    flex_flows = set(manifest()["flex_flows"])
    flex_aligns = set(manifest()["flex_aligns"])

    for node, create in NODE_CREATE.items():
        if create not in creates:
            issues.append({"code": "VOCAB_WIDGET", "token": create, "message": f"{node}: {create} not in LVGL manifest"})

    for key, targets in SPEC_STYLE_PROPS.items():
        for target in targets:
            if target not in props:
                issues.append({"code": "VOCAB_STYLE", "token": target, "message": f"style {key}: {target} not in LVGL style props"})
            style_const = "LV_STYLE_" + target.upper()
            if style_const not in constants:
                issues.append({"code": "VOCAB_STYLE_CONST", "token": style_const, "message": f"style {key}: {style_const} not in style constants"})

    for attr, event in EVENT_ATTRS.items():
        if event not in events:
            issues.append({"code": "VOCAB_EVENT", "token": event, "message": f"event {attr}: {event} not in LVGL events"})

    for name, flow in FLEX_DIRS.items():
        if flow not in flex_flows:
            issues.append({"code": "VOCAB_FLEX", "token": flow, "message": f"flex dir {name}: {flow} not in LVGL flex flows"})
    for name, align in {**FLEX_MAIN, **FLEX_CROSS}.items():
        if align not in flex_aligns:
            issues.append({"code": "VOCAB_FLEX", "token": align, "message": f"flex align {name}: {align} not in LVGL flex aligns"})

    return tuple(issues)


def assert_mapping() -> None:
    issues = mapping_issues()
    if issues:
        detail = "; ".join(item["message"] for item in issues[:10])
        raise AssertionError(f"markup vocabulary is not grounded in LVGL {manifest_version()}: {detail}")


def widget_create(node_type: str) -> str:
    try:
        return NODE_CREATE[node_type]
    except KeyError:
        raise KeyError(f"unknown IR node type {node_type!r}") from None


def style_targets(spec_key: str) -> tuple[str, ...]:
    try:
        return SPEC_STYLE_PROPS[spec_key]
    except KeyError:
        raise KeyError(f"unknown spec style key {spec_key!r}") from None


def event_code(attr: str) -> str:
    try:
        return EVENT_ATTRS[attr]
    except KeyError:
        raise KeyError(f"unknown event attribute {attr!r}") from None


def describe() -> dict[str, Any]:
    """Small JSON-friendly summary for docs/tests/CLI."""
    data = manifest()
    return {
        "markup_version": MARKUP_VERSION,
        "lvgl_version": data["lvgl_version"],
        "manifest_source": data["source"],
        "manifest_source_sha256": data["source_sha256"],
        "node_types": sorted(NODE_CREATE),
        "node_tags": sorted(NODE_TAGS),
        "style_keys": sorted(SPEC_STYLE_PROPS),
        "style_attrs": sorted(STYLE_ATTRS),
        "event_attrs": sorted(EVENT_ATTRS),
        "flex_dirs": sorted(FLEX_DIRS),
        "flex_main": sorted(FLEX_MAIN),
        "flex_cross": sorted(FLEX_CROSS),
    }
