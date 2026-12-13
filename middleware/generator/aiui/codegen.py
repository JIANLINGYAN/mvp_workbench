"""Generate the MVP project (Model / Presenter / View + simulator + tests).

Everything here is a pure function of the approved prototype spec and the
contract.  Generated files are overwritten on every ``aiui gen``; seed files
(presenter.c, app.h) are written only when missing; user files are never
touched.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import AIUIError
from .fontconv import convert_fonts
from .jsonio import read_json
from .paths import COMPONENT_ROOT, Project

# middleware.tooling.vision is shipped with the component; it is only used at generation
# time to turn prototype PNGs into LVGL image descriptors.
sys.path.insert(0, str(COMPONENT_ROOT))
try:
    from middleware.tooling.vision.png import read_png  # type: ignore
except Exception:  # noqa: BLE001
    read_png = None


# --------------------------------------------------------------------- helpers
def cstr(value: Any) -> str:
    text = "" if value is None else str(value)
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "") + '"'


def cname(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "_", value)


def enum_subject(name: str) -> str:
    return "AIUI_SUBJ_" + cname(name).upper()


def enum_command(name: str) -> str:
    return "AIUI_CMD_" + cname(name).upper()


def enum_event(name: str) -> str:
    return "AIUI_EV_" + cname(name).upper()


def hex_rgba(value: str) -> tuple[int, int]:
    """#RRGGBB / #RRGGBBAA -> (0xRRGGBB, alpha 0..255)."""
    text = value.lstrip("#")
    if len(text) == 3:
        text = "".join(ch * 2 for ch in text)
    if len(text) == 6:
        return int(text, 16), 255
    if len(text) == 8:
        return int(text[:6], 16), int(text[6:], 16)
    return 0x000000, 255


def builtin_font(size: int) -> str:
    sizes = [14, 16, 18, 20, 22, 24, 28, 30, 32, 36, 40, 44, 48]
    nearest = min(sizes, key=lambda s: abs(s - size))
    return f"&lv_font_montserrat_{nearest}"


@dataclass
class GenResult:
    files: dict[str, str] = field(default_factory=dict)      # generated
    seeds: dict[str, str] = field(default_factory=dict)      # written if missing
    warnings: list[str] = field(default_factory=list)
    fonts: dict[str, dict[str, Any]] = field(default_factory=dict)


