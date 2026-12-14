#!/usr/bin/env python3
"""Generate the hand-written UI-BIN v1 fixture used by the C loader test.

This is a *test fixture builder*, not part of the generator: it emits a tiny,
fully deterministic ``ui.bin`` that exercises every value in the P0 contracts
(``middleware/docs/UI-BIN.md``):

* all 13 node types, both flex directions and abs layout;
* every subject-binding kind of ``aiui_bind_kind`` (0..10);
* every ``on`` value of the EVENTS section (click / long_press /
  value_changed / checked);
* every curated style prop (``ui_vocab.SPEC_STYLE_PROPS`` physical props);
* PROPS keys 1..11, NAV, POINTS and VALUES.

Encoding agreed with the Python serializer (workstream B):

* all ``*_off`` fields are offsets from the referenced **section payload**
  start (0 is a valid first offset);
* STRINGS: ``u32 count; u32 offsets[count]; u8 data[]`` (index 0 = "");
* THEME / ASSETS / CONTRACT / SCREENS / NODES as documented;
* PROPS records are 16 bytes (key u16 @0, type u8 @2, reserved u8 @3,
  value u32 @4, aux u32 @8, reserved u32 @12);
* STYLES 16 B, BINDS 20 B, EVENTS 12 B;
* VALUES: one flat ``u32 count; u32 str_idx[count]`` array shared by all
  TEXT_MAP binds; ``values_off`` is the section-relative offset of the map's
  first entry (>=4);
* POINTS: ``u32 count; i16 coords[count*2]``; PROP key 11 value = section
  relative offset of the first x, aux = point count;
* sections sorted by id, 4-byte aligned; CRC32 (zlib/IEEE) over the whole file
  with the header checksum field zeroed.

Run:

    python3 middleware/tests/fixtures/gen_ui_fixture.py [--dump]

writes ``ui.bin`` next to this file and exits non-zero if self-checks fail.
"""

from __future__ import annotations

import argparse
import struct
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "ui.bin"

MAGIC = b"AIUIBIN\0"
VERSION = 1
HEADER_SIZE = 48
LVGL = (9, 5, 0)
NONE = 0xFFFFFFFF

# --- section ids -----------------------------------------------------------
S_STRINGS = 0x0001
S_THEME = 0x0002
S_ASSETS = 0x0003
S_CONTRACT = 0x0004
S_SCREENS = 0x0005
S_NODES = 0x0006
S_PROPS = 0x0007
S_STYLES = 0x0008
S_BINDS = 0x0009
S_EVENTS = 0x000A
S_NAV = 0x000B
S_POINTS = 0x000C
S_VALUES = 0x000D

# --- node types (UI-BIN.md §10) -------------------------------------------
T_OBJ, T_LABEL, T_BUTTON, T_IMAGE, T_SLIDER, T_ARC, T_BAR = range(7)
T_SWITCH, T_CHECKBOX, T_DROPDOWN, T_ROLLER, T_LED, T_LINE = range(7, 13)

# --- node layouts ----------------------------------------------------------
L_ABS, L_ROW, L_COL = 0, 1, 2

# --- aiui_bind_kind (middleware/include/aiui/lvgl_view.h) ------------------
BIND_TEXT = 0
BIND_TEXT_INT = 1
BIND_SLIDER = 2
BIND_ARC = 3
BIND_BAR = 4
BIND_HIDDEN_IF_ZERO = 5
BIND_TEXT_MAP = 6
BIND_CHECKED = 7
BIND_DROPDOWN = 8
BIND_HIDDEN_IF_TRUE = 9
BIND_DISABLED_IF_TRUE = 10

# --- PROPS keys (UI-BIN.md §11) -------------------------------------------
P_TEXT, P_SRC, P_CHECKED, P_VALUE, P_MIN, P_MAX = 1, 2, 3, 4, 5, 6
P_OPTIONS, P_SELECTED, P_VISIBLE_ROWS, P_COLOR, P_POINTS = 7, 8, 9, 10, 11

