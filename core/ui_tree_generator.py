"""View layer (L4): IR -> LVGL C page tree.

AIDOGUI projects already ship an exported UI tree. Projects that only supply
their design as JSON (EEZ Studio through the MCP/Studio bridge) do not, so the
engine's CMake build has no ``ui/`` sources. This module generates the missing
tree from the SAME neutral IR that drives the MVP skeleton.

Generated contract (pure C and minimal):

    mvp_ui_t / mvp_ui              mvp_objects.h
    mvp_ui_init / _destroy         ui.c
    SCREEN_WIDTH / SCREEN_HEIGHT   ui.h
    ui_<screen>_screen_init/destroy screens/ui_<screen>.c
    custom_init                    custom/custom.h (custom.c comes from
                                   core.generator's USER-block template)

The ``aidogui`` prefix is a legacy name from the tool this workbench grew out
of; exported code uses ``mvp_`` so a board integrator never sees it.

Layer rules: this tree is the only place that creates LVGL objects. It never
includes the model/presenter headers; navigation reaches it exclusively
through the ``app_screen_desc_t`` vtable in app_nav_table.c.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from core.generator import GEN_BANNER, _c_string, _ident
from core.ir.model import IRProject
from core.styles import style_statements

#: Public symbols of a generated UI tree. One place so the rename is total.
MV_UI_PREFIX = "mvp_ui_"
MV_UI_VAR = "mvp_ui"

_LVGL_CREATE = {
    "root": "lv_obj_create",
    "obj": "lv_obj_create",
    "unknown": "lv_obj_create",
    "button": "lv_button_create",
    "label": "lv_label_create",
    "image": "lv_image_create",
    "slider": "lv_slider_create",
    "arc": "lv_arc_create",
    "bar": "lv_bar_create",
    "switch": "lv_switch_create",
    "checkbox": "lv_checkbox_create",
    "dropdown": "lv_dropdown_create",
    "roller": "lv_roller_create",
    "chart": "lv_chart_create",
    "textarea": "lv_textarea_create",
    "led": "lv_led_create",
}

_LAYER_NOTE = (
    "/* View layer (L4): LVGL widget tree. May use lvgl.h / ui.h; "
    "never include model/presenter headers. */"
)


def _write(path: Path, text: str, written: list[str], root: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    written.append(path.relative_to(root).as_posix())


def _objects_header(ir: IRProject) -> str:
    blocks: list[str] = []
    fields: list[str] = []
    for screen in ir.screens:
        sid = _ident(screen.id)
        members = ["    lv_obj_t * root;"]
        for widget in screen.widgets:
            wid = _ident(widget.id)
            if wid == "root":
                continue
            members.append(f"    lv_obj_t * {wid};")
        blocks.append(
            f"typedef struct {{\n" + "\n".join(members) + f"\n}} mvp_{sid}_objects_t;"
        )
        fields.append(f"    mvp_{sid}_objects_t {sid};")

    return "\n".join([
        GEN_BANNER,
        _LAYER_NOTE,
        "#ifndef MVP_UI_OBJECTS_H",
        "#define MVP_UI_OBJECTS_H",
        '#include "lvgl.h"',
        "#ifdef __cplusplus",
        'extern "C" {',
        "#endif",
        "",
        *blocks,
        "",
        "typedef struct {",
        *fields,
        "} mvp_ui_t;",
        "",
        "extern mvp_ui_t mvp_ui;",
        "",
        "#ifdef __cplusplus",
        "}",
        "#endif",
        "#endif",
        "",
    ])


def _ui_header(ir: IRProject) -> str:
    w = int(ir.display.get("width", 320))
    h = int(ir.display.get("height", 240))
    return "\n".join([
        GEN_BANNER,
        _LAYER_NOTE,
        "#ifndef MVP_UI_H",
        "#define MVP_UI_H",
        '#include "lvgl.h"',
        '#include "mvp_objects.h"',
        '#include "assets.h"',
        '#include "custom/custom.h"',
        f"#define SCREEN_WIDTH {w}",
        f"#define SCREEN_HEIGHT {h}",
        "#ifdef __cplusplus",
        'extern "C" {',
        "#endif",
        "void mvp_ui_init(void);",
        "void mvp_ui_destroy(void);",
        "int mvp_ui_get_screen_width(void);",
        "int mvp_ui_get_screen_height(void);",
        "#ifdef __cplusplus",
        "}",
        "#endif",
        "#endif",
        "",
    ])


def _custom_header() -> str:
    return "\n".join([
        GEN_BANNER,
        "/* USER-owned bootstrap: custom/custom.c is generated once by",
        " * core.generator and keeps its MVP_USER_BEGIN/END block. */",
        "#ifndef MVP_CUSTOM_H",
        "#define MVP_CUSTOM_H",
        '#include "../ui.h"',
        "#ifdef __cplusplus",
        'extern "C" {',
        "#endif",
        "void custom_init(mvp_ui_t * ui);",
        "#ifdef __cplusplus",
        "}",
        "#endif",
        "#endif",
        "",
    ])


_LVGL_LONG_MODE = {
    "WRAP": "LV_LABEL_LONG_WRAP",
    "DOT": "LV_LABEL_LONG_DOT",
    "SCROLL": "LV_LABEL_LONG_SCROLL",
    "SCROLL_CIRCULAR": "LV_LABEL_LONG_SCROLL_CIRCULAR",
    "CLIP": "LV_LABEL_LONG_CLIP",
}


def _size_expr(value: Any, unit: Any) -> str:
    if str(unit or "").lower() == "content":
        return "LV_SIZE_CONTENT"
    try:
        return str(max(1, int(value)))
    except (TypeError, ValueError):
        return "1"


def _arc_geometry(obj: str, props: dict[str, Any]) -> list[str]:
    """Emit lv_arc_set_* from IR props authored in the design file."""
    lines: list[str] = []
    if "min" in props or "max" in props:
        try:
            lo = int(props.get("min", 0))
            hi = int(props.get("max", 100))
            lines.append(f"    lv_arc_set_range({obj}, {lo}, {hi});")
        except (TypeError, ValueError):
            pass
    if "bg_start_angle" in props or "bg_end_angle" in props:
        try:
            start = int(props.get("bg_start_angle", 135))
            end = int(props.get("bg_end_angle", 45))
            lines.append(f"    lv_arc_set_bg_angles({obj}, {start}, {end});")
        except (TypeError, ValueError):
            pass
    if props.get("use_angle") and ("start_angle" in props or "end_angle" in props):
        try:
            start = int(props.get("start_angle", 135))
            end = int(props.get("end_angle", 45))
            lines.append(f"    lv_arc_set_angles({obj}, {start}, {end});")
        except (TypeError, ValueError):
            pass
    if "rotation" in props:
        try:
            lines.append(f"    lv_arc_set_rotation({obj}, {int(props['rotation'])});")
        except (TypeError, ValueError):
            pass
    if "value" in props:
        try:
            lines.append(f"    lv_arc_set_value({obj}, {int(props['value'])});")
        except (TypeError, ValueError):
            pass
    mode = str(props.get("mode", "")).strip().upper()
    if mode in ("NORMAL", "SYMMETRICAL", "REVERSE"):
        lines.append(f"    lv_arc_set_mode({obj}, LV_ARC_MODE_{mode});")
    if "clickable" in props and not props["clickable"]:
        lines.append(f"    lv_obj_remove_flag({obj}, LV_OBJ_FLAG_CLICKABLE);")
    return lines


def _widget_code(widget: Any, asset_symbols: dict[str, str],
                 font_symbols: dict[str, str]) -> list[str]:
    wid = _ident(widget.id)
    if wid == "root":
        return []
    props = widget.props or {}
    create = _LVGL_CREATE.get(widget.type, "lv_obj_create")
    lines = [f"    o->{wid} = {create}(o->root);"]

    if "x" in props or "y" in props:
        x = int(props.get("x", 0))
        y = int(props.get("y", 0))
        lines.append(f"    lv_obj_set_pos(o->{wid}, {x}, {y});")
    if "w" in props or "h" in props:
        w = _size_expr(props.get("w", 0), props.get("width_unit"))
        h = _size_expr(props.get("h", 0), props.get("height_unit"))
        lines.append(f"    lv_obj_set_size(o->{wid}, {w}, {h});")

    text = props.get("text")
    if widget.type == "label":
        # LVGL's label constructor pre-fills every label with
        # LV_LABEL_DEFAULT_TEXT ("Text"). A label whose text the design
        # leaves empty would therefore show a stray "Text" - right aligned
        # in a narrow value column that reads as a random glyph in the
        # corner of the row. Always set the text, even when it is empty.
        literal = _c_string(str(text) if text is not None else "")
        lines.append(f"    lv_label_set_text(o->{wid}, {literal});")
    elif text is not None:
        literal = _c_string(str(text))
        if widget.type in ("button", "checkbox", "switch"):
            lines.append(
                f"    {{{{ lv_obj_t * lbl = lv_label_create(o->{wid}); "
                f"lv_label_set_text(lbl, {literal}); lv_obj_center(lbl); }}}}"
            )
    long_mode = _LVGL_LONG_MODE.get(str(props.get("long_mode", "")).upper())
    if long_mode and widget.type == "label":
        lines.append(f"    lv_label_set_long_mode(o->{wid}, {long_mode});")
    image = props.get("image")
    if image and image in asset_symbols:
        lines.append(
            f"    lv_image_set_src(o->{wid}, &{asset_symbols[image]});")
    if widget.type == "arc":
        lines.extend(_arc_geometry(f"o->{wid}", props))
    # Styles (colours, fonts, alignment, ...) come from the design file.
    lines.extend(style_statements(f"o->{wid}", getattr(widget, "styles", {}) or {},
                                  font_symbols, asset_symbols))
    if "visible" in props and not props["visible"]:
        lines.append(f"    lv_obj_add_flag(o->{wid}, LV_OBJ_FLAG_HIDDEN);")
    return lines


def _screen_source(ir: IRProject, screen: Any) -> str:
    sid = _ident(screen.id)
    asset_symbols = {a.name: a.symbol for a in ir.assets if a.symbol}
    font_symbols = {f.name: f.symbol for f in ir.fonts if f.symbol}
    lines = [
        GEN_BANNER,
        _LAYER_NOTE,
        f"/* Screen: {screen.title or screen.id} */",
        '#include "../ui.h"',
        f'#include "ui_{sid}.h"',
        "#include <string.h>",
        "",
        f"void ui_{sid}_screen_init(void)",
        "{",
        f"    mvp_{sid}_objects_t * o = &mvp_ui.{sid};",
        "    if (o->root && lv_obj_is_valid(o->root)) return;",
        "    o->root = lv_obj_create(NULL);",
        "    lv_obj_set_size(o->root, SCREEN_WIDTH, SCREEN_HEIGHT);",
        # A page is the LCD glass: it never scrolls. LVGL screens are scrollable
        # by default, so one label that pokes past the right edge (the reference
        # clips it with overflow:hidden) would paint a full-width horizontal
        # scrollbar across the bottom of the page.
        "    lv_obj_remove_flag(o->root, LV_OBJ_FLAG_SCROLLABLE);",
        "    lv_obj_set_scrollbar_mode(o->root, LV_SCROLLBAR_MODE_OFF);",
    ]
    bg = str(getattr(screen, "bg_color", "") or "")
    if bg:
        color = bg.lstrip("#")
        if re.fullmatch(r"[0-9A-Fa-f]{6}", color):
            lines.append(
                "    lv_obj_set_style_bg_color(o->root, "
                f"lv_color_hex(0x{color.upper()}), LV_PART_MAIN);")
            lines.append(
                "    lv_obj_set_style_bg_opa(o->root, LV_OPA_COVER, LV_PART_MAIN);")
    for widget in screen.widgets:
        lines.extend(_widget_code(widget, asset_symbols, font_symbols))
    lines += [
        "}",
        "",
        f"void ui_{sid}_screen_destroy(void)",
        "{",
        f"    mvp_{sid}_objects_t * o = &mvp_ui.{sid};",
        "    if (o->root && lv_obj_is_valid(o->root)) lv_obj_delete(o->root);",
        "    memset(o, 0, sizeof(*o));",
        "}",
        "",
    ]
    return "\n".join(lines)


def _screen_header(screen: Any) -> str:
    sid = _ident(screen.id)
    guard = "MVP_SCREEN_" + sid.upper() + "_H"
    return "\n".join([
        GEN_BANNER,
        _LAYER_NOTE,
        f"#ifndef {guard}",
        f"#define {guard}",
        f"void ui_{sid}_screen_init(void);",
        f"void ui_{sid}_screen_destroy(void);",
        "#endif",
        "",
    ])


def _ui_source(ir: IRProject) -> str:
    """ui.c: the LVGL bootstrap. Reads the theme flag the design declares."""
    boot = _ident(ir.bootstrap)
    # The designer and the board must agree on the default theme: a design that
    # relies on the dark theme (no explicit page bg) otherwise renders light in
    # the simulator, and the editor-vs-SDL pixel diff reports the whole screen.
    dark = "true" if bool(ir.display.get("dark_theme")) else "false"
    """ui.c: screen lifecycle only.

    Only the bootstrap screen is created here. Every other screen is built on
    first navigation by the nav layer and destroyed when it is left (DEL
    policy), so peak RAM is one screen instead of all of them. Creating all
    roots up front just to delete them again in nav_bootstrap() burned the
    memory budget for nothing.
    """
    boot = _ident(ir.bootstrap)
    includes = [f'#include "screens/ui_{_ident(s.id)}.h"' for s in ir.screens]
    destroys = [
        f"    ui_{_ident(s.id)}_screen_destroy();" for s in reversed(ir.screens)
    ]
    return "\n".join([
        GEN_BANNER,
        _LAYER_NOTE,
        "/* Screen lifecycle entrypoint. Navigation itself lives in the MVP",
        " * runtime (nav layer); this file only creates/destroys LVGL roots.",
        " *",
        " * Only the bootstrap screen is created eagerly. The rest are created on",
        " * first navigation (nav_goto) and destroyed when left, so RAM peaks at",
        " * one screen rather than at the sum of all screens. */",
        '#include "ui.h"',
        "#include <string.h>",
        *includes,
        "",
        "static bool ui_initialized = false;",
        f"{MV_UI_VAR}_t {MV_UI_VAR} = {{0}};",
        "",
        f"int {MV_UI_PREFIX}get_screen_width(void) {{ return SCREEN_WIDTH; }}",
        f"int {MV_UI_PREFIX}get_screen_height(void) {{ return SCREEN_HEIGHT; }}",
        "",
        "void " + MV_UI_PREFIX + "init(void)",
        "{",
        "    if (ui_initialized) return;",
        "    if (lv_display_get_default() == NULL) return;",
        "#if LV_USE_THEME_DEFAULT",
        "    lv_display_set_theme(lv_display_get_default(),",
        "        lv_theme_default_init(lv_display_get_default(),",
        "            lv_palette_main(LV_PALETTE_BLUE),",
        "            lv_palette_main(LV_PALETTE_AMBER), " + dark + ", LV_FONT_DEFAULT));",
        "#endif",
        "    ui_initialized = true;",
        f"    /* bootstrap screen only; the rest are created on demand */",
        f"    ui_{boot}_screen_init();",
        f"    lv_screen_load({MV_UI_VAR}.{boot}.root);",
        f"    custom_init(&{MV_UI_VAR});",
        "}",
        "",
        "void " + MV_UI_PREFIX + "destroy(void)",
        "{",
        "    if (!ui_initialized) return;",
        *destroys,
        f"    memset(&{MV_UI_VAR}, 0, sizeof({MV_UI_VAR}));",
        "    ui_initialized = false;",
        "}",
        "",
    ])


def _cmake(ir: IRProject, ui_dir: Path | str = ".") -> str:
    sources = [
        '    "${CMAKE_CURRENT_SOURCE_DIR}/ui.c"',
        '    "${CMAKE_CURRENT_SOURCE_DIR}/custom/custom.c"',
    ]
    sources += [
        f'    "${{CMAKE_CURRENT_SOURCE_DIR}}/screens/ui_{_ident(s.id)}.c"'
        for s in ir.screens
    ]
    # Assets imported from the design file (LVGL C arrays).
    for asset in ir.assets:
        if asset.kind != "image" or not asset.file:
            continue
        if (Path(ui_dir) / asset.file).is_file():
            sources.append(f'    "${{CMAKE_CURRENT_SOURCE_DIR}}/{asset.file}"')
    # Fonts converted from the design file.
    for font in ir.fonts:
        if font.kind != "file" or not font.file:
            continue
        if (Path(ui_dir) / font.file).is_file():
            sources.append(f'    "${{CMAKE_CURRENT_SOURCE_DIR}}/{font.file}"')
    return "\n".join([
        "# GENERATED by core.ui_tree_generator from project.json - do not edit",
        "# View layer: LVGL page tree. The engine adds runtime + mvp sources to",
        "# this same `ui` target (see engine/CMakeLists.txt).",
        "set(UI_TREE_SOURCES",
        *sources,
        ")",
        "add_library(ui ${UI_TREE_SOURCES})",
        "target_include_directories(ui PUBLIC",
        "    ${CMAKE_CURRENT_SOURCE_DIR}",
        "    ${CMAKE_CURRENT_SOURCE_DIR}/screens",
        "    ${CMAKE_CURRENT_SOURCE_DIR}/custom",
        ")",
        "",
    ])


def ensure_ui_tree(ir: IRProject, ui_dir: Path) -> list[str]:
    """Generate the LVGL C tree only when the project has no imported one.

    Imported AIDOGUI trees are identified by ``ui/CMakeLists.txt`` and are
    never touched. Returns the list of generated files (relative to ui_dir).
    """
    ui_dir = Path(ui_dir)
    cmake = ui_dir / "CMakeLists.txt"
    if cmake.is_file():
        # Imported AIDOGUI trees are read-only. Trees generated by us are
        # refreshed on every `generate` so they never drift from the IR.
        try:
            if "core.ui_tree_generator" not in cmake.read_text(
                encoding="utf-8", errors="replace"
            ):
                return []
        except OSError:
            return []

    written: list[str] = []
    _write(ui_dir / "CMakeLists.txt", _cmake(ir, ui_dir), written, ui_dir)
    _write(ui_dir / "ui.h", _ui_header(ir), written, ui_dir)
    _write(ui_dir / "mvp_objects.h", _objects_header(ir), written, ui_dir)
    _write(ui_dir / "ui.c", _ui_source(ir), written, ui_dir)
    _write(ui_dir / "custom" / "custom.h", _custom_header(), written, ui_dir)
    for screen in ir.screens:
        sid = _ident(screen.id)
        _write(ui_dir / "screens" / f"ui_{sid}.h",
               _screen_header(screen), written, ui_dir)
        _write(ui_dir / "screens" / f"ui_{sid}.c",
               _screen_source(ir, screen), written, ui_dir)
    return written