class Codegen:
    def __init__(self, project: Project, spec: dict[str, Any], ir: dict[str, Any], contract: dict[str, Any]) -> None:
        self.project = project
        self.spec = spec
        self.ir = ir
        self.contract = contract
        self.theme = spec.get("theme") or {}
        self.colors = self.theme.get("colors") or {}
        self.radii = self.theme.get("radius") or {}
        self.spaces = self.theme.get("space") or {}
        self.fonts = self.theme.get("fonts") or {}
        self.subjects = {s["name"]: s for s in spec.get("subjects") or []}
        self.screens = spec.get("screens") or []
        self.screen_index = {s["id"]: i for i, s in enumerate(self.screens)}
        self.display = (spec.get("meta") or {}).get("display") or {"width": 480, "height": 480}
        self.width = int(self.display.get("width", 480))
        self.height = int(self.display.get("height", 480))
        self.assets = {a["id"]: a for a in spec.get("assets") or []}
        self.font_info = convert_fonts(project, spec)
        self.font_map = self.font_info["map"]
        self.warnings = list(self.font_info["warnings"])
        self.file_prelude: list[str] = []
        self.map_arrays: list[str] = []
        self.files: dict[str, str] = {}
        self.seeds: dict[str, str] = {}
        try:
            self.panel = read_json(project.root / "panel" / "panel.json", what="panel")
        except Exception:  # noqa: BLE001
            self.panel = {"version": 2, "controls": [], "groups": [], "checklist": []}

    # -- style -----------------------------------------------------------
    def color(self, token: str) -> tuple[int, int]:
        value = self.colors.get(token) or token or "#000000"
        return hex_rgba(value)

    def font_symbol(self, name: str) -> str:
        info = self.font_map.get(name)
        if info:
            return info["symbol"]
        desc = self.fonts.get(name) or {}
        self.warnings.append(f"unknown font token {name!r}; using builtin")
        return builtin_font(int(desc.get("size", 16)))

    def radius_value(self, value: Any) -> int:
        if isinstance(value, int):
            return value
        return int(self.radii.get(value, 0))

    def space_value(self, value: Any) -> int:
        if isinstance(value, int):
            return value
        return int(self.spaces.get(value, 0))

    def emit_style(self, lines: list[str], obj: str, node: dict[str, Any]) -> None:
        style = node.get("style") or {}
        typ = node.get("type")
        has_bg = "bg_color" in style
        if typ == "obj" and not has_bg:
            lines.append(f"lv_obj_set_style_bg_opa({obj}, 0, 0);")
            lines.append(f"lv_obj_set_style_border_width({obj}, 0, 0);")
        if has_bg:
            rgb, alpha = self.color(style["bg_color"])
            lines.append(f"lv_obj_set_style_bg_color({obj}, lv_color_hex(0x{rgb:06X}), 0);")
            opa = style.get("bg_opa")
            effective = alpha if opa is None else max(0, min(255, alpha * int(opa) // 255))
            if opa is not None or alpha < 255:
                lines.append(f"lv_obj_set_style_bg_opa({obj}, {effective}, 0);")
        elif "bg_opa" in style:
            lines.append(f"lv_obj_set_style_bg_opa({obj}, {int(style['bg_opa'])}, 0);")
        if "text_color" in style:
            rgb, alpha = self.color(style["text_color"])
            lines.append(f"lv_obj_set_style_text_color({obj}, lv_color_hex(0x{rgb:06X}), 0);")
            opa = style.get("text_opa")
            effective = alpha if opa is None else max(0, min(255, alpha * int(opa) // 255))
            if opa is not None or alpha < 255:
                lines.append(f"lv_obj_set_style_text_opa({obj}, {effective}, 0);")
        if "border_color" in style or "border_width" in style:
            rgb, alpha = self.color(style.get("border_color") or "ink")
            lines.append(f"lv_obj_set_style_border_color({obj}, lv_color_hex(0x{rgb:06X}), 0);")
            lines.append(f"lv_obj_set_style_border_width({obj}, {int(style.get('border_width', 1))}, 0);")
            opa = style.get("border_opa")
            effective = alpha if opa is None else max(0, min(255, alpha * int(opa) // 255))
            if opa is not None or alpha < 255:
                lines.append(f"lv_obj_set_style_border_opa({obj}, {effective}, 0);")
        if "radius" in style:
            lines.append(f"lv_obj_set_style_radius({obj}, {self.radius_value(style['radius'])}, 0);")
        if "pad_all" in style:
            lines.append(f"lv_obj_set_style_pad_all({obj}, {self.space_value(style['pad_all'])}, 0);")
        if "pad_x" in style:
            px = self.space_value(style["pad_x"])
            lines.append(f"lv_obj_set_style_pad_left({obj}, {px}, 0);")
            lines.append(f"lv_obj_set_style_pad_right({obj}, {px}, 0);")
        if "pad_y" in style:
            py = self.space_value(style["pad_y"])
            lines.append(f"lv_obj_set_style_pad_top({obj}, {py}, 0);")
            lines.append(f"lv_obj_set_style_pad_bottom({obj}, {py}, 0);")
        if "font" in style:
            lines.append(f"lv_obj_set_style_text_font({obj}, {self.font_symbol(style['font'])}, 0);")
        if "text_align" in style:
            align = {"left": "LV_TEXT_ALIGN_LEFT", "center": "LV_TEXT_ALIGN_CENTER", "right": "LV_TEXT_ALIGN_RIGHT"}.get(
                str(style["text_align"]), "LV_TEXT_ALIGN_LEFT"
            )
            lines.append(f"lv_obj_set_style_text_align({obj}, {align}, 0);")
        if "letter_space" in style:
            lines.append(f"lv_obj_set_style_text_letter_space({obj}, {int(style['letter_space'])}, 0);")
        if "line_space" in style:
            lines.append(f"lv_obj_set_style_text_line_space({obj}, {int(style['line_space'])}, 0);")
        if "shadow_width" in style:
            lines.append(f"lv_obj_set_style_shadow_width({obj}, {int(style['shadow_width'])}, 0);")
            rgb, alpha = self.color(style.get("shadow_color") or "ink")
            lines.append(f"lv_obj_set_style_shadow_color({obj}, lv_color_hex(0x{rgb:06X}), 0);")
            opa = int(style.get("shadow_opa", 80))
            lines.append(f"lv_obj_set_style_shadow_opa({obj}, {opa}, 0);")
        if "opa" in style:
            lines.append(f"lv_obj_set_style_opa({obj}, {int(style['opa'])}, 0);")

    def emit_layout(self, lines: list[str], obj: str, node: dict[str, Any], *, is_root: bool = False) -> None:
        layout = node.get("layout") or {}
        if is_root:
            lines.append(f"lv_obj_set_size({obj}, {self.width}, {self.height});")
            lines.append(f"lv_obj_remove_flag({obj}, LV_OBJ_FLAG_SCROLLABLE);")
            return
        typ = layout.get("type", "abs")
        if typ == "flex":
            direction = "LV_FLEX_FLOW_ROW" if layout.get("dir") == "row" else "LV_FLEX_FLOW_COLUMN"
            lines.append(f"lv_obj_set_flex_flow({obj}, {direction});")
            cross = {
                "start": "LV_FLEX_ALIGN_START",
                "center": "LV_FLEX_ALIGN_CENTER",
                "end": "LV_FLEX_ALIGN_END",
                "stretch": "LV_FLEX_ALIGN_START",
            }.get(layout.get("align_cross", "start"), "LV_FLEX_ALIGN_START")
            main = {
                "start": "LV_FLEX_ALIGN_START",
                "center": "LV_FLEX_ALIGN_CENTER",
                "end": "LV_FLEX_ALIGN_END",
                "space_between": "LV_FLEX_ALIGN_SPACE_BETWEEN",
                "space_around": "LV_FLEX_ALIGN_SPACE_AROUND",
            }.get(layout.get("align_main", "start"), "LV_FLEX_ALIGN_START")
            lines.append(f"lv_obj_set_flex_align({obj}, {main}, {cross}, {cross});")
            if layout.get("gap") is not None:
                lines.append(f"lv_obj_set_style_pad_row({obj}, {int(layout['gap'])}, 0);")
                lines.append(f"lv_obj_set_style_pad_column({obj}, {int(layout['gap'])}, 0);")
            if layout.get("pad") is not None:
                lines.append(f"lv_obj_set_style_pad_all({obj}, {int(layout['pad'])}, 0);")
            if layout.get("size"):
                lines.append(f"lv_obj_set_size({obj}, {int(layout['size'][0])}, {int(layout['size'][1])});")
        else:
            pos = layout.get("pos") or [0, 0]
            size = layout.get("size") or [0, 0]
            lines.append(f"lv_obj_set_pos({obj}, {int(pos[0])}, {int(pos[1])});")
            lines.append(f"lv_obj_set_size({obj}, {int(size[0])}, {int(size[1])});")

    # -- model -----------------------------------------------------------
    def gen_app_model(self) -> None:
        subjects = list(self.subjects.values())
        h = [
            "/* @generated from the approved prototype's contract - do not edit */",
            "#ifndef AIUI_APP_MODEL_H",
            "#define AIUI_APP_MODEL_H",
            "#include <stdint.h>",
            "#include <stdbool.h>",
            '#include "aiui/config.h"',
            "",
            "typedef struct {",
        ]
        for s in subjects:
            typ = s.get("type")
            name = s["name"]
            if typ == "int":
                h.append(f"    int32_t {name};")
            elif typ == "bool":
                h.append(f"    bool {name};")
            else:
                if s.get("storage", "flash") == "ram":
                    h.append(f"    char {name}[AIUI_STR_LEN];")
                else:
                    h.append(f"    const char *{name};")
        h += ["} app_model_t;", "", "void app_model_init(app_model_t *m);", "void app_model_publish(const app_model_t *m);", "", "#endif"]
        self.files["app/include/app_model.h"] = "\n".join(h) + "\n"

        need_stdio = any(s.get("type") == "string" and s.get("storage", "flash") == "ram" for s in subjects)
        c = [
            "/* @generated from the approved prototype's contract - do not edit */",
            '#include "app_model.h"',
            '#include "aiui.h"',
            '#include "aiui/contract_gen.h"',
        ]
        if need_stdio:
            c.append("#include <stdio.h>")
        c += ["", "void app_model_init(app_model_t *m)", "{"]
        for s in subjects:
            name = s["name"]
            typ = s.get("type")
            if typ == "int":
                c.append(f"    m->{name} = {int(s.get('init', 0))};")
            elif typ == "bool":
                c.append(f"    m->{name} = {'true' if s.get('init', False) else 'false'};")
            else:
                if s.get("storage", "flash") == "ram":
                    c.append(f'    snprintf(m->{name}, sizeof(m->{name}), "%s", {cstr(s.get("init", ""))});')
                else:
                    c.append(f"    m->{name} = {cstr(s.get('init', ''))};")
        c += ["}", "", "void app_model_publish(const app_model_t *m)", "{"]
        for s in subjects:
            name = s["name"]
            typ = s.get("type")
            if typ == "int":
                c.append(f"    aiui_pub_i({enum_subject(name)}, m->{name});")
            elif typ == "bool":
                c.append(f"    aiui_pub_b({enum_subject(name)}, m->{name});")
            else:
                c.append(f"    aiui_pub_s({enum_subject(name)}, m->{name});")
        c += ["}", ""]
        self.files["app/src/app_model.c"] = "\n".join(c)

    # -- presenter -------------------------------------------------------
    def subject_minmax(self, name: str) -> tuple[int | None, int | None]:
        s = self.subjects.get(name) or {}
        lo = s.get("min") if isinstance(s.get("min"), int) else None
        hi = s.get("max") if isinstance(s.get("max"), int) else None
        return lo, hi

    def op_lines(self, op: dict[str, Any], subject_name: str, arg_expr: str) -> list[str]:
        lines: list[str] = []
        if "goto" in op:
            idx = self.screen_index.get(op["goto"])
            if idx is None:
                self.warnings.append(f"rule goto unknown screen {op['goto']!r}")
                return lines
            lines.append(f"g_screen = {idx};")
            lines.append("aiui_pub_i(AIUI_SUBJ_SCREEN, g_screen);")
            return lines
        subj = self.subjects.get(subject_name)
        if not subj:
            return lines
        field = f"g_model.{subject_name}"
        typ = subj.get("type")
        kind = op.get("op", "set")
        if op.get("value_from") == "arg":
            rhs = arg_expr
        elif op.get("value_from") == "current":
            rhs = field
        elif "value" in op:
            rhs = op["value"]
        else:
            rhs = None
        lo, hi = self.subject_minmax(subject_name)
        if typ == "int":
            if kind == "toggle":
                return lines
            expr: str
            if kind == "add":
                expr = f"{field} + (int32_t)({rhs if rhs is not None else 0})"
            elif kind == "clamp":
                expr = f"aiui_clamp_i({enum_subject(subject_name)}, {field})"
            else:
                expr = f"(int32_t)({rhs if rhs is not None else 0})"
            if kind in ("add", "set") and lo is not None and hi is not None:
                expr = f"aiui_clamp_i({enum_subject(subject_name)}, {expr})"
            lines.append(f"{field} = {expr};")
            lines.append(f"aiui_pub_i({enum_subject(subject_name)}, {field});")
        elif typ == "bool":
            if kind == "toggle":
                expr = f"!{field}"
            elif rhs is None:
                expr = field
            elif isinstance(rhs, bool) or (isinstance(rhs, str) and rhs in ("true", "false")):
                expr = "true" if rhs is True or rhs == "true" else "false"
            else:
                expr = f"(({rhs}) != 0)"
            lines.append(f"{field} = {expr};")
            lines.append(f"aiui_pub_b({enum_subject(subject_name)}, {field});")
        elif typ == "string" and kind == "set" and isinstance(rhs, str):
            lines.append(f"{field} = {cstr(rhs)};")
            lines.append(f"aiui_pub_s({enum_subject(subject_name)}, {field});")
        return lines

    def gen_presenter(self) -> None:
        cmds = self.contract.get("commands") or []
        evs = self.contract.get("events") or []
        rules = self.spec.get("rules") or []
        nav = {edge.get("cmd"): edge.get("screen") for edge in (self.spec.get("nav") or [])}
        cmd_rules: dict[str, list[dict]] = {}
        ev_rules: dict[str, list[dict]] = {}
        for rule in rules:
            on = rule.get("on") or {}
            if "cmd" in on:
                cmd_rules.setdefault(on["cmd"], []).extend(rule.get("do") or [])
            elif "event" in on:
                ev_rules.setdefault(on["event"], []).extend(rule.get("do") or [])

        c = [
            "/* @aiui seed: rules generated from the approved prototype; extend below. */",
            '#include "app.h"',
            '#include "app_model.h"',
            '#include "aiui.h"',
            '#include "aiui/contract_gen.h"',
            "",
            "static app_model_t g_model;",
            "static int32_t g_screen;",
            "",
            "static void handle_cmd(const aiui_cmd *c)",
            "{",
            "    int32_t arg = c->arg;",
            "    switch (c->id) {",
        ]
        for cmd in cmds:
            name = cmd["name"]
            ops = cmd_rules.get(name) or []
            target = nav.get(name)
            if not ops and not target:
                continue
            c.append(f"    case {enum_command(name)}: {{")
            c.append("        (void)arg;")
            for op in ops:
                c.extend("        " + line for line in self.op_lines(op, op.get("target", ""), "arg"))
            if target is not None:
                idx = self.screen_index.get(target)
                if idx is not None:
                    c.append(f"        g_screen = {idx};")
                    c.append("        aiui_pub_i(AIUI_SUBJ_SCREEN, g_screen);")
            c.append("        break;")
            c.append("    }")
        c += ["    default: break;", "    }", "}", ""]
        c += [
            "static void handle_event(const aiui_event *e)",
            "{",
            "    int32_t arg = e->arg;",
            "    switch (e->id) {",
        ]
        for ev in evs:
            name = ev["name"]
            ops = ev_rules.get(name) or []
            if not ops:
                continue
            c.append(f"    case {enum_event(name)}: {{")
            c.append("        (void)arg;")
            for op in ops:
                c.extend("        " + line for line in self.op_lines(op, op.get("target", ""), "arg"))
            c.append("        break;")
            c.append("    }")
        c += ["    default: break;", "    }", "}", ""]
        c += [
            "void aiui_app_init(void)",
            "{",
            "    aiui_bus_init();",
            "    app_model_init(&g_model);",
            "    g_screen = 0;",
            "    aiui_pub_i(AIUI_SUBJ_SCREEN, g_screen);",
            "    app_model_publish(&g_model);",
            "}",
            "",
            "void aiui_app_tick(void)",
            "{",
            "    aiui_cmd c;",
            "    while (aiui_pop_cmd(&c)) handle_cmd(&c);",
            "    aiui_event e;",
            "    while (aiui_pop_event(&e)) handle_event(&e);",
            "}",
            "",
        ]
        self.seeds["app/src/presenter.c"] = "\n".join(c)
        self.seeds["app/include/app.h"] = (
            "#ifndef AIUI_APP_H\n#define AIUI_APP_H\n\n"
            "void aiui_app_init(void);\nvoid aiui_app_tick(void);\n\n#endif\n"
        )

    # -- view ------------------------------------------------------------
    def bind_list(self, node: dict[str, Any]) -> list[dict[str, Any]]:
        bind = node.get("bind")
        if not bind:
            return []
        return bind if isinstance(bind, list) else [bind]

    def node_create(self, lines: list[str], node: dict[str, Any], parent: str) -> str:
        typ = node["type"]
        var = "n_" + node["id"]
        props = node.get("props") or {}
        if typ == "obj":
            lines.append(f"lv_obj_t *{var} = lv_obj_create({parent});")
            lines.append(f"lv_obj_remove_flag({var}, LV_OBJ_FLAG_SCROLLABLE);")
        elif typ == "label":
            lines.append(f"lv_obj_t *{var} = lv_label_create({parent});")
        elif typ == "button":
            lines.append(f"lv_obj_t *{var} = lv_button_create({parent});")
            lines.append(f"lv_obj_remove_flag({var}, LV_OBJ_FLAG_SCROLLABLE);")
        elif typ == "image":
            asset = props.get("src")
            lines.append(f"lv_obj_t *{var} = lv_image_create({parent});")
            if asset:
                lines.append(f"lv_image_set_src({var}, &aiui_img_{asset});")
            lines.append(f"lv_image_set_inner_align({var}, LV_IMAGE_ALIGN_CONTAIN);")
        elif typ == "slider":
            layout = node.get("layout") or {}
            if layout.get("type", "abs") == "abs":
                pos = layout.get("pos") or [0, 0]
                size = layout.get("size") or [100, 24]
                track = "t_" + cname(node["id"])
                lines.append(f"lv_obj_t *{track} = lv_obj_create({parent});")
                lines.append(f"lv_obj_remove_flag({track}, LV_OBJ_FLAG_SCROLLABLE);")
                lines.append(f"lv_obj_set_pos({track}, {int(pos[0])}, {int(pos[1]) + (int(size[1]) - 8) // 2});")
                lines.append(f"lv_obj_set_size({track}, {int(size[0])}, 8);")
                rgb, _ = self.color("ink")
                lines.append(f"lv_obj_set_style_bg_color({track}, lv_color_hex(0x{rgb:06X}), 0);")
                lines.append("lv_obj_set_style_bg_opa(" + track + ", 46, 0);")
                lines.append(f"lv_obj_set_style_radius({track}, LV_RADIUS_CIRCLE, 0);")
                lines.append(f"lv_obj_set_style_border_width({track}, 0, 0);")
                lines.append(f"lv_obj_set_style_pad_all({track}, 0, 0);")
            lines.append(f"lv_obj_t *{var} = lv_slider_create({parent});")
            lo, hi = self.range_for(node)
            lines.append(f"lv_slider_set_range({var}, {lo}, {hi});")
            lines.append(f"lv_slider_set_value({var}, {int(props.get('value', lo))}, LV_ANIM_OFF);")
        elif typ == "arc":
            lines.append(f"lv_obj_t *{var} = lv_arc_create({parent});")
            lo, hi = self.range_for(node)
            lines.append(f"lv_arc_set_range({var}, {lo}, {hi});")
            lines.append(f"lv_arc_set_bg_angles({var}, 0, 360);")
            lines.append(f"lv_arc_set_rotation({var}, 270);")
            lines.append(f"lv_arc_set_value({var}, {int(props.get('value', lo))});")
            lines.append(f"lv_obj_remove_style({var}, NULL, LV_PART_KNOB);")
            lines.append(f"lv_obj_set_style_arc_width({var}, 8, LV_PART_MAIN);")
            lines.append(f"lv_obj_set_style_arc_width({var}, 8, LV_PART_INDICATOR);")
        elif typ == "bar":
            lines.append(f"lv_obj_t *{var} = lv_bar_create({parent});")
            lo, hi = self.range_for(node)
            lines.append(f"lv_bar_set_range({var}, {lo}, {hi});")
            lines.append(f"lv_bar_set_value({var}, {int(props.get('value', lo))}, LV_ANIM_OFF);")
        elif typ == "switch":
            lines.append(f"lv_obj_t *{var} = lv_switch_create({parent});")
            if props.get("checked"):
                lines.append(f"lv_obj_add_state({var}, LV_STATE_CHECKED);")
        elif typ == "checkbox":
            lines.append(f"lv_obj_t *{var} = lv_checkbox_create({parent});")
            lines.append(f"lv_checkbox_set_text({var}, {cstr(props.get('text', ''))});")
            if props.get("checked"):
                lines.append(f"lv_obj_add_state({var}, LV_STATE_CHECKED);")
        elif typ == "dropdown":
            options = "\\n".join(props.get("options") or [])
            lines.append(f"lv_obj_t *{var} = lv_dropdown_create({parent});")
            lines.append(f"lv_dropdown_set_options({var}, {cstr(options)});")
            lines.append(f"lv_dropdown_set_selected({var}, {int(props.get('selected', 0))});")
        elif typ == "roller":
            options = "\\n".join(props.get("options") or [])
            lines.append(f"lv_obj_t *{var} = lv_roller_create({parent});")
            lines.append(f"lv_roller_set_options({var}, {cstr(options)}, LV_ROLLER_MODE_NORMAL);")
            if props.get("visible_rows"):
                lines.append(f"lv_roller_set_visible_row_count({var}, {int(props['visible_rows'])});")
            lines.append(f"lv_roller_set_selected({var}, {int(props.get('selected', 0))}, LV_ANIM_OFF);")
        elif typ == "led":
            lines.append(f"lv_obj_t *{var} = lv_led_create({parent});")
            rgb, _ = self.color(props.get("color") or "accent")
            lines.append(f"lv_led_set_color({var}, lv_color_hex(0x{rgb:06X}));")
        elif typ == "line":
            pts = props.get("points") or []
            arr = f"PTS_{node['id'].upper()}"
            self.file_prelude.append(
                f"static const lv_point_t {arr}[] = {{"
                + ", ".join(f"{{{int(p[0])}, {int(p[1])}}}" for p in pts)
                + "};"
            )
            lines.append(f"lv_obj_t *{var} = lv_line_create({parent});")
            lines.append(f"lv_line_set_points({var}, {arr}, {len(pts)});")
        else:
            lines.append(f"lv_obj_t *{var} = lv_obj_create({parent}); /* unsupported {typ} */")
        return var

    def range_for(self, node: dict[str, Any]) -> tuple[int, int]:
        props = node.get("props") or {}
        lo = props.get("min")
        hi = props.get("max")
        if lo is None or hi is None:
            for b in self.bind_list(node):
                if b.get("prop") == "value":
                    desc = self.subjects.get(b.get("subject")) or {}
                    lo = lo if lo is not None else desc.get("min", 0)
                    hi = hi if hi is not None else desc.get("max", 100)
                    break
        return int(lo if lo is not None else 0), int(hi if hi is not None else 100)

    def node_text(self, node: dict[str, Any]) -> str | None:
        for b in self.bind_list(node):
            if b.get("prop") == "text":
                return None
        props = node.get("props") or {}
        return props.get("text")

    def emit_label_valign(self, lines: list[str], var: str, node: dict[str, Any]) -> None:
        """LVGL labels draw from the top; the prototype's flex boxes center them."""
        layout = node.get("layout") or {}
        size = layout.get("size")
        style = node.get("style") or {}
        font_name = style.get("font")
        if not size or not font_name:
            return
        info = self.font_map.get(font_name) or {}
        line_height = int(info.get("line_height") or 0)
        if line_height <= 0:
            desc = self.fonts.get(font_name) or {}
            line_height = int(round(int(desc.get("size", 16)) * 1.2))
        text = (node.get("props") or {}).get("text") or ""
        binds = self.bind_list(node)
        text_bind = next((b for b in binds if b.get("prop") == "text"), None)
        lines_count = 1 if text_bind else max(1, str(text).count("\n") + 1)
        pad = (int(size[1]) - line_height * lines_count) // 2
        if pad > 0:
            lines.append(f"lv_obj_set_style_pad_top({var}, {pad}, 0);")

    def emit_widget_theme(self, lines: list[str], var: str, node: dict[str, Any]) -> None:
        """Apply the LVGL default theme overrides for widgets the prototype styles.

        The prototype's theme tokens are the design system; LVGL's default theme
        is blue and would break the visual diff.  These calls are the mechanical
        translation of the prototype runtime's slider/switch/arc/bar CSS.
        """
        typ = node["type"]
        accent = self.color("accent")[0]
        ink = self.color("ink")[0]
        if typ == "slider":
            node_h = int(((node.get("layout") or {}).get("size") or [0, 24])[1] or 24)
            track_pad = max(0, (node_h - 8) // 2)
            knob_pad = max(0, 22 - node_h // 2 - 2)
            lines += [
                f"lv_obj_set_style_pad_top({var}, {track_pad}, LV_PART_MAIN);",
                f"lv_obj_set_style_pad_bottom({var}, {track_pad}, LV_PART_MAIN);",
                f"lv_obj_set_style_pad_all({var}, {knob_pad}, LV_PART_KNOB);",
                f"lv_obj_set_style_bg_opa({var}, 0, LV_PART_MAIN);",
                f"lv_obj_set_style_border_width({var}, 0, LV_PART_MAIN);",
                f"lv_obj_set_style_bg_color({var}, lv_color_hex(0x{accent:06X}), LV_PART_INDICATOR);",
                f"lv_obj_set_style_radius({var}, LV_RADIUS_CIRCLE, LV_PART_INDICATOR);",
                f"lv_obj_set_style_bg_color({var}, lv_color_white(), LV_PART_KNOB);",
                f"lv_obj_set_style_radius({var}, LV_RADIUS_CIRCLE, LV_PART_KNOB);",
                f"lv_obj_set_style_shadow_width({var}, 4, LV_PART_KNOB);",
                f"lv_obj_set_style_shadow_color({var}, lv_color_black(), LV_PART_KNOB);",
                f"lv_obj_set_style_shadow_opa({var}, 60, LV_PART_KNOB);",
            ]
        elif typ == "switch":
            lines += [
                f"lv_obj_set_style_bg_color({var}, lv_color_hex(0x{ink:06X}), LV_PART_MAIN);",
                f"lv_obj_set_style_bg_opa({var}, 56, LV_PART_MAIN);",
                f"lv_obj_set_style_bg_color({var}, lv_color_hex(0x{accent:06X}), LV_PART_INDICATOR);",
                f"lv_obj_set_style_bg_color({var}, lv_color_white(), LV_PART_KNOB);",
            ]
        elif typ == "checkbox":
            lines += [
                f"lv_obj_set_style_bg_color({var}, lv_color_hex(0x{accent:06X}), LV_PART_INDICATOR);",
                f"lv_obj_set_style_border_color({var}, lv_color_hex(0x{accent:06X}), LV_PART_INDICATOR);",
            ]
        elif typ == "arc":
            lines += [
                f"lv_obj_set_style_arc_color({var}, lv_color_hex(0x{ink:06X}), LV_PART_MAIN);",
                f"lv_obj_set_style_arc_opa({var}, 36, LV_PART_MAIN);",
                f"lv_obj_set_style_arc_color({var}, lv_color_hex(0x{accent:06X}), LV_PART_INDICATOR);",
            ]
        elif typ == "bar":
            lines += [
                f"lv_obj_set_style_bg_color({var}, lv_color_hex(0x{ink:06X}), LV_PART_MAIN);",
                f"lv_obj_set_style_bg_opa({var}, 40, LV_PART_MAIN);",
                f"lv_obj_set_style_bg_color({var}, lv_color_hex(0x{accent:06X}), LV_PART_INDICATOR);",
            ]

    def emit_node(self, lines: list[str], node: dict[str, Any], parent: str) -> None:
        # Labels are wrapped in a transparent flex box that mirrors the
        # prototype's `.label { display:flex; align-items:center }`.  A bare
        # LVGL label draws from its top edge, which shifted every text block.
        if node["type"] == "label":
            box = "b_" + cname(node["id"])
            var = "n_" + cname(node["id"])
            lines.append(f"lv_obj_t *{box} = lv_obj_create({parent});")
            lines.append(f"lv_obj_remove_flag({box}, LV_OBJ_FLAG_SCROLLABLE);")
            lines.append(f"lv_obj_set_style_bg_opa({box}, 0, 0);")
            lines.append(f"lv_obj_set_style_border_width({box}, 0, 0);")
            lines.append(f"lv_obj_set_style_pad_all({box}, 0, 0);")
            self.emit_layout(lines, box, node)
            align = {"left": "LV_FLEX_ALIGN_START", "center": "LV_FLEX_ALIGN_CENTER", "right": "LV_FLEX_ALIGN_END"}.get(
                str((node.get("style") or {}).get("text_align", "left")), "LV_FLEX_ALIGN_START"
            )
            lines.append(f"lv_obj_set_flex_flow({box}, LV_FLEX_FLOW_ROW);")
            lines.append(f"lv_obj_set_flex_align({box}, {align}, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);")
            lines.append(f"lv_obj_t *{var} = lv_label_create({box});")
            lines.append(f"lv_obj_set_size({var}, LV_SIZE_CONTENT, LV_SIZE_CONTENT);")
            self.emit_style(lines, var, node)
            font_name = (node.get("style") or {}).get("font")
            if font_name:
                size = int((self.fonts.get(font_name) or {}).get("size", 16))
                offset = int(round(size * 0.115))
                if offset:
                    lines.append(f"lv_obj_set_style_translate_y({var}, {offset}, 0);")
            lines.append(f"lv_label_set_text({var}, {cstr(self.node_text(node) or '')});")
            lines.append(f'aiui_view_add(v, "{node["id"]}", {var});')
            return

        var = self.node_create(lines, node, parent)
        self.emit_layout(lines, var, node)
        self.emit_style(lines, var, node)
        self.emit_widget_theme(lines, var, node)
        typ = node["type"]
        if typ == "button":
            text = self.node_text(node)
            if text is not None:
                lines.append(f"lv_obj_t *{var}_label = lv_label_create({var});")
                lines.append(f"lv_label_set_text({var}_label, {cstr(text)});")
                lines.append(f"lv_obj_center({var}_label);")
        for child in node.get("children") or []:
            self.emit_node(lines, child, var)
        lines.append(f'aiui_view_add(v, "{node["id"]}", {var});')

    def gen_ui_screens(self) -> None:
        h = [
            "/* @generated from the approved prototype - do not edit */",
            "#ifndef AIUI_UI_SCREENS_H",
            "#define AIUI_UI_SCREENS_H",
            '#include "aiui/lvgl_view.h"',
            "",
        ]
        build_funcs: list[tuple[dict[str, Any], str]] = []
        screen_sources: dict[str, str] = {}
        for screen in self.screens:
            sid = cname(screen["id"])
            func = "aiui_screen_" + sid + "_build"
            build_funcs.append((screen, func))
            h.append(f"void {func}(aiui_view *v);")

            # Preludes such as line point arrays belong to this screen file.
            self.file_prelude = []
            body: list[str] = []
            body += [f"void {func}(aiui_view *v)", "{"]
            body.append("    lv_obj_t *root = aiui_view_root(v);")
            self.emit_layout(body, "root", screen.get("root") or {}, is_root=True)
            self.emit_style(body, "root", screen.get("root") or {})
            body.append(f'aiui_view_add(v, "{screen["root"].get("id", screen["id"])}", root);')
            for child in (screen.get("root") or {}).get("children") or []:
                self.emit_node(body, child, "root")
            body += ["}", ""]
            prelude = "\n".join(self.file_prelude)
            source = [
                "/* @generated from the approved prototype - do not edit */",
                '#include "ui_screens.h"',
                '#include "ui_assets_gen.h"',
                '#include "ui_fonts_gen.h"',
                "",
            ]
            if prelude:
                source += [prelude, ""]
            source += body
            screen_sources[f"ui/src/screens/{sid}.c"] = "\n".join(source)
        self.file_prelude = []
        h += [
            "const aiui_screen_def *aiui_project_screens(int *count);",
            "const aiui_bind *aiui_project_binds(int *count);",
            "",
            "#endif",
        ]
        self.files["ui/include/ui_screens.h"] = "\n".join(h) + "\n"
        self.files.update(screen_sources)

        screen_defs = ", ".join(f'{{"{s["id"]}", {func}}}' for s, func in build_funcs)

        bind_entries: list[str] = []
        for screen in self.screens:
            sid = screen["id"]
            stack = [screen.get("root") or {}]
            while stack:
                node = stack.pop()
                if not isinstance(node, dict):
                    continue
                for b in self.bind_list(node):
                    prop = b.get("prop")
                    subject = b.get("subject")
                    if prop == "text":
                        desc = self.subjects.get(subject) or {}
                        if desc.get("type") == "string":
                            bind_entries.append(
                                f'    {{"{sid}", "{node["id"]}", AIUI_BIND_TEXT, {enum_subject(subject)}, NULL, NULL, 0}},'
                            )
                        elif desc.get("values"):
                            arr = f"MAP_{node['id'].upper()}"
                            values = ", ".join(cstr(v) for v in desc["values"])
                            self.map_arrays.append(f"static const char *const {arr}[] = {{{values}}};")
                            bind_entries.append(
                                f'    {{"{sid}", "{node["id"]}", AIUI_BIND_TEXT_MAP, {enum_subject(subject)}, NULL, {arr}, {len(desc["values"])}}},'
                            )
                        else:
                            fmt = b.get("fmt") or "%d"
                            bind_entries.append(
                                f'    {{"{sid}", "{node["id"]}", AIUI_BIND_TEXT_INT, {enum_subject(subject)}, {cstr(fmt)}, NULL, 0}},'
                            )
                    elif prop == "value":
                        kind = {"slider": "AIUI_BIND_SLIDER", "arc": "AIUI_BIND_ARC", "bar": "AIUI_BIND_BAR"}.get(node["type"])
                        if kind:
                            bind_entries.append(
                                f'    {{"{sid}", "{node["id"]}", {kind}, {enum_subject(subject)}, NULL, NULL, 0}},'
                            )
                    elif prop == "checked":
                        bind_entries.append(
                            f'    {{"{sid}", "{node["id"]}", AIUI_BIND_CHECKED, {enum_subject(subject)}, NULL, NULL, 0}},'
                        )
                    elif prop == "selected":
                        bind_entries.append(
                            f'    {{"{sid}", "{node["id"]}", AIUI_BIND_DROPDOWN, {enum_subject(subject)}, NULL, NULL, 0}},'
                        )
                    elif prop == "hidden":
                        bind_entries.append(
                            f'    {{"{sid}", "{node["id"]}", AIUI_BIND_HIDDEN_IF_TRUE, {enum_subject(subject)}, NULL, NULL, 0}},'
                        )
                    elif prop == "disabled":
                        bind_entries.append(
                            f'    {{"{sid}", "{node["id"]}", AIUI_BIND_DISABLED_IF_TRUE, {enum_subject(subject)}, NULL, NULL, 0}},'
                        )
                for ev in node.get("events") or []:
                    on = ev.get("on")
                    if on == "click" and ev.get("cmd"):
                        bind_entries.append(
                            f'    {{"{sid}", "{node["id"]}", AIUI_BIND_CLICK_CMD, {enum_command(ev["cmd"])}, NULL, NULL, 0}},'
                        )
                    elif on == "click" and ev.get("event"):
                        bind_entries.append(
                            f'    {{"{sid}", "{node["id"]}", AIUI_BIND_CLICK_EVENT, {enum_event(ev["event"])}, NULL, NULL, 0}},'
                        )
                    elif on in ("value_changed", "checked"):
                        if ev.get("event"):
                            bind_entries.append(
                                f'    {{"{sid}", "{node["id"]}", AIUI_BIND_VALUE_EVENT, {enum_event(ev["event"])}, NULL, NULL, 0}},'
                            )
                        elif ev.get("cmd"):
                            bind_entries.append(
                                f'    {{"{sid}", "{node["id"]}", AIUI_BIND_VALUE_CMD, {enum_command(ev["cmd"])}, NULL, NULL, 0}},'
                            )
                for child in node.get("children") or []:
                    stack.append(child)

        prelude = "\n".join(self.map_arrays)
        body = [f"static const aiui_screen_def SCREENS[] = {{{screen_defs}}};", ""]
        if bind_entries:
            body += ["static const aiui_bind BINDS[] = {"] + bind_entries + ["};", ""]
        body += [
            f"const aiui_screen_def *aiui_project_screens(int *count) {{ if (count) *count = {len(build_funcs)}; return SCREENS; }}",
            f"const aiui_bind *aiui_project_binds(int *count) {{ if (count) *count = {len(bind_entries)}; return "
            + ("BINDS" if bind_entries else "NULL") + "; }",
            "",
        ]
        c = [
            "/* @generated from the approved prototype - do not edit */",
            '#include "ui_screens.h"',
            '#include "aiui/contract_gen.h"',
            '#include "ui_assets_gen.h"',
            '#include "ui_fonts_gen.h"',
            "",
            prelude,
            "",
            "\n".join(body),
        ]
        self.files["ui/src/ui_screens.c"] = "\n".join(c)

    # -- runtime / backend ----------------------------------------------
    def gen_ui_runtime(self) -> None:
        h = [
            "/* @generated from the approved prototype - do not edit */",
            "#ifndef AIUI_UI_RUNTIME_H",
            "#define AIUI_UI_RUNTIME_H",
            '#include "lvgl.h"',
            '#include "aiui/lvgl_view.h"',
            '#include "aiui/backend.h"',
            "",
            "aiui_view *aiui_ui_create(lv_display_t *disp);",
            "aiui_view *aiui_ui_create_in(lv_display_t *disp, lv_obj_t *viewport);",
            "void aiui_ui_set_viewport(lv_obj_t *viewport);",
            "void aiui_ui_destroy(void);",
            "void aiui_ui_pump(void);",
            "const char *aiui_ui_text(const char *widget);",
            "int32_t aiui_ui_value(const char *widget);",
            "void aiui_ui_tap(const char *widget);",
            "void aiui_ui_set_value(const char *widget, int32_t value);",
            "int aiui_ui_screen(void);",
            "int aiui_ui_screen_index(const char *name);",
            "int aiui_ui_hit_test(int x, int y, char *name, size_t cap);",
            "aiui_view *aiui_ui_view(void);",
            "const aiui_backend *aiui_ui_backend(void);",
            "",
            "#endif",
        ]
        self.files["ui/include/ui_runtime.h"] = "\n".join(h) + "\n"
        screens = ", ".join(f'{{"{s["id"]}", {i}}}' for i, s in enumerate(self.screens))
        c = [
            "/* @generated from the approved prototype - do not edit */",
            '#include "ui_runtime.h"',
            '#include "ui_screens.h"',
            '#include "aiui/contract_gen.h"',
            "#include <string.h>",
            "",
            "static aiui_view *g_view;",
            "static lv_obj_t *g_viewport;",
            f"static const struct {{ const char *name; int index; }} SCREEN_INDEX[] = {{{screens}}};",
            f"static const int SCREEN_COUNT = {len(self.screens)};",
            "",
            "aiui_view *aiui_ui_create(lv_display_t *disp)",
            "{",
            "    int ns = 0, nb = 0;",
            "    const aiui_screen_def *screens = aiui_project_screens(&ns);",
            "    const aiui_bind *binds = aiui_project_binds(&nb);",
            "    aiui_view_cfg cfg;",
            "    memset(&cfg, 0, sizeof(cfg));",
            f"    cfg.width = {self.width}; cfg.height = {self.height};",
            "    cfg.screens = screens; cfg.n_screens = ns;",
            "    cfg.binds = binds; cfg.n_binds = nb;",
            "    cfg.screen_subject = AIUI_SUBJ_SCREEN;",
            "    cfg.screen_ready_event = AIUI_EV_SCREEN_READY;",
            "    cfg.display = disp;",
            "    cfg.viewport = g_viewport;",
            "    g_view = aiui_view_create(&cfg);",
            "    return g_view;",
            "}",
            "aiui_view *aiui_ui_create_in(lv_display_t *disp, lv_obj_t *viewport)",
            "{",
            "    g_viewport = viewport;",
            "    return aiui_ui_create(disp);",
            "}",
            "void aiui_ui_set_viewport(lv_obj_t *viewport) { g_viewport = viewport; }",
            "void aiui_ui_destroy(void) { aiui_view_destroy(g_view); g_view = NULL; }",
            "void aiui_ui_pump(void) { aiui_view_pump(g_view); }",
            "const char *aiui_ui_text(const char *w) { return aiui_view_text(g_view, w); }",
            "int32_t aiui_ui_value(const char *w) { return aiui_view_value(g_view, w); }",
            "void aiui_ui_tap(const char *w) { aiui_view_tap(g_view, w); }",
            "void aiui_ui_set_value(const char *w, int32_t v) { aiui_view_set_value(g_view, w, v); }",
            "int aiui_ui_screen(void) { return aiui_view_screen_index(g_view); }",
            "int aiui_ui_screen_index(const char *name)",
            "{",
            "    for (int i = 0; i < SCREEN_COUNT; i++) if (strcmp(SCREEN_INDEX[i].name, name) == 0) return SCREEN_INDEX[i].index;",
            "    return -1;",
            "}",
            "int aiui_ui_hit_test(int x, int y, char *name, size_t cap) { return aiui_view_hit_test(g_view, x, y, name, cap); }",
            "aiui_view *aiui_ui_view(void) { return g_view; }",
            "",
            "static void be_init(void) { if (g_view) aiui_ui_destroy(); aiui_ui_create(NULL); }",
            "static void be_pump(void) { aiui_ui_pump(); }",
            "static const char *be_text(const char *w) { return aiui_ui_text(w); }",
            "static int32_t be_value(const char *w) { return aiui_ui_value(w); }",
            "static void be_tap(const char *w) { aiui_ui_tap(w); }",
            "static void be_set(const char *w, int32_t v) { aiui_ui_set_value(w, v); }",
            "static int be_screen(void) { return aiui_ui_screen(); }",
            "static int be_screen_index(const char *name) { return aiui_ui_screen_index(name); }",
            "const aiui_backend *aiui_ui_backend(void)",
            "{",
            "    static const aiui_backend b = {",
            '        "generated", be_init, be_pump, be_text, be_value, be_tap, be_set, be_screen, be_screen_index',
            "    };",
            "    return &b;",
            "}",
            "",
        ]
        self.files["ui/src/ui_runtime.c"] = "\n".join(c)

    # -- review panel descriptors -----------------------------------------
    def gen_review_panel(self) -> None:
        panel = self.panel or {}
        controls = panel.get("controls") or []
        groups = panel.get("groups") or []
        steps = panel.get("checklist") or []
        input_mode = panel.get("input") or "touch"
        touch = panel.get("touch") or {}
        gestures = [k for k in ("tap", "long_press", "swipe", "multi_touch") if touch.get(k)]
        input_label = input_mode + (" (" + ", ".join(gestures) + ")" if gestures else "")
        if input_mode == "touch":
            input_label += " - mouse simulates finger"

        screen_index = {s.get("id"): i for i, s in enumerate(panel.get("screens") or [])}

        def target_for(control: dict[str, Any]) -> tuple[str, str]:
            kind = control.get("kind")
            if kind == "command":
                return "REVIEW_KIND_COMMAND", enum_command(control.get("command", ""))
            if kind == "event":
                return "REVIEW_KIND_EVENT", enum_event(control.get("event", ""))
            if kind == "subject":
                return "REVIEW_KIND_SUBJECT", enum_subject(control.get("subject", ""))
            return "REVIEW_KIND_SCREEN", str(screen_index.get(control.get("screen"), 0))

        control_enum = {
            "button": "REVIEW_CONTROL_BUTTON",
            "slider": "REVIEW_CONTROL_SLIDER",
            "switch": "REVIEW_CONTROL_SWITCH",
            "number": "REVIEW_CONTROL_NUMBER",
            "select": "REVIEW_CONTROL_SELECT",
            "text": "REVIEW_CONTROL_NUMBER",
        }
        c = [
            "/* @generated from panel.json - do not edit */",
            '#include "review_panel.h"',
            '#include "aiui/contract_gen.h"',
            "",
            "static const review_control_def CONTROLS[] = {",
        ]
        for control in controls:
            kind_enum, target = target_for(control)
            ctrl = control_enum.get(control.get("control") or "button", "REVIEW_CONTROL_BUTTON")
            c.append(
                "    {"
                f".id={cstr(control.get('id'))}, .screen={cstr(control.get('screen'))}, "
                f".label={cstr(control.get('label'))}, .hint={cstr(control.get('hint'))}, "
                f".group={cstr(control.get('group'))}, .unit={cstr(control.get('unit'))}, "
                f".widget={cstr(control.get('widget'))}, "
                f".kind={kind_enum}, .control={ctrl}, .target={target}, "
                f".min={int(control.get('min') or 0)}, .max={int(control.get('max') or 0)}, "
                f".order={int(control.get('order') or 0)}, .primary={1 if control.get('primary') else 0}, "
                f".danger={1 if control.get('danger') else 0}"
                "},"
            )
        c += ["};", "", "static const review_group_def GROUPS[] = {"]
        for group in groups:
            c.append(
                f"    {{.id={cstr(group.get('id'))}, .label={cstr(group.get('label'))}, .order={int(group.get('order') or 0)}}},"
            )
        c += ["};", "", "static const review_step_def STEPS[] = {"]
        for step in steps:
            c.append(
                f"    {{.screen={cstr(step.get('screen'))}, .step={cstr(step.get('step'))}, "
                f".expect={cstr(step.get('expect'))}, .control={cstr(step.get('control'))}}},"
            )
        c += [
            "};",
            "",
            "const review_panel_def REVIEW_PANEL = {",
            f"    .title={cstr(panel.get('project') or self.spec.get('meta', {}).get('name', 'project'))},",
            f"    .input_label={cstr(input_label)},",
            '    .report_hint="Open report.html for the full report; this is simulator acceptance.",',
            "    .controls=CONTROLS, .n_controls=(int)(sizeof(CONTROLS)/sizeof(CONTROLS[0])),",
            "    .groups=GROUPS, .n_groups=(int)(sizeof(GROUPS)/sizeof(GROUPS[0])),",
            "    .steps=STEPS, .n_steps=(int)(sizeof(STEPS)/sizeof(STEPS[0])),",
            "};",
            "",
        ]
        self.files["ui/src/review_panel_gen.c"] = "\n".join(c)

    # -- assets ----------------------------------------------------------
    def gen_assets(self) -> None:
        images = [(aid, a) for aid, a in self.assets.items() if a.get("kind") in ("image", "icon")]
        if not images:
            self.files["ui/include/ui_assets_gen.h"] = (
                "#ifndef AIUI_ASSETS_GEN_H\n#define AIUI_ASSETS_GEN_H\n#endif\n"
            )
            self.files["ui/src/ui_assets_gen.c"] = (
                "/* @generated: no image assets */\n#include \"ui_assets_gen.h\"\n"
            )
            return
        if read_png is None:
            raise AIUIError("E_PNG", "middleware.tooling.vision.png is unavailable", "the component checkout is incomplete")
        header = ["#ifndef AIUI_ASSETS_GEN_H", "#define AIUI_ASSETS_GEN_H", '#include "lvgl.h"', ""]
        source = [
            "/* @generated from the approved prototype assets - do not edit */",
            '#include "ui_assets_gen.h"',
            "",
        ]
        for aid, asset in images:
            path = (self.project.design_dir / asset["path"]).resolve()
            if not path.is_file():
                raise AIUIError("E_ASSET", f"asset not found: {path}", "fix assets[].path")
            if path.suffix.lower() != ".png":
                self.warnings.append(f"asset {aid!r} is not PNG; skipped (P1 adds more formats)")
                continue
            img = read_png(path)
            symbol = f"aiui_img_{aid}"
            data = []
            for y in range(img.height):
                for x in range(img.width):
                    r, g, b, a = img.pixel(x, y)
                    data.append(f"0x{(a << 24) | (r << 16) | (g << 8) | b:08X}u")
            rows = []
            for i in range(0, len(data), 12):
                rows.append("    " + ", ".join(data[i:i + 12]) + ",")
            source += [
                f"static const uint32_t {symbol.upper()}_DATA[] = {{",
                *rows,
                "};",
                "",
                f"const lv_image_dsc_t {symbol} = {{",
                f"    .header = {{ .magic = LV_IMAGE_HEADER_MAGIC, .cf = LV_COLOR_FORMAT_ARGB8888, .w = {img.width}, .h = {img.height}, .stride = {img.width * 4} }},",
                f"    .data_size = sizeof({symbol.upper()}_DATA),",
                f"    .data = (const uint8_t *){symbol.upper()}_DATA,",
                "};",
                "",
            ]
            header.append(f"LV_IMAGE_DECLARE({symbol});")
        header.append("")
        header.append("#endif")
        self.files["ui/include/ui_assets_gen.h"] = "\n".join(header) + "\n"
        self.files["ui/src/ui_assets_gen.c"] = "\n".join(source) + "\n"

    # -- sim -------------------------------------------------------------
    def key_cmd(self, patterns: list[str]) -> str | None:
        for cmd in self.contract.get("commands") or []:
            name = cmd["name"].upper()
            if any(p in name for p in patterns):
                return cmd["name"]
        return None

    def gen_sim(self) -> None:
        up = self.key_cmd(["UP", "INC", "NEXT", "PLUS"])
        down = self.key_cmd(["DOWN", "DEC", "PREV", "MINUS"])
        back = self.key_cmd(["BACK", "HOME", "CLOSE", "CANCEL"])
        push = self.key_cmd(["PUSH", "OK", "CONFIRM", "ENTER", "SELECT"])
        subjects = list(self.subjects.values())
        c = [
            "/* @generated from the approved prototype - do not edit */",
            '#include "sim_app.h"',
            '#include "ui_runtime.h"',
            '#include "app.h"',
            '#include "aiui.h"',
            '#include "aiui/contract_gen.h"',
            "#include <stdio.h>",
            "#include <string.h>",
            "",
            "static int post_cmd(const char *name, int32_t arg)",
            "{",
            "    aiui_id id = aiui_cmd_by_name(name);",
            "    if (id == AIUI_ID_NONE) return -1;",
            "    return aiui_post_cmd(id, arg) ? 0 : -1;",
            "}",
            "static int post_event(const char *name, int32_t arg)",
            "{",
            "    aiui_id id = aiui_event_by_name(name);",
            "    if (id == AIUI_ID_NONE) return -1;",
            "    return aiui_post_event(id, arg) ? 0 : -1;",
            "}",
            "static int tap(const char *w) { aiui_ui_tap(w); return 0; }",
            "static int set_widget(const char *w, int32_t v) { aiui_ui_set_value(w, v); return 0; }",
            "",
            "static void json_escape(char *dst, size_t cap, const char *src)",
            "{",
            "    size_t n = 0;",
            "    if (!cap) return;",
            "    if (!src) src = \"\";",
            "    for (; *src && n + 1 < cap; src++) {",
            "        unsigned char c = (unsigned char)*src;",
            "        if (c == '\"' || c == '\\\\') { if (n + 2 >= cap) break; dst[n++] = '\\\\'; dst[n++] = (char)c; }",
            "        else if (c == '\\n') { if (n + 2 >= cap) break; dst[n++] = '\\\\'; dst[n++] = 'n'; }",
            "        else if (c == '\\r') { if (n + 2 >= cap) break; dst[n++] = '\\\\'; dst[n++] = 'r'; }",
            "        else if (c == '\\t') { if (n + 2 >= cap) break; dst[n++] = '\\\\'; dst[n++] = 't'; }",
            "        else if (c < 0x20) { if (n + 6 >= cap) break; n += (size_t)snprintf(dst + n, cap - n, \"\\\\u%04x\", c); }",
            "        else dst[n++] = (char)c;",
            "    }",
            "    dst[n] = '\\0';",
            "}",
            "",
            "static int state(char *buf, size_t cap)",
            "{",
            "    const aiui_schema_t *s = aiui_schema();",
            "    size_t n = 0;",
            '    n += (size_t)snprintf(buf + n, cap - n, "{");',
            "    int first = 1;",
            "    for (uint16_t i = 0; i < s->n_subjects && n + 1 < cap; i++) {",
            "        aiui_state st;",
            "        if (!aiui_latest(i, &st)) continue;",
            '        n += (size_t)snprintf(buf + n, cap - n, "%s\\"%s\\":", first ? "" : ",", s->subjects[i].name);',
            "        first = 0;",
            "        if (st.type == AIUI_VAL_STR) {",
            '            n += (size_t)snprintf(buf + n, cap - n, "\\"%s\\"", st.v.s ? st.v.s : "");',
            "        } else if (st.type == AIUI_VAL_BOOL) {",
            '            n += (size_t)snprintf(buf + n, cap - n, "%s", st.v.b ? "true" : "false");',
            "        } else {",
            '            n += (size_t)snprintf(buf + n, cap - n, "%d", (int)st.v.i);',
            "        }",
            "    }",
            '    n += (size_t)snprintf(buf + n, cap - n, "}");',
            "    buf[n < cap ? n : cap - 1] = '\\0';",
            "    return 0;",
            "}",
            "",
            "static int widgets(char *buf, size_t cap)",
            "{",
            "    size_t n = 0;",
            "    int count = aiui_view_widget_count(aiui_ui_view());",
            "    for (int i = 0; i < count && n + 1 < cap; i++) {",
            "        const char *nm = aiui_view_widget_name(aiui_ui_view(), i);",
            '        n += (size_t)snprintf(buf + n, cap - n, "%s%s", n ? "," : "", nm ? nm : "");',
            "    }",
            "    buf[n < cap ? n : cap - 1] = '\\0';",
            "    return 0;",
            "}",
            "",
            "static void init(lv_display_t *disp) { aiui_app_init(); aiui_ui_create(disp); }",
            "static void tick(void) { aiui_app_tick(); aiui_ui_pump(); }",
            "",
            "#include <stdlib.h>",
            "",
            "static int set_state(const char *name, const char *value)",
            "{",
            "    aiui_id id = aiui_subject_by_name(name);",
            "    const aiui_schema_t *s = aiui_schema();",
            "    if (id == AIUI_ID_NONE || !s || id >= s->n_subjects) return -1;",
            "    static char bufs[4][AIUI_STR_LEN];",
            "    static int slot;",
            "    if (s->subjects[id].type == AIUI_VAL_INT) aiui_pub_i(id, (int32_t)strtol(value, NULL, 10));",
            "    else if (s->subjects[id].type == AIUI_VAL_BOOL) aiui_pub_b(id, (value[0] == '1' || value[0] == 't' || value[0] == 'T'));",
            "    else { char *b = bufs[slot++ & 3]; snprintf(b, AIUI_STR_LEN, \"%s\", value); aiui_pub_s(id, b); }",
            "    return 0;",
            "}",
            "",
            "static const char *obj_type(lv_obj_t *obj)",
            "{",
            "    if (lv_obj_check_type(obj, &lv_label_class)) return \"label\";",
            "    if (lv_obj_check_type(obj, &lv_button_class)) return \"button\";",
            "    if (lv_obj_check_type(obj, &lv_image_class)) return \"image\";",
            "    if (lv_obj_check_type(obj, &lv_slider_class)) return \"slider\";",
            "    if (lv_obj_check_type(obj, &lv_arc_class)) return \"arc\";",
            "    if (lv_obj_check_type(obj, &lv_bar_class)) return \"bar\";",
            "    if (lv_obj_check_type(obj, &lv_switch_class)) return \"switch\";",
            "    if (lv_obj_check_type(obj, &lv_checkbox_class)) return \"checkbox\";",
            "    if (lv_obj_check_type(obj, &lv_dropdown_class)) return \"dropdown\";",
            "    if (lv_obj_check_type(obj, &lv_roller_class)) return \"roller\";",
            "    return \"obj\";",
            "}",
            "",
            "static void tree_node(lv_obj_t *obj, char *buf, size_t cap, size_t *n, const aiui_view *view)",
            "{",
            "    lv_area_t a; lv_obj_get_coords(obj, &a);",
            "    const char *name = aiui_view_name_of((aiui_view *)view, obj);",
            "    const char *cls = obj_type(obj);",
            "    *n += (size_t)snprintf(buf + *n, cap - *n, \"{\\\"type\\\":\\\"%s\\\",\\\"name\\\":\\\"%s\\\",\\\"x\\\":%d,\\\"y\\\":%d,\\\"w\\\":%d,\\\"h\\\":%d,\\\"hidden\\\":%s\",",
            "        cls, name ? name : \"\", (int)a.x1, (int)a.y1, (int)(a.x2 - a.x1 + 1), (int)(a.y2 - a.y1 + 1),",
            "        lv_obj_has_flag(obj, LV_OBJ_FLAG_HIDDEN) ? \"true\" : \"false\");",
            "    if (lv_obj_check_type(obj, &lv_label_class)) {",
            "        const char *t = lv_label_get_text(obj);",
            "        char esc[512]; json_escape(esc, sizeof(esc), t);",
            "        *n += (size_t)snprintf(buf + *n, cap - *n, \",\\\"text\\\":\\\"%s\\\"\", esc);",
            "    } else if (lv_obj_check_type(obj, &lv_slider_class)) {",
            "        *n += (size_t)snprintf(buf + *n, cap - *n, \",\\\"value\\\":%d\", (int)lv_slider_get_value(obj));",
            "    } else if (lv_obj_check_type(obj, &lv_arc_class)) {",
            "        *n += (size_t)snprintf(buf + *n, cap - *n, \",\\\"value\\\":%d\", (int)lv_arc_get_value(obj));",
            "    } else if (lv_obj_check_type(obj, &lv_bar_class)) {",
            "        *n += (size_t)snprintf(buf + *n, cap - *n, \",\\\"value\\\":%d\", (int)lv_bar_get_value(obj));",
            "    } else if (lv_obj_check_type(obj, &lv_switch_class) || lv_obj_check_type(obj, &lv_checkbox_class)) {",
            "        *n += (size_t)snprintf(buf + *n, cap - *n, \",\\\"checked\\\":%s\", lv_obj_has_state(obj, LV_STATE_CHECKED) ? \"true\" : \"false\");",
            "    }",
            "    uint32_t count = lv_obj_get_child_count(obj);",
            "    *n += (size_t)snprintf(buf + *n, cap - *n, \",\\\"children\\\":[\");",
            "    for (uint32_t i = 0; i < count; i++) {",
            "        if (i) *n += (size_t)snprintf(buf + *n, cap - *n, \",\");",
            "        tree_node(lv_obj_get_child(obj, (int32_t)i), buf, cap, n, view);",
            "    }",
            "    *n += (size_t)snprintf(buf + *n, cap - *n, \"]}\") ;",
            "}",
            "",
            "static int tree(char *buf, size_t cap)",
            "{",
            "    size_t n = 0;",
            "    lv_obj_t *root = aiui_view_root(aiui_ui_view());",
            "    tree_node(root ? root : lv_screen_active(), buf, cap, &n, aiui_ui_view());",
            "    buf[n < cap ? n : cap - 1] = '\\0';",
            "    return 0;",
            "}",
            "",
            "static int perf(char *buf, size_t cap)",
            "{",
            "    lv_mem_monitor_t m; lv_mem_monitor(&m);",
            "    snprintf(buf, cap, \"{\\\"heap_total\\\":%u,\\\"heap_free\\\":%u,\\\"heap_used\\\":%u,\\\"heap_max\\\":%u,\\\"heap_frag\\\":%u,\\\"writes\\\":%u,\\\"coalesced\\\":%u,\\\"cmd_overflow\\\":%u}\",",
            "        (unsigned)m.total_size, (unsigned)m.free_size, (unsigned)(m.total_size - m.free_size),",
            "        (unsigned)m.max_used, (unsigned)m.frag_pct, aiui_stat_writes(), aiui_stat_coalesced(), aiui_stat_cmd_overflow());",
            "    return 0;",
            "}",
            "",
            "static int screen_index(const char *name) { return aiui_ui_screen_index(name); }",
            "static int set_screen(int index) { aiui_view_set_screen(aiui_ui_view(), index); return 0; }",
            "",
            "static const sim_app_t APP = {",
            f'    "{cstr((self.spec.get("meta") or {}).get("name", "aiui"))[1:-1]}", {self.width}, {self.height},',
            f'    {cstr(up) if up else "NULL"}, {cstr(down) if down else "NULL"}, {cstr(push) if push else "NULL"}, {cstr(back) if back else "NULL"},',
            "    init, tick, post_cmd, post_event, tap, set_widget, state, widgets,",
            "    tree, perf, aiui_ui_screen, screen_index, set_screen, set_state",
            "};",
            "const sim_app_t *sim_app(void) { return &APP; }",
            "",
        ]
        self.files["sim/sim_app.c"] = "\n".join(c)

    # -- tests -----------------------------------------------------------
    def gen_tests(self) -> None:
        self.files["tests/test_display.c"] = (
            '#include "lvgl.h"\n#include <stdlib.h>\n\n'
            "static void aiui_test_flush(lv_display_t *d, const lv_area_t *a, uint8_t *px) { (void)a; (void)px; lv_display_flush_ready(d); }\n"
            "lv_display_t *aiui_test_display(int w, int h)\n{\n"
            "    lv_init();\n"
            "    lv_display_t *d = lv_display_create(w, h);\n"
            "    uint32_t *buf = malloc((size_t)w * h * 4);\n"
            "    lv_display_set_buffers(d, buf, NULL, (uint32_t)(w * h * 4), LV_DISPLAY_RENDER_MODE_PARTIAL);\n"
            "    lv_display_set_flush_cb(d, aiui_test_flush);\n"
            "    return d;\n}\n"
        )
        subjects = list(self.subjects.values())
        contract_test = [
            '#include "aiui/schema.h"',
            '#include "aiui/contract_gen.h"',
            "#include <assert.h>",
            "#include <string.h>",
            "#include <stdio.h>",
            "",
            "int main(void)",
            "{",
            "    const aiui_schema_t *s = aiui_schema();",
            f"    assert(s->n_subjects == AIUI_SUBJ_COUNT);",
            f"    assert(s->n_cmds == AIUI_CMD_COUNT);",
            f"    assert(s->n_events == AIUI_EV_COUNT);",
            '    assert(strcmp(aiui_subject_name(AIUI_SUBJ_SCREEN), "SCREEN") == 0);',
            '    assert(strcmp(aiui_event_name(AIUI_EV_SCREEN_READY), "SCREEN_READY") == 0);',
        ]
        for subj in subjects:
            contract_test.append(
                f'    assert(strcmp(aiui_subject_name({enum_subject(subj["name"])}), {cstr(subj["name"])}) == 0);'
            )
        for cmd in self.contract.get("commands") or []:
            contract_test.append(
                f'    assert(strcmp(aiui_cmd_name({enum_command(cmd["name"])}), {cstr(cmd["name"])}) == 0);'
            )
        for ev in self.contract.get("events") or []:
            contract_test.append(
                f'    assert(strcmp(aiui_event_name({enum_event(ev["name"])}), {cstr(ev["name"])}) == 0);'
            )
        for subj in subjects:
            if subj.get("type") == "int" and isinstance(subj.get("min"), int) and isinstance(subj.get("max"), int):
                lo, hi = subj["min"], subj["max"]
                contract_test.append(
                    f"    assert(aiui_clamp_i({enum_subject(subj['name'])}, {hi + 1}) == {hi});"
                )
                contract_test.append(
                    f"    assert(aiui_clamp_i({enum_subject(subj['name'])}, {lo - 1}) == {lo});"
                )
        contract_test += ["    puts(\"contract OK\");", "    return 0;", "}", ""]
        self.files["tests/m/test_contract.c"] = "\n".join(contract_test)

        ui_test = [
            '#include "lvgl.h"',
            '#include "aiui.h"',
            '#include "aiui/contract_gen.h"',
            '#include "ui_runtime.h"',
            '#include "ui_screens.h"',
            '#include "app.h"',
            "#include <assert.h>",
            "#include <stdio.h>",
            "#include <string.h>",
            "",
            "lv_display_t *aiui_test_display(int w, int h);",
            "",
            "int main(void)",
            "{",
            f"    lv_display_t *disp = aiui_test_display({self.width}, {self.height});",
            "    aiui_app_init();",
            "    aiui_ui_create(disp);",
            "    int ns = 0, nb = 0;",
            "    const aiui_screen_def *screens = aiui_project_screens(&ns);",
            "    const aiui_bind *binds = aiui_project_binds(&nb);",
            "    for (int s = 0; s < ns; s++) {",
            "        aiui_view_set_screen(aiui_ui_view(), s);",
            "        aiui_ui_pump();",
            "        for (int i = 0; i < nb; i++) {",
            "            const aiui_bind *b = &binds[i];",
            "            if (b->screen && b->screen[0] && strcmp(b->screen, screens[s].name) != 0) continue;",
            "            if (b->kind == AIUI_BIND_CLICK_CMD) {",
            "                aiui_ui_tap(b->widget);",
            "                aiui_cmd c;",
            "                while (aiui_pop_cmd(&c)) { }",
            "            } else if (b->kind == AIUI_BIND_VALUE_EVENT || b->kind == AIUI_BIND_VALUE_CMD) {",
            "                aiui_ui_set_value(b->widget, 1);",
            "                aiui_event e;",
            "                while (aiui_pop_event(&e)) { }",
            "            }",
            "        }",
            "    }",
            "    lv_mem_monitor_t before, after;",
            "    lv_mem_monitor(&before);",
            "    for (int i = 0; i < 200; i++) { aiui_view_set_screen(aiui_ui_view(), i % ns); aiui_ui_pump(); }",
            "    lv_mem_monitor(&after);",
            "    printf(\"screens=%d binds=%d heap free before=%u after=%u\\n\", ns, nb, (unsigned)before.free_size, (unsigned)after.free_size);",
            "    assert(after.free_size + 4096 >= before.free_size);",
            "    aiui_ui_destroy();",
            '    puts("ui OK");',
            "    return 0;",
            "}",
            "",
        ]
        self.files["tests/v/test_ui.c"] = "\n".join(ui_test)

        # Scenario runner: split each prototype scenario into the V-only and
        # M-only projections.  A single mixed scenario is also kept in
        # tests/scenarios/gen for the end-to-end verifier over the sim pipe.
        nav_map = {edge.get("cmd"): self.screen_index.get(edge.get("screen")) for edge in (self.spec.get("nav") or [])}

        def v_variant(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            # A command/event that V cannot synthesize makes later state-derived
            # widget expectations meaningless in a V-only run.
            unsupported = False
            for step in steps:
                if "cmd" in step:
                    idx = nav_map.get(step["cmd"])
                    if idx is not None:
                        out.append({"dir": "m2v", "subj": "SCREEN", "v": idx})
                    else:
                        unsupported = True
                    continue
                if "event" in step:
                    unsupported = True
                    continue
                if "tap" in step:
                    out.append({"dir": "tap", "widget": step["tap"]})
                elif "set" in step:
                    out.append({"dir": "set", "widget": step["set"], "v": step.get("value", 0)})
                elif "expect" in step:
                    expect = step["expect"] or {}
                    if "screen" in expect:
                        out.append({"dir": "expect_screen", "screen": expect["screen"]})
                    if "widget" in expect and not unsupported:
                        if "text" in expect:
                            out.append({"dir": "expect_widget", "widget": expect["widget"], "text": expect["text"]})
                        if "value" in expect:
                            out.append({"dir": "expect_widget", "widget": expect["widget"], "v": expect["value"]})
            has_check = any(line["dir"].startswith("expect") for line in out)
            return out if has_check else []

        def m_variant(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
            out: list[dict[str, Any]] = []
            dirty = False
            for step in steps:
                if "cmd" in step:
                    out.append({"dir": "cmd", "cmd": step["cmd"], **({"arg": step["arg"]} if step.get("arg") is not None else {})})
                elif "event" in step:
                    out.append({"dir": "event", "event": step["event"], **({"arg": step["arg"]} if step.get("arg") is not None else {})})
                elif "tap" in step or "set" in step:
                    dirty = True
                elif "expect" in step:
                    expect = step["expect"] or {}
                    if "screen" in expect:
                        idx = self.screen_index.get(expect["screen"])
                        if idx is not None:
                            out.append({"dir": "expect_state", "subj": "SCREEN", "v": idx})
                    elif "subject" in expect and not dirty:
                        out.append({"dir": "expect_state", "subj": expect["subject"], "v": expect.get("value")})
            has_check = any(line["dir"].startswith("expect") for line in out)
            return out if has_check else []

        scenario_c = [
            '#include "aiui/scenario.h"',
            '#include "ui_runtime.h"',
            '#include "app.h"',
            "#include <stdio.h>",
            "#include <string.h>",
            "",
            "static void emit(void *ctx, const char *text) { (void)ctx; fputs(text, stdout); }",
            "",
        ]
        jobs: list[tuple[str, str, str]] = []
        for i, scenario in enumerate(self.spec.get("scenarios") or []):
            raw_name = scenario.get("name") or f"scenario_{i}"
            name = cname(raw_name)
            v_lines = v_variant(scenario.get("steps") or [])
            m_lines = m_variant(scenario.get("steps") or [])
            if v_lines:
                var = f"SV_{name.upper()}"
                body = "\n".join(json.dumps(step, ensure_ascii=False, separators=(",", ":")) for step in v_lines)
                scenario_c.append(f'static const char {var}[] = {cstr(body)};')
                jobs.append(("v", raw_name, var))
            if m_lines:
                var = f"SM_{name.upper()}"
                body = "\n".join(json.dumps(step, ensure_ascii=False, separators=(",", ":")) for step in m_lines)
                scenario_c.append(f'static const char {var}[] = {cstr(body)};')
                jobs.append(("m", raw_name, var))
        scenario_c += [
            "",
            "int main(void)",
            "{",
            "    aiui_report rep = { emit, NULL };",
            "    aiui_app_hooks hooks = { aiui_app_init, aiui_app_tick };",
            "    const aiui_backend *be = aiui_ui_backend();",
            "    int failures = 0;",
        ]
        for kind, raw_name, var in jobs:
            runner = "aiui_run_v_buffer" if kind == "v" else "aiui_run_m_buffer"
            extra = ", be" if kind == "v" else ", &hooks"
            scenario_c += [
                f'    printf("--- {kind}/%s ---\\n", {cstr(raw_name)});',
                f"    failures += {runner}({var}, sizeof({var}) - 1{extra}, &rep);",
            ]
        scenario_c += [
            "    printf(\"scenario failures: %d\\n\", failures);",
            "    return failures ? 1 : 0;",
            "}",
            "",
        ]
        self.files["tests/v/test_scenarios.c"] = "\n".join(scenario_c)

        fuzz = [
            '#include "lvgl.h"',
            '#include "aiui.h"',
            '#include "aiui/contract_gen.h"',
            '#include "ui_runtime.h"',
            '#include "ui_screens.h"',
            '#include "app.h"',
            "#include <stdio.h>",
            "#include <stdint.h>",
            "",
            "lv_display_t *aiui_test_display(int w, int h);",
            "",
            "static uint32_t rng = 0x12345678u;",
            "static uint32_t next(void) { rng = rng * 1664525u + 1013904223u; return rng; }",
            "",
            "int main(void)",
            "{",
            f"    lv_display_t *disp = aiui_test_display({self.width}, {self.height});",
            "    aiui_app_init();",
            "    aiui_ui_create(disp);",
            "    const aiui_schema_t *s = aiui_schema();",
            "    int ns = 0;",
            "    aiui_project_screens(&ns);",
            "    for (int i = 0; i < 10000; i++) {",
            "        uint32_t r = next();",
            "        switch (r & 3u) {",
            "        case 0: aiui_post_cmd((aiui_id)(r % s->n_cmds), (int32_t)(r >> 8)); break;",
            "        case 1: aiui_post_event((aiui_id)(r % s->n_events), (int32_t)(r >> 8)); break;",
            "        case 2: if (ns > 1) aiui_view_set_screen(aiui_ui_view(), (int)(r % (uint32_t)ns)); break;",
            "        default: aiui_pub_i((aiui_id)(r % s->n_subjects), (int32_t)(r >> 8)); break;",
            "        }",
            "        aiui_app_tick();",
            "        aiui_ui_pump();",
            "    }",
            "    printf(\"fuzz ok, cmd_overflow=%u coalesced=%u\\n\", aiui_stat_cmd_overflow(), aiui_stat_coalesced());",
            "    aiui_ui_destroy();",
            "    return aiui_stat_cmd_overflow() == 0 ? 0 : 1;",
            "}",
            "",
        ]
        self.files["tests/fuzz/test_fuzz.c"] = "\n".join(fuzz)

        # Native pointer test: push real SDL mouse events through LVGL's SDL
        # indev.  This is the regression test for the simulator stealing events
        # or never running lv_timer_handler.
        input_test = [
            '#include <SDL2/SDL.h>',
            '#include "lvgl.h"',
            '#include "aiui.h"',
            '#include "aiui/contract_gen.h"',
            '#include "aiui/lvgl_view.h"',
            '#include "app.h"',
            '#include "ui_runtime.h"',
            '#include "port_sdl.h"',
            '#include <stdio.h>',
            '#include <stdlib.h>',
            '',
            'static void push_mouse(uint32_t wid, uint32_t type, int x, int y)',
            '{',
            '    SDL_Event ev;',
            '    SDL_zero(ev);',
            '    ev.type = type;',
            '    ev.button.windowID = wid;',
            '    ev.button.which = 0;',
            '    ev.button.button = SDL_BUTTON_LEFT;',
            '    ev.button.state = (type == SDL_MOUSEBUTTONDOWN) ? SDL_PRESSED : SDL_RELEASED;',
            '    ev.button.clicks = 1;',
            '    ev.button.x = x;',
            '    ev.button.y = y;',
            '    ev.motion.x = x;',
            '    ev.motion.y = y;',
            '    SDL_PushEvent(&ev);',
            '}',
            '',
            'int main(void)',
            '{',
            '    SDL_setenv("SDL_VIDEODRIVER", "dummy", 1);',
            '    lv_init();',
            f'    lv_display_t *disp = port_sdl_init({self.width}, {self.height}, "input-test");',
            '    if (!disp) { printf("no display\\n"); return 1; }',
            '    aiui_app_init();',
            '    aiui_ui_create(disp);',
            '    aiui_app_tick();',
            '    aiui_ui_pump();',
            '    lv_obj_t *btn = aiui_view_obj(aiui_ui_view(), "btn_plus");',
            '    if (!btn) { printf("btn_plus missing\\n"); return 1; }',
            '    lv_area_t a; lv_obj_get_coords(btn, &a);',
            '    int x = (int)((a.x1 + a.x2) / 2), y = (int)((a.y1 + a.y2) / 2);',
            '    SDL_Window *win = lv_sdl_window_get_window(disp);',
            '    uint32_t wid = SDL_GetWindowID(win);',
            '    aiui_state st; aiui_latest(AIUI_SUBJ_TARGET_C, &st); int before = st.v.i;',
            '    push_mouse(wid, SDL_MOUSEBUTTONDOWN, x, y);',
            '    SDL_Delay(15);',
            '    aiui_app_tick(); aiui_ui_pump();',
            '    push_mouse(wid, SDL_MOUSEBUTTONUP, x, y);',
            '    SDL_Delay(15);',
            '    for (int i = 0; i < 20; i++) { aiui_app_tick(); aiui_ui_pump(); SDL_Delay(5); }',
            '    aiui_latest(AIUI_SUBJ_TARGET_C, &st); int after = st.v.i;',
            '    printf("input: btn_plus %d,%d before=%d after=%d\\n", x, y, before, after);',
            '    return after == before + 1 ? 0 : 1;',
            '}',
            '',
        ]
        self.files["tests/v/test_input.c"] = "\n".join(input_test)

    # -- cmake -----------------------------------------------------------
    def gen_cmake(self) -> None:
        cmake = f'''cmake_minimum_required(VERSION 3.16)
project(aiui_generated C)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)

option(AIUI_SANITIZE "Build with AddressSanitizer" OFF)
if(AIUI_SANITIZE)
  add_compile_options(-fsanitize=address -fno-omit-frame-pointer -g)
  add_link_options(-fsanitize=address)
endif()

# Component root: installed under .aiui/component, or this repo's checkout.
set(AIUI_ROOT "${{CMAKE_CURRENT_SOURCE_DIR}}/../.aiui/component" CACHE PATH "aiui component root")
if(NOT EXISTS "${{AIUI_ROOT}}/middleware")
  set(AIUI_ROOT "${{CMAKE_CURRENT_SOURCE_DIR}}/.." CACHE PATH "aiui component root")
endif()
if(NOT EXISTS "${{AIUI_ROOT}}/middleware")
  set(AIUI_ROOT "${{CMAKE_CURRENT_SOURCE_DIR}}/../.." CACHE PATH "aiui component root")
endif()

set(AIUI_PROJECT "${{CMAKE_CURRENT_SOURCE_DIR}}/.." CACHE PATH "generated project")
if(NOT DEFINED AIUI_LVGL_DIR)
  if(EXISTS "${{AIUI_ROOT}}/tools/opt/lvgl-9.5.0/lvgl.h")
    set(AIUI_LVGL_DIR "${{AIUI_ROOT}}/tools/opt/lvgl-9.5.0" CACHE PATH "LVGL 9.5 source")
  elseif(EXISTS "${{AIUI_PROJECT}}/.aiui/vendor/lvgl/9.5.0/lvgl.h")
    set(AIUI_LVGL_DIR "${{AIUI_PROJECT}}/.aiui/vendor/lvgl/9.5.0" CACHE PATH "LVGL 9.5 source")
  else()
    set(AIUI_LVGL_DIR "${{AIUI_ROOT}}/middleware/tooling/engine/vendor/lvgl" CACHE PATH "LVGL 9.5 source")
  endif()
endif()
set(AIUI_LVGL_CONF_DIR "${{AIUI_ROOT}}/middleware/tooling/engine" CACHE PATH "lv_conf.h directory")
if(NOT DEFINED AIUI_SDL2_DIR AND EXISTS "${{AIUI_ROOT}}/tools/sysroot")
  set(AIUI_SDL2_DIR "${{AIUI_ROOT}}/tools/sysroot" CACHE PATH "SDL2 prefix")
endif()

include("${{AIUI_ROOT}}/middleware/tooling/engine/aiui_sim.cmake")
aiui_sim_add(sim_sdl)
aiui_review_add(sim_review)

enable_testing()
aiui_test_add(test_contract ../tests/m/test_contract.c)
aiui_test_add(test_ui ../tests/v/test_ui.c)
if(EXISTS "${{CMAKE_CURRENT_SOURCE_DIR}}/../tests/v/test_scenarios.c")
  aiui_test_add(test_scenarios ../tests/v/test_scenarios.c)
  add_test(NAME scenarios COMMAND test_scenarios)
endif()
if(EXISTS "${{CMAKE_CURRENT_SOURCE_DIR}}/../tests/fuzz/test_fuzz.c")
  aiui_test_add(test_fuzz ../tests/fuzz/test_fuzz.c)
  add_test(NAME fuzz COMMAND test_fuzz)
endif()
if(EXISTS "${{CMAKE_CURRENT_SOURCE_DIR}}/../tests/v/test_input.c")
  aiui_test_add(test_input ../tests/v/test_input.c "${{AIUI_ROOT}}/middleware/tooling/engine/port/sdl/port_sdl.c")
  add_test(NAME input COMMAND test_input)
endif()
add_test(NAME contract COMMAND test_contract)
add_test(NAME ui COMMAND test_ui)
'''
        self.files["sim/CMakeLists.txt"] = cmake

    # -- orchestrate -----------------------------------------------------
    def generate(self) -> GenResult:
        self.gen_app_model()
        self.gen_presenter()
        self.gen_ui_screens()
        self.gen_ui_runtime()
        self.gen_review_panel()
        self.gen_assets()
        self.gen_sim()
        self.gen_tests()
        self.gen_cmake()
        # Fonts: merge converter output; header is always present.
        self.files["ui/include/ui_fonts_gen.h"] = self.font_info["header"]
        self.files.update(self.font_info["files"])
        return GenResult(
            files=self.files,
            seeds=self.seeds,
            warnings=self.warnings,
            fonts=self.font_map,
        )
