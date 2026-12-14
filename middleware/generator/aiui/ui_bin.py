"""AIUI-UI-BIN v1 compiler (canonical IR -> ``ui.bin``) and reference decoder.

This module is workstream B of the runtime-UI-data project.  It turns the
canonical IR (``prototype.spec.json`` v1, see ``docs/PROTO-SPEC.md`` and
``spec.py``) into the runtime binary consumed by ``middleware/src/ui_data.c``.
The byte format is specified by ``docs/UI-BIN.md`` (pinned to LVGL 9.5.0).

Python API
==========

``serialize(ir: dict) -> bytes``
    Compile a canonical IR dict into deterministic UI-BIN v1 bytes.  The same
    IR always produces byte-identical output: strings are deduped and sorted,
    sections are emitted in id order, nodes are numbered screen-by-screen in
    depth-first/sibling order, maps are sorted (theme tokens by name, assets by
    id, contract names, nav) and every reserved field is zero.
    Raises :class:`UiBinError` (``code`` attribute, ``E_IR``/``E_RANGE``) on
    invalid IR.

``write_ui_bin(path, ir) -> int``
    ``serialize()`` and write the result; returns the number of bytes written.

``sha256(data) -> str``
    Hex sha256 of ``ui.bin`` (this value belongs in manifests/receipts).

``crc32(data) -> int``
    CRC32/IEEE as stored in the header.

``decode(blob, *, format_version=1, lvgl_version=(9, 5, 0)) -> dict``
    Strict reference parser.  Validates header, LVGL/format version, section
    table, CRC, strings, every record and the node tree, then returns a
    human-friendly dump dict (header, sections, strings, theme, assets,
    contract, screens, nodes with resolved props/styles/binds/events, nav,
    points, values, sha256).  Raises :class:`UiBinError` with a stable
    ``code`` (``E_MAGIC``, ``E_VERSION``, ``E_LVGL_VERSION``, ``E_CHECKSUM``,
    ``E_TRUNCATED``, ``E_SECTION``, ``E_STRING``, ``E_NODE``, ``E_PROP``,
    ``E_STYLE``, ``E_BIND``, ``E_EVENT``, ``E_SCREEN``, ``E_NAV``,
    ``E_POINTS``, ``E_VALUES``, ``E_RESERVED``).

``dump(blob)`` / ``format_dump(blob) -> str``
    Alias for ``decode()`` and a compact human-readable rendering (useful for
    fixture review and C interop).

Byte-level conventions (resolving UI-BIN.md ambiguities; agreed with the C
loader, workstream C)
==========================================================================
* Little-endian throughout.  Header is 48 bytes; section table entries are 16
  bytes immediately after it; sections are sorted by id, 4-byte aligned and
  non-overlapping.
* All ``*_off`` fields are offsets **relative to the referenced section's
  payload** (not absolute file offsets): ``node.style_off`` -> STYLES,
  ``node.prop_off`` -> PROPS, ``node.bind_off`` -> BINDS, ``node.event_off``
  -> EVENTS, ``bind.values_off`` -> VALUES, ``prop(points).value`` -> POINTS.
  0 is a valid first offset; ``count == 0`` means "unused" (offset ignored).
* PROPS records are **16 bytes** (UI-BIN.md §11 says 定长 16 even though the
  documented fields sum to 12): ``u16 key; u8 type; u8 reserved; u32 value;
  u32 aux; u32 reserved2`` (trailing 4 bytes zero).
* STYLES records are 16 bytes: ``u16 prop; u16 part; u16 state; u8 type;
  u8 reserved; u32 value; u32 aux`` with ``prop == LV_STYLE_*`` numeric from
  the pinned 9.5.0 headers, ``part == LV_PART_MAIN (0)``,
  ``state == LV_STATE_DEFAULT (0)``, type 0 int32 / 1 color RGBA / 2 string
  index (theme font name) / 3 opacity.
* BINDS (20 bytes each) carries IR ``node.bind`` data bindings only; the kind
  is the numeric ``aiui_bind_kind`` from ``aiui/lvgl_view.h`` (TEXT=0,
  TEXT_INT=1, SLIDER=2, ARC=3, BAR=4, TEXT_MAP=6, CHECKED=7, DROPDOWN=8,
  HIDDEN_IF_TRUE=9, DISABLED_IF_TRUE=10).  ``prop`` keeps the documented bit
  flags (bit0 text, bit1 value, bit2 checked, bit3 selected, bit4 hidden,
  bit5 disabled).
* EVENTS (12 bytes each) carries every IR ``node.events`` entry
  (``u32 node; u8 on; u8 kind; u16 reserved; u32 target_str``), so command/event
  wiring is not duplicated in BINDS.  ``on``: click=0, long_press=1,
  value_changed=2, checked=3; ``kind``: cmd=0, event=1.
* VALUES is the flat table of UI-BIN.md §17: ``u32 count; u32 str_idx[count]``
  across all TEXT_MAP maps.  A bind's ``values_off`` is the offset of its first
  ``str_idx`` entry (``>= 4``, 4-aligned); maps are contiguous in ascending
  traversal order and never shared, so map length is derivable from the next
  larger offset or the section end (the C loader does exactly that).
* POINTS is ``u32 count; i16 coords[count * 2]``; a line prop's ``value`` is
  the offset of its first ``x`` coordinate (``>= 4``, 4-aligned) and ``aux`` is
  the point count.
* Required sections (STRINGS, THEME, CONTRACT, SCREENS, NODES) are always
  present; optional sections are omitted when they would be empty.  Font
  records are 16 bytes.
* Checksum is CRC32/IEEE (``zlib.crc32``) over the whole file with the header
  checksum field set to zero; ``sha256`` is the manifest/receipt hash.

Only the Python standard library is used; no I/O beyond the explicit helpers.
"""

from __future__ import annotations

import hashlib
import struct
import zlib
from pathlib import Path
from typing import Any

from . import ui_vocab

__all__ = [
    "MAGIC",
    "FORMAT_VERSION",
    "LVGL_VERSION",
    "HEADER_SIZE",
    "UiBinError",
    "serialize",
    "write_ui_bin",
    "decode",
    "dump",
    "format_dump",
    "sha256",
    "crc32",
]

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MAGIC = b"AIUIBIN\0"
FORMAT_VERSION = 1
LVGL_VERSION = (9, 5, 0)
HEADER_SIZE = 48
SECTION_ENTRY_SIZE = 16
NONE = 0xFFFFFFFF

NODE_RECORD_SIZE = 72
PROP_RECORD_SIZE = 16  # documented fields (12) + reserved trailer, §11 says 16
STYLE_RECORD_SIZE = 16
BIND_RECORD_SIZE = 20
EVENT_RECORD_SIZE = 12
SCREEN_RECORD_SIZE = 12
ASSET_RECORD_SIZE = 20
THEME_FONT_RECORD_SIZE = 16

STRINGS, THEME, ASSETS, CONTRACT, SCREENS, NODES = 1, 2, 3, 4, 5, 6
PROPS, STYLES, BINDS, EVENTS, NAV, POINTS, VALUES = 7, 8, 9, 10, 11, 12, 13

#: section id -> name (UI-BIN.md §3); dict order is id order.
SECTION_NAMES: dict[int, str] = {
    STRINGS: "STRINGS",
    THEME: "THEME",
    ASSETS: "ASSETS",
    CONTRACT: "CONTRACT",
    SCREENS: "SCREENS",
    NODES: "NODES",
    PROPS: "PROPS",
    STYLES: "STYLES",
    BINDS: "BINDS",
    EVENTS: "EVENTS",
    NAV: "NAV",
    POINTS: "POINTS",
    VALUES: "VALUES",
}
REQUIRED_SECTIONS = (STRINGS, THEME, CONTRACT, SCREENS, NODES)

#: canonical IR node type -> UI-BIN type byte (UI-BIN.md §10 == ui_vocab.NODE_CREATE order).
NODE_TYPE_IDS: dict[str, int] = {
    "obj": 0,
    "label": 1,
    "button": 2,
    "image": 3,
    "slider": 4,
    "arc": 5,
    "bar": 6,
    "switch": 7,
    "checkbox": 8,
    "dropdown": 9,
    "roller": 10,
    "led": 11,
    "line": 12,
}
NODE_TYPE_NAMES = {value: name for name, value in NODE_TYPE_IDS.items()}
NODE_LAYOUT_NAMES = {0: "abs", 1: "flex-row", 2: "flex-column"}

ALIGN_MAIN_IDS = {
    "start": 0,
    "center": 1,
    "end": 2,
    "space_between": 3,
    "space-between": 3,
    "space_around": 4,
    "space-around": 4,
    "space_evenly": 5,
    "space-evenly": 5,
}
ALIGN_CROSS_IDS = {"start": 0, "center": 1, "end": 2, "stretch": 3}
TEXT_ALIGN_IDS = {"left": 0, "center": 1, "right": 2}
TEXT_ALIGN_NAMES = {value: name for name, value in TEXT_ALIGN_IDS.items()}

#: physical LVGL 9.5.0 style prop -> numeric ``LV_STYLE_*``.
#: Derived from ``tools/opt/lvgl-9.5.0/src/misc/lv_style.h`` (a test re-derives
#: and compares these when the vendored source is present).  These are the
#: curations exposed by :data:`aiui.ui_vocab.SPEC_STYLE_PROPS`.
LV_STYLE_PROP: dict[str, int] = {
    "bg_color": 73,
    "bg_opa": 72,
    "text_color": 92,
    "text_opa": 84,
    "border_color": 57,
    "border_width": 56,
    "border_opa": 58,
    "radius": 120,
    "pad_top": 24,
    "pad_bottom": 25,
    "pad_left": 26,
    "pad_right": 27,
    "opa": 112,
    "text_font": 77,
    "text_align": 101,
    "text_letter_space": 102,
    "text_line_space": 103,
    "shadow_width": 74,
    "shadow_color": 88,
    "shadow_opa": 81,
}
LV_STYLE_PROP_NAMES = {value: name for name, value in LV_STYLE_PROP.items()}
STYLE_PROP_COLOR = {"bg_color", "text_color", "border_color", "shadow_color"}
STYLE_PROP_OPACITY = {"bg_opa", "text_opa", "border_opa", "opa", "shadow_opa"}

#: Props record key -> (name, type) from UI-BIN.md §11.
PROP_SPECS: dict[int, tuple[str, int]] = {
    1: ("text", 2),
    2: ("src", 2),
    3: ("checked", 1),
    4: ("value", 0),
    5: ("min", 0),
    6: ("max", 0),
    7: ("options", 2),
    8: ("selected", 0),
    9: ("visible_rows", 0),
    10: ("color", 1),
    11: ("points", 3),
}
PROP_KEY_IDS = {name: key for key, (name, _type) in PROP_SPECS.items()}
PROP_TYPE_NAMES = {0: "int", 1: "bool", 2: "string", 3: "points"}

