"""Generate the pixel-parity layout patch for TymphanyPA.

Reads the probed reference spec (page titles + rows) and the IR (widget ids),
then emits one layout document that turns the existing 160x140 design into the
reference's 160x128 LCD:

* display and every screen become 160x128 (the hint line under the LCD is not
  part of the LCD in the reference, so it is deleted separately),
* nav bar: super at (8,20), a "闂? then sub right after its measured width
  (LVGL Montserrat metrics, not a guess),
* list rows: text at x=10, value column right-aligned to x=147, symbol rows get
  the LVGL right-chevron glyph, disabled rows turn #585858,
* the two arc pages get the reference's arc (76x76 at (41,47), 4 px, black
  track, green progress) plus the 7 px knob dot,
* lock page gets the 64x64 padlock and its three text lines at y=69/85/101,
* soundcheck/summary get the reference's font sizes and split value column,
* knobSnake gets the reference's "ready" splash and HUD.

Outputs (relative to projects/TymphanyPA/mcp-steps/):
  _layout-patch.xml     the document for apply_layout_xml (patch mode)
  _bitmaps.json         create_bitmap steps (run first)
  _hints-delete.json    delete_widget steps for the hint strip
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT))
import tymphany_metrics as metrics  # noqa: E402

PROJ = ROOT / "projects" / "TymphanyPA"
STEPS = PROJ / "mcp-steps"
PROJECT = PROJ / "TymphanyPA.eez-project"

ARROW = "\uf054"      # LVGL symbol RIGHT (FontAwesome chevron) in Montserrat
W = 160
H = 128
BG = "#202830"
ACCENT = "#ADD1EC"
GREEN = "#66D575"
DIMTXT = "#d5d5d5"
DISABLED = "#585858"

# The reference draws every string in Titillium Web 600 (converted by
# tools/tymphany-fonts.py); only the row/nav "闂? fall back to a symbol font.
F_NAV = "TITILLIUM_12"
F_ROW = "TITILLIUM_14"
F_ARC = "TITILLIUM_16"
F_SMALL = "TITILLIUM_10"
F_DB = "TITILLIUM_24"
F_SUB = "TITILLIUM_14"
F_SYM = "MONTSERRAT_14"


def width(text: str, size: int) -> int:
    """Exact LVGL label width of the converted Titillium font."""
    if not text:
        return 0
    return metrics.font(size).width(text)


# The row "闁? is drawn with LFGL's FontAwesome chevron (U+F054) because neither
# embedded TTF carries U+25B8; 9 px is its advance in montserrat_14 (8 px at 12).
ARROW14 = 9
ARROW12 = 8


def esc(value: str) -> str:
    return str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


NAV_Y = 19  # reference ink top is 21; LVGL's line box starts 2 px above it


def label(wid, x, y, w, h, text=None, font=F_ROW, color="#ffffff",
          align="LEFT", bg=None, style_extra=None, long_mode="CLIP", extra=False):
    attrs = [
        f'id="{wid}"',
        f'x="{round(x)}"',
        f'y="{round(y)}"',
        f'w="{max(1, round(w))}"',
        f'h="{max(1, round(h))}"',
    ]
    if text is not None:
        attrs.append(f'text="{esc(text)}"')
    if long_mode:
        attrs.append(f'long_mode="{long_mode}"')
    style = [
        f"text-font: {font}",
        f"text-color: {color}",
        f"text-align: {align}",
        "pad-top: 0",
        "pad-bottom: 0",
        "pad-left: 0",
        "pad-right: 0",
    ]
    if bg:
        style += [f"bg-color: {bg}", "bg-opa: 255"]
    if style_extra:
        style += style_extra
    attrs.append(f'style="{"; ".join(style)}"')
    if extra:
        attrs.append(extra)
    return "    <label " + " ".join(attrs) + "/>"


def obj(wid, x, y, w, h, **styles):
    style = "; ".join(f"{k.replace('_', '-')}: {v}" for k, v in styles.items())
    return (
        f'    <obj id="{wid}" x="{round(x)}" y="{round(y)}" w="{max(1, round(w))}" '
        f'h="{max(1, round(h))}" style="{style}"/>'
    )


def arc(wid, x, y, w, h, value, **styles):
    style = "; ".join(f"{k.replace('_', '-')}: {v}" for k, v in styles.items())
    return (
        f'    <arc id="{wid}" x="{round(x)}" y="{round(y)}" w="{round(w)}" '
        f'h="{round(h)}" min="0" max="32" value="{value}" style="{style}">\n'
        f'      <style part="INDICATOR" arc-color="{GREEN}" arc-width="4"/>\n'
        f"    </arc>"
    )


def image(wid, x, y, w, h, name):
    return (
        f'    <image id="{wid}" x="{round(x)}" y="{round(y)}" w="{round(w)}" '
        f'h="{round(h)}" image="{name}"/>'
    )


# ---------------------------------------------------------------- inputs
ir = json.loads((PROJ / "project.json").read_text(encoding="utf-8"))
spec_pages = {p["id"]: p for p in json.loads((STEPS / "ref" / "spec.json").read_text(encoding="utf-8"))}
# The spec scrape saw `title` as a function on the channel pages and recorded
# an empty title; the runtime probe resolves them (tools/tymphany-nav-probe.mjs).
nav_titles = {
    p["id"]: p
    for p in json.loads((STEPS / "ref" / "nav-titles.json").read_text(encoding="utf-8"))
}
screens = [s["id"] for s in ir["screens"]]
ids_by_screen = {s["id"]: {widget["id"] for widget in s.get("widgets", [])} for s in ir["screens"]}
props_by_screen = {
    s["id"]: {widget["id"]: widget.get("props", {}) for widget in s.get("widgets", [])}
    for s in ir["screens"]
}

out: list[str] = []
notes: list[str] = []
out.append(f'<ui width="{W}" height="{H}" lvgl="9.3.0" dark-theme="true">')

for sid in screens:
    page = spec_pages.get(sid, {})
    ids = ids_by_screen[sid]
    props = props_by_screen[sid]
    title = page.get("title") or {}
    sup = (title.get("super") or "").strip()
    sub = (title.get("sub") or "").strip()
    navrec = nav_titles.get(sid) or {}
    if not sup:
        sup = (navrec.get("super") or "").strip()
    if not sub:
        sub = (navrec.get("sub") or "").strip()
    # The reference hardcodes the main menu's nav title in its render() instead
    # of the page's title record, so neither probe captures it.
    if sid == "mainMenu" and not sup:
        sup = "Main Menu"
    items = page.get("items") or []
    out.append(f'  <screen name="{sid}" width="{W}" height="{H}" bg="{BG}">')

    # ---------------------------------------------------------------- focus frame
    if "frame" in ids:
        out.append(obj("frame", 6, 36, 146, 22,
                       bg_opa=0, border_width=2, border_color=ACCENT, radius=0,
                       border_side="FULL", pad_top=0, pad_bottom=0, pad_left=0, pad_right=0))

    # ---------------------------------------------------------------- rows
    for i, item in enumerate(items):
        # Reference row box top is 36 + i*22, padding-top 3 -> text top 39, but
        # LVGL's baseline for the converted face lands 1 px higher than Chrome's,
        # so the label top is nudged to 40.
        y = 40 + i * 22
        left = str(item.get("left") or "")
        right = item.get("right")
        right = "" if right is None else str(right)
        is_sym = bool(item.get("symbol")) or right == "\u25b8"
        disabled = bool(item.get("disabled"))

        if is_sym:
            # The reference's row arrow is a solid 6x5 triangle; no embedded
            # TTF carries U+25B8, so the exact bitmap is a real image widget
            # (rN_a). The value label stays as the menu's value widget but is
            # reduced to an invisible 1 px stub; core/generator.py moves and
            # hides rN_a together with its row.
            vx, vw, vy = 146, 1, y
            vtext = ""
        elif right and right != "":
            rtext = right.replace("\u2014", "-").replace("\u25cf", "\u2022")
            vw = width(rtext, 14) + 2
            vx = 147 - vw
            vtext = rtext
        else:
            vx = 146
            vw = 1
            vtext = ""

        lw = max(10, (vx - 4) - 10)
        color = DISABLED if disabled else "#ffffff"
        vcolor = DISABLED if disabled else "#ffffff"
        if f"r{i}_l" in ids:
            out.append(label(f"r{i}_l", 10, y, lw, 16, left, color=color, font=F_ROW))
        if f"r{i}_v" in ids:
            out.append(label(f"r{i}_v", vx, y, vw, 16, vtext, color=vcolor,
                             align="RIGHT",
                             font=F_SYM if is_sym else F_ROW))
        if is_sym:
            out.append(image(f"r{i}_a", 138, 45 + i * 22, 6, 5, "arrow_row"))

    # ---------------------------------------------------------------- nav bar
    if sup or sub:
        navm = metrics.nav_metrics(sid, sup) or {}
        if "n_sup" in ids:
            if sup:
                wsup = width(sup, 12) + 1
                out.append(label("n_sup", 8, NAV_Y, wsup, 14, sup, font=F_NAV))
            else:
                out.append(label("n_sup", 8, NAV_Y, 1, 14, "", font=F_NAV))
        if "n_sub" in ids:
            if sub:
                measured = (navm.get("sub_ink") or [None])[0]
                if measured is not None:
                    x = max(9, measured - 1)
                else:
                    x = 8 + (width(sup, 12) + 2 if sup else 0) + 5 + 4
                arrow = navm.get("arrow")
                if arrow:
                    ax, ay = arrow[0], arrow[2]
                else:
                    ax, ay = 8 + (width(sup, 12) + 2 if sup else 0), 24
                out.append(image("n_arrow", ax, ay, 5, 4, "arrow_nav"))
                out.append(label("n_sub", x, NAV_Y, max(1, 8 + width(sub, 12) + 2), 14, sub,
                                font=F_NAV))
            else:
                out.append(label("n_sub", 8, NAV_Y, 1, 14, "", font=F_NAV))

    # ---------------------------------------------------------------- arc pages
    if "arc_vol" in ids:
        out.append(arc("arc_vol", 41, 47, 76, 76, 32,
                       arc_width=4, arc_color="#000000", bg_color="#000000",
                       bg_opa=0, border_width=0, radius=0,
                       pad_top=0, pad_bottom=0, pad_left=0, pad_right=0))
        out.append(obj("arc_knob", 101, 107, 7, 7,
                       bg_color=GREEN, bg_opa=255, radius=7, border_width=0))
        if "vol_label" in ids:
            out.append(label("vol_label", 49, 71, 59, 17, "0 dB", font=F_ARC,
                             align="CENTER"))
        if sid == "startup":
            out.append(label("ch_name", 10, 22, 140, 20, "", font=F_ARC,
                             align="CENTER"))
        elif sid == "channelVolume":
            out.append(label("ch_name", 17, 24, 126, 20, "Channel 1", font=F_ARC,
                             align="CENTER"))

    # ---------------------------------------------------------------- lock
    if sid == "lock":
        out.append(image("lock_icon", 48, 4, 64, 64, "lock_big"))
        for idx, line in enumerate(
            ["To unlock, press", "1st and 3rd knobs", "for 3 seconds."]
        ):
            out.append(label(f"lock_hint{idx}", 3, 69 + 16 * idx, 154, 16, line,
                             font=F_ARC, align="CENTER"))
        notes.append("lock: 3 text lines replace one wrapped label (no \\n in layout XML)")

    # ---------------------------------------------------------------- soundcheck
    if sid == "soundcheck":
        out.append(label("sc_title", 8, 20, 144, 16,
                         str(props.get("sc_title", {}).get("text") or "SOUNDCHECK Channel 1"),
                         font=F_NAV))
        out.append(label("sc_db", 10, 51, 140, 28,
                         str(props.get("sc_db", {}).get("text") or "-18 dB"),
                         font=F_DB, align="CENTER"))
        out.append(label("sc_sub", 8, 84, 144, 16,
                         str(props.get("sc_sub", {}).get("text") or "Channel 1   G:0dB"),
                         font=F_SUB, align="CENTER"))

    # ---------------------------------------------------------------- summary rows
    if sid == "soundcheckSum":
        for i in range(3):
            lid, vid = f"sum{i}_l", f"sum{i}_v"
            if lid not in ids:
                continue
            # Rebuild the full caption ("DSP level 0 dB") from the two columns
            # and split it again off the trailing value: an earlier one-word
            # split left "level 0 dB" in the value column.
            text = " ".join(
                str(props.get(w, {}).get("text") or "").strip() for w in (lid, vid)
            ).strip()
            m2 = re.match(r"^(.*\S)\s+(-?\d+(?:\.\d+)?\s*[A-Za-z%]+|ON|OFF)$", text)
            if m2:
                left, right = m2.group(1), m2.group(2)
            else:
                left, right = text, ""
            out.append(label(lid, 10, 44 + 22 * i, 90, 22, left))
            out.append(label(vid, 90, 44 + 22 * i, 60, 22, right, align="RIGHT"))
        notes.append("soundcheckSum: one 'Gain 0 dB' label split into left/right columns")

    # ---------------------------------------------------------------- snake
    if sid == "knobSnake":
        out.append(obj("snake_hud_bar", 0, 0, 160, 16, bg_color=BG, bg_opa=255))
        out.append(obj("snake_hud_line", 0, 15, 160, 1, bg_color="#161d27", bg_opa=255))
        out.append(label("snake_hud_title", 4, 2, 60, 10, "SNAKE", font=F_SMALL))
        out.append(label("snake_hud_score", 66, 2, 28, 10, "0", font=F_SMALL,
                         align="CENTER"))
        out.append(label("snake_hud_best", 96, 2, 60, 10, "BEST 0", font=F_SMALL,
                         color="#7d8b9c", align="RIGHT"))
        out.append(label("snake", 0, 40, 160, 28, "SNAKE", font=F_DB,
                         align="CENTER"))
        out.append(label("snake_sub1", 0, 76, 160, 14, "ROTATE: STEER",
                         font=F_NAV, color=DIMTXT, align="CENTER"))
        out.append(label("snake_sub2", 0, 90, 160, 14, "ENTER: START",
                         font=F_NAV, color=DIMTXT, align="CENTER"))

    out.append("  </screen>")

out.append("</ui>")
(STEPS / "_layout-patch.xml").write_text("\n".join(out) + "\n", encoding="utf-8")

# ---------------------------------------------------------------- steps
bitmaps = [
    {"tool": "create_bitmap", "args": {
        "path": str(PROJECT), "name": name, "file": str(PROJ / "assets" / f"{name}.png")}}
    for name in ("lock_big", "lock_small", "batt_78", "vol", "mute", "arrow_nav", "arrow_row")
]
(STEPS / "_bitmaps.json").write_text(json.dumps(bitmaps, indent=2), encoding="utf-8")

# Widgets the patch replaces with a better decomposition, plus the hint strip.
REPLACED = {
    "lock": ["lock_hint"],
    "soundcheckSum": ["sum0", "sum1", "sum2"],
    "knobSnake": ["snake_hud"],
}
deletes = []
for sid in screens:
    doomed = ["hint"] if "hint" in ids_by_screen[sid] else []
    doomed += [w for w in REPLACED.get(sid, []) if w in ids_by_screen[sid]]
    # n_dir was a Montserrat glyph; the exact 5x4 triangle is now n_arrow.
    if "n_dir" in ids_by_screen[sid]:
        doomed.append("n_dir")
    for wid in doomed:
        deletes.append({"tool": "delete_widget",
                        "args": {"path": str(PROJECT), "page": sid, "widget": wid}})
(STEPS / "_hints-delete.json").write_text(json.dumps(deletes, indent=2), encoding="utf-8")

print(json.dumps({
    "screens": len(screens),
    "xml_lines": len(out),
    "bitmaps": len(bitmaps),
    "hint_deletes": len(deletes),
    "arrow_w12": ARROW12,
    "arrow_w14": ARROW14,
    "notes": notes,
}, indent=2))





