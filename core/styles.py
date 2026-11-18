"""LVGL style properties -> generated C.

The IR keeps LVGL's own property names and value spellings, so the mapping
lives here (one place) instead of being spread over the adapters.

A style property becomes::

    lv_obj_set_style_<prop>(<obj>, <value>, <selector>)

where the selector is ``LV_PART_<part>`` plus the widget state. States other
than DEFAULT use ``LV_STATE_*``, so a pressed button can have its own colour.

IR style shapes accepted:

* legacy flat: ``{ "DEFAULT": { "bg_color": ... } }``  (= MAIN.DEFAULT)
* part-aware:  ``{ "MAIN": { "DEFAULT": {...} }, "INDICATOR": { "DEFAULT": {...} } }``
"""

from __future__ import annotations

import re
from typing import Any, Iterator

# EEZ property name -> LVGL setter suffix. Only the names that differ.
SETTER_ALIASES = {
    "bg_img_src": "bg_image_src",
    "img_opa": "image_opa",
    "img_recolor": "image_recolor",
    "img_recolor_opa": "image_recolor_opa",
    "grow": "flex_grow",
    "text_decor": "text_decor",
}

# Properties whose value is an LVGL enum; the value is a bare name ("CENTER")
# and needs the enum's prefix.
ENUM_PREFIX = {
    "align": "LV_ALIGN_",
    "text_align": "LV_TEXT_ALIGN_",
    "flex_flow": "LV_FLEX_FLOW_",
    "flex_main_place": "LV_FLEX_MAIN_PLACE_",
    "flex_cross_place": "LV_FLEX_CROSS_PLACE_",
    "flex_track_place": "LV_FLEX_TRACK_PLACE_",
    "border_side": "LV_BORDER_SIDE_",
    "outline_side": "LV_OUTLINE_SIDE_",
    "text_decor": "LV_TEXT_DECOR_",
    "bg_grad_dir": "LV_GRAD_DIR_",
    "base_dir": "LV_BASE_DIR_",
    "blend_mode": "LV_BLEND_MODE_",
    "line_rounded": "LV_STROKE_ROUND_",
}

# Boolean style props (true/false -> true/false in C).
BOOL_PROPS = {
    "arc_rounded",
    "line_rounded",
}

# Properties whose value is a colour.
COLOR_PROPS = {
    "bg_color", "text_color", "border_color", "outline_color", "shadow_color",
    "line_color", "arc_color", "text_outline_stroke_color", "bg_grad_color",
}

# Image properties: the design value is a bitmaps[] name, the C value is the
# imported symbol. Used to draw the reference's 6x5 row arrow as a background
# of the row's value label (so the menu runtime still moves/hides it with the row).
IMAGE_PROPS = {"bg_img_src", "bg_image_src"}

# Properties whose value is an opacity (LV_OPA_* or 0..255).
OPACITY_PROPS = {
    "bg_opa", "text_opa", "border_opa", "outline_opa", "shadow_opa", "opa",
    "opa_layered", "image_opa", "image_recolor_opa", "bg_main_opa",
    "bg_grad_opa", "text_outline_stroke_opa", "arc_opa",
}

# EEZ state name -> LVGL state constant.
STATE_CONSTANTS = {
    "DEFAULT": "",
    "PRESSED": "LV_STATE_PRESSED",
    "CHECKED": "LV_STATE_CHECKED",
    "FOCUS": "LV_STATE_FOCUSED",
    "FOCUSED": "LV_STATE_FOCUSED",
    "FOCUS_KEY": "LV_STATE_FOCUS_KEY",
    "HOVER": "LV_STATE_HOVERED",
    "DISABLED": "LV_STATE_DISABLED",
    "EDITED": "LV_STATE_EDITED",
    "SCROLLED": "LV_STATE_SCROLLED",
    "USER_1": "LV_STATE_USER_1",
    "USER_2": "LV_STATE_USER_2",
    "USER_3": "LV_STATE_USER_3",
    "USER_4": "LV_STATE_USER_4",
}

PART_CONSTANTS = {
    "MAIN": "LV_PART_MAIN",
    "SCROLLBAR": "LV_PART_SCROLLBAR",
    "INDICATOR": "LV_PART_INDICATOR",
    "KNOB": "LV_PART_KNOB",
    "SELECTED": "LV_PART_SELECTED",
    "ITEMS": "LV_PART_ITEMS",
    "TICKS": "LV_PART_TICKS",
    "CURSOR": "LV_PART_CURSOR",
    "TEXTAREA_PLACEHOLDER": "LV_PART_TEXTAREA_PLACEHOLDER",
}

# Colours EEZ can name. LVGL only takes hex, so named colours are mapped.
NAMED_COLORS = {
    "black": 0x000000, "white": 0xFFFFFF, "red": 0xFF0000,
    "green": 0x008000, "lime": 0x00FF00, "blue": 0x0000FF,
    "yellow": 0xFFFF00, "cyan": 0x00FFFF, "aqua": 0x00FFFF,
    "magenta": 0xFF00FF, "fuchsia": 0xFF00FF, "silver": 0xC0C0C0,
    "gray": 0x808080, "grey": 0x808080, "maroon": 0x800000,
    "olive": 0x808000, "purple": 0x800080, "teal": 0x008080,
    "navy": 0x000080, "orange": 0xFFA500, "transparent": 0x000000,
}