# --- numeric LV_STYLE_* props from lvgl-9.5.0/src/misc/lv_style.h ----------
ST = {
    "bg_opa": 72,
    "bg_color": 73,
    "shadow_width": 74,
    "text_font": 77,
    "shadow_opa": 81,
    "text_opa": 84,
    "shadow_color": 88,
    "text_color": 92,
    "text_align": 101,
    "text_letter_space": 102,
    "text_line_space": 103,
    "opa": 112,
    "radius": 120,
    "border_width": 56,
    "border_color": 57,
    "border_opa": 58,
    "pad_top": 24,
    "pad_bottom": 25,
    "pad_left": 26,
    "pad_right": 27,
    "pad_row": 29,
    "pad_column": 30,
}
# style value types
SVAL_INT, SVAL_COLOR, SVAL_STR, SVAL_OPA = 0, 1, 2, 3
SVAL_BOOL = 1  # UI-BIN marks bool-like scalar props with type 1
SVAL_POINTS = 3


class Strings:
    """Dedup + byte-order string table; index 0 is the empty string."""

    def __init__(self) -> None:
        self.items = {""}

    def add(self, s: str) -> int:
        self.items.add(s)
        return 0

    def sorted(self) -> list[str]:
        return sorted(self.items, key=lambda x: x.encode("utf-8"))


def color(hex_rgba: str) -> int:
    h = hex_rgba.lstrip("#")
    if len(h) == 6:
        h += "FF"
    return int(h, 16)


def style(prop: str, typ: int, value: object) -> tuple[int, int, int, int, object, int]:
    return (ST[prop], 0, 0, typ, value, 0)


def _rgba(value: str) -> int:
    return color(value)


def _align(value: str) -> int:
    return {"left": 0, "center": 1, "right": 2}[value]


# ---------------------------------------------------------------------------
# Semantic UI description
# ---------------------------------------------------------------------------


def node(
    nid: str,
    typ: int,
    *,
    layout: int = L_ABS,
    x: int = -1,
    y: int = -1,
    w: int = -1,
    h: int = -1,
    gap: int = 0,
    pad_row: int = 0,
    pad_column: int = 0,
    align_main: int = 0,
    align_cross: int = 0,
    pad: tuple[int, int, int, int] = (0, 0, 0, 0),
    flags: int = 0,
    styles: list | None = None,
    props: list | None = None,
    binds: list | None = None,
    events: list | None = None,
    children: list | None = None,
) -> dict:
    return {
        "id": nid,
        "type": typ,
        "layout": layout,
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "gap": gap,
        "pad_row": pad_row,
        "pad_column": pad_column,
        "align_main": align_main,
        "align_cross": align_cross,
        "pad_top": pad[0],
        "pad_bottom": pad[1],
        "pad_left": pad[2],
        "pad_right": pad[3],
        "flags": flags,
        "styles": styles or [],
        "props": props or [],
        "binds": binds or [],
        "events": events or [],
        "children": children or [],
    }


def bind(node_idx_placeholder: str, kind: int, target: str, *, fmt: str = "", values: list[str] | None = None) -> dict:
    return {"node": node_idx_placeholder, "kind": kind, "target": target, "fmt": fmt, "values": values}


def ev(node_idx_placeholder: str, on: int, kind: int, target: str) -> dict:
    return {"node": node_idx_placeholder, "on": on, "kind": kind, "target": target}


