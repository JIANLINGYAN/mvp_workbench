#!/usr/bin/env python3
"""Author the NADIR-9 MINI design file (.eez-project).

Why this exists
---------------
The MCP bridge can READ a design and TUNE the widgets that already exist
(``set_widget_props``), but it cannot CREATE a page or a widget. Authoring
the 9 pages of this menu by hand in EEZ's internal JSON is not something an
agent should do, so this script generates the design file and the MCP bridge
then does the rest (export -> IR -> commands / fields / navigation / menus).

The layout follows the NADIR-9 MINI mock-up (160x128 LCD):
  status bar   top 0, height 16
  breadcrumb   left 8, top 17, height 14, bold
  list         left 4, top 34, 150 x 92, row height 22, 4 visible rows
  focus frame  2 px border in #add1ec around the focused row

Usage:
    python scripts/nadir9_design.py [out.eez-project]
"""

from __future__ import annotations

import base64
import json
import math
import struct
import sys
import uuid
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lv_text_width import font as lv_font  # noqa: E402

# Ship the design next to the IR so the whole demo is self-contained and can
# be opened directly with EEZ Studio on any machine (no absolute paths).
DEFAULT_OUT = (Path(__file__).resolve().parents[1]
               / "projects" / "nadir9_mini" / "nadir9_mini.eez-project")
DEFAULT_MENU_OUT = Path(__file__).resolve().parent / "nadir9_menu_specs.json"

# ---------------------------------------------------------------- colours --
LCD_BG = "#202830"
FG = "#ffffff"
HI = "#add1ec"
SB_TEXT = "#d5d5d5"
BT_BLUE = "#2196f3"
DIM_BG = "#151a1f"          # rgba(0,0,0,.35) over the LCD background
LOCK_BG = "#171a1e"
POPUP_BG = "#202830"

# --------------------------------------------------------------- geometry --
# The mock-up lays a row out like this (CSS):
#   .row   { left:4px; width:142px }        -> absolute 8 .. 150
#   .lbl   { flex:1 1 auto }                -> takes what is left
#   .val   { flex:0 0 auto; padding:0 4px } -> the text ends 4 px before 150
# LVGL has no flexbox, so the widths are computed here from the real font
# metrics (scripts/lv_text_width.py) instead of being guessed.
ROW_H = 22
VIS_ROWS = 4
ROW_X = 8                   # row text, left
ROW_Y0 = 36                 # row 0, top (list is at 34, first row +2)
ROW_W = 142                 # row width (8 .. 150)
VALUE_RIGHT = 146           # right edge of the value text (150 - 4 px)
VALUE_GAP = 4               # gap between the label and the value text
# The mock-up draws the rows in Titillium Web 14, which is about 18% narrower
# than Montserrat at the same nominal size (Montserrat is a wide grotesque).
# At Montserrat 14 five entries of this menu do not fit into the 142 px row
# and get cut ("Energy Management" alone needs 154 px), so the rows use
# Montserrat 12 - the same optical size as the mock-up.  Set this to
# "MONTSERRAT_14" to get the mock-up's nominal size instead; the focused row
# then scrolls instead of showing the whole text.
ROW_FONT = "MONTSERRAT_12"
FRAME_X = 6
FRAME_Y0 = 34
FRAME_W = 146
FRAME_H = 26
CRUMB_X, CRUMB_Y, CRUMB_W, CRUMB_H = 8, 17, 148, 14


def uid() -> str:
    return str(uuid.uuid4())


# ------------------------------------------------------------- PNG output --
def _png(width: int, height: int, rows: list[bytes]) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    raw = b"".join(b"\x00" + row for row in rows)
    header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def _render(width: int, height: int, shapes, ss: int = 4) -> list[bytes]:
    """Rasterise shapes (colour, inside(x, y)) with 4x4 supersampling."""
    rows: list[bytes] = []
    for y in range(height):
        row = bytearray()
        for x in range(width):
            r = g = b = a = 0.0
            for sy in range(ss):
                for sx in range(ss):
                    px = x + (sx + 0.5) / ss
                    py = y + (sy + 0.5) / ss
                    colour = None
                    for col, inside in shapes:
                        if inside(px, py):
                            colour = col
                    if colour is None:
                        continue
                    r += colour[0]
                    g += colour[1]
                    b += colour[2]
                    a += 1.0
            total = ss * ss
            if a == 0:
                row += bytes((0, 0, 0, 0))
            else:
                row += bytes((round(r / a), round(g / a), round(b / a),
                              round(a / total * 255)))
        rows.append(bytes(row))
    return rows