#: aiui_bind_kind numeric values (middleware/include/aiui/lvgl_view.h).
BIND_KIND_NAMES = (
    "TEXT",
    "TEXT_INT",
    "SLIDER",
    "ARC",
    "BAR",
    "HIDDEN_IF_ZERO",
    "TEXT_MAP",
    "CHECKED",
    "DROPDOWN",
    "HIDDEN_IF_TRUE",
    "DISABLED_IF_TRUE",
    "CLICK_CMD",
    "CLICK_EVENT",
    "VALUE_EVENT",
    "VALUE_CMD",
)
BIND_TEXT, BIND_TEXT_INT, BIND_SLIDER, BIND_ARC, BIND_BAR = 0, 1, 2, 3, 4
BIND_TEXT_MAP, BIND_CHECKED, BIND_DROPDOWN = 6, 7, 8
BIND_HIDDEN_IF_TRUE, BIND_DISABLED_IF_TRUE = 9, 10

BIND_PROP_BITS = {
    "text": 0x01,
    "value": 0x02,
    "checked": 0x04,
    "selected": 0x08,
    "hidden": 0x10,
    "disabled": 0x20,
}

EVENT_ON_IDS = {
    "click": 0,
    "long_press": 1,
    "long-press": 1,
    "value_changed": 2,
    "value-changed": 2,
    "checked": 3,
}
EVENT_ON_NAMES = {0: "click", 1: "long_press", 2: "value_changed", 3: "checked"}
EVENT_KIND_NAMES = {0: "cmd", 1: "event"}

ASSET_KIND_IDS = {"image": 0, "icon": 1, "font": 2}
ASSET_KIND_NAMES = {value: name for name, value in ASSET_KIND_IDS.items()}

MAX_STRING_BYTES = 512
MAX_STRING_COUNT = 0xFFFF
MAX_FILE_SIZE = 0xFFFFFFFF
MAX_SECTIONS = 64


# ---------------------------------------------------------------------------
# Errors / tiny helpers
# ---------------------------------------------------------------------------


class UiBinError(ValueError):
    """Invalid IR (``E_IR``/``E_RANGE``) or invalid ``ui.bin`` bytes."""

    def __init__(self, code: str, message: str, offset: int | None = None) -> None:
        self.code = code
        self.offset = offset
        detail = f"{code}: {message}"
        if offset is not None:
            detail += f" (offset {offset:#x})"
        super().__init__(detail)


def _ir_error(message: str, where: str = "") -> "Any":
    raise UiBinError("E_IR", f"{where}: {message}" if where else message)


def _range_error(message: str, where: str = "") -> "Any":
    raise UiBinError("E_RANGE", f"{where}: {message}" if where else message)


def _fail(code: str, message: str, offset: int | None = None) -> "Any":
    raise UiBinError(code, message, offset)


def _align4(value: int) -> int:
    return (value + 3) & ~3