def _ident(value: str) -> str:
    out = re.sub(r"[^A-Za-z0-9_]", "_", str(value or ""))
    return out if out and not out[0].isdigit() else ("_" + out)


def color_expr(value: Any) -> str | None:
    """LVGL colour expression for an EEZ colour value."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return f"lv_color_hex(0x{int(value) & 0xFFFFFF:06x})"
    text = str(value).strip()
    if not text:
        return None
    if text.upper() == "TRANSPARENT":
        return "lv_color_hex(0x000000)"
    if text.lower() in NAMED_COLORS:
        return f"lv_color_hex(0x{NAMED_COLORS[text.lower()]:06x})"
    if re.fullmatch(r"0x[0-9a-fA-F]{6}", text):
        return f"lv_color_hex({text})"
    if re.fullmatch(r"[0-9a-fA-F]{6}", text):
        return f"lv_color_hex(0x{text})"
    if re.fullmatch(r"#[0-9a-fA-F]{6}", text):
        return f"lv_color_hex(0x{text[1:]})"
    return None


def _number_expr(value: Any) -> str | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number == int(number):
        return str(int(number))
    return repr(number)


def _bool_expr(value: Any) -> str | None:
    if isinstance(value, bool):
        return "true" if value else "false"
    text = str(value).strip().lower()
    if text in ("true", "1", "yes"):
        return "true"
    if text in ("false", "0", "no"):
        return "false"
    return None


def value_expr(prop: str, value: Any, fonts: dict[str, str],
               assets: dict[str, str] | None = None) -> str | None:
    """C expression for one style property value."""
    if prop == "text_font":
        if not isinstance(value, str) or not value.strip():
            return None
        symbol = fonts.get(value.strip())
        if not symbol:
            return None
        # A converted font (ui_font_<NAME>) is legitimate as long as its C file
        # is in place: ui_tree_generator links ui/fonts/*.c and assets.h declares
        # the symbol. The build fails loudly if the file is missing, which is
        # better than silently dropping the designer's font.
        return f"&{symbol}"

    if prop in IMAGE_PROPS:
        # A background image is a bitmaps[] reference by NAME in the design;
        # the C side needs the imported symbol (&ui_img_<name>).
        name = str(value).strip()
        symbol = (assets or {}).get(name)
        if not symbol:
            return None
        return f"&{symbol}"

    if prop in COLOR_PROPS:
        return color_expr(value)

    if prop in OPACITY_PROPS:
        text = str(value).strip()
        if re.fullmatch(r"LV_OPA_\w+", text):
            return text
        number = _number_expr(value)
        if number is None:
            return None
        return f"(lv_opa_t)({number})"

    if prop in BOOL_PROPS:
        return _bool_expr(value)

    prefix = ENUM_PREFIX.get(prop)
    if prefix:
        text = str(value).strip()
        if not text:
            return None
        if text.startswith(prefix):
            return text
        if re.fullmatch(r"[A-Z][A-Z0-9_]*", text):
            return prefix + text
        return None

    number = _number_expr(value)
    if number is not None:
        return number

    text = str(value).strip()
    if re.fullmatch(r"LV_[A-Z0-9_]+", text):
        return text
    return None


def expand_pad_all(props: dict[str, Any]) -> dict[str, Any]:
    """Expand pad_all into the four pad_* properties LVGL / EEZ share."""
    if not isinstance(props, dict) or "pad_all" not in props:
        return props
    out = dict(props)
    value = out.pop("pad_all")
    for key in ("pad_top", "pad_bottom", "pad_left", "pad_right"):
        if key not in out:
            out[key] = value
    return out


def _is_part_aware(styles: dict[str, Any]) -> bool:
    for key, bucket in styles.items():
        if str(key).upper() not in PART_CONSTANTS:
            continue
        if not isinstance(bucket, dict):
            continue
        for state_props in bucket.values():
            if isinstance(state_props, dict):
                return True
    return False


def iter_style_rows(
    styles: dict[str, Any] | None,
) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """Yield (part, state, props) from legacy or part-aware IR styles."""
    if not isinstance(styles, dict):
        return
    if _is_part_aware(styles):
        for part, states in styles.items():
            if not isinstance(states, dict):
                continue
            for state, props in states.items():
                if not isinstance(props, dict):
                    continue
                yield str(part).upper(), str(state).upper(), expand_pad_all(props)
        return
    for state, props in styles.items():
        if not isinstance(props, dict):
            continue
        yield "MAIN", str(state).upper(), expand_pad_all(props)


def selector_expr(state: str, part: str = "MAIN") -> str:
    """LVGL style selector for a widget part + state."""
    part_const = PART_CONSTANTS.get(part.upper(), "LV_PART_MAIN")
    const = STATE_CONSTANTS.get(state.upper(), "")
    if not const:
        return part_const
    return f"{part_const} | {const}"


def style_statements(
    obj: str,
    styles: dict[str, dict[str, Any]],
    fonts: dict[str, str],
    assets: dict[str, str] | None = None,
) -> list[str]:
    """C statements applying a widget's styles to an LVGL object."""
    out: list[str] = []
    for part, state, props in iter_style_rows(styles):
        selector = selector_expr(state, part)
        for prop in sorted(props.keys()):
            value = props.get(prop)
            setter = SETTER_ALIASES.get(prop, prop)
            expr = value_expr(prop, value, fonts, assets)
            if not expr:
                continue
            out.append(
                f"    lv_obj_set_style_{setter}({obj}, {expr}, {selector});")
    return out