def _hex_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


def _seg_dist(px, py, x0, y0, x1, y1) -> float:
    dx, dy = x1 - x0, y1 - y0
    if dx == 0 and dy == 0:
        return math.hypot(px - x0, py - y0)
    t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (x0 + t * dx), py - (y0 + t * dy))


def _poly_dist(px, py, points) -> float:
    best = 1e9
    for i in range(len(points) - 1):
        best = min(best, _seg_dist(px, py, *points[i], *points[i + 1]))
    return best


def _quad(p0, p1, p2, steps: int = 18):
    points = []
    for i in range(steps + 1):
        t = i / steps
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1]
        points.append((x, y))
    return points


def _rounded_rect(x, y, w, h, r) -> bool:
    def inside(px, py) -> bool:
        if not (x <= px <= x + w and y <= py <= y + h):
            return False
        for cx, cy in ((x + r, y + r), (x + w - r, y + r),
                       (x + r, y + h - r), (x + w - r, y + h - r)):
            if ((px < x + r or px > x + w - r)
                    and (py < y + r or py > y + h - r)
                    and math.hypot(px - cx, py - cy) <= r):
                return True
        return True
    return inside


def _circle(cx, cy, r) -> bool:
    return lambda px, py: math.hypot(px - cx, py - cy) <= r


def _icon_wifi() -> bytes:
    colour = _hex_rgb(SB_TEXT)
    arc1 = _quad((2.55, 5.25), (4.5, 3.4), (6.45, 5.25))
    arc2 = _quad((1.15, 3.55), (4.5, 0.5), (7.85, 3.55))
    shapes = [
        (colour, lambda px, py: _poly_dist(px, py, arc1) <= 0.475),
        (colour, lambda px, py: _poly_dist(px, py, arc2) <= 0.475),
        (colour, _circle(4.5, 7.1, 0.95)),
    ]
    return _png(9, 9, _render(9, 9, shapes))


def _icon_bt() -> bytes:
    colour = _hex_rgb(BT_BLUE)
    lines = [
        [(3, 1), (6.2, 3.1), (1.6, 6.6)],
        [(3, 8), (6.2, 5.9), (1.6, 2.4)],
        [(3, 1), (3, 8)],
    ]
    shapes = [(colour, lambda px, py: any(
        _poly_dist(px, py, pts) <= 0.45 for pts in lines))]
    return _png(8, 9, _render(8, 9, shapes))


def _icon_volume() -> bytes:
    colour = _hex_rgb(SB_TEXT)
    speaker = [(0.9, 3.3), (2.7, 3.3), (4.6, 1.4), (4.6, 7.6), (2.7, 5.7), (0.9, 5.7)]
    wave = _quad((5.9, 2.9), (7.2, 4.5), (5.9, 6.1))

    def in_poly(px, py) -> bool:
        inside = False
        j = len(speaker) - 1
        for i in range(len(speaker)):
            xi, yi = speaker[i]
            xj, yj = speaker[j]
            if (yi > py) != (yj > py):
                if px < (xj - xi) * (py - yi) / (yj - yi) + xi:
                    inside = not inside
            j = i
        return inside

    shapes = [
        (colour, in_poly),
        (colour, lambda px, py: _poly_dist(px, py, wave) <= 0.45),
    ]
    return _png(9, 9, _render(9, 9, shapes))


def _icon_battery() -> bytes:
    colour = _hex_rgb(SB_TEXT)
    outer = _rounded_rect(0.5, 0.5, 13, 9, 1.2)
    inner = _rounded_rect(1.5, 1.5, 11, 7, 0.2)
    fill = _rounded_rect(1.6, 1.6, 9.4, 6.8, 0.0)
    tip = _rounded_rect(14.4, 3, 1.4, 4, 0.4)
    shapes = [
        (colour, lambda px, py: outer(px, py) and not inner(px, py)),
        (colour, fill),
        (colour, tip),
    ]
    return _png(16, 10, _render(16, 10, shapes))