def build_model() -> dict:
    home = node(
        "home",
        T_OBJ,
        w=480,
        h=480,
        gap=0,
        pad=(8, 8, 8, 8),
        styles=[style("bg_color", SVAL_COLOR, color("#0F1418")), style("radius", SVAL_INT, 0)],
        props=[],
        children=[
            node(
                "temp_value",
                T_LABEL,
                x=20,
                y=20,
                w=200,
                h=40,
                styles=[
                    style("text_color", SVAL_COLOR, color("#F4F1EA")),
                    style("text_font", SVAL_STR, "h1"),
                    style("text_align", SVAL_INT, _align("center")),
                ],
                props=[(P_TEXT, SVAL_STR, "21°C")],
                binds=[bind("temp_value", BIND_TEXT_INT, "target_c", fmt="%d°C")],
            ),
            node(
                "temp_slider",
                T_SLIDER,
                x=20,
                y=80,
                w=200,
                h=32,
                props=[(P_MIN, SVAL_INT, 10), (P_MAX, SVAL_INT, 30), (P_VALUE, SVAL_INT, 21)],
                binds=[bind("temp_slider", BIND_SLIDER, "target_c")],
                events=[ev("temp_slider", 2, 1, "TEMP_SET")],
            ),
            node(
                "btn_minus",
                T_BUTTON,
                x=240,
                y=80,
                w=100,
                h=48,
                props=[(P_TEXT, SVAL_STR, "-")],
                events=[ev("btn_minus", 0, 0, "TEMP_DOWN")],
            ),
            node(
                "btn_plus",
                T_BUTTON,
                x=240,
                y=140,
                w=100,
                h=48,
                props=[(P_TEXT, SVAL_STR, "+")],
                styles=[
                    style("bg_color", SVAL_COLOR, color("#FFB347")),
                    style("bg_opa", SVAL_OPA, 255),
                    style("radius", SVAL_INT, 16),
                    style("border_color", SVAL_COLOR, color("#F4F1EA")),
                    style("border_width", SVAL_INT, 2),
                    style("border_opa", SVAL_OPA, 200),
                    style("pad_top", SVAL_INT, 4),
                    style("pad_bottom", SVAL_INT, 4),
                    style("pad_left", SVAL_INT, 4),
                    style("pad_right", SVAL_INT, 4),
                    style("text_opa", SVAL_OPA, 250),
                    style("opa", SVAL_OPA, 240),
                ],
                events=[ev("btn_plus", 0, 0, "TEMP_UP"), ev("btn_plus", 1, 0, "SET_RAW")],
            ),
            node(
                "logo",
                T_IMAGE,
                x=20,
                y=140,
                w=64,
                h=64,
                props=[(P_SRC, SVAL_STR, "logo")],
            ),
            node(
                "temp_arc",
                T_ARC,
                x=20,
                y=220,
                w=80,
                h=80,
                props=[(P_MIN, SVAL_INT, 10), (P_MAX, SVAL_INT, 30), (P_VALUE, SVAL_INT, 21)],
                binds=[bind("temp_arc", BIND_ARC, "target_c")],
                styles=[style("shadow_width", SVAL_INT, 2), style("shadow_color", SVAL_COLOR, color("#FFB347")),
                        style("shadow_opa", SVAL_OPA, 80)],
            ),
            node(
                "temp_bar",
                T_BAR,
                x=110,
                y=220,
                w=180,
                h=16,
                props=[(P_MIN, SVAL_INT, 10), (P_MAX, SVAL_INT, 30), (P_VALUE, SVAL_INT, 21)],
                binds=[bind("temp_bar", BIND_BAR, "target_c")],
                styles=[style("text_letter_space", SVAL_INT, 1), style("text_line_space", SVAL_INT, 2)],
            ),
            node(
                "lock_switch",
                T_SWITCH,
                x=320,
                y=220,
                w=60,
                h=30,
                props=[(P_CHECKED, SVAL_BOOL, 0)],
                binds=[bind("lock_switch", BIND_CHECKED, "child_lock")],
                events=[ev("lock_switch", 3, 1, "CHILD_LOCK_CHANGED")],
            ),
            node(
                "mute_check",
                T_CHECKBOX,
                x=320,
                y=260,
                w=140,
                h=30,
                props=[(P_TEXT, SVAL_STR, "Mute"), (P_CHECKED, SVAL_BOOL, 1)],
                binds=[bind("mute_check", BIND_CHECKED, "child_lock")],
            ),
            node(
                "mode_dd",
                T_DROPDOWN,
                x=20,
                y=320,
                w=160,
                h=40,
                props=[(P_OPTIONS, SVAL_STR, "Cool,Heat"), (P_SELECTED, SVAL_INT, 1)],
                binds=[bind("mode_dd", BIND_DROPDOWN, "mode")],
                events=[ev("mode_dd", 2, 0, "SET_RAW")],
            ),
            node(
                "mode_roller",
                T_ROLLER,
                x=200,
                y=320,
                w=100,
                h=80,
                props=[
                    (P_OPTIONS, SVAL_STR, "Cool,Heat"),
                    (P_VISIBLE_ROWS, SVAL_INT, 2),
                    (P_SELECTED, SVAL_INT, 0),
                ],
                binds=[bind("mode_roller", BIND_DROPDOWN, "mode")],
            ),
            node(
                "status_led",
                T_LED,
                x=430,
                y=20,
                w=24,
                h=24,
                props=[(P_COLOR, SVAL_BOOL, color("#FFB347"))],
            ),
            node(
                "spark",
                T_LINE,
                x=20,
                y=420,
                w=200,
                h=40,
                props=[(P_POINTS, SVAL_POINTS, "points")],
            ),
            node(
                "flex_col",
                T_OBJ,
                layout=L_COL,
                x=300,
                y=320,
                w=160,
                h=130,
                gap=8,
                pad_row=8,
                pad_column=8,
                pad=(4, 4, 4, 4),
                styles=[
                    style("bg_color", SVAL_COLOR, color("#8A8F98")),
                    style("radius", SVAL_INT, 16),
                    style("opa", SVAL_OPA, 200),
                ],
                children=[
                    node(
                        "flex_label",
                        T_LABEL,
                        props=[(P_TEXT, SVAL_STR, "Flex")],
                        styles=[
                            style("text_color", SVAL_COLOR, color("#0F1418")),
                            style("text_font", SVAL_STR, "body"),
                        ],
                    ),
                    node(
                        "flex_btn",
                        T_BUTTON,
                        props=[(P_TEXT, SVAL_STR, "Go")],
                        events=[ev("flex_btn", 0, 1, "TEMP_SET")],
                    ),
                ],
            ),
            node(
                "map_label",
                T_LABEL,
                x=20,
                y=360,
                w=200,
                h=30,
                props=[(P_TEXT, SVAL_STR, "Heat")],
                binds=[bind("map_label", BIND_TEXT_MAP, "mode", values=["Cool", "Heat"])],
            ),
            node(
                "track_label",
                T_LABEL,
                x=20,
                y=390,
                w=200,
                h=30,
                props=[(P_TEXT, SVAL_STR, "--")],
                binds=[bind("track_label", BIND_TEXT, "status")],
            ),
            node(
                "hint_label",
                T_LABEL,
                x=300,
                y=460,
                w=160,
                h=20,
                props=[(P_TEXT, SVAL_STR, "lock hint")],
                binds=[bind("hint_label", BIND_HIDDEN_IF_TRUE, "child_lock")],
            ),
            node(
                "zero_hint",
                T_LABEL,
                x=20,
                y=460,
                w=200,
                h=20,
                props=[(P_TEXT, SVAL_STR, "on")],
                binds=[bind("zero_hint", BIND_HIDDEN_IF_ZERO, "brightness")],
            ),
            node(
                "disabled_btn",
                T_BUTTON,
                x=300,
                y=200,
                w=140,
                h=40,
                props=[(P_TEXT, SVAL_STR, "Dis")],
                binds=[bind("disabled_btn", BIND_DISABLED_IF_TRUE, "child_lock")],
            ),
        ],
    )

    settings = node(
        "settings",
        T_OBJ,
        w=480,
        h=480,
        pad=(8, 8, 8, 8),
        styles=[style("bg_color", SVAL_COLOR, color("#0F1418")), style("radius", SVAL_INT, 0)],
        children=[
            node(
                "settings_title",
                T_LABEL,
                x=20,
                y=20,
                w=300,
                h=50,
                props=[(P_TEXT, SVAL_STR, "Settings")],
                styles=[style("text_color", SVAL_COLOR, color("#F4F1EA")), style("text_font", SVAL_STR, "h1")],
            ),
            node(
                "back_btn",
                T_BUTTON,
                x=20,
                y=400,
                w=120,
                h=48,
                props=[(P_TEXT, SVAL_STR, "Back")],
                events=[ev("back_btn", 0, 0, "GO_HOME")],
            ),
            node(
                "settings_status",
                T_LABEL,
                x=20,
                y=80,
                w=300,
                h=30,
                props=[(P_TEXT, SVAL_STR, "--")],
                binds=[bind("settings_status", BIND_TEXT, "status")],
            ),
        ],
    )

    return {
        "display": (480, 480),
        "colors": [
            ("bg", color("#0F1418")),
            ("text", color("#F4F1EA")),
            ("accent", color("#FFB347")),
            ("muted", color("#8A8F98")),
        ],
        "fonts": [
            ("h1", "", 40, 700, "Montserrat"),
            ("body", "", 18, 400, "Montserrat"),
        ],
        "radii": [("card", 16)],
        "spaces": [("md", 16)],
        "assets": [("logo", 0, "assets/logo.png", "generated", "CC0-1.0")],
        "subjects": [
            ("target_c", None),
            ("brightness", None),
            ("child_lock", None),
            ("status", None),
            ("mode", None),
        ],
        "cmds": ["TEMP_UP", "TEMP_DOWN", "GO_HOME", "GO_SETTINGS", "SET_RAW"],
        "events": ["TEMP_SET", "BRIGHTNESS_SET", "CHILD_LOCK_CHANGED", "TEMP_SENSOR", "SCREEN_READY"],
        "screens": [("home", home), ("settings", settings)],
        "nav": [("GO_HOME", "settings"), ("GO_SETTINGS", "home")],
        "values": [["Cool", "Heat"]],
        "points": [(0, 40), (20, 20), (40, 30), (60, 0), (80, 10)],
    }