def _u16(value: Any, where: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0 or value > 0xFFFF:
        _range_error(f"value {value!r} does not fit u16", where)
    return value


def _i16(value: Any, where: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < -0x8000 or value > 0x7FFF:
        _range_error(f"value {value!r} does not fit i16", where)
    return value


def _i32(value: Any, where: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < -0x80000000 or value > 0x7FFFFFFF:
        _range_error(f"value {value!r} does not fit i32", where)
    return value


def _i32_bits(value: int) -> int:
    return value & 0xFFFFFFFF


def _sw32(value: int) -> int:
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value & 0x80000000 else value


def _hex_color(text: str) -> int:
    """``#RRGGBB``/``#RRGGBBAA`` -> 0xRRGGBBAA."""
    if not isinstance(text, str) or not text.startswith("#") or len(text) not in (7, 9):
        _ir_error(f"invalid color literal {text!r}")
    try:
        value = int(text[1:], 16)
    except ValueError:
        _ir_error(f"invalid color literal {text!r}")
    return (value << 8) | 0xFF if len(text) == 7 else value


def crc32(data: bytes) -> int:
    """CRC32/IEEE of ``data`` exactly as stored in the header checksum."""
    return zlib.crc32(data) & 0xFFFFFFFF


def sha256(data: bytes) -> str:
    """Hex sha256 of a ``ui.bin`` blob (manifest/receipt digest)."""
    return hashlib.sha256(data).hexdigest()


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


# ---------------------------------------------------------------------------
# String table
# ---------------------------------------------------------------------------


class _StringTable:
    """Deduped, byte-sorted UTF-8 string table with the empty string at index 0."""

    def __init__(self) -> None:
        self._values: set[str] = {""}

    def add(self, value: Any, where: str) -> str:
        if not isinstance(value, str):
            _ir_error(f"expected a string, got {type(value).__name__}", where)
        size = len(value.encode("utf-8"))
        if size > MAX_STRING_BYTES:
            _range_error(f"string is {size} bytes (limit {MAX_STRING_BYTES}): {value!r}", where)
        self._values.add(value)
        return value

    def build(self) -> tuple[list[str], dict[str, int], bytes]:
        strings = sorted(self._values, key=lambda item: item.encode("utf-8"))
        if len(strings) > MAX_STRING_COUNT:
            _range_error(f"{len(strings)} strings exceed the {MAX_STRING_COUNT} limit")
        index = {value: i for i, value in enumerate(strings)}
        data = bytearray()
        offsets: list[int] = []
        for value in strings:
            offsets.append(len(data))
            data += value.encode("utf-8") + b"\0"
        payload = bytearray(struct.pack("<I", len(strings)))
        for offset in offsets:
            payload += struct.pack("<I", offset)
        payload += data
        return strings, index, bytes(payload)


# ---------------------------------------------------------------------------
# IR compilation
# ---------------------------------------------------------------------------


class _Compiler:
    """Compiles one canonical IR dict into section payloads."""

    def __init__(self, ir: dict[str, Any]) -> None:
        if not isinstance(ir, dict):
            _ir_error("IR must be a JSON object")
        self.ir = ir
        theme = ir.get("theme")
        if theme is None:
            theme = {}
        if not isinstance(theme, dict):
            _ir_error("IR theme must be an object", "/theme")
        self.theme = theme
        meta = ir.get("meta") if isinstance(ir.get("meta"), dict) else {}
        display = meta.get("display") if isinstance(meta.get("display"), dict) else {}
        width = display.get("width") if isinstance(display.get("width"), int) else 0
        height = display.get("height") if isinstance(display.get("height"), int) else 0
        self.display = (width, height)

        self.strings = _StringTable()
        self._register_theme_tokens()
        self.subjects: dict[str, dict[str, Any]] = {}
        for subject in _as_list(ir.get("subjects")):
            if not isinstance(subject, dict) or not isinstance(subject.get("name"), str) or not subject["name"]:
                _ir_error("subject entry needs a name", "/subjects")
            self.subjects[subject["name"]] = subject
        self.assets: dict[str, dict[str, Any]] = {}
        for asset in _as_list(ir.get("assets")):
            if not isinstance(asset, dict) or not isinstance(asset.get("id"), str) or not asset["id"]:
                _ir_error("asset entry needs an id", "/assets")
            kind = asset.get("kind")
            if kind not in ASSET_KIND_IDS:
                _ir_error(f"asset kind must be image/icon/font, got {kind!r}", f"/assets/{asset['id']}/kind")
            self.assets[asset["id"]] = asset
            for field in ("path", "origin", "license"):
                value = asset.get(field)
                if value is not None:
                    self.strings.add(value, f"/assets/{asset['id']}/{field}")
            self.strings.add(asset["id"], "/assets")

        self.nodes, self.screens = self._flatten()
        self.props: list[dict[str, Any]] = []
        self.styles: list[dict[str, Any]] = []
        self.binds: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.points: list[tuple[int, int]] = []
        self.values: list[str] = []
        self.node_records: list[dict[str, Any]] = []
        self.node_prop_records: list[list[dict[str, Any]]] = []
        self._prepare_theme_records()
        self._prepare_contract_records()
        self._prepare_nav_records()

    # -- registration ---------------------------------------------------
    def _register_theme_tokens(self) -> None:
        colors = self.theme.get("colors") or {}
        fonts = self.theme.get("fonts") or {}
        radii = self.theme.get("radius") or {}
        spaces = self.theme.get("space") or {}
        for group, values in (
            ("colors", colors),
            ("fonts", fonts),
            ("radius", radii),
            ("space", spaces),
        ):
            if not isinstance(values, dict):
                _ir_error(f"theme.{group} must be an object", f"/theme/{group}")
        for name, value in colors.items():
            self.strings.add(name, "/theme/colors")
            _hex_color(value)
        for name, desc in fonts.items():
            self.strings.add(name, "/theme/fonts")
            if not isinstance(desc, dict):
                _ir_error("font entry must be an object", f"/theme/fonts/{name}")
            builtin = desc.get("builtin") or desc.get("family")
            if desc.get("file") is not None:
                self.strings.add(desc["file"], f"/theme/fonts/{name}/file")
            if builtin is not None:
                self.strings.add(builtin, f"/theme/fonts/{name}/builtin")
            _u16(desc.get("size", 16), f"/theme/fonts/{name}/size")
            _u16(desc.get("weight", 400), f"/theme/fonts/{name}/weight")
        for group, values in (("radius", radii), ("space", spaces)):
            for name, value in values.items():
                self.strings.add(name, f"/theme/{group}")
                _i32(value, f"/theme/{group}/{name}")

    def _flatten(self) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        screens_ir = self.ir.get("screens")
        if not isinstance(screens_ir, list) or not screens_ir:
            _ir_error("IR must declare at least one screen", "/screens")
        nodes: list[dict[str, Any]] = []
        screens: list[dict[str, Any]] = []
        node_ids: set[str] = set()

        def add(node: Any, parent: int, screen_index: int, where: str) -> int:
            if not isinstance(node, dict):
                _ir_error("node must be an object", where)
            index = len(nodes)
            record = {
                "ir": node,
                "parent": parent,
                "first_child": NONE,
                "next_sibling": NONE,
                "screen": screen_index,
                "children": [],
            }
            nodes.append(record)
            node_id = node.get("id")
            if not isinstance(node_id, str) or not node_id:
                _ir_error("node id is required", where)
            if node_id in node_ids:
                _ir_error(f"duplicate node id {node_id!r} (ids must be unique across screens)", f"{where}/id")
            node_ids.add(node_id)
            self.strings.add(node_id, f"{where}/id")
            previous = NONE
            for child_index, child in enumerate(_as_list(node.get("children"))):
                child_node = add(child, index, screen_index, f"{where}/children/{child_index}")
                if previous == NONE:
                    record["first_child"] = child_node
                else:
                    nodes[previous]["next_sibling"] = child_node
                record["children"].append(child_node)
                previous = child_node
            return index

        for screen_index, screen in enumerate(screens_ir):
            if not isinstance(screen, dict):
                _ir_error("screen must be an object", f"/screens/{screen_index}")
            screen_id = screen.get("id")
            if not isinstance(screen_id, str) or not screen_id:
                _ir_error("screen id is required", f"/screens/{screen_index}/id")
            if screen_id in {item["ir"]["id"] for item in screens}:
                _ir_error(f"duplicate screen id {screen_id!r}", f"/screens/{screen_index}/id")
            self.strings.add(screen_id, f"/screens/{screen_index}/id")
            root = screen.get("root")
            if not isinstance(root, dict):
                _ir_error("screen root is required", f"/screens/{screen_index}/root")
            root_index = add(root, NONE, screen_index, f"/screens/{screen_index}/root")
            screens.append({"ir": screen, "root": root_index})
        return nodes, screens

    def _prepare_theme_records(self) -> None:
        colors = self.theme.get("colors") or {}
        fonts = self.theme.get("fonts") or {}
        radii = self.theme.get("radius") or {}
        spaces = self.theme.get("space") or {}
        self.theme_colors = [
            {"name": name, "rgba": _hex_color(value)} for name, value in colors.items()
        ]
        self.theme_fonts = []
        for name, desc in fonts.items():
            self.theme_fonts.append(
                {
                    "name": name,
                    "file": desc.get("file"),
                    "size": _u16(desc.get("size", 16), f"/theme/fonts/{name}/size"),
                    "weight": _u16(desc.get("weight", 400), f"/theme/fonts/{name}/weight"),
                    "builtin": desc.get("builtin") or desc.get("family"),
                }
            )
        self.theme_radius = [{"name": name, "value": _i32(value, f"/theme/radius/{name}")} for name, value in radii.items()]
        self.theme_space = [{"name": name, "value": _i32(value, f"/theme/space/{name}")} for name, value in spaces.items()]

    def _prepare_contract_records(self) -> None:
        self.contract: dict[str, list[str]] = {}
        for group in ("subjects", "commands", "events"):
            names = []
            for item in _as_list(self.ir.get(group)):
                if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]:
                    _ir_error(f"{group} entry needs a name", f"/{group}")
                self.strings.add(item["name"], f"/{group}")
                names.append(item["name"])
            self.contract[group] = names

    def _prepare_nav_records(self) -> None:
        self.nav: list[dict[str, str]] = []
        for edge in _as_list(self.ir.get("nav")):
            if not isinstance(edge, dict):
                _ir_error("nav edge must be an object", "/nav")
            cmd = edge.get("cmd")
            screen = edge.get("screen")
            if not isinstance(cmd, str) or not isinstance(screen, str):
                _ir_error("nav edge needs cmd and screen names", "/nav")
            self.strings.add(cmd, "/nav")
            self.strings.add(screen, "/nav")
            self.nav.append({"cmd": cmd, "screen": screen})

    # -- token resolution ----------------------------------------------
    def _color(self, value: Any, where: str) -> int:
        if isinstance(value, int) and not isinstance(value, bool):
            return value & 0xFFFFFFFF
        if not isinstance(value, str):
            _ir_error(f"color must be a theme token or #RRGGBB(A), got {value!r}", where)
        if value.startswith("#"):
            return _hex_color(value)
        colors = self.theme.get("colors") or {}
        if value not in colors:
            _ir_error(f"unknown theme color token {value!r}", where)
        return _hex_color(colors[value])

    def _scalar(self, value: Any, group: str, where: str) -> int:
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        if not isinstance(value, str):
            _ir_error(f"theme {group} value must be an integer or token, got {value!r}", where)
        tokens = self.theme.get(group) or {}
        if value not in tokens:
            _ir_error(f"unknown theme {group} token {value!r}", where)
        return _i32(tokens[value], where)

    # -- compile --------------------------------------------------------
    def compile(self) -> dict[int, bytes]:
        for index, node in enumerate(self.nodes):
            self._compile_node(index, node)
        strings, self.string_index, string_payload = self.strings.build()
        self.strings_list = strings
        sections: dict[int, bytes] = {
            STRINGS: string_payload,
            THEME: self._build_theme(),
            CONTRACT: self._build_contract(),
            SCREENS: self._build_screens(),
            NODES: self._build_nodes(),
        }
        if self.assets:
            sections[ASSETS] = self._build_assets()
        if self.props:
            sections[PROPS] = self._build_props()
        if self.styles:
            sections[STYLES] = self._build_styles()
        if self.binds:
            sections[BINDS] = self._build_binds()
        if self.events:
            sections[EVENTS] = self._build_events()
        if self.nav:
            sections[NAV] = self._build_nav()
        if self.points:
            sections[POINTS] = self._build_points()
        if self.values:
            sections[VALUES] = self._build_values()
        return sections

    # -- per-node -------------------------------------------------------
    def _compile_node(self, index: int, record: dict[str, Any]) -> None:
        node = record["ir"]
        where = f"/screens/{record['screen']}/nodes/{index}"
        node_type = node.get("type")
        if node_type not in NODE_TYPE_IDS:
            _ir_error(f"unsupported node type {node_type!r}", f"{where}/type")
        layout = node.get("layout") if isinstance(node.get("layout"), dict) else {}
        layout_type = layout.get("type", "abs")
        if layout_type == "flex":
            direction = layout.get("dir", "column")
            if direction not in ("row", "column"):
                _ir_error(f"flex dir must be row/column, got {direction!r}", f"{where}/layout/dir")
            layout_id = 1 if direction == "row" else 2
            size = layout.get("size")
            if size is None:
                w = h = -1
            else:
                if not isinstance(size, list) or len(size) != 2:
                    _ir_error("layout size must be [w, h]", f"{where}/layout/size")
                w, h = _i16(size[0], f"{where}/layout/size"), _i16(size[1], f"{where}/layout/size")
            x = y = -1
            gap = _u16(layout.get("gap", 0), f"{where}/layout/gap")
            pad = _u16(layout.get("pad", 0), f"{where}/layout/pad")
            pad_row = pad_column = gap
            pad_top = pad_bottom = pad_left = pad_right = pad
            align_main = ALIGN_MAIN_IDS.get(layout.get("align_main", "start"))
            align_cross = ALIGN_CROSS_IDS.get(layout.get("align_cross", "start"))
            if align_main is None:
                _ir_error(f"invalid align_main {layout.get('align_main')!r}", f"{where}/layout/align_main")
            if align_cross is None:
                _ir_error(f"invalid align_cross {layout.get('align_cross')!r}", f"{where}/layout/align_cross")
        elif layout_type == "abs":
            layout_id = 0
            pos = layout.get("pos", [-1, -1])
            if not isinstance(pos, list) or len(pos) != 2:
                _ir_error("abs layout pos must be [x, y]", f"{where}/layout/pos")
            x, y = _i16(pos[0], f"{where}/layout/pos"), _i16(pos[1], f"{where}/layout/pos")
            size = layout.get("size")
            if size is None:
                if record["parent"] == NONE and self.display[0] and self.display[1]:
                    w, h = self.display
                else:
                    w = h = -1
            else:
                if not isinstance(size, list) or len(size) != 2:
                    _ir_error("layout size must be [w, h]", f"{where}/layout/size")
                w, h = _i16(size[0], f"{where}/layout/size"), _i16(size[1], f"{where}/layout/size")
            gap = pad_row = pad_column = pad_top = pad_bottom = pad_left = pad_right = 0
            align_main = align_cross = 0
        else:
            _ir_error(f"layout type must be abs/flex, got {layout_type!r}", f"{where}/layout")

        node_record = {
            "type": NODE_TYPE_IDS[node_type],
            "layout": layout_id,
            "flags": self._node_flags(node, where),
            "id": node.get("id"),
            "parent": record["parent"],
            "first_child": record["first_child"],
            "next_sibling": record["next_sibling"],
            "x": x,
            "y": y,
            "w": w,
            "h": h,
            "gap": gap,
            "pad_row": pad_row,
            "pad_column": pad_column,
            "align_main": align_main,
            "align_cross": align_cross,
            "pad_top": pad_top,
            "pad_bottom": pad_bottom,
            "pad_left": pad_left,
            "pad_right": pad_right,
            "style_off": len(self.styles) * STYLE_RECORD_SIZE,
            "style_count": 0,
            "prop_count": 0,
            "prop_off": len(self.props) * PROP_RECORD_SIZE,
            "bind_off": len(self.binds) * BIND_RECORD_SIZE,
            "bind_count": 0,
            "event_count": 0,
            "event_off": len(self.events) * EVENT_RECORD_SIZE,
        }
        node_props = self._compile_props(node, where)
        node_record["prop_count"] = len(node_props)
        node_styles = self._compile_styles(node, where)
        node_record["style_count"] = len(node_styles)
        node_binds = self._compile_binds(node, where)
        node_record["bind_count"] = len(node_binds)
        node_events = self._compile_events(node, where)
        node_record["event_count"] = len(node_events)
        for prefix in ("style", "prop", "bind", "event"):
            if not node_record[f"{prefix}_count"]:
                node_record[f"{prefix}_off"] = 0
        if len(node_props) > 0xFFFF or len(node_styles) > 0xFFFF:
            _range_error("per-node prop/style count exceeds u16", where)
        if len(node_binds) > 0xFFFF or len(node_events) > 0xFFFF:
            _range_error("per-node bind/event count exceeds u16", where)
        self.node_prop_records.append(node_props)
        self.node_records.append(node_record)

    @staticmethod
    def _node_flags(node: dict[str, Any], where: str) -> int:
        flags = 0
        if node.get("hidden"):
            flags |= 0x01
        if node.get("disabled"):
            flags |= 0x02
        explicit = node.get("flags", 0)
        if explicit:
            if not isinstance(explicit, int) or isinstance(explicit, bool) or explicit & ~0x03:
                _ir_error(f"node flags {explicit!r} must only use bits 0..1", where)
            flags |= explicit
        return flags

    def _compile_props(self, node: dict[str, Any], where: str) -> list[dict[str, Any]]:
        props = node.get("props") or {}
        if not isinstance(props, dict):
            _ir_error("props must be an object", f"{where}/props")
        records: list[dict[str, Any]] = []
        for name, value in props.items():
            key = PROP_KEY_IDS.get(name)
            if key is None:
                _ir_error(f"unknown prop {name!r}", f"{where}/props/{name}")
            prop_where = f"{where}/props/{name}"
            record: dict[str, Any] = {"key": key, "type": PROP_SPECS[key][1], "value": 0, "aux": 0}
            if name in ("text", "src"):
                if name == "src" and (not isinstance(value, str) or value not in self.assets):
                    _ir_error(f"src must reference a declared asset, got {value!r}", prop_where)
                self.strings.add(value, prop_where)
                record["value"] = value
            elif name == "options":
                if not isinstance(value, list) or not value or not all(isinstance(item, str) for item in value):
                    _ir_error("options must be a non-empty list of strings", prop_where)
                joined = ",".join(value)
                self.strings.add(joined, prop_where)
                record["value"] = joined
            elif name == "checked":
                record["value"] = 1 if value else 0
            elif name == "color":
                record["value"] = self._color(value, prop_where)
            elif name == "points":
                if (
                    not isinstance(value, list)
                    or len(value) < 2
                    or not all(isinstance(point, list) and len(point) == 2 for point in value)
                ):
                    _ir_error("points must be [[x, y], ...] with >= 2 points", prop_where)
                start = len(self.points)
                for point in value:
                    self.points.append((_i16(point[0], prop_where), _i16(point[1], prop_where)))
                record["value"] = 4 + start * 4  # section-relative offset of first x
                record["aux"] = len(value)
            else:  # int-valued props: value/min/max/selected/visible_rows
                record["value"] = _i32(value, prop_where)
            records.append(record)
        records.sort(key=lambda item: item["key"])
        self.props.extend(records)
        return records

    def _compile_styles(self, node: dict[str, Any], where: str) -> list[dict[str, Any]]:
        style = node.get("style") or {}
        if not isinstance(style, dict):
            _ir_error("style must be an object", f"{where}/style")
        style_where = f"{where}/style"
        unknown = sorted(set(style) - set(ui_vocab.SPEC_STYLE_PROPS))
        if unknown:
            _ir_error(f"unknown style key(s) {', '.join(unknown)}", style_where)
        records: list[dict[str, Any]] = []
        # Fixed iteration order so dict insertion order cannot change the output.
        for key, targets in ui_vocab.SPEC_STYLE_PROPS.items():
            if key not in style:
                continue
            value = style[key]
            for target in targets:
                record: dict[str, Any] = {"prop": LV_STYLE_PROP[target], "part": 0, "state": 0, "type": 0, "value": 0, "aux": 0}
                if target in STYLE_PROP_COLOR:
                    record["type"] = 1
                    record["value"] = self._color(value, f"{style_where}/{key}")
                elif target in STYLE_PROP_OPACITY:
                    record["type"] = 3
                    record["value"] = max(0, min(255, _i32(value, f"{style_where}/{key}")))
                elif target == "text_font":
                    record["type"] = 2
                    fonts = self.theme.get("fonts") or {}
                    if not isinstance(value, str) or value not in fonts:
                        _ir_error(f"unknown theme font token {value!r}", f"{style_where}/{key}")
                    self.strings.add(value, f"{style_where}/{key}")
                    record["value"] = value
                elif target == "text_align":
                    if value not in TEXT_ALIGN_IDS:
                        _ir_error(f"text_align must be left/center/right, got {value!r}", f"{style_where}/{key}")
                    record["value"] = TEXT_ALIGN_IDS[value]
                elif target in ("pad_top", "pad_bottom", "pad_left", "pad_right"):
                    record["value"] = self._scalar(value, "space", f"{style_where}/{key}")
                elif target == "radius":
                    record["value"] = self._scalar(value, "radius", f"{style_where}/{key}")
                else:
                    record["value"] = _i32(value, f"{style_where}/{key}")
                records.append(record)
        records.sort(key=lambda item: item["prop"])
        self.styles.extend(records)
        return records

    def _compile_binds(self, node: dict[str, Any], where: str) -> list[dict[str, Any]]:
        node_type = node.get("type")
        node_index = len(self.node_records)
        records: list[dict[str, Any]] = []
        for bind in _as_list(node.get("bind")):
            if not isinstance(bind, dict):
                _ir_error("bind must be an object", f"{where}/bind")
            prop = bind.get("prop")
            subject = bind.get("subject")
            if prop not in BIND_PROP_BITS:
                _ir_error(f"unsupported bind prop {prop!r}", f"{where}/bind/prop")
            if not isinstance(subject, str) or subject not in self.subjects:
                _ir_error(f"unknown bind subject {subject!r}", f"{where}/bind/subject")
            desc = self.subjects[subject]
            fmt = bind.get("fmt")
            if fmt is not None and not isinstance(fmt, str):
                _ir_error("bind fmt must be a string", f"{where}/bind/fmt")
            values = bind.get("values")
            if values is None:
                values = desc.get("values")
            values_off = 0
            if prop == "text":
                if desc.get("type") == "string":
                    kind = BIND_TEXT
                elif values:
                    kind = BIND_TEXT_MAP
                    values_off = self._append_values(values, f"{where}/bind/values")
                else:
                    kind = BIND_TEXT_INT
                    if fmt is None:
                        fmt = "%d"
            elif prop == "value":
                kind = {"slider": BIND_SLIDER, "arc": BIND_ARC, "bar": BIND_BAR}.get(node_type)
                if kind is None:
                    _ir_error(f"{node_type} cannot bind value", f"{where}/bind/prop")
            elif prop == "checked":
                kind = BIND_CHECKED
            elif prop == "selected":
                kind = BIND_DROPDOWN
            elif prop == "hidden":
                kind = BIND_HIDDEN_IF_TRUE
            else:  # disabled
                kind = BIND_DISABLED_IF_TRUE
            if fmt is not None:
                self.strings.add(fmt, f"{where}/bind/fmt")
            records.append(
                {
                    "node": node_index,
                    "kind": kind,
                    "prop": BIND_PROP_BITS[prop],
                    "target": subject,
                    "fmt": fmt,
                    "values_off": values_off,
                }
            )
        self.binds.extend(records)
        return records

    def _append_values(self, values: Any, where: str) -> int:
        if not isinstance(values, list) or not values or not all(isinstance(item, str) for item in values):
            _ir_error("bind values must be a non-empty list of strings", where)
        if len(values) > 0xFFFF:
            _range_error("too many bind values", where)
        start = len(self.values)
        for value in values:
            self.strings.add(value, where)
            self.values.append(value)
        return 4 + start * 4  # section-relative offset of the first str_idx entry

    def _compile_events(self, node: dict[str, Any], where: str) -> list[dict[str, Any]]:
        node_index = len(self.node_records)
        records: list[dict[str, Any]] = []
        for event in _as_list(node.get("events")):
            if not isinstance(event, dict):
                _ir_error("event must be an object", f"{where}/events")
            on = EVENT_ON_IDS.get(event.get("on"))
            if on is None:
                _ir_error(f"invalid event on {event.get('on')!r}", f"{where}/events/on")
            has_cmd = "cmd" in event and event.get("cmd") is not None
            has_event = "event" in event and event.get("event") is not None
            if has_cmd == has_event:
                _ir_error("event needs exactly one of cmd/event", f"{where}/events")
            kind, target = (0, event["cmd"]) if has_cmd else (1, event["event"])
            if not isinstance(target, str) or not target:
                _ir_error("event target must be a name", f"{where}/events")
            self.strings.add(target, f"{where}/events")
            records.append({"node": node_index, "on": on, "kind": kind, "target": target})
        self.events.extend(records)
        return records

    # -- section payloads ----------------------------------------------
    def _build_theme(self) -> bytes:
        payload = bytearray()
        colors = sorted(self.theme_colors, key=lambda item: item["name"].encode("utf-8"))
        payload += struct.pack("<I", len(colors))
        for record in colors:
            payload += struct.pack("<II", self.string_index[record["name"]], record["rgba"])
        fonts = sorted(self.theme_fonts, key=lambda item: item["name"].encode("utf-8"))
        payload += struct.pack("<I", len(fonts))
        for record in fonts:
            payload += struct.pack(
                "<IIHHI",
                self.string_index[record["name"]],
                0 if record["file"] is None else self.string_index[record["file"]],
                record["size"],
                record["weight"],
                0 if record["builtin"] is None else self.string_index[record["builtin"]],
            )
        radius = sorted(self.theme_radius, key=lambda item: item["name"].encode("utf-8"))
        payload += struct.pack("<I", len(radius))
        for record in radius:
            payload += struct.pack("<Ii", self.string_index[record["name"]], record["value"])
        space = sorted(self.theme_space, key=lambda item: item["name"].encode("utf-8"))
        payload += struct.pack("<I", len(space))
        for record in space:
            payload += struct.pack("<Ii", self.string_index[record["name"]], record["value"])
        return bytes(payload)

    def _build_assets(self) -> bytes:
        payload = bytearray(struct.pack("<I", len(self.assets)))
        for asset_id in sorted(self.assets, key=lambda item: item.encode("utf-8")):
            asset = self.assets[asset_id]
            payload += struct.pack(
                "<IB3xIII",
                self.string_index[asset_id],
                ASSET_KIND_IDS[asset["kind"]],
                0 if asset.get("path") is None else self.string_index[asset["path"]],
                0 if asset.get("origin") is None else self.string_index[asset["origin"]],
                0 if asset.get("license") is None else self.string_index[asset["license"]],
            )
        return bytes(payload)

    def _build_contract(self) -> bytes:
        payload = bytearray()
        for group in ("subjects", "commands", "events"):
            names = sorted(self.contract[group], key=lambda value: value.encode("utf-8"))
            payload += struct.pack("<I", len(names))
            for name in names:
                payload += struct.pack("<I", self.string_index[name])
        return bytes(payload)

    def _build_screens(self) -> bytes:
        payload = bytearray(struct.pack("<I", len(self.screens)))
        for screen in self.screens:
            payload += struct.pack(
                "<IIHH",
                self.string_index[screen["ir"]["id"]],
                screen["root"],
                _u16(screen["ir"].get("flags", 0), "/screens/flags"),
                0,
            )
        return bytes(payload)

    def _build_nodes(self) -> bytes:
        payload = bytearray()
        for record in self.node_records:
            payload += struct.pack(
                "<BBHIIIIhhhhHHHBBHHHHIHHIIHHII",
                record["type"],
                record["layout"],
                record["flags"],
                self.string_index[record["id"]],
                record["parent"],
                record["first_child"],
                record["next_sibling"],
                record["x"],
                record["y"],
                record["w"],
                record["h"],
                record["gap"],
                record["pad_row"],
                record["pad_column"],
                record["align_main"],
                record["align_cross"],
                record["pad_top"],
                record["pad_bottom"],
                record["pad_left"],
                record["pad_right"],
                record["style_off"],
                record["style_count"],
                record["prop_count"],
                record["prop_off"],
                record["bind_off"],
                record["bind_count"],
                record["event_count"],
                record["event_off"],
                0,
            )
        if len(payload) != len(self.node_records) * NODE_RECORD_SIZE:
            _ir_error("internal error: node record size mismatch")
        return bytes(payload)

    def _build_props(self) -> bytes:
        payload = bytearray()
        for record in self.props:
            value = record["value"]
            if isinstance(value, str):
                value = self.string_index[value]
            payload += struct.pack("<HBBII", record["key"], record["type"], 0, _i32_bits(value), _i32_bits(record["aux"]))
            payload += b"\0" * 4  # reserved trailer (record is 16 bytes, §11)
        return bytes(payload)

    def _build_styles(self) -> bytes:
        payload = bytearray()
        for record in self.styles:
            value = record["value"]
            if isinstance(value, str):
                value = self.string_index[value]
            payload += struct.pack(
                "<HHHBBII",
                record["prop"],
                record["part"],
                record["state"],
                record["type"],
                0,
                _i32_bits(value),
                _i32_bits(record["aux"]),
            )
        return bytes(payload)

    def _build_binds(self) -> bytes:
        payload = bytearray()
        for record in self.binds:
            payload += struct.pack(
                "<IHBBIII",
                record["node"],
                record["kind"],
                record["prop"],
                0,
                self.string_index[record["target"]],
                0 if record["fmt"] is None else self.string_index[record["fmt"]],
                record["values_off"],
            )
        return bytes(payload)

    def _build_events(self) -> bytes:
        payload = bytearray()
        for record in self.events:
            payload += struct.pack(
                "<IBBHI",
                record["node"],
                record["on"],
                record["kind"],
                0,
                self.string_index[record["target"]],
            )
        return bytes(payload)

    def _build_nav(self) -> bytes:
        records = sorted(
            self.nav,
            key=lambda item: (self.string_index[item["cmd"]], self.string_index[item["screen"]]),
        )
        payload = bytearray(struct.pack("<I", len(records)))
        for record in records:
            payload += struct.pack("<II", self.string_index[record["cmd"]], self.string_index[record["screen"]])
        return bytes(payload)

    def _build_points(self) -> bytes:
        payload = bytearray(struct.pack("<I", len(self.points)))
        for x, y in self.points:
            payload += struct.pack("<hh", x, y)
        return bytes(payload)

    def _build_values(self) -> bytes:
        payload = bytearray(struct.pack("<I", len(self.values)))
        for value in self.values:
            payload += struct.pack("<I", self.string_index[value])
        return bytes(payload)

    # -- file assembly --------------------------------------------------
    def assemble(self, sections: dict[int, bytes]) -> bytes:
        present = [(sid, sections[sid]) for sid in sorted(sections)]
        count = len(present)
        if count > MAX_SECTIONS:
            _range_error(f"{count} sections exceed the {MAX_SECTIONS} limit")
        cursor = HEADER_SIZE + count * SECTION_ENTRY_SIZE
        offsets: dict[int, int] = {}
        for sid, payload in present:
            cursor = _align4(cursor)
            offsets[sid] = cursor
            cursor += len(payload)
        file_size = cursor
        if file_size > MAX_FILE_SIZE:
            _range_error(f"ui.bin would be {file_size} bytes (u32 file_size overflow)")
        blob = bytearray(file_size)
        struct.pack_into(
            "<8sHHBBBBIIIIIIII",
            blob,
            0,
            MAGIC,
            FORMAT_VERSION,
            HEADER_SIZE,
            LVGL_VERSION[0],
            LVGL_VERSION[1],
            LVGL_VERSION[2],
            0,  # flags
            file_size,
            count,
            HEADER_SIZE,
            offsets[STRINGS],
            len(sections[STRINGS]),
            len(self.node_records),
            len(self.screens),
            0,  # checksum (patched below)
        )
        position = HEADER_SIZE
        for sid, payload in present:
            struct.pack_into(
                "<HHIII",
                blob,
                position,
                sid,
                0,
                offsets[sid],
                len(payload),
                0,
            )
            position += SECTION_ENTRY_SIZE
        for sid, payload in present:
            blob[offsets[sid] : offsets[sid] + len(payload)] = payload
        checksum = crc32(bytes(blob))
        struct.pack_into("<I", blob, 44, checksum)
        return bytes(blob)


# ---------------------------------------------------------------------------
# Public compiler API
# ---------------------------------------------------------------------------


def serialize(ir: dict) -> bytes:
    """Compile a canonical IR dict into deterministic UI-BIN v1 bytes."""
    compiler = _Compiler(ir)
    return compiler.assemble(compiler.compile())


def write_ui_bin(path: str | Path, ir: dict) -> int:
    """Serialize ``ir`` and write it to ``path``; returns the byte count."""
    blob = serialize(ir)
    Path(path).write_bytes(blob)
    return len(blob)


# ---------------------------------------------------------------------------
# Reference parser
# ---------------------------------------------------------------------------


class _Reader:
    """Bounds-checked little-endian reader over an immutable byte string."""

    __slots__ = ("data", "size")

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.size = len(data)

    def need(self, offset: int, size: int, code: str = "E_TRUNCATED", what: str = "field") -> None:
        if not isinstance(offset, int) or not isinstance(size, int) or offset < 0 or size < 0 or offset + size > self.size:
            _fail(code, f"{what} {offset:#x}+{size} outside file of {self.size} bytes", offset)

    def u8(self, offset: int, code: str = "E_TRUNCATED") -> int:
        self.need(offset, 1, code)
        return self.data[offset]

    def u16(self, offset: int, code: str = "E_TRUNCATED") -> int:
        self.need(offset, 2, code)
        return struct.unpack_from("<H", self.data, offset)[0]

    def u32(self, offset: int, code: str = "E_TRUNCATED") -> int:
        self.need(offset, 4, code)
        return struct.unpack_from("<I", self.data, offset)[0]

    def i16(self, offset: int, code: str = "E_TRUNCATED") -> int:
        self.need(offset, 2, code)
        return struct.unpack_from("<h", self.data, offset)[0]

    def i32(self, offset: int, code: str = "E_TRUNCATED") -> int:
        self.need(offset, 4, code)
        return struct.unpack_from("<i", self.data, offset)[0]

    def raw(self, offset: int, size: int, code: str = "E_TRUNCATED") -> bytes:
        self.need(offset, size, code)
        return self.data[offset : offset + size]


class _Decoder:
    """Strict UI-BIN v1 decoder used as the test oracle."""

    def __init__(self, blob: Any, format_version: int = FORMAT_VERSION, lvgl_version: tuple[int, ...] = LVGL_VERSION) -> None:
        self.blob = bytes(blob)
        self.reader = _Reader(self.blob)
        self.format_version = int(format_version)
        self.lvgl_version = tuple(int(part) for part in lvgl_version)
        self.sections: dict[int, dict[str, int]] = {}
        self.strings: list[str] = []
        self.string_index: dict[str, int] = {}
        self.theme: dict[str, Any] = {}
        self.theme_font_names: set[str] = set()
        self.assets: list[dict[str, Any]] = []
        self.asset_ids: set[str] = set()
        self.contract: dict[str, list[str]] = {}
        self.screens: list[dict[str, Any]] = []
        self.nodes: list[dict[str, Any]] = []
        self.points: list[list[int]] = []
        self.points_section: tuple[int, int] | None = None
        self.values: list[str] = []
        self.values_section: tuple[int, int] | None = None
        self.binds: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []

    # -- helpers --------------------------------------------------------
    def _str(self, index: int, code: str, what: str) -> str:
        if not isinstance(index, int) or index < 0 or index >= len(self.strings):
            _fail(code, f"{what}: string index {index} out of range (count {len(self.strings)})")
        return self.strings[index]

    def _section(self, section_id: int, code: str, required: bool = False) -> tuple[int, int] | None:
        entry = self.sections.get(section_id)
        if entry is None:
            if required:
                _fail(code, f"required section {SECTION_NAMES[section_id]} missing")
            return None
        return entry["offset"], entry["size"]

    # -- run ------------------------------------------------------------
    def run(self) -> dict[str, Any]:
        self._read_header()
        self._read_sections()
        self._check_checksum()
        self._read_strings()
        self._read_theme()
        self._read_assets()
        self._read_contract()
        self._read_screens()
        self._read_nodes()
        self._validate_tree()
        self._read_points()
        self._read_values()
        self._read_props()
        self._read_styles()
        self._read_binds()
        self._read_events()
        self._read_nav()
        return self._dump()

    # -- header / sections ---------------------------------------------
    def _read_header(self) -> None:
        reader = self.reader
        if reader.size < HEADER_SIZE:
            _fail("E_TRUNCATED", f"file is {reader.size} bytes, smaller than the {HEADER_SIZE}-byte header")
        if reader.raw(0, 8) != MAGIC:
            _fail("E_MAGIC", f"bad magic {reader.raw(0, 8)!r}, expected {MAGIC!r}", 0)
        self.version = reader.u16(8)
        if self.version != self.format_version:
            _fail("E_VERSION", f"bin format version {self.version}, expected {self.format_version}", 8)
        self.header_size = reader.u16(10)
        if self.header_size != HEADER_SIZE:
            _fail("E_FORMAT", f"header_size {self.header_size}, expected {HEADER_SIZE}", 10)
        self.lvgl = (reader.u8(12), reader.u8(13), reader.u8(14))
        if self.lvgl != self.lvgl_version:
            _fail(
                "E_LVGL_VERSION",
                f"bin built for LVGL {'.'.join(str(part) for part in self.lvgl)}, loader expects "
                f"{'.'.join(str(part) for part in self.lvgl_version)}",
                12,
            )
        self.flags = reader.u8(15)
        if self.flags != 0:
            _fail("E_RESERVED", f"header flags must be 0, got {self.flags}", 15)
        self.file_size = reader.u32(16)
        if self.file_size != reader.size:
            _fail("E_FORMAT", f"header file_size {self.file_size} != actual {reader.size}", 16)
        self.section_count = reader.u32(20)
        if not (len(REQUIRED_SECTIONS) <= self.section_count <= MAX_SECTIONS):
            _fail("E_SECTION", f"section_count {self.section_count} outside {len(REQUIRED_SECTIONS)}..{MAX_SECTIONS}", 20)
        self.section_table_offset = reader.u32(24)
        if self.section_table_offset != HEADER_SIZE:
            _fail("E_FORMAT", f"section_table_offset {self.section_table_offset}, expected {HEADER_SIZE}", 24)
        self.string_table_offset = reader.u32(28)
        self.string_table_size = reader.u32(32)
        self.node_count = reader.u32(36)
        self.screen_count = reader.u32(40)
        self.checksum = reader.u32(44)

    def _read_sections(self) -> None:
        reader = self.reader
        table_end = HEADER_SIZE + self.section_count * SECTION_ENTRY_SIZE
        if table_end > reader.size:
            _fail("E_TRUNCATED", f"section table needs {table_end} bytes, file is {reader.size}", HEADER_SIZE)
        previous_id = 0
        previous_end = table_end
        entries: list[dict[str, int]] = []
        for index in range(self.section_count):
            position = HEADER_SIZE + index * SECTION_ENTRY_SIZE
            section_id = reader.u16(position)
            flags = reader.u16(position + 2)
            offset = reader.u32(position + 4)
            size = reader.u32(position + 8)
            reserved = reader.u32(position + 12)
            if section_id not in SECTION_NAMES:
                _fail("E_SECTION", f"unknown section id {section_id:#06x}", position)
            if section_id <= previous_id:
                _fail("E_SECTION", f"section ids not strictly ascending: {section_id:#06x} after {previous_id:#06x}", position)
            previous_id = section_id
            if flags != 0:
                _fail("E_RESERVED", f"section flags must be 0, got {flags:#x}", position + 2)
            if reserved != 0:
                _fail("E_RESERVED", f"section reserved must be 0, got {reserved}", position + 12)
            if offset % 4:
                _fail("E_SECTION", f"section {SECTION_NAMES[section_id]} offset {offset:#x} not 4-byte aligned", position + 4)
            if offset < table_end:
                _fail("E_SECTION", f"section {SECTION_NAMES[section_id]} overlaps the section table", position + 4)
            if offset + size > reader.size:
                _fail("E_SECTION", f"section {SECTION_NAMES[section_id]} {offset:#x}+{size} outside file", position + 4)
            if offset < previous_end:
                _fail("E_SECTION", f"section {SECTION_NAMES[section_id]} overlaps the previous section", position + 4)
            previous_end = offset + size
            self.sections[section_id] = {"id": section_id, "flags": flags, "offset": offset, "size": size, "reserved": reserved}
            entries.append({"id": section_id, "name": SECTION_NAMES[section_id], "flags": flags, "offset": offset, "size": size, "reserved": reserved})
        for required in REQUIRED_SECTIONS:
            if required not in self.sections:
                _fail("E_SECTION", f"required section {SECTION_NAMES[required]} missing")
        strings = self.sections[STRINGS]
        if self.string_table_offset != strings["offset"] or self.string_table_size != strings["size"]:
            _fail(
                "E_FORMAT",
                "header string_table_offset/size disagree with the STRINGS section",
                28,
            )
        self.section_entries = entries

    def _check_checksum(self) -> None:
        blob = bytearray(self.blob)
        blob[44:48] = b"\0\0\0\0"
        expected = crc32(bytes(blob))
        if expected != self.checksum:
            _fail("E_CHECKSUM", f"CRC32 {self.checksum:#010x}, expected {expected:#010x}", 44)
        self.checksum_expected = expected

    # -- strings --------------------------------------------------------
    def _read_strings(self) -> None:
        offset, size = self._section(STRINGS, "E_STRING", required=True)
        reader = self.reader
        if size < 4:
            _fail("E_STRING", f"STRINGS section is {size} bytes, need at least 4", offset)
        count = reader.u32(offset)
        if count == 0:
            _fail("E_STRING", "string table must contain at least the empty string", offset)
        if count > MAX_STRING_COUNT:
            _fail("E_STRING", f"string count {count} exceeds {MAX_STRING_COUNT}", offset)
        table_size = 4 + 4 * count
        if table_size > size:
            _fail("E_TRUNCATED", f"string offset table needs {table_size} bytes, section is {size}", offset)
        data_start = offset + table_size
        data_size = size - table_size
        offsets = [reader.u32(offset + 4 + 4 * index) for index in range(count)]
        raws: list[bytes] = []
        previous = -1
        for index, string_offset in enumerate(offsets):
            if string_offset <= previous:
                _fail("E_STRING", f"string {index} offset {string_offset} is not strictly ascending", data_start + string_offset)
            if string_offset >= data_size:
                _fail("E_STRING", f"string {index} offset {string_offset} outside string data ({data_size} bytes)", data_start + string_offset)
            end = self.blob.find(b"\0", data_start + string_offset, data_start + data_size)
            if end < 0:
                _fail("E_STRING", f"string {index} is not NUL-terminated", data_start + string_offset)
            raw = self.blob[data_start + string_offset : end]
            if len(raw) > MAX_STRING_BYTES:
                _fail("E_STRING", f"string {index} is {len(raw)} bytes (limit {MAX_STRING_BYTES})", data_start + string_offset)
            raws.append(raw)
            previous = string_offset
        if raws[0] != b"":
            _fail("E_STRING", "string 0 must be the empty string", data_start)
        if raws != sorted(set(raws)):
            _fail("E_STRING", "string table is not byte-sorted and deduped", data_start)
        last = offsets[-1] + len(raws[-1]) + 1
        if last != data_size:
            _fail("E_STRING", f"{data_size - last} trailing bytes in the string table", data_start + last)
        try:
            self.strings = [raw.decode("utf-8") for raw in raws]
        except UnicodeDecodeError as exc:
            _fail("E_STRING", f"string table is not valid UTF-8: {exc}", data_start)
        self.string_index = {value: index for index, value in enumerate(self.strings)}

    # -- theme / assets / contract -------------------------------------
    def _read_theme(self) -> None:
        offset, size = self._section(THEME, "E_THEME", required=True)
        reader = self.reader
        position = offset
        color_count = reader.u32(position, "E_THEME")
        position += 4
        colors = []
        for _ in range(color_count):
            name = self._str(reader.u32(position, "E_THEME"), "E_THEME", "color name")
            rgba = reader.u32(position + 4, "E_THEME")
            colors.append({"name": name, "rgba": rgba})
            position += 8
        font_count = reader.u32(position, "E_THEME")
        position += 4
        fonts = []
        for _ in range(font_count):
            name = self._str(reader.u32(position, "E_THEME"), "E_THEME", "font name")
            file_index = reader.u32(position + 4, "E_THEME")
            file_name = None if file_index == 0 else self._str(file_index, "E_THEME", "font file")
            font_size = reader.u16(position + 8, "E_THEME")
            weight = reader.u16(position + 10, "E_THEME")
            builtin_index = reader.u32(position + 12, "E_THEME")
            builtin = None if builtin_index == 0 else self._str(builtin_index, "E_THEME", "font builtin")
            fonts.append({"name": name, "file": file_name, "size": font_size, "weight": weight, "builtin": builtin})
            position += THEME_FONT_RECORD_SIZE
        radius_count = reader.u32(position, "E_THEME")
        position += 4
        radius = []
        for _ in range(radius_count):
            name = self._str(reader.u32(position, "E_THEME"), "E_THEME", "radius name")
            radius.append({"name": name, "value": reader.i32(position + 4, "E_THEME")})
            position += 8
        space_count = reader.u32(position, "E_THEME")
        position += 4
        space = []
        for _ in range(space_count):
            name = self._str(reader.u32(position, "E_THEME"), "E_THEME", "space name")
            space.append({"name": name, "value": reader.i32(position + 4, "E_THEME")})
            position += 8
        if position != offset + size:
            _fail("E_THEME", f"THEME size {size}, parsed {position - offset}", offset)
        self.theme = {"colors": colors, "fonts": fonts, "radius": radius, "space": space}
        self.theme_font_names = {record["name"] for record in fonts}

    def _read_assets(self) -> None:
        section = self._section(ASSETS, "E_ASSET")
        if section is None:
            self.assets = []
            return
        offset, size = section
        reader = self.reader
        count = reader.u32(offset, "E_ASSET")
        expected = 4 + ASSET_RECORD_SIZE * count
        if size != expected:
            _fail("E_ASSET", f"ASSETS size {size}, expected {expected} for {count} assets", offset)
        position = offset + 4
        assets = []
        for _ in range(count):
            asset_id = self._str(reader.u32(position, "E_ASSET"), "E_ASSET", "asset id")
            kind = reader.u8(position + 4, "E_ASSET")
            if kind not in ASSET_KIND_NAMES:
                _fail("E_ASSET", f"asset {asset_id!r} has unknown kind {kind}", position + 4)
            if reader.raw(position + 5, 3, "E_ASSET") != b"\0\0\0":
                _fail("E_RESERVED", f"asset {asset_id!r} reserved bytes must be 0", position + 5)
            path_index = reader.u32(position + 8, "E_ASSET")
            origin_index = reader.u32(position + 12, "E_ASSET")
            license_index = reader.u32(position + 16, "E_ASSET")
            assets.append(
                {
                    "id": asset_id,
                    "kind": ASSET_KIND_NAMES[kind],
                    "kind_id": kind,
                    "path": None if path_index == 0 else self._str(path_index, "E_ASSET", "asset path"),
                    "origin": None if origin_index == 0 else self._str(origin_index, "E_ASSET", "asset origin"),
                    "license": None if license_index == 0 else self._str(license_index, "E_ASSET", "asset license"),
                }
            )
            position += ASSET_RECORD_SIZE
        self.assets = assets
        self.asset_ids = {asset["id"] for asset in assets}

    def _read_contract(self) -> None:
        offset, size = self._section(CONTRACT, "E_CONTRACT", required=True)
        reader = self.reader
        position = offset
        contract: dict[str, list[str]] = {}
        for group in ("subjects", "commands", "events"):
            count = reader.u32(position, "E_CONTRACT")
            position += 4
            names = []
            for _ in range(count):
                names.append(self._str(reader.u32(position, "E_CONTRACT"), "E_CONTRACT", f"{group} name"))
                position += 4
            contract[group] = names
        if position != offset + size:
            _fail("E_CONTRACT", f"CONTRACT size {size}, parsed {position - offset}", offset)
        self.contract = contract

    # -- screens / nodes -----------------------------------------------
    def _read_screens(self) -> None:
        offset, size = self._section(SCREENS, "E_SCREEN", required=True)
        reader = self.reader
        count = reader.u32(offset, "E_SCREEN")
        expected = 4 + SCREEN_RECORD_SIZE * count
        if size != expected:
            _fail("E_SCREEN", f"SCREENS size {size}, expected {expected} for {count} screens", offset)
        if count != self.screen_count:
            _fail("E_SCREEN", f"header screen_count {self.screen_count} != SCREENS count {count}", offset)
        if count == 0:
            _fail("E_SCREEN", "at least one screen is required", offset)
        position = offset + 4
        screens = []
        for _ in range(count):
            screen_id = self._str(reader.u32(position, "E_SCREEN"), "E_SCREEN", "screen id")
            root = reader.u32(position + 4, "E_SCREEN")
            flags = reader.u16(position + 8, "E_SCREEN")
            reserved = reader.u16(position + 10, "E_SCREEN")
            if flags != 0:
                _fail("E_RESERVED", f"screen {screen_id!r} flags must be 0", position + 8)
            if reserved != 0:
                _fail("E_RESERVED", f"screen {screen_id!r} reserved must be 0", position + 10)
            screens.append({"id": screen_id, "root": root, "flags": flags})
            position += SCREEN_RECORD_SIZE
        self.screens = screens

    def _read_nodes(self) -> None:
        offset, size = self._section(NODES, "E_NODE", required=True)
        if size != self.node_count * NODE_RECORD_SIZE:
            _fail("E_NODE", f"NODES size {size} != node_count {self.node_count} * {NODE_RECORD_SIZE}", offset)
        if self.node_count == 0:
            _fail("E_NODE", "no nodes in the file", offset)
        reader = self.reader
        fields = struct.Struct("<BBHIIIIhhhhHHHBBHHHHIHHIIHHII")
        if fields.size != NODE_RECORD_SIZE:
            _fail("E_NODE", "internal node record layout mismatch")
        nodes = []
        for index in range(self.node_count):
            position = offset + index * NODE_RECORD_SIZE
            (
                node_type,
                layout,
                flags,
                id_str,
                parent,
                first_child,
                next_sibling,
                x,
                y,
                w,
                h,
                gap,
                pad_row,
                pad_column,
                align_main,
                align_cross,
                pad_top,
                pad_bottom,
                pad_left,
                pad_right,
                style_off,
                style_count,
                prop_count,
                prop_off,
                bind_off,
                bind_count,
                event_count,
                event_off,
                reserved,
            ) = fields.unpack_from(self.blob, position)
            if node_type not in NODE_TYPE_NAMES:
                _fail("E_NODE", f"node {index} has unknown type {node_type}", position)
            if layout not in NODE_LAYOUT_NAMES:
                _fail("E_NODE", f"node {index} has unknown layout {layout}", position + 1)
            if flags & ~0x03:
                _fail("E_NODE", f"node {index} flags {flags:#x} use unsupported bits", position + 2)
            if align_main > 5:
                _fail("E_NODE", f"node {index} align_main {align_main} out of range", position + 34)
            if align_cross > 3:
                _fail("E_NODE", f"node {index} align_cross {align_cross} out of range", position + 35)
            if reserved != 0:
                _fail("E_RESERVED", f"node {index} reserved must be 0", position + 68)
            for relation, value in (("parent", parent), ("first_child", first_child), ("next_sibling", next_sibling)):
                if value != NONE and value >= self.node_count:
                    _fail("E_NODE", f"node {index} {relation} {value} outside node table", position)
            node = {
                "index": index,
                "id": self._str(id_str, "E_NODE", f"node {index} id"),
                "type": NODE_TYPE_NAMES[node_type],
                "type_id": node_type,
                "layout": NODE_LAYOUT_NAMES[layout],
                "layout_id": layout,
                "flags": flags,
                "parent": parent,
                "first_child": first_child,
                "next_sibling": next_sibling,
                "x": x,
                "y": y,
                "w": w,
                "h": h,
                "gap": gap,
                "pad_row": pad_row,
                "pad_column": pad_column,
                "align_main": align_main,
                "align_cross": align_cross,
                "pad_top": pad_top,
                "pad_bottom": pad_bottom,
                "pad_left": pad_left,
                "pad_right": pad_right,
                "style_off": style_off,
                "style_count": style_count,
                "prop_off": prop_off,
                "prop_count": prop_count,
                "bind_off": bind_off,
                "bind_count": bind_count,
                "event_off": event_off,
                "event_count": event_count,
                "reserved": reserved,
                "children": [],
                "props": [],
                "styles": [],
                "binds": [],
                "events": [],
            }
            if style_count:
                section = self._section(STYLES, "E_STYLE")
                if section is None or style_off + style_count * STYLE_RECORD_SIZE > section[1]:
                    _fail("E_STYLE", f"node {index} style records outside STYLES", position + 44)
                if style_off % STYLE_RECORD_SIZE:
                    _fail("E_STYLE", f"node {index} style_off {style_off} not record-aligned", position + 44)
            if prop_count:
                section = self._section(PROPS, "E_PROP")
                if section is None or prop_off + prop_count * PROP_RECORD_SIZE > section[1]:
                    _fail("E_PROP", f"node {index} prop records outside PROPS", position + 52)
                if prop_off % PROP_RECORD_SIZE:
                    _fail("E_PROP", f"node {index} prop_off {prop_off} not record-aligned", position + 52)
            if bind_count:
                section = self._section(BINDS, "E_BIND")
                if section is None or bind_off + bind_count * BIND_RECORD_SIZE > section[1]:
                    _fail("E_BIND", f"node {index} bind records outside BINDS", position + 56)
                if bind_off % BIND_RECORD_SIZE:
                    _fail("E_BIND", f"node {index} bind_off {bind_off} not record-aligned", position + 56)
            if event_count:
                section = self._section(EVENTS, "E_EVENT")
                if section is None or event_off + event_count * EVENT_RECORD_SIZE > section[1]:
                    _fail("E_EVENT", f"node {index} event records outside EVENTS", position + 64)
                if event_off % EVENT_RECORD_SIZE:
                    _fail("E_EVENT", f"node {index} event_off {event_off} not record-aligned", position + 64)
            nodes.append(node)
        self.nodes = nodes

    def _validate_tree(self) -> None:
        if not self.nodes:
            _fail("E_NODE", "empty node table")
        visited: set[int] = set()
        expected = 0
        for screen in self.screens:
            root = screen["root"]
            if root >= len(self.nodes):
                _fail("E_SCREEN", f"screen {screen['id']!r} root {root} outside node table")
            if root != expected:
                _fail("E_SCREEN", f"screen {screen['id']!r} root {root}, expected {expected} for DFS numbering")
            root_node = self.nodes[root]
            if root_node["parent"] != NONE:
                _fail("E_SCREEN", f"screen {screen['id']!r} root has parent {root_node['parent']}")
            if root_node["type"] != "obj":
                _fail("E_SCREEN", f"screen {screen['id']!r} root must be type obj")
            if root_node["layout"] != "abs":
                _fail("E_SCREEN", f"screen {screen['id']!r} root must use abs layout")
            stack: list[tuple[int, int]] = [(root, NONE)]
            while stack:
                index, parent = stack.pop()
                if index in visited:
                    _fail("E_NODE", f"node {index} is reachable twice (cycle or shared child)")
                visited.add(index)
                node = self.nodes[index]
                if index != expected:
                    _fail("E_NODE", f"node {index} visited out of DFS order, expected {expected}")
                expected += 1
                if node["parent"] != parent:
                    _fail("E_NODE", f"node {index} parent {node['parent']} != tree parent {parent}")
                siblings: list[int] = []
                child = node["first_child"]
                guard = 0
                while child != NONE:
                    if child >= len(self.nodes):
                        _fail("E_NODE", f"node {index} child {child} outside node table")
                    if child in visited:
                        _fail("E_NODE", f"node {index} child {child} already visited (cycle)")
                    siblings.append(child)
                    guard += 1
                    if guard > len(self.nodes):
                        _fail("E_NODE", f"node {index} child chain loops")
                    child = self.nodes[child]["next_sibling"]
                node["children"] = siblings
                for sibling in reversed(siblings):
                    stack.append((sibling, index))
        if expected != len(self.nodes):
            _fail("E_NODE", f"{len(self.nodes) - expected} node(s) are not reachable from any screen root")

    # -- points / values -----------------------------------------------
    def _read_points(self) -> None:
        section = self._section(POINTS, "E_POINTS")
        if section is None:
            self.points = []
            return
        offset, size = section
        self.points_section = (offset, size)
        reader = self.reader
        count = reader.u32(offset, "E_POINTS")
        expected = 4 + 4 * count
        if size != expected:
            _fail("E_POINTS", f"POINTS size {size}, expected {expected} for {count} points", offset)
        self.points = [[reader.i16(offset + 4 + 4 * index, "E_POINTS"), reader.i16(offset + 6 + 4 * index, "E_POINTS")] for index in range(count)]

    def _read_values(self) -> None:
        section = self._section(VALUES, "E_VALUES")
        if section is None:
            self.values = []
            return
        offset, size = section
        self.values_section = (offset, size)
        reader = self.reader
        count = reader.u32(offset, "E_VALUES")
        expected = 4 + 4 * count
        if size != expected:
            _fail("E_VALUES", f"VALUES size {size}, expected {expected} for {count} entries", offset)
        self.values = [self._str(reader.u32(offset + 4 + 4 * index, "E_VALUES"), "E_VALUES", "value") for index in range(count)]

    # -- props ----------------------------------------------------------
    def _read_props(self) -> None:
        section = self._section(PROPS, "E_PROP")
        base = 0 if section is None else section[0]
        for node in self.nodes:
            if not node["prop_count"]:
                continue
            position = base + node["prop_off"]
            for index in range(node["prop_count"]):
                record_position = position + index * PROP_RECORD_SIZE
                key = struct.unpack_from("<H", self.blob, record_position)[0]
                prop_type = self.blob[record_position + 2]
                reserved = self.blob[record_position + 3]
                raw_value = struct.unpack_from("<I", self.blob, record_position + 4)[0]
                raw_aux = struct.unpack_from("<I", self.blob, record_position + 8)[0]
                trailer = struct.unpack_from("<I", self.blob, record_position + 12)[0]
                if key not in PROP_SPECS:
                    _fail("E_PROP", f"node {node['index']} has unknown prop key {key}", record_position)
                name, expected_type = PROP_SPECS[key]
                if prop_type != expected_type:
                    _fail("E_PROP", f"prop {name} type {prop_type}, expected {expected_type}", record_position + 2)
                if reserved != 0:
                    _fail("E_RESERVED", f"prop {name} reserved byte must be 0", record_position + 3)
                if trailer != 0:
                    _fail("E_RESERVED", f"prop {name} reserved trailer must be 0", record_position + 12)
                record: dict[str, Any] = {
                    "key": key,
                    "key_name": name,
                    "type": prop_type,
                    "type_name": PROP_TYPE_NAMES[prop_type],
                    "value": 0,
                    "aux": 0,
                }
                if prop_type == 0:
                    record["value"] = _sw32(raw_value)
                elif prop_type == 1:
                    if name == "color":
                        record["value"] = raw_value
                        record["rgba"] = _rgba_hex(raw_value)
                    else:  # checked
                        if raw_value not in (0, 1):
                            _fail("E_PROP", f"prop checked must be 0/1, got {raw_value}", record_position + 4)
                        record["value"] = raw_value
                elif prop_type == 2:
                    record["value"] = self._str(raw_value, "E_PROP", f"prop {name} string")
                elif prop_type == 3:
                    if self.points_section is None:
                        _fail("E_PROP", "prop points references a missing POINTS section", record_position + 4)
                    if raw_value < 4 or raw_value % 4 or raw_aux == 0:
                        _fail("E_PROP", f"prop points offset/count {raw_value}/{raw_aux} invalid", record_position + 4)
                    start = (raw_value - 4) // 4
                    if start + raw_aux > len(self.points):
                        _fail("E_PROP", f"prop points {start}+{raw_aux} outside POINTS", record_position + 4)
                    record["value"] = raw_value
                    record["aux"] = raw_aux
                    record["points"] = [list(point) for point in self.points[start : start + raw_aux]]
                node["props"].append(record)

    # -- styles ---------------------------------------------------------
    def _read_styles(self) -> None:
        section = self._section(STYLES, "E_STYLE")
        base = 0 if section is None else section[0]
        for node in self.nodes:
            if not node["style_count"]:
                continue
            position = base + node["style_off"]
            for index in range(node["style_count"]):
                record_position = position + index * STYLE_RECORD_SIZE
                prop, part, state, value_type, reserved = struct.unpack_from("<HHHBB", self.blob, record_position)
                raw_value = struct.unpack_from("<I", self.blob, record_position + 8)[0]
                raw_aux = struct.unpack_from("<I", self.blob, record_position + 12)[0]
                if prop not in LV_STYLE_PROP_NAMES:
                    _fail("E_STYLE", f"node {node['index']} uses unsupported style prop {prop}", record_position)
                if part != 0 or state != 0:
                    _fail("E_STYLE", f"style {LV_STYLE_PROP_NAMES[prop]} part/state must be MAIN/DEFAULT", record_position + 2)
                if value_type not in (0, 1, 2, 3):
                    _fail("E_STYLE", f"style {LV_STYLE_PROP_NAMES[prop]} type {value_type} invalid", record_position + 6)
                if reserved != 0:
                    _fail("E_RESERVED", f"style {LV_STYLE_PROP_NAMES[prop]} reserved must be 0", record_position + 7)
                record: dict[str, Any] = {
                    "prop": prop,
                    "prop_name": LV_STYLE_PROP_NAMES[prop],
                    "part": part,
                    "state": state,
                    "type": value_type,
                    "value": 0,
                    "aux": raw_aux,
                }
                if value_type == 0:
                    record["value"] = _sw32(raw_value)
                elif value_type == 1:
                    record["value"] = raw_value
                    record["rgba"] = _rgba_hex(raw_value)
                elif value_type == 2:
                    font_name = self._str(raw_value, "E_STYLE", "style font")
                    if self.theme_font_names and font_name not in self.theme_font_names:
                        _fail("E_STYLE", f"style font {font_name!r} is not a THEME font token", record_position + 8)
                    record["value"] = font_name
                else:
                    if raw_value > 255:
                        _fail("E_STYLE", f"opacity {raw_value} outside 0..255", record_position + 8)
                    record["value"] = raw_value
                node["styles"].append(record)

    # -- binds ----------------------------------------------------------
    def _read_binds(self) -> None:
        section = self._section(BINDS, "E_BIND")
        if section is None:
            for node in self.nodes:
                if node["bind_count"]:
                    _fail("E_BIND", f"node {node['index']} has binds but no BINDS section")
            self.binds = []
            return
        base, size = section
        if size % BIND_RECORD_SIZE:
            _fail("E_BIND", f"BINDS size {size} is not a multiple of {BIND_RECORD_SIZE}", base)
        values_size = 0 if self.values_section is None else self.values_section[1]
        flat: list[dict[str, Any]] = []
        for node in self.nodes:
            if not node["bind_count"]:
                continue
            position = base + node["bind_off"]
            for index in range(node["bind_count"]):
                record_position = position + index * BIND_RECORD_SIZE
                (
                    node_index,
                    kind,
                    prop,
                    reserved,
                    target_str,
                    fmt_str,
                    values_off,
                ) = struct.unpack_from("<IHBBIII", self.blob, record_position)
                if node_index != node["index"]:
                    _fail("E_BIND", f"bind row node {node_index} != node {node['index']}", record_position)
                if kind >= len(BIND_KIND_NAMES):
                    _fail("E_BIND", f"bind kind {kind} out of range", record_position + 4)
                if prop & ~0x3F:
                    _fail("E_BIND", f"bind prop flags {prop:#x} out of range", record_position + 6)
                if reserved != 0:
                    _fail("E_RESERVED", "bind reserved byte must be 0", record_position + 7)
                target = self._str(target_str, "E_BIND", "bind target")
                fmt = self._str(fmt_str, "E_BIND", "bind fmt")
                if values_off:
                    if values_off < 4 or values_off % 4 or values_off > values_size:
                        _fail("E_BIND", f"bind values_off {values_off} outside VALUES", record_position + 16)
                record = {
                    "node": node_index,
                    "kind": kind,
                    "kind_name": BIND_KIND_NAMES[kind],
                    "prop": prop,
                    "target": target,
                    "fmt": fmt,
                    "values_off": values_off,
                    "values": [],
                }
                flat.append(record)
        offsets = sorted({record["values_off"] for record in flat if record["values_off"]})
        for record in flat:
            values_off = record["values_off"]
            if not values_off:
                continue
            next_offsets = [offset for offset in offsets if offset > values_off]
            end = next_offsets[0] if next_offsets else values_size
            if end < values_off:
                _fail("E_BIND", f"VALUES map offsets are not ascending ({values_off} then {end})")
            start_entry = (values_off - 4) // 4
            end_entry = (end - 4) // 4
            if end_entry > len(self.values):
                _fail("E_BIND", f"VALUES map ends at entry {end_entry} beyond {len(self.values)}")
            record["values"] = self.values[start_entry:end_entry]
        self.binds = flat
        for node in self.nodes:
            node["binds"] = [record for record in flat if record["node"] == node["index"]]

    # -- events / nav ---------------------------------------------------
    def _read_events(self) -> None:
        section = self._section(EVENTS, "E_EVENT")
        if section is None:
            for node in self.nodes:
                if node["event_count"]:
                    _fail("E_EVENT", f"node {node['index']} has events but no EVENTS section")
            self.events = []
            return
        base, size = section
        if size % EVENT_RECORD_SIZE:
            _fail("E_EVENT", f"EVENTS size {size} is not a multiple of {EVENT_RECORD_SIZE}", base)
        flat = []
        for node in self.nodes:
            if not node["event_count"]:
                continue
            position = base + node["event_off"]
            for index in range(node["event_count"]):
                record_position = position + index * EVENT_RECORD_SIZE
                node_index, on, kind, reserved, target_str = struct.unpack_from("<IBBHI", self.blob, record_position)
                if node_index != node["index"]:
                    _fail("E_EVENT", f"event row node {node_index} != node {node['index']}", record_position)
                if on not in EVENT_ON_NAMES:
                    _fail("E_EVENT", f"event on {on} out of range", record_position + 4)
                if kind not in EVENT_KIND_NAMES:
                    _fail("E_EVENT", f"event kind {kind} out of range", record_position + 5)
                if reserved != 0:
                    _fail("E_RESERVED", "event reserved must be 0", record_position + 6)
                record = {
                    "node": node_index,
                    "on": on,
                    "on_name": EVENT_ON_NAMES[on],
                    "kind": kind,
                    "kind_name": EVENT_KIND_NAMES[kind],
                    "target": self._str(target_str, "E_EVENT", "event target"),
                }
                flat.append(record)
        self.events = flat
        for node in self.nodes:
            node["events"] = [record for record in flat if record["node"] == node["index"]]

    def _read_nav(self) -> None:
        section = self._section(NAV, "E_NAV")
        if section is None:
            self.nav = []
            return
        offset, size = section
        reader = self.reader
        count = reader.u32(offset, "E_NAV")
        expected = 4 + 8 * count
        if size != expected:
            _fail("E_NAV", f"NAV size {size}, expected {expected} for {count} edges", offset)
        nav = []
        for index in range(count):
            position = offset + 4 + 8 * index
            nav.append(
                {
                    "cmd": self._str(reader.u32(position, "E_NAV"), "E_NAV", "nav cmd"),
                    "screen": self._str(reader.u32(position + 4, "E_NAV"), "E_NAV", "nav screen"),
                }
            )
        self.nav = nav

    # -- dump -----------------------------------------------------------
    def _dump(self) -> dict[str, Any]:
        return {
            "header": {
                "magic": MAGIC.decode("latin-1"),
                "version": self.version,
                "header_size": self.header_size,
                "lvgl": list(self.lvgl),
                "flags": self.flags,
                "file_size": self.file_size,
                "section_count": self.section_count,
                "section_table_offset": self.section_table_offset,
                "string_table_offset": self.string_table_offset,
                "string_table_size": self.string_table_size,
                "node_count": self.node_count,
                "screen_count": self.screen_count,
                "checksum": self.checksum,
            },
            "sections": self.section_entries,
            "strings": self.strings,
            "theme": self.theme,
            "assets": self.assets,
            "contract": self.contract,
            "screens": self.screens,
            "nodes": self.nodes,
            "binds": self.binds,
            "events": self.events,
            "nav": self.nav,
            "points": self.points,
            "values": self.values,
            "sha256": sha256(self.blob),
        }


def _rgba_hex(value: int) -> str:
    return f"#{value:08X}"


def decode(blob: Any, *, format_version: int = FORMAT_VERSION, lvgl_version: tuple[int, ...] = LVGL_VERSION) -> dict[str, Any]:
    """Strictly parse and validate a UI-BIN v1 blob; returns a decoded dump."""
    decoder = _Decoder(blob, format_version=format_version, lvgl_version=lvgl_version)
    return decoder.run()


def dump(blob: Any, **kwargs: Any) -> dict[str, Any]:
    """Alias for :func:`decode` (reference parser used by tests/tools)."""
    return decode(blob, **kwargs)


def format_dump(blob: Any) -> str:
    """Render :func:`decode` as a compact human-readable report."""
    result = decode(blob)
    header = result["header"]
    lines = [
        f"AIUI-UI-BIN v{header['version']} LVGL {'.'.join(str(part) for part in header['lvgl'])} "
        f"size={header['file_size']} sha256={result['sha256']}",
        "sections: " + ", ".join(f"{section['name']}@{section['offset']:#x}({section['size']})" for section in result["sections"]),
        f"strings ({len(result['strings'])}): " + " ".join(repr(value) for value in result["strings"]),
        f"theme: colors={len(result['theme']['colors'])} fonts={len(result['theme']['fonts'])} "
        f"radius={len(result['theme']['radius'])} space={len(result['theme']['space'])}",
        "contract: subjects=" + repr(result["contract"]["subjects"]) + " commands=" + repr(result["contract"]["commands"])
        + " events=" + repr(result["contract"]["events"]),
    ]
    for index, screen in enumerate(result["screens"]):
        lines.append(f"screen[{index}] id={screen['id']!r} root={screen['root']} flags={screen['flags']}")
    for node in result["nodes"]:
        lines.append(
            f"node[{node['index']}] id={node['id']!r} type={node['type']} layout={node['layout']} "
            f"parent={node['parent']} children={node['children']} "
            f"x/y/w/h={node['x']}/{node['y']}/{node['w']}/{node['h']} "
            f"styles={len(node['styles'])} props={len(node['props'])} binds={len(node['binds'])} events={len(node['events'])}"
        )
        for record in node["props"]:
            lines.append(f"    prop {record['key_name']}={record['value']!r} aux={record['aux']}")
        for record in node["styles"]:
            lines.append(f"    style {record['prop_name']}={record['value']!r}")
        for record in node["binds"]:
            lines.append(f"    bind {record['kind_name']} target={record['target']!r} fmt={record['fmt']!r} values={record['values']}")
        for record in node["events"]:
            lines.append(f"    event on={record['on_name']} {record['kind_name']}={record['target']!r}")
    lines.append(f"nav: {result['nav']}")
    lines.append(f"points: {result['points']}")
    lines.append(f"values: {result['values']}")
    return "\n".join(lines)