def _icon_lock() -> bytes:
    body = _hex_rgb("#e6e9ea")
    hole = _hex_rgb(LOCK_BG)
    shackle = _quad((22, 22), (32, 8), (42, 22))
    shapes = [
        (body, lambda px, py: _poly_dist(px, py, shackle) <= 2.5
         or (22 - 2.5 <= px <= 22 + 2.5 and 20 <= py <= 28)
         or (42 - 2.5 <= px <= 42 + 2.5 and 20 <= py <= 28)),
        (body, _rounded_rect(14, 28, 36, 30, 5)),
        (hole, _rounded_rect(29, 38, 6, 12, 3)),
    ]
    return _png(64, 64, _render(64, 64, shapes, ss=3))


BITMAPS = {
    "icon_wifi": _icon_wifi,
    "icon_bt": _icon_bt,
    "icon_volume": _icon_volume,
    "icon_battery": _icon_battery,
    "icon_lock": _icon_lock,
}


# ------------------------------------------------------------ EEZ helpers --
# EEZ Studio registers the basic lv_obj container as "LVGLContainerWidget".
# There is no "LVGLObjectWidget" class: a design using it renders as a
# checkerboard with "LVGLObjectWidget NOT FOUND" in the editor.
_EEZ_TYPE_ALIASES = {"Object": "Container"}


def style_node(props: dict) -> dict:
    return {"objID": uid(), "definition": {"MAIN": {"DEFAULT": dict(props)}}}


def widget(kind: str, name: str, x: int, y: int, w: int, h: int, *,
           text: str | None = None, styles: dict | None = None,
           image: str | None = None, long_mode: str | None = None) -> dict:
    node: dict = {
        "objID": uid(),
        "type": f"LVGL{_EEZ_TYPE_ALIASES.get(kind, kind)}Widget",
        "left": x,
        "top": y,
        "width": w,
        "height": h,
        "customInputs": [],
        "customOutputs": [],
        "style": {"objID": uid(), "useStyle": "default",
                  "conditionalStyles": [], "childStyles": []},
        "timeline": [],
        "eventHandlers": [],
        "leftUnit": "px",
        "topUnit": "px",
        "widthUnit": "px",
        "heightUnit": "px",
        "widgetFlags": "CLICKABLE|PRESS_LOCK|CLICK_FOCUSABLE|GESTURE_BUBBLE|SNAPPABLE",
        "hiddenFlagType": "literal",
        "clickableFlagType": "literal",
        "checkedStateType": "literal",
        "disabledStateType": "literal",
        "states": "",
        "name": name,
        "groupIndex": 0,
        "recolor": False,
        "useStaticText": False,
        "children": [],
    }
    if kind == "Label":
        node["textType"] = "literal"
        node["longMode"] = long_mode or "WRAP"
        if text is not None:
            node["text"] = text
    if kind == "Image":
        if image:
            node["image"] = image
        node["imageAlwaysOnTop"] = False
        node["imageFill"] = False
    if styles:
        node["localStyles"] = style_node(styles)
    return node


def label_styles(font: str, colour: str = FG, align: str | None = None) -> dict:
    props = {"text_font": font, "text_color": colour}
    if align:
        props["text_align"] = align
    return props


# --------------------------------------------------------------- the menu --
# kind: "nav" (push opens a sub screen), "toggle" (ON/OFF), "value" (number)
def item(label: str, right: str = "", go: str = "", kind: str = "plain", *,
         field: str = "", init=None, fmt: str = "", pfmt: str = "", values=None,
         vmin: int = 0, vmax: int = 0, step: int = 1,
         scale=None, offset=None) -> dict:
    out = {"label": label, "right": right, "go": go, "kind": kind,
           "field": field, "init": init, "fmt": fmt, "pfmt": pfmt,
           "values": values,
           "min": vmin, "max": vmax, "step": step,
           "scale": scale, "offset": offset}
    return out


#: The navigation command a "nav" row dispatches (IR command ids).
NAV_COMMAND = {
    "input": "GO_INPUT",
    "mixout": "GO_MIXOUT",
    "settings": "GO_SETTINGS",
    "inputch12": "GO_INPUTCH12",
    "nfc": "GO_NFC",
    "energy": "GO_ENERGY",
    "popup_reset": "GO_POPUP_RESET",
}