# ---------------------------------------------------------------------------
# Serializer
# ---------------------------------------------------------------------------


class Builder:
    def __init__(self, model: dict) -> None:
        self.model = model
        self.strings = Strings()
        self.node_id_to_index: dict[str, int] = {}
        self.flat_nodes: list[dict] = []
        self.styles: list[tuple] = []
        self.props: list[tuple] = []
        self.binds: list[dict] = []
        self.events: list[dict] = []
        # per-node section record offsets (filled while laying out)
        self.flat_nodes = self._flatten()
        self._layout_records()
        self.value_offsets: dict[tuple, int] = {}

    # -- flatten the tree into DFS order, per screen ----------------------
    def _flatten(self) -> list[dict]:
        flat: list[dict] = []
        root_indices: list[int] = []
        for screen_name, root in self.model["screens"]:
            root_indices.append(len(flat))
            stack = [(root, NONE)]
            while stack:
                cur, parent = stack.pop()
                idx = len(flat)
                cur["_index"] = idx
                cur["_parent"] = parent
                cur["_first_child"] = NONE
                cur["_next_sibling"] = NONE
                self.node_id_to_index[cur["id"]] = idx
                flat.append(cur)
                # assign sibling links in reverse so the DFS order is stable
                kids = cur["children"]
                for i, kid in enumerate(kids):
                    kid["_sibling_hint"] = i
                # push children reversed so first child is processed next
                for kid in reversed(kids):
                    stack.append((kid, idx))
            # resolve parent's first_child / sibling links after indices exist
            pending = list(flat)
            for cur in pending:
                kids = cur["children"]
                for i, kid in enumerate(kids):
                    ki = kid["_index"]
                    if i == 0:
                        cur["_first_child"] = ki
                    if i + 1 < len(kids):
                        kid["_next_sibling"] = kids[i + 1]["_index"]
        self.screen_roots = [(name, flat[idx]) for (name, _), idx in zip(self.model["screens"], root_indices)]
        return flat

    # -- flatten per-node records into global style/prop/bind/event lists --
    def _layout_records(self) -> None:
        for n in self.flat_nodes:
            n["_style_start"] = len(self.styles)
            self.styles.extend(n["styles"])
            n["_style_count"] = len(n["styles"])
            n["_prop_start"] = len(self.props)
            for p in n["props"]:
                self.props.append((n["_index"], p))
            n["_prop_count"] = len(n["props"])
            n["_bind_start"] = len(self.binds)
            for b in n["binds"]:
                b["node"] = n["_index"]
                self.binds.append(b)
            n["_bind_count"] = len(n["binds"])
            n["_event_start"] = len(self.events)
            for e in n["events"]:
                e["node"] = n["_index"]
                self.events.append(e)
            n["_event_count"] = len(n["events"])

    # -- collect canonical strings ---------------------------------------
    def _collect_strings(self) -> None:
        st = self.strings
        for n in self.flat_nodes:
            st.add(n["id"])
        for name, _ in self.model["screens"]:
            st.add(name)
        for name, _rgba in self.model["colors"]:
            st.add(name)
        for name, file, _size, _weight, builtin in self.model["fonts"]:
            st.add(name)
            st.add(file)
            st.add(builtin)
        for name, _v in self.model["radii"]:
            st.add(name)
        for name, _v in self.model["spaces"]:
            st.add(name)
        for asset in self.model["assets"]:
            st.add(asset[0])
            st.add(asset[2])
            st.add(asset[3])
            st.add(asset[4])
        for name, _ in self.model["subjects"]:
            st.add(name)
        for c in self.model["cmds"]:
            st.add(c)
        for e in self.model["events"]:
            st.add(e)
        for cmd, screen in self.model["nav"]:
            st.add(cmd)
            st.add(screen)
        for group in self.model["values"]:
            for v in group:
                st.add(v)
        for n in self.flat_nodes:
            for (_key, _typ, val) in n["props"]:
                if _typ == SVAL_STR:
                    st.add(val)
            for (_prop, _part, _state, typ, val, _aux) in n["styles"]:
                if typ == SVAL_STR:
                    st.add(val)
        for b in self.binds:
            st.add(b["target"])
            if b["fmt"]:
                st.add(b["fmt"])
        for e in self.events:
            st.add(e["target"])
        st.add("")

    def str_idx(self, s: str) -> int:
        return self._string_index[s]

    def build(self) -> bytes:
        self._collect_strings()
        order = self.strings.sorted()
        self._string_index = {s: i for i, s in enumerate(order)}
        if order[0] != "":
            raise AssertionError("empty string must be index 0")

        # ----- strings payload ------------------------------------------
        data = bytearray()
        offsets = []
        for s in order:
            offsets.append(len(data))
            data += s.encode("utf-8") + b"\0"
        strings_payload = struct.pack("<I", len(order))
        strings_payload += b"".join(struct.pack("<I", o) for o in offsets)
        strings_payload += bytes(data)

        # ----- theme payload --------------------------------------------
        theme = bytearray()
        theme += struct.pack("<I", len(self.model["colors"]))
        for name, rgba in self.model["colors"]:
            theme += struct.pack("<II", self.str_idx(name), rgba)
        theme += struct.pack("<I", len(self.model["fonts"]))
        for name, file, size, weight, builtin in self.model["fonts"]:
            theme += struct.pack("<IIHHI", self.str_idx(name), self.str_idx(file), size,
                                 weight, self.str_idx(builtin))
        theme += struct.pack("<I", len(self.model["radii"]))
        for name, value in self.model["radii"]:
            theme += struct.pack("<Ii", self.str_idx(name), value)
        theme += struct.pack("<I", len(self.model["spaces"]))
        for name, value in self.model["spaces"]:
            theme += struct.pack("<Ii", self.str_idx(name), value)

        # ----- assets ----------------------------------------------------
        assets = bytearray(struct.pack("<I", len(self.model["assets"])))
        for aid, kind, path, origin, license_ in self.model["assets"]:
            assets += struct.pack("<IB3xIII", self.str_idx(aid), kind,
                                  self.str_idx(path), self.str_idx(origin), self.str_idx(license_))

        # ----- contract --------------------------------------------------
        contract = bytearray()
        contract += struct.pack("<I", len(self.model["subjects"]))
        for name, _desc in self.model["subjects"]:
            contract += struct.pack("<I", self.str_idx(name))
        contract += struct.pack("<I", len(self.model["cmds"]))
        for c in self.model["cmds"]:
            contract += struct.pack("<I", self.str_idx(c))
        contract += struct.pack("<I", len(self.model["events"]))
        for e in self.model["events"]:
            contract += struct.pack("<I", self.str_idx(e))

        # ----- screens ---------------------------------------------------
        screen_payload = bytearray(struct.pack("<I", len(self.screen_roots)))
        for name, root in self.screen_roots:
            screen_payload += struct.pack("<IIHH", self.str_idx(name), root["_index"], 0, 0)

        # ----- nodes -----------------------------------------------------
        node_count = len(self.flat_nodes)
        node_payload = bytearray(node_count * 72)

        # ----- style/prop/bind/event payloads (offsets patched below) ----
        style_payload = bytearray()
        for (prop, part, state, typ, value, aux) in self.styles:
            if typ == SVAL_STR:
                value = self.str_idx(value)
            style_payload += struct.pack("<HHHBBII", prop, part, state, typ, 0, value, aux)

        prop_payload = bytearray()
        for (_node, (key, typ, value)) in self.props:
            aux = 0
            if typ == SVAL_STR:
                value = self.str_idx(value)
            if key == P_POINTS:
                value = 0  # patched after the POINTS pointer is known
                aux = len(self.model["points"])
            prop_payload += struct.pack("<HBBI II", key, typ, 0, value, aux, 0)

        # flat VALUES array: each TEXT_MAP map is a contiguous run
        values_flat: list[int] = []
        for b in self.binds:
            if b["values"] is not None:
                start = len(values_flat)
                values_flat.extend(self.str_idx(v) for v in b["values"])
                b["_values_rel_start"] = start
        values_payload = struct.pack("<I", len(values_flat))
        values_payload += b"".join(struct.pack("<I", v) for v in values_flat)

        bind_payload = bytearray()
        for b in self.binds:
            values_off = 0
            if b["values"] is not None:
                values_off = 4 + 4 * b["_values_rel_start"]
            fmt = self.str_idx(b["fmt"]) if b["fmt"] else 0
            prop_bits = {BIND_TEXT: 0x01, BIND_TEXT_INT: 0x01, BIND_TEXT_MAP: 0x01,
                         BIND_SLIDER: 0x02, BIND_ARC: 0x02, BIND_BAR: 0x02,
                         BIND_CHECKED: 0x04, BIND_DROPDOWN: 0x08,
                         BIND_HIDDEN_IF_TRUE: 0x10, BIND_HIDDEN_IF_ZERO: 0x10,
                         BIND_DISABLED_IF_TRUE: 0x20}.get(b["kind"], 0)
            bind_payload += struct.pack("<IHBBIII", b["node"], b["kind"], prop_bits, 0,
                                        self.str_idx(b["target"]), fmt, values_off)

        event_payload = bytearray()
        for e in self.events:
            event_payload += struct.pack("<IBBH I", e["node"], e["on"], e["kind"], 0,
                                         self.str_idx(e["target"]))

        nav_payload = struct.pack("<I", len(self.model["nav"]))
        for cmd, screen in self.model["nav"]:
            nav_payload += struct.pack("<II", self.str_idx(cmd), self.str_idx(screen))

        pts = self.model["points"]
        points_payload = struct.pack("<I", len(pts))
        for x, y in pts:
            points_payload += struct.pack("<hh", x, y)

        # ----- section table and offsets --------------------------------
        sections = [
            (S_STRINGS, bytes(strings_payload)),
            (S_THEME, bytes(theme)),
            (S_ASSETS, bytes(assets)),
            (S_CONTRACT, bytes(contract)),
            (S_SCREENS, bytes(screen_payload)),
            (S_NODES, bytes(node_payload)),
            (S_PROPS, bytes(prop_payload)),
            (S_STYLES, bytes(style_payload)),
            (S_BINDS, bytes(bind_payload)),
            (S_EVENTS, bytes(event_payload)),
            (S_NAV, bytes(nav_payload)),
            (S_POINTS, bytes(points_payload)),
            (S_VALUES, bytes(values_payload)),
        ]
        offsets: dict[int, int] = {}
        pos = HEADER_SIZE + 16 * len(sections)
        for sid, payload in sections:
            pos = (pos + 3) & ~3
            offsets[sid] = pos
            pos += len(payload)
        file_size = (pos + 3) & ~3

        # patch node records now that section offsets are known
        for n in self.flat_nodes:
            # offsets are relative to the referenced section payload
            style_off = 16 * n["_style_start"] if n["_style_count"] else 0
            prop_off = 16 * n["_prop_start"] if n["_prop_count"] else 0
            bind_off = 20 * n["_bind_start"] if n["_bind_count"] else 0
            event_off = 12 * n["_event_start"] if n["_event_count"] else 0
            rec = struct.pack(
                "<BBHIIIIhhhhHHHBBHHHHIHHIIHHII",
                n["type"], n["layout"], n["flags"], self.str_idx(n["id"]),
                n["_parent"], n["_first_child"], n["_next_sibling"],
                n["x"], n["y"], n["w"], n["h"],
                n["gap"], n["pad_row"], n["pad_column"],
                n["align_main"], n["align_cross"],
                n["pad_top"], n["pad_bottom"], n["pad_left"], n["pad_right"],
                style_off, n["_style_count"],
                n["_prop_count"], prop_off,
                bind_off, n["_bind_count"],
                n["_event_count"], event_off, 0,
            )
            assert len(rec) == 72, len(rec)
            node_payload[n["_index"] * 72:(n["_index"] + 1) * 72] = rec
        sections[5] = (S_NODES, bytes(node_payload))

        # patch POINTS prop value (section-relative offset of the first x)
        points_rel = 4
        prop_payload = bytearray()
        for (_node, (key, typ, value)) in self.props:
            aux = 0
            if typ == SVAL_STR:
                value = self.str_idx(value)
            if key == P_POINTS:
                value = points_rel
                aux = len(pts)
            prop_payload += struct.pack("<HBBI II", key, typ, 0, value, aux, 0)
        sections[6] = (S_PROPS, bytes(prop_payload))

        # ----- assemble --------------------------------------------------
        header = bytearray(HEADER_SIZE)
        header[0:8] = MAGIC
        struct.pack_into("<HH", header, 8, VERSION, HEADER_SIZE)
        header[12] = LVGL[0]
        header[13] = LVGL[1]
        header[14] = LVGL[2]
        header[15] = 0
        struct.pack_into("<IIIIIIII", header, 16, file_size, len(sections), HEADER_SIZE,
                         offsets[S_STRINGS], len(sections[0][1]), node_count,
                         len(self.screen_roots), 0)

        table = bytearray()
        for sid, payload in sections:
            table += struct.pack("<HHIII", sid, 0, offsets[sid], len(payload), 0)

        out = bytearray(file_size)
        out[0:HEADER_SIZE] = header
        out[HEADER_SIZE:HEADER_SIZE + len(table)] = table
        for sid, payload in sections:
            out[offsets[sid]:offsets[sid] + len(payload)] = payload

        crc = zlib.crc32(bytes(out)) & 0xFFFFFFFF
        struct.pack_into("<I", out, 44, crc)
        return bytes(out)