def _fmt_num(value: int, entry: dict) -> str:
    """Render a numeric field the way the generator will render it."""
    scale = entry["scale"] if entry["scale"] is not None else 1
    offset = entry["offset"] if entry["offset"] is not None else 0
    shown = value * scale + offset
    if entry["pfmt"] and shown > 0:
        return entry["pfmt"] % shown
    return entry["fmt"] % shown


def value_candidates(entry: dict) -> list[str]:
    """Every text the row's value column can show.

    The column is sized for the widest of them so the layout does not
    jitter when the value changes (the mock-up re-flows the flexbox, a
    real device must not move the text around).
    """
    kind = entry["kind"]
    if kind == "toggle":
        return ["ON", "OFF"]
    if kind == "value":
        if entry["values"]:
            return list(entry["values"])
        if entry["fmt"]:
            return [_fmt_num(entry["min"], entry), _fmt_num(entry["max"], entry)]
    if entry["right"]:
        return [entry["right"]]
    return []


def value_width(entry: dict) -> int:
    """Width of the value column of a row, in real LVGL font pixels."""
    candidates = value_candidates(entry)
    if not candidates:
        return 0
    f = lv_font(int(ROW_FONT.rsplit("_", 1)[1]))
    return max(f.width(text) for text in candidates)


PAGES: list[dict] = [
    {
        "name": "mainmenu",
        "crumb": ["Main Menu"],
        "items": [
            item("Input", ">", go="input", kind="nav"),
            item("Ducking", ">"),
            item("Output", ">"),
            item("Limiter", ">"),
            item("Mixout", ">", go="mixout", kind="nav"),
            item("FX", ">"),
            item("Settings", ">", go="settings", kind="nav"),
        ],
    },
    {
        "name": "input",
        "crumb": ["Main Menu", "Input"],
        "items": [
            item("Channel 1", ">", go="inputch12", kind="nav"),
            item("Channel 2", ">", go="inputch12", kind="nav"),
            item("Channel 3", ">"),
            item("Wireless 1", ">"),
            item("Wireless 2", ">"),
            item("AUX/BT/USB", ">"),
        ],
    },
    {
        "name": "inputch12",
        "crumb": ["Input", "Channel 1"],
        "items": [
            item("Gain", kind="value", field="gain", init=0, fmt="%d dB",
                 pfmt="%+d dB", vmin=-20, vmax=30, step=1),
            item("Level", kind="value", field="level", init=0, fmt="%d dB",
                 pfmt="%+d dB", vmin=-30, vmax=10, step=1),
            item("Phantom Power", kind="toggle", field="phantom", init=False),
            item("HiZ"),
            item("EQ", ">"),
            item("FX", ">"),
            item("Gate", ">"),
            item("Compressor", ">"),
        ],
    },
    {
        "name": "mixout",
        "crumb": ["Main Menu", "Mixout"],
        "items": [
            item("Mixout", kind="toggle", field="mixon", init=False),
            item("Pre/Post", kind="value", field="prepost", init=0,
                 values=["Pre", "Post"], vmin=0, vmax=1, step=1),
            item("Presets", kind="value", field="preset", init=0,
                 values=["Custom", "Full Range", "Sub"], vmin=0, vmax=2, step=1),
            item("HPF", kind="value", field="hpf", init=0, fmt="%d Hz",
                 vmin=0, vmax=60, step=1, scale=10, offset=20),
            item("LPF", kind="value", field="lpf", init=60, fmt="%d Hz",
                 vmin=0, vmax=60, step=1, scale=10, offset=20),
            item("Delay Speaker", kind="value", field="delay_speaker", init=0,
                 fmt="%d ms", vmin=0, vmax=200, step=1),
            item("Delay Mixout", kind="value", field="delay_mixout", init=0,
                 fmt="%d ms", vmin=0, vmax=200, step=1),
            item("Mixout Level", kind="value", field="mixout_level", init=0,
                 fmt="%d dB", pfmt="%+d dB", vmin=-40, vmax=10, step=1),
        ],
    },
    {
        "name": "settings",
        "crumb": ["Main Menu", "Settings"],
        "items": [
            item("BT Audio Pairing"),
            item("BT Control Pairing"),
            item("TWS Pairing"),
            item("Run Roadie"),
            item("Wireless Devices"),
            item("NFC", ">", go="nfc", kind="nav"),
            item("Energy Management", ">", go="energy", kind="nav"),
            item("Screen Settings", ">"),
            item("Playback Source", ">"),
            item("USB Charging", kind="toggle", field="usb_charging", init=True),
            item("Front LED", kind="toggle", field="front_led", init=True),
            item("Firmware version", right="1.2.3"),
            item("Wireless RX version", right="2.04"),
            item("Factory Reset", go="popup_reset", kind="nav"),
        ],
    },
    {
        "name": "energy",
        "crumb": ["Settings", "Energy Management"],
        "items": [
            item("ECO mode", kind="toggle", field="eco_mode", init=False),
            item("Sleep", kind="toggle", field="sleep", init=True),
            item("Sleep time", kind="value", field="sleep_time", init=2,
                 values=["2 min", "5 min", "10 min", "15 min", "20 min",
                         "30 min", "60 min"], vmin=0, vmax=6, step=1),
            item("Battery health", right="98 %"),
            item("Time to empty", right="6h 42m"),
        ],
    },
    {
        "name": "nfc",
        "crumb": ["Settings", "NFC"],
        "items": [
            item("NFC", kind="toggle", field="nfc", init=True),
            item("Pair BT Audio", kind="toggle", field="pair_bt_audio", init=True),
            item("Pair BT Control", kind="toggle", field="pair_bt_control",
                 init=False),
        ],
    },
]


def status_bar() -> list[dict]:
    return [
        widget("Image", "sb_wifi", 1, 3, 9, 9, image="icon_wifi"),
        widget("Label", "sb_wifi_num", 11, 1, 12, 12, text="1",
               styles=label_styles("MONTSERRAT_8", SB_TEXT)),
        widget("Image", "sb_volume", 65, 3, 9, 9, image="icon_volume"),
        widget("Label", "sb_volume_num", 75, 1, 20, 12, text="12",
               styles=label_styles("MONTSERRAT_10", SB_TEXT)),
        widget("Image", "sb_bt", 104, 3, 8, 9, image="icon_bt"),
        widget("Image", "sb_battery", 115, 3, 16, 10, image="icon_battery"),
        widget("Label", "sb_battery_pct", 132, 1, 26, 12, text="85%",
               styles=label_styles("MONTSERRAT_10", SB_TEXT)),
    ]


def list_page(page: dict) -> list[dict]:
    children = status_bar()
    crumb = " › ".join(page["crumb"]) if len(page["crumb"]) > 1 else page["crumb"][0]
    crumb = crumb.replace("›", ">")
    children.append(widget("Label", "crumb", CRUMB_X, CRUMB_Y, CRUMB_W, CRUMB_H,
                           text=crumb,
                           styles=label_styles("MONTSERRAT_12", FG)))
    for index, entry in enumerate(page["items"]):
        top = ROW_Y0 + index * ROW_H
        vw = value_width(entry)
        # the label takes what the value column does not use (CSS flex)
        label_w = max(20, ROW_W - vw - VALUE_GAP)
        children.append(widget(
            "Label", f"row_{index}", ROW_X, top + 2, label_w, ROW_H,
            text=entry["label"],
            styles=label_styles(ROW_FONT, FG), long_mode="CLIP"))
        if vw <= 0:
            # ".row .val:empty{display:none}" - a row without a value has
            # no value widget at all.
            continue
        right = entry.get("right", "")
        if entry["kind"] == "toggle":
            right = "ON" if entry["init"] else "OFF"
        elif entry["kind"] == "value":
            right = ""
        children.append(widget(
            "Label", f"val_{index}", VALUE_RIGHT - vw, top + 2, vw, ROW_H,
            text=right, styles=label_styles(ROW_FONT, FG, "RIGHT"),
            long_mode="CLIP"))
    # the focus frame is the last widget so it is drawn on top of the rows
    children.append(widget("Object", "focus_frame", FRAME_X, FRAME_Y0, FRAME_W,
                           FRAME_H, styles={
                               "bg_opa": "LV_OPA_TRANSP",
                               "border_width": 2,
                               "border_color": HI,
                               "radius": 0,
                           }))
    return children