def dump(blob: bytes) -> None:
    magic = blob[0:8]
    version, header_size, maj, mi, pa, flags, file_size, nsec, table_off = struct.unpack_from(
        "<HHBBBBIII", blob, 8)
    str_off, str_size, node_count, screen_count, crc = struct.unpack_from("<IIIII", blob, 28)
    print(f"magic={magic!r} version={version} header={header_size} lvgl={maj}.{mi}.{pa} "
          f"flags={flags} size={file_size} sections={nsec} table={table_off}")
    print(f"strings@{str_off}+{str_size} nodes={node_count} screens={screen_count} crc=0x{crc:08X}")
    for i in range(nsec):
        sid, sflags, off, size, reserved = struct.unpack_from("<HHIII", blob, table_off + 16 * i)
        print(f"  section 0x{sid:04X} flags={sflags} off={off} size={size} reserved={reserved}")
    print(f"self-check crc32: expected 0x{zlib.crc32(blob) & 0xFFFFFFFF:08X}")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dump", action="store_true")
    ap.add_argument("-o", "--out", type=Path, default=OUT)
    args = ap.parse_args(argv)

    blob = Builder(build_model()).build()
    args.out.write_bytes(blob)
    # ---- self-checks: re-parse what we wrote -------------------------------
    if blob[0:8] != MAGIC or len(blob) < HEADER_SIZE:
        print("bad magic/header", file=sys.stderr)
        return 1
    file_size = struct.unpack_from("<I", blob, 16)[0]
    if file_size != len(blob):
        print("file_size mismatch", file=sys.stderr)
        return 1
    zeroed = bytearray(blob)
    zeroed[44:48] = b"\0\0\0\0"
    if (zlib.crc32(bytes(zeroed)) & 0xFFFFFFFF) != struct.unpack_from("<I", blob, 44)[0]:
        print("crc mismatch", file=sys.stderr)
        return 1
    nsec = struct.unpack_from("<I", blob, 20)[0]
    last = 0
    for i in range(nsec):
        sid = struct.unpack_from("<H", blob, 48 + 16 * i)[0]
        if sid <= last:
            print("sections not ascending", file=sys.stderr)
            return 1
        last = sid
    if args.dump:
        dump(blob)
    print(f"wrote {args.out} ({len(blob)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