def popup_page() -> list[dict]:
    children = status_bar()
    children.append(widget("Object", "popup_dim", 0, 0, 160, 128,
                           styles={"bg_color": DIM_BG, "bg_opa": "LV_OPA_COVER",
                                   "border_width": 0}))
    children.append(widget("Object", "popup_box", 12, 12, 136, 104,
                           styles={"bg_color": POPUP_BG,
                                   "bg_opa": "LV_OPA_COVER",
                                   "border_width": 2,
                                   "border_color": FG,
                                   "radius": 0}))
    # The mock-up breaks the title after "reset the". Montserrat needs more
    # room than the mock-up's Titillium Web, so the title is one step down
    # in size - the wording stays the same, the second line wraps once more.
    children.append(widget("Label", "popup_title", 14, 44, 132, 40,
                           text="Do you want to reset the\n"
                                "device to factory settings?",
                           styles=label_styles("MONTSERRAT_10", FG, "CENTER")))
    for name, caption, x, w in (("popup_yes", "Reset", 12, 68),
                                ("popup_no", "Cancel", 80, 64)):
        children.append(widget("Object", name, x, 95, w, 21,
                               styles={"bg_color": POPUP_BG,
                                       "bg_opa": "LV_OPA_COVER",
                                       "border_width": 2,
                                       "border_color": FG,
                                       "radius": 0}))
        children.append(widget("Label", f"{name}_label", x, 95, w, 21,
                               text=caption,
                               styles=label_styles("MONTSERRAT_12", FG, "CENTER")))
    return children


def lock_page() -> list[dict]:
    # the mock-up uses 16 px here; Montserrat 16 keeps "1st and 3rd knobs"
    # at 132 px, so it still fits into the 154 px text column.
    return [
        widget("Image", "lock_icon", 48, 4, 64, 64, image="icon_lock"),
        widget("Label", "lock_text", 3, 69, 154, 48,
               text="To unlock, press\n1st and 3rd knobs\nfor 3 seconds.",
               styles=label_styles("MONTSERRAT_16", FG, "CENTER")),
    ]


def menu_spec(page: dict) -> dict:
    """The IR menu spec of a screen (architecture, not design).

    It is pushed into the IR through the MCP tool ``set_screen_menu``:
    which widget is which row, which row shows a value and what PUSH does
    on it.  The design file only knows about pixels.
    """
    items = []
    for index, entry in enumerate(page["items"]):
        spec = {"label": f"row_{index}"}
        if value_width(entry) > 0:
            spec["value"] = f"val_{index}"
        kind = entry["kind"]
        if kind == "nav":
            spec["kind"] = "nav"
            spec["command"] = NAV_COMMAND[entry["go"]]
        elif kind == "toggle":
            spec["kind"] = "toggle"
            spec["field"] = entry["field"]
        elif kind == "value":
            spec["kind"] = "value"
            spec["field"] = entry["field"]
            spec["min"] = entry["min"]
            spec["max"] = entry["max"]
            spec["step"] = entry["step"]
        items.append(spec)
    return {
        "focus_field": f"focus_{page['name']}",
        "scroll_field": f"scroll_{page['name']}",
        "adjust_field": "adjusting",
        "frame_widget": "focus_frame",
        "x": 4,
        "y": 34,
        "row_height": ROW_H,
        "visible_rows": VIS_ROWS,
        "items": items,
    }


def menu_specs() -> dict:
    return {page["name"]: menu_spec(page) for page in PAGES}


def build() -> dict:
    pages = []
    for page in PAGES:
        pages.append({
            "objID": uid(),
            "name": page["name"],
            "type": "LVGLScreen",
            "left": 0,
            "top": 0,
            "width": 160,
            "height": 128,
            "customInputs": [],
            "customOutputs": [],
            "components": [{
                "objID": uid(),
                "type": "LVGLScreenWidget",
                "left": 0,
                "top": 0,
                "width": 160,
                "height": 128,
                "customInputs": [],
                "customOutputs": [],
                "style": {"objID": uid(), "useStyle": "default",
                          "conditionalStyles": [], "childStyles": []},
                "timeline": [],
                "eventHandlers": [],
                "leftUnit": "px",
                "topUnit": "px",
                "widthUnit": "px",
                "heightUnit": "px",
                "widgetFlags": "CLICKABLE|PRESS_LOCK|CLICK_FOCUSABLE|GESTURE_BUBBLE|SNAPPABLE",
                "hiddenFlagType": "literal",
                "clickableFlagType": "literal",
                "checkedStateType": "literal",
                "disabledStateType": "literal",
                "states": "",
                "localStyles": style_node({"bg_color": LCD_BG,
                                           "bg_opa": "LV_OPA_COVER"}),
                "groupIndex": 0,
                "children": list_page(page),
            }],
            "connectionLines": [],
            "localVariables": [],
            "componentGroups": [],
            "userProperties": [],
            "createAtStart": True,
            "deleteOnScreenUnload": False,
            "isUsedAsUserWidget": False,
        })

    popup = json.loads(json.dumps(pages[0]))
    popup["objID"] = uid()
    popup["name"] = "popup_reset"
    popup["components"][0]["objID"] = uid()
    popup["components"][0]["children"] = popup_page()
    pages.append(popup)

    lock = json.loads(json.dumps(pages[0]))
    lock["objID"] = uid()
    lock["name"] = "lock"
    lock["components"][0]["objID"] = uid()
    lock["components"][0]["localStyles"] = style_node({"bg_color": LOCK_BG,
                                                       "bg_opa": "LV_OPA_COVER"})
    lock["components"][0]["children"] = lock_page()
    pages.append(lock)

    bitmaps = []
    for name, maker in BITMAPS.items():
        bitmaps.append({
            "objID": uid(),
            "name": name,
            "image": "data:image/png;base64,"
                     + base64.b64encode(maker()).decode("ascii"),
            "bpp": 32,
            "alwaysBuild": False,
            "lvglBinaryOutputFormat": 3,
            "lvglDither": False,
        })

    return {
        "objID": uid(),
        "userPages": pages,
        "userWidgets": [],
        "actions": [],
        "variables": {"objID": uid(), "globalVariables": [], "structures": [],
                      "enums": []},
        "bitmaps": bitmaps,
        "fonts": [],
        "colors": [],
        "themes": [],
        "themesVersion": 35,
        "lvglGroups": {"objID": uid(), "lvglGroups": []},
        "lvglStyles": {"objID": uid(), "styles": [], "defaultStyles": {}},
        "readme": {"objID": uid(), "text": "NADIR-9 MINI 160x128 menu"},
        "settings": {
            "objID": uid(),
            "general": {
                "objID": uid(),
                "projectVersion": "v3",
                "projectType": "lvgl",
                # EEZ Studio renders pages with the WASM runtime matching this
                # version. The v8 runtime is the studio default and the one
                # verified to render this design. The C engine is LVGL 9.3.0,
                # but that is a separate pipeline: codegen reads project.json
                # (the IR), never this design file.
                "lvglVersion": "8.4.0",
                "extensions": [],
                "imports": [],
                "flowSupport": True,
                "displayWidth": 160,
                "displayHeight": 128,
                "displayBorderRadius": 0,
                "colorBpp": "32",
                # settings.general.bitmapColorFormat is a byte-order enum
                # ("RGB" | "BGR"), NOT an LVGL pixel format such as ARGB8888.
                "bitmapColorFormat": "BGR",
                "description": "NADIR-9 MINI 160x128 embedded menu",
            },
            "build": {
                "objID": uid(),
                "fileSystemPath": "",
                "imageExportMode": "carray",
                "fontExportMode": "source",
                "separateFolderForImagesAndFonts": False,
            },
            "shortcuts": {"objID": uid(), "shortcuts": []},
        },
    }


def main(argv: list[str]) -> int:
    out = Path(argv[1]) if len(argv) > 1 else DEFAULT_OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(build(), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    menu_out = Path(argv[2]) if len(argv) > 2 else DEFAULT_MENU_OUT
    menu_out.write_text(json.dumps(menu_specs(), indent=2) + "\n",
                        encoding="utf-8")
    print(f"wrote {menu_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
