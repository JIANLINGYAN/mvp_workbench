"""Validation for the fixed-format prototype specification (HTML-PROTO v1).

The validator is the contract between the agent, the browser runtime and the C
generator.  It is deliberately hand-written (no jsonschema dependency) so the
errors can carry stable codes, JSON pointers and repair hints.

Vocabulary rules are intentionally narrow: the prototype is only allowed to
express what LVGL can render, so "the user approved the HTML" implies "the
generated firmware can reproduce it".
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable

from . import PROTO_VERSION, version_string
from .errors import IssueList
from .paths import Project

COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")

RESERVED_SUBJECTS = {"SCREEN"}
RESERVED_EVENTS = {"SCREEN_READY"}
RESERVED_COMMANDS: set[str] = set()

NODE_TYPES = {
    "obj",
    "label",
    "button",
    "image",
    "slider",
    "arc",
    "bar",
    "switch",
    "checkbox",
    "dropdown",
    "roller",
    "led",
    "line",
}

CONTAINER_TYPES = {"obj", "button"}

#: Properties accepted on each widget type.
NODE_PROPS: dict[str, set[str]] = {
    "obj": set(),
    "label": {"text"},
    "button": {"text"},
    "image": {"src"},
    "slider": {"value", "min", "max"},
    "arc": {"value", "min", "max"},
    "bar": {"value", "min", "max"},
    "switch": {"checked"},
    "checkbox": {"text", "checked"},
    "dropdown": {"options", "selected"},
    "roller": {"options", "selected", "visible_rows"},
    "led": {"color"},
    "line": {"points"},
}

#: Binding property accepted on each widget type.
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

#: Events that may be wired from a widget to a command / event.
NODE_EVENTS: dict[str, set[str]] = {
    "obj": {"click", "long_press"},
    "label": {"click"},
    "button": {"click", "long_press"},
    "image": {"click"},
    "slider": {"value_changed"},
    "arc": {"value_changed"},
    "bar": {"value_changed"},
    "switch": {"checked"},
    "checkbox": {"checked"},
    "dropdown": {"value_changed"},
    "roller": {"value_changed"},
    "led": set(),
    "line": set(),
}

#: LVGL-expressible style keys.  Anything else is rejected: the prototype must
#: not use CSS the generator cannot project.
STYLE_KEYS = {
    "bg_color",
    "bg_opa",
    "text_color",
    "text_opa",
    "border_color",
    "border_width",
    "border_opa",
    "radius",
    "pad_all",
    "pad_x",
    "pad_y",
    "opa",
    "font",
    "text_align",
    "letter_space",
    "line_space",
    "shadow_width",
    "shadow_color",
    "shadow_opa",
}

STYLE_COLORS = {"bg_color", "text_color", "border_color", "shadow_color"}
STYLE_OPACITIES = {"bg_opa", "text_opa", "border_opa", "opa", "shadow_opa"}
STYLE_INTS = {
    "border_width",
    "pad_x",
    "pad_y",
    "letter_space",
    "line_space",
    "shadow_width",
}

ALIGN_VALUES = {"left", "center", "right"}
FLEX_DIRS = {"row", "column"}
FLEX_MAIN = {"start", "center", "end", "space_between", "space_around"}
FLEX_CROSS = {"start", "center", "end", "stretch"}
INPUT_MODES = {"touch", "encoder", "keys", "touch+encoder"}
COLOR_DEPTHS = {1, 8, 16, 24, 32}


def pointer(*parts: Any) -> str:
    """Build a JSON pointer.

    The first part may already be a pointer (starting with "/"); later parts are
    escaped as keys.  This keeps call sites readable:
    ``pointer("/screens/0/root", "children", 2)``.
    """
    out = ""
    parts = list(parts)
    if parts and isinstance(parts[0], str) and parts[0].startswith("/"):
        out = parts.pop(0)
    for part in parts:
        if isinstance(part, int):
            out += f"/{part}"
        else:
            out += "/" + str(part).replace("~", "~0").replace("/", "~1")
    return out or "/"


def as_node_binds(node: dict[str, Any]) -> list[Any]:
    binds = node.get("bind")
    if binds is None:
        return []
    return binds if isinstance(binds, list) else [binds]


def is_int(value: Any) -> bool:
    return type(value) is int


def is_number(value: Any) -> bool:
    return type(value) in (int, float)


def iter_nodes(screen: dict[str, Any]) -> Iterable[tuple[str, dict[str, Any]]]:
    """Yield (json_pointer, node) for a screen, root first."""
    root = screen.get("root")
    if not isinstance(root, dict):
        return
    stack: list[tuple[str, dict[str, Any]]] = [(f"/screens/{_screen_index(screen)}/root", root)]
    while stack:
        base, node = stack.pop()
        yield base, node
        children = node.get("children")
        if isinstance(children, list):
            for i in range(len(children) - 1, -1, -1):
                child = children[i]
                if isinstance(child, dict):
                    stack.append((pointer(base, "children", i), child))


def _screen_index(screen: dict[str, Any]) -> int:
    # Only used for error paths in tests; callers that care pass the real index.
    return int(screen.get("_index", 0))


def collect_node_index(spec: dict[str, Any]) -> dict[str, tuple[str, dict[str, Any]]]:
    """widget id -> (screen id, node) for the whole prototype."""
    index: dict[str, tuple[str, dict[str, Any]]] = {}
    for screen in spec.get("screens") or []:
        if not isinstance(screen, dict):
            continue
        sid = screen.get("id", "")
        root = screen.get("root")
        if not isinstance(root, dict):
            continue
        stack = [root]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                nid = node.get("id")
                if isinstance(nid, str) and nid not in index:
                    index[nid] = (sid, node)
                children = node.get("children")
                if isinstance(children, list):
                    stack.extend(c for c in children if isinstance(c, dict))
    return index


class _Ctx:
    def __init__(self, spec: dict[str, Any], project: Project | None) -> None:
        self.spec = spec
        self.project = project
        self.issues = IssueList()
        self.subject_names: set[str] = set()
        self.command_names: set[str] = set()
        self.event_names: set[str] = set()
        self.screen_ids: set[str] = set()
        self.asset_ids: set[str] = set()
        self.node_ids: dict[str, str] = {}
        self.used_assets: set[str] = set()
        self.theme_colors: set[str] = set()
        self.theme_fonts: set[str] = set()
        self.theme_radius: set[str] = set()
        self.theme_space: set[str] = set()

    # -- utilities -------------------------------------------------------
    def err(self, code: str, path: str, message: str, hint: str = "") -> None:
        self.issues.error(code, path, message, hint)

    def warn(self, code: str, path: str, message: str, hint: str = "") -> None:
        self.issues.warning(code, path, message, hint)

    def design_rel(self, rel: str) -> Path | None:
        if self.project is None:
            return None
        return (self.project.design_dir / rel).resolve()

    # -- validation ------------------------------------------------------
    def run(self) -> IssueList:
        spec = self.spec
        if not isinstance(spec, dict):
            self.err("SP001", "/", "prototype spec must be a JSON object")
            return self.issues

        if spec.get("proto_version") != PROTO_VERSION:
            self.err(
                "SP001",
                "/proto_version",
                f"expected proto_version {PROTO_VERSION}, got {spec.get('proto_version')!r}",
                "run `aiui design new` to create a v1 spec",
            )

        self.check_meta()
        self.check_theme()
        self.check_assets()
        self.check_contract()
        self.check_screens()
        self.check_nav()
        self.check_rules()
        self.check_scenarios()
        self.check_shots()
        self.check_questions()

        if self.asset_ids and self.asset_ids - self.used_assets:
            unused = ", ".join(sorted(self.asset_ids - self.used_assets))
            self.warn("SP020", "/assets", f"assets never referenced: {unused}", "remove them or use them")

        return self.issues

    # -- meta ------------------------------------------------------------
    def check_meta(self) -> None:
        meta = self.spec.get("meta")
        if not isinstance(meta, dict):
            self.err("SP001", "/meta", "missing meta object")
            return
        if not isinstance(meta.get("name"), str) or not meta.get("name").strip():
            self.err("SP001", "/meta/name", "project name is required", "e.g. \"thermostat\"")
        disp = meta.get("display")
        if not isinstance(disp, dict):
            self.err("SP002", "/meta/display", "display {width,height,color_depth} is required")
        else:
            w, h = disp.get("width"), disp.get("height")
            for key, val in (("width", w), ("height", h)):
                if not is_int(val) or not (64 <= val <= 4096):
                    self.err(
                        "SP002",
                        f"/meta/display/{key}",
                        f"{key} must be an integer in 64..4096",
                        "ESP/POS style panels are usually 320..800 px",
                    )
            depth = disp.get("color_depth", 16)
            if depth not in COLOR_DEPTHS:
                self.err(
                    "SP002",
                    "/meta/display/color_depth",
                    f"color_depth must be one of {sorted(COLOR_DEPTHS)}",
                )
        mode = meta.get("input", "touch")
        if mode not in INPUT_MODES:
            self.err(
                "SP002",
                "/meta/input",
                f"input must be one of {sorted(INPUT_MODES)}",
                "encoder UIs need focus styling; keys need a key map",
            )
        touch = meta.get("touch")
        if touch is not None:
            if not isinstance(touch, dict):
                self.err("SP002", "/meta/touch", "touch must be an object")
            else:
                for key in ("tap", "long_press", "swipe", "multi_touch"):
                    if key in touch and not isinstance(touch[key], bool):
                        self.err("SP002", pointer("meta", "touch", key), f"touch.{key} must be a boolean")
                if mode == "touch" and touch.get("tap") is False:
                    self.err("SP002", "/meta/touch/tap", "touch input requires tap=true", "MVP implements single-finger tap")
                if touch.get("long_press") or touch.get("swipe") or touch.get("multi_touch"):
                    self.warn(
                        "SP032",
                        "/meta/touch",
                        "long_press/swipe/multi_touch requested; MVP only implements tap",
                        "record as a known limitation or reduce the scope to tap",
                    )
        if not isinstance(meta.get("language", "en"), str):
            self.err("SP002", "/meta/language", "language must be a BCP-47-like string")
        target = meta.get("lvgl_target", "9.5.0")
        if not isinstance(target, str) or not target.startswith("9."):
            self.warn(
                "SP031",
                "/meta/lvgl_target",
                f"lvgl_target {target!r} is not a 9.x version",
                "this component targets LVGL 9.5.0",
            )

    # -- theme -----------------------------------------------------------
    def check_theme(self) -> None:
        theme = self.spec.get("theme")
        if not isinstance(theme, dict):
            self.err("SP003", "/theme", "missing theme object")
            return
        colors = theme.get("colors")
        if not isinstance(colors, dict) or not colors:
            self.err("SP003", "/theme/colors", "theme.colors must be a non-empty object")
        else:
            for name, value in colors.items():
                if not isinstance(name, str) or not name:
                    self.err("SP003", pointer("theme", "colors", name), "color token name must be a string")
                    continue
                if not isinstance(value, str) or not COLOR_RE.match(value):
                    self.err(
                        "SP003",
                        pointer("theme", "colors", name),
                        f"color {value!r} must be #RRGGBB or #RRGGBBAA",
                    )
                else:
                    self.theme_colors.add(name)

        fonts = theme.get("fonts")
        if not isinstance(fonts, dict) or not fonts:
            self.err("SP004", "/theme/fonts", "theme.fonts must be a non-empty object")
        else:
            for name, desc in fonts.items():
                path = pointer("theme", "fonts", name)
                if not isinstance(desc, dict):
                    self.err("SP004", path, "font entry must be an object")
                    continue
                sources = [k for k in ("family", "builtin", "file") if k in desc]
                if len(sources) != 1:
                    self.err(
                        "SP004",
                        path,
                        "font needs exactly one of family / builtin / file",
                        "use builtin for LVGL Montserrat, file for the exact TTF you also convert",
                    )
                size = desc.get("size")
                if not is_int(size) or not (6 <= size <= 200):
                    self.err("SP004", pointer(path, "size"), "font size must be an integer in 6..200")
                if "family" in desc:
                    self.warn(
                        "SP031",
                        path,
                        f"system font family {desc.get('family')!r} is not deterministic",
                        "ship a TTF via \"file\" for pixel-accurate prototypes",
                    )
                if "file" in desc:
                    self.check_asset_file(pointer(path, "file"), desc.get("file"), "font")
                if "builtin" in desc and not isinstance(desc.get("builtin"), str):
                    self.err("SP004", pointer(path, "builtin"), "builtin font name must be a string")
                self.theme_fonts.add(name)

        for group in ("radius", "space"):
            values = theme.get(group)
            if not isinstance(values, dict) or not values:
                self.err("SP003", pointer("theme", group), f"theme.{group} must be a non-empty object")
                continue
            for name, value in values.items():
                if not is_int(value) or value < 0:
                    self.err(
                        "SP003",
                        pointer("theme", group, name),
                        f"{group}.{name} must be a non-negative integer",
                    )
                elif group == "radius":
                    self.theme_radius.add(name)
                else:
                    self.theme_space.add(name)

    def check_asset_file(self, path: str, rel: Any, kind: str) -> None:
        if not isinstance(rel, str) or not rel:
            self.err("SP005", path, f"{kind} file path must be a non-empty string")
            return
        target = self.design_rel(rel)
        if target is not None and not target.is_file():
            self.err(
                "SP005",
                path,
                f"{kind} file not found: design/{rel}",
                "drop the file under design/assets/ or fix the relative path",
            )

    # -- assets ----------------------------------------------------------
    def check_assets(self) -> None:
        assets = self.spec.get("assets", [])
        if not isinstance(assets, list):
            self.err("SP005", "/assets", "assets must be a list")
            return
        for i, asset in enumerate(assets):
            path = f"/assets/{i}"
            if not isinstance(asset, dict):
                self.err("SP005", path, "asset must be an object")
                continue
            aid = asset.get("id")
            if not isinstance(aid, str) or not ID_RE.match(aid):
                self.err("SP005", pointer(path, "id"), f"asset id {aid!r} must match [a-z][a-z0-9_]*")
            elif aid in self.asset_ids:
                self.err("SP005", pointer(path, "id"), f"duplicate asset id {aid!r}")
            else:
                self.asset_ids.add(aid)
            kind = asset.get("kind")
            if kind not in ("image", "icon", "font"):
                self.err("SP005", pointer(path, "kind"), "asset kind must be image/icon/font")
            origin = asset.get("origin", "imported")
            if origin not in ("imported", "user", "generated"):
                self.err(
                    "SP005",
                    pointer(path, "origin"),
                    "asset origin must be imported/user/generated",
                    "generated assets need explicit user permission (skill: aiui-grill)",
                )
            self.check_asset_file(pointer(path, "path"), asset.get("path"), "asset")
            if origin in ("imported", "user") and not asset.get("license"):
                self.warn(
                    "SP005",
                    pointer(path, "license"),
                    "asset has no license note",
                    "record the source/license so the fixture can be redistributed",
                )

    # -- contract --------------------------------------------------------
    def check_contract(self) -> None:
        spec = self.spec
        subjects = spec.get("subjects")
        commands = spec.get("commands")
        events = spec.get("events")
        for key, value in (("subjects", subjects), ("commands", commands), ("events", events)):
            if not isinstance(value, list):
                self.err("SP006", f"/{key}", f"{key} must be a list (may be empty)")
                return

        all_names: dict[str, str] = {}
        for i, subj in enumerate(subjects):
            path = f"/subjects/{i}"
            if not isinstance(subj, dict):
                self.err("SP006", path, "subject must be an object")
                continue
            name = subj.get("name")
            if not isinstance(name, str) or not NAME_RE.match(name):
                self.err("SP006", pointer(path, "name"), f"subject name {name!r} must match [A-Za-z][A-Za-z0-9_]*")
                continue
            if name.upper() in RESERVED_SUBJECTS:
                self.err("SP019", pointer(path, "name"), f"{name} is reserved", "the generator appends SCREEN itself")
            key = name.casefold()
            if key in all_names:
                self.err("SP006", pointer(path, "name"), f"duplicate name {name!r} (also in {all_names[key]})")
            all_names[key] = "subjects"
            self.subject_names.add(name)
            self.check_subject(path, subj)

        for i, cmd in enumerate(commands):
            path = f"/commands/{i}"
            if not isinstance(cmd, dict):
                self.err("SP007", path, "command must be an object")
                continue
            name = cmd.get("name")
            if not isinstance(name, str) or not NAME_RE.match(name):
                self.err("SP007", pointer(path, "name"), f"command name {name!r} must match [A-Za-z][A-Za-z0-9_]*")
                continue
            if name.upper() in RESERVED_COMMANDS:
                self.err("SP019", pointer(path, "name"), f"{name} is reserved")
            key = name.casefold()
            if key in all_names:
                self.err("SP007", pointer(path, "name"), f"duplicate name {name!r} (also in {all_names[key]})")
            all_names[key] = "commands"
            self.command_names.add(name)
            if cmd.get("arg", "none") not in ("none", "int"):
                self.err("SP007", pointer(path, "arg"), "command arg must be none or int")
            if not isinstance(cmd.get("exposed", True), bool):
                self.err("SP007", pointer(path, "exposed"), "exposed must be a boolean")

        for i, ev in enumerate(events):
            path = f"/events/{i}"
            if not isinstance(ev, dict):
                self.err("SP007", path, "event must be an object")
                continue
            name = ev.get("name")
            if not isinstance(name, str) or not NAME_RE.match(name):
                self.err("SP007", pointer(path, "name"), f"event name {name!r} must match [A-Za-z][A-Za-z0-9_]*")
                continue
            if name.upper() in RESERVED_EVENTS:
                self.err("SP019", pointer(path, "name"), f"{name} is reserved", "the generator appends SCREEN_READY itself")
            key = name.casefold()
            if key in all_names:
                self.err("SP007", pointer(path, "name"), f"duplicate name {name!r} (also in {all_names[key]})")
            all_names[key] = "events"
            self.event_names.add(name)
            if ev.get("arg", "none") not in ("none", "int"):
                self.err("SP007", pointer(path, "arg"), "event arg must be none or int")
            if not isinstance(ev.get("exposed", True), bool):
                self.err("SP007", pointer(path, "exposed"), "exposed must be a boolean")

        if not subjects:
            self.warn("SP006", "/subjects", "no subjects declared: the UI cannot show live data")
        if not self.spec.get("screens"):
            self.err("SP008", "/screens", "at least one screen is required")

    def check_subject(self, path: str, subj: dict[str, Any]) -> None:
        typ = subj.get("type")
        if typ not in ("int", "bool", "string"):
            self.err("SP006", pointer(path, "type"), "subject type must be int/bool/string")
            return
        if typ == "int":
            init = subj.get("init", 0)
            if not is_int(init):
                self.err("SP006", pointer(path, "init"), "int subject init must be an integer")
            lo, hi = subj.get("min"), subj.get("max")
            if lo is not None and not is_int(lo):
                self.err("SP006", pointer(path, "min"), "min must be an integer")
            if hi is not None and not is_int(hi):
                self.err("SP006", pointer(path, "max"), "max must be an integer")
            if is_int(lo) and is_int(hi) and lo > hi:
                self.err("SP006", path, f"min ({lo}) > max ({hi})")
            if is_int(init):
                if is_int(lo) and init < lo:
                    self.err("SP006", pointer(path, "init"), f"init {init} is below min {lo}")
                if is_int(hi) and init > hi:
                    self.err("SP006", pointer(path, "init"), f"init {init} is above max {hi}")
            values = subj.get("values")
            if values is not None:
                if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
                    self.err("SP006", pointer(path, "values"), "values must be a list of strings")
                elif is_int(init) and not (0 <= init < len(values)):
                    self.err("SP006", pointer(path, "init"), f"init {init} is outside values[0..{len(values)-1}]")
        elif typ == "bool":
            if not isinstance(subj.get("init", False), bool):
                self.err("SP006", pointer(path, "init"), "bool subject init must be true/false")
        else:
            if not isinstance(subj.get("init", ""), str):
                self.err("SP006", pointer(path, "init"), "string subject init must be a string")
            storage = subj.get("storage", "flash")
            if storage not in ("flash", "ram"):
                self.err("SP006", pointer(path, "storage"), "storage must be flash or ram")
            max_len = subj.get("max_len")
            if max_len is not None and (not is_int(max_len) or not (1 <= max_len <= 256)):
                self.err("SP006", pointer(path, "max_len"), "max_len must be an integer in 1..256")
        if not isinstance(subj.get("exposed", True), bool):
            self.err("SP006", pointer(path, "exposed"), "exposed must be a boolean")
        unit = subj.get("unit")
        if unit is not None and not isinstance(unit, str):
            self.err("SP006", pointer(path, "unit"), "unit must be a string")

    # -- screens / nodes -------------------------------------------------
    def check_screens(self) -> None:
        screens = self.spec.get("screens")
        if not isinstance(screens, list) or not screens:
            self.err("SP008", "/screens", "screens must be a non-empty list")
            return
        for si, screen in enumerate(screens):
            path = f"/screens/{si}"
            if not isinstance(screen, dict):
                self.err("SP008", path, "screen must be an object")
                continue
            sid = screen.get("id")
            if not isinstance(sid, str) or not ID_RE.match(sid):
                self.err("SP008", pointer(path, "id"), f"screen id {sid!r} must match [a-z][a-z0-9_]*")
            elif sid in self.screen_ids:
                self.err("SP008", pointer(path, "id"), f"duplicate screen id {sid!r}")
            else:
                self.screen_ids.add(sid)
            root = screen.get("root")
            if not isinstance(root, dict):
                self.err("SP008", pointer(path, "root"), "screen.root is required")
                continue
            node_count = 0
            for base, _node in iter_nodes({"root": root, "_index": si}):
                node_count += 1
            if node_count > 400:
                self.err("SP021", pointer(path, "root"), f"{node_count} nodes on one screen exceeds the 400 limit")
            elif node_count > 300:
                self.warn("SP021", pointer(path, "root"), f"{node_count} nodes on one screen is a lot for LVGL")
            self.check_node(root, pointer(path, "root"), None, sid, is_root=True)

    def check_node(
        self,
        node: dict[str, Any],
        path: str,
        parent_type: str | None,
        screen_id: str,
        *,
        is_root: bool = False,
    ) -> None:
        if not isinstance(node, dict):
            self.err("SP009", path, "node must be an object")
            return
        nid = node.get("id")
        if not isinstance(nid, str) or not ID_RE.match(nid):
            self.err("SP009", pointer(path, "id"), f"node id {nid!r} must match [a-z][a-z0-9_]*")
        else:
            if nid in self.node_ids:
                self.err("SP009", pointer(path, "id"), f"duplicate node id {nid!r} (also on screen {self.node_ids[nid]})")
            self.node_ids[nid] = screen_id

        typ = node.get("type")
        if typ not in NODE_TYPES:
            self.err(
                "SP009",
                pointer(path, "type"),
                f"unsupported widget type {typ!r}",
                "allowed: " + ", ".join(sorted(NODE_TYPES)),
            )
            return

        if is_root and typ != "obj":
            self.err("SP009", pointer(path, "type"), "screen root must be type obj")

        layout = node.get("layout")
        self.check_layout(path, layout, parent_type, is_root)

        style = node.get("style", {})
        self.check_style(path, style)

        props = node.get("props", {})
        if props is None:
            props = {}
        if not isinstance(props, dict):
            self.err("SP009", pointer(path, "props"), "props must be an object")
            props = {}
        self.check_props(path, typ, props, node)

        children = node.get("children", [])
        if children is None:
            children = []
        if not isinstance(children, list):
            self.err("SP009", pointer(path, "children"), "children must be a list")
            children = []
        if children and typ not in CONTAINER_TYPES:
            self.err(
                "SP009",
                pointer(path, "children"),
                f"{typ} cannot contain children",
                "wrap it in type obj",
            )
        for i, child in enumerate(children):
            if not isinstance(child, dict):
                self.err("SP009", pointer(path, "children", i), "child must be an object")
                continue
            self.check_node(child, pointer(path, "children", i), typ, screen_id)

        binds = node.get("bind")
        if binds is not None:
            items = binds if isinstance(binds, list) else [binds]
            for bi, bind in enumerate(items):
                self.check_bind(pointer(path, "bind", bi) if isinstance(binds, list) else pointer(path, "bind"), typ, bind)

        events = node.get("events", [])
        if events is None:
            events = []
        if not isinstance(events, list):
            self.err("SP013", pointer(path, "events"), "events must be a list")
            events = []
        for i, ev in enumerate(events):
            self.check_event(pointer(path, "events", i), typ, ev)

    def check_layout(self, path: str, layout: Any, parent_type: str | None, is_root: bool) -> None:
        if layout is None:
            if is_root:
                self.err("SP010", pointer(path, "layout"), "root layout is required", "use abs with the display size")
            elif parent_type not in CONTAINER_TYPES:
                self.err("SP010", pointer(path, "layout"), "layout is required")
            else:
                self.warn(
                    "SP010",
                    pointer(path, "layout"),
                    "node has no layout; it will be placed at 0,0 with content size",
                )
            return
        if not isinstance(layout, dict):
            self.err("SP010", pointer(path, "layout"), "layout must be an object")
            return
        typ = layout.get("type", "abs")
        if typ not in ("abs", "flex"):
            self.err("SP010", pointer(path, "layout"), "layout.type must be abs or flex")
            return
        if is_root and typ != "abs":
            self.err("SP010", path, "screen root layout must be abs")
        if typ == "abs":
            pos = layout.get("pos")
            size = layout.get("size")
            if not isinstance(pos, list) or len(pos) != 2 or not all(is_int(v) for v in pos):
                self.err("SP010", pointer(path, "layout", "pos"), "abs layout needs pos: [x, y] integers")
            if not isinstance(size, list) or len(size) != 2 or not all(is_int(v) and v > 0 for v in size):
                self.err("SP010", pointer(path, "layout", "size"), "abs layout needs size: [w, h] positive integers")
            if parent_type == "flex":
                self.warn("SP010", pointer(path, "layout"), "abs child inside a flex parent will not flow")
        else:
            direction = layout.get("dir", "column")
            if direction not in FLEX_DIRS:
                self.err("SP010", pointer(path, "layout", "dir"), "flex dir must be row or column")
            for key in ("gap", "pad"):
                if key in layout and (not is_int(layout[key]) or layout[key] < 0):
                    self.err("SP010", pointer(path, "layout", key), f"flex {key} must be a non-negative integer")
            if "size" in layout:
                size = layout["size"]
                if not isinstance(size, list) or len(size) != 2 or not all(is_int(v) and v > 0 for v in size):
                    self.err("SP010", pointer(path, "layout", "size"), "flex size must be [w, h]")
            if layout.get("align_main", "start") not in FLEX_MAIN:
                self.err("SP010", pointer(path, "layout", "align_main"), f"align_main must be one of {sorted(FLEX_MAIN)}")
            if layout.get("align_cross", "start") not in FLEX_CROSS:
                self.err("SP010", pointer(path, "layout", "align_cross"), f"align_cross must be one of {sorted(FLEX_CROSS)}")
            if is_root:
                self.err("SP010", path, "root cannot be flex")

    def check_style(self, path: str, style: Any) -> None:
        if style is None:
            return
        if not isinstance(style, dict):
            self.err("SP011", pointer(path, "style"), "style must be an object")
            return
        for key, value in style.items():
            spath = pointer(path, "style", key)
            if key not in STYLE_KEYS:
                self.err(
                    "SP011",
                    spath,
                    f"style key {key!r} is not LVGL-expressible",
                    "allowed: " + ", ".join(sorted(STYLE_KEYS)),
                )
                continue
            if key in STYLE_COLORS:
                if isinstance(value, str) and value in self.theme_colors:
                    continue
                if isinstance(value, str) and COLOR_RE.match(value):
                    self.warn(
                        "SP030",
                        spath,
                        f"literal color {value} bypasses theme tokens",
                        "add it to theme.colors and reference the token",
                    )
                    continue
                self.err("SP011", spath, f"color must be a theme token or #RRGGBB(A), got {value!r}")
            elif key in STYLE_OPACITIES:
                if not is_int(value) or not (0 <= value <= 255):
                    self.err("SP011", spath, "opacity must be an integer 0..255")
            elif key == "radius":
                if isinstance(value, str) and value in self.theme_radius:
                    continue
                if is_int(value) and value >= 0:
                    self.warn("SP030", spath, "literal radius bypasses theme tokens", "add a theme.radius token")
                    continue
                self.err("SP011", spath, f"radius must be a theme token or non-negative integer, got {value!r}")
            elif key in ("pad_all", "pad_x", "pad_y"):
                if isinstance(value, str) and value in self.theme_space:
                    continue
                if is_int(value) and value >= 0:
                    self.warn("SP030", spath, "literal spacing bypasses theme tokens", "add a theme.space token")
                    continue
                self.err("SP011", spath, f"{key} must be a theme.space token or non-negative integer")
            elif key == "font":
                if not isinstance(value, str) or value not in self.theme_fonts:
                    self.err("SP011", spath, f"font must reference theme.fonts, got {value!r}")
            elif key == "text_align":
                if value not in ALIGN_VALUES:
                    self.err("SP011", spath, f"text_align must be one of {sorted(ALIGN_VALUES)}")
            elif key in STYLE_INTS:
                if not is_int(value) or value < 0:
                    self.err("SP011", spath, f"{key} must be a non-negative integer")

    def check_props(self, path: str, typ: str, props: dict[str, Any], node: dict[str, Any]) -> None:
        allowed = NODE_PROPS.get(typ, set())
        for key in props:
            if key not in allowed:
                self.err(
                    "SP009",
                    pointer(path, "props", key),
                    f"{typ} has no property {key!r}",
                    "allowed: " + (", ".join(sorted(allowed)) or "(none)"),
                )
        has_text_bind = any(
            isinstance(b, dict) and b.get("prop") == "text" for b in as_node_binds(node)
        )
        if typ in ("label", "button", "checkbox") and "text" not in props and not has_text_bind:
            self.warn("SP009", pointer(path, "props"), f"{typ} has no text")
        if typ in ("label", "button", "checkbox") and "text" in props and not isinstance(props["text"], str):
            self.err("SP009", pointer(path, "props", "text"), "text must be a string")
        if typ == "image":
            src = props.get("src")
            if not isinstance(src, str) or src not in self.asset_ids:
                self.err("SP009", pointer(path, "props", "src"), f"image src must be an asset id, got {src!r}")
            else:
                self.used_assets.add(src)
        for key in ("min", "max", "visible_rows"):
            if key in props and (not is_int(props[key]) or props[key] < 0):
                self.err("SP009", pointer(path, "props", key), f"{key} must be a non-negative integer")
        if "value" in props and not is_int(props["value"]):
            self.err("SP009", pointer(path, "props", "value"), "value must be an integer")
        if "checked" in props and not isinstance(props["checked"], bool):
            self.err("SP009", pointer(path, "props", "checked"), "checked must be boolean")
        if typ in ("dropdown", "roller"):
            options = props.get("options")
            if not isinstance(options, list) or not options or not all(isinstance(o, str) for o in options):
                self.err("SP009", pointer(path, "props", "options"), "options must be a non-empty list of strings")
            selected = props.get("selected", 0)
            if not is_int(selected):
                self.err("SP009", pointer(path, "props", "selected"), "selected must be an integer")
            elif isinstance(options, list) and not (0 <= selected < len(options)):
                self.err("SP009", pointer(path, "props", "selected"), "selected is outside options")
        if typ == "led" and "color" in props:
            color = props["color"]
            if not isinstance(color, str) or (color not in self.theme_colors and not COLOR_RE.match(color)):
                self.err("SP009", pointer(path, "props", "color"), "led color must be a theme token or hex")
        if typ == "line" and "points" in props:
            points = props["points"]
            if (
                not isinstance(points, list)
                or len(points) < 2
                or not all(isinstance(p, list) and len(p) == 2 and all(is_int(v) for v in p) for p in points)
            ):
                self.err("SP009", pointer(path, "props", "points"), "line points must be [[x,y], ...] with >=2 points")

    def check_bind(self, path: str, typ: str, bind: Any) -> None:
        if not isinstance(bind, dict):
            self.err("SP012", path, "bind must be an object")
            return
        prop = bind.get("prop")
        allowed = BIND_PROPS.get(typ, set())
        if prop not in allowed:
            self.err(
                "SP012",
                pointer(path, "prop"),
                f"{typ} cannot bind {prop!r}",
                "allowed: " + (", ".join(sorted(allowed)) or "(none)"),
            )
        subject = bind.get("subject")
        if not isinstance(subject, str) or subject not in self.subject_names:
            self.err("SP012", pointer(path, "subject"), f"unknown subject {subject!r}")
        else:
            desc = self.subject_desc(subject)
            if desc and prop == "text" and desc.get("type") != "string":
                fmt = bind.get("fmt")
                if not fmt and not desc.get("values"):
                    self.warn(
                        "SP012",
                        pointer(path, "fmt"),
                        f"text binding to {desc.get('type')} subject has no fmt",
                        'use something like "%d°C"',
                    )
                elif fmt and "%" not in fmt:
                    self.warn(
                        "SP012",
                        pointer(path, "fmt"),
                        f"fmt {fmt!r} has no placeholder, the value will never appear",
                        'include %d / %s, e.g. "%d°C"',
                    )
        fmt = bind.get("fmt")
        if fmt is not None and not isinstance(fmt, str):
            self.err("SP012", pointer(path, "fmt"), "fmt must be a string")
        if prop in ("hidden", "disabled") and "fmt" in bind:
            self.err("SP012", path, f"{prop} binding does not take fmt")
        if "values" in bind and (not isinstance(bind["values"], list) or not all(isinstance(v, str) for v in bind["values"])):
            self.err("SP012", pointer(path, "values"), "values must be a list of strings")

    def subject_desc(self, name: str) -> dict[str, Any] | None:
        for subj in self.spec.get("subjects") or []:
            if isinstance(subj, dict) and subj.get("name") == name:
                return subj
        return None

    def check_event(self, path: str, typ: str, ev: Any) -> None:
        if not isinstance(ev, dict):
            self.err("SP013", path, "event must be an object")
            return
        on = ev.get("on")
        allowed = NODE_EVENTS.get(typ, set())
        if on not in allowed:
            self.err(
                "SP013",
                pointer(path, "on"),
                f"{typ} cannot emit {on!r}",
                "allowed: " + (", ".join(sorted(allowed)) or "(none)"),
            )
        has_cmd = "cmd" in ev
        has_ev = "event" in ev
        if has_cmd == has_ev:
            self.err("SP013", path, "event needs exactly one of cmd / event")
            return
        if has_cmd:
            name = ev["cmd"]
            if not isinstance(name, str) or name not in self.command_names:
                self.err("SP013", pointer(path, "cmd"), f"unknown command {name!r}")
        else:
            name = ev["event"]
            if not isinstance(name, str) or name not in self.event_names:
                self.err("SP013", pointer(path, "event"), f"unknown event {name!r}")
        if "arg" in ev and not is_int(ev["arg"]):
            self.err("SP013", pointer(path, "arg"), "arg must be an integer")

    # -- nav / rules -----------------------------------------------------
    def check_nav(self) -> None:
        nav = self.spec.get("nav", [])
        if nav is None:
            return
        if not isinstance(nav, list):
            self.err("SP014", "/nav", "nav must be a list")
            return
        for i, edge in enumerate(nav):
            path = f"/nav/{i}"
            if not isinstance(edge, dict):
                self.err("SP014", path, "nav edge must be an object")
                continue
            cmd = edge.get("cmd")
            if not isinstance(cmd, str) or cmd not in self.command_names:
                self.err("SP014", pointer(path, "cmd"), f"unknown command {cmd!r}")
            screen = edge.get("screen")
            if not isinstance(screen, str) or screen not in self.screen_ids:
                self.err("SP014", pointer(path, "screen"), f"unknown screen {screen!r}")

    def check_rules(self) -> None:
        rules = self.spec.get("rules", [])
        if rules is None:
            return
        if not isinstance(rules, list):
            self.err("SP015", "/rules", "rules must be a list")
            return
        for i, rule in enumerate(rules):
            path = f"/rules/{i}"
            if not isinstance(rule, dict):
                self.err("SP015", path, "rule must be an object")
                continue
            on = rule.get("on")
            if not isinstance(on, dict) or (("cmd" in on) == ("event" in on)):
                self.err("SP015", pointer(path, "on"), "rule.on needs exactly one of cmd / event")
            else:
                key, value = ("cmd", on["cmd"]) if "cmd" in on else ("event", on["event"])
                known = self.command_names if key == "cmd" else self.event_names
                if not isinstance(value, str) or value not in known:
                    self.err("SP015", pointer(path, "on", key), f"unknown {key} {value!r}")
            do = rule.get("do")
            if not isinstance(do, list) or not do:
                self.err("SP015", pointer(path, "do"), "rule.do must be a non-empty list")
                continue
            for j, op in enumerate(do):
                self.check_rule_op(pointer(path, "do", j), op)

    def check_rule_op(self, path: str, op: Any) -> None:
        if not isinstance(op, dict):
            self.err("SP015", path, "rule operation must be an object")
            return
        if "goto" in op:
            if op.get("goto") not in self.screen_ids:
                self.err("SP015", pointer(path, "goto"), f"unknown screen {op.get('goto')!r}")
            return
        target = op.get("target")
        if not isinstance(target, str) or target not in self.subject_names:
            self.err("SP015", pointer(path, "target"), f"unknown subject {target!r}")
            return
        kind = op.get("op", "set")
        if kind not in ("set", "add", "toggle", "clamp"):
            self.err("SP015", pointer(path, "op"), "op must be set/add/toggle/clamp")
            return
        has_value = "value" in op
        has_from = "value_from" in op
        if kind in ("toggle", "clamp"):
            if has_value or has_from:
                self.err("SP015", path, f"{kind} takes no value; it works on the subject itself")
        elif has_value == has_from:
            self.err("SP015", path, "rule op needs exactly one of value / value_from")
        if has_value and not (is_int(op["value"]) or isinstance(op["value"], (bool, str))):
            self.err("SP015", pointer(path, "value"), "value must be an int/bool/string")
        if has_from and op["value_from"] not in ("arg", "current"):
            self.err("SP015", pointer(path, "value_from"), "value_from must be arg or current")
        if kind in ("add", "clamp") and not self.subject_is_int(target):
            self.err("SP015", path, f"{kind} needs an int subject")
        if kind == "toggle" and not self.subject_is_bool(target):
            self.err("SP015", path, "toggle needs a bool subject")

    def subject_is_int(self, name: str) -> bool:
        desc = self.subject_desc(name)
        return bool(desc and desc.get("type") == "int")

    def subject_is_bool(self, name: str) -> bool:
        desc = self.subject_desc(name)
        return bool(desc and desc.get("type") == "bool")

    # -- scenarios / shots / questions -----------------------------------
    def check_scenarios(self) -> None:
        scenarios = self.spec.get("scenarios", [])
        if scenarios is None:
            return
        if not isinstance(scenarios, list):
            self.err("SP016", "/scenarios", "scenarios must be a list")
            return
        seen: set[str] = set()
        node_index = collect_node_index(self.spec)
        for i, scenario in enumerate(scenarios):
            path = f"/scenarios/{i}"
            if not isinstance(scenario, dict):
                self.err("SP016", path, "scenario must be an object")
                continue
            name = scenario.get("name")
            if not isinstance(name, str) or not name:
                self.err("SP016", pointer(path, "name"), "scenario name is required")
            elif name in seen:
                self.err("SP016", pointer(path, "name"), f"duplicate scenario name {name!r}")
            else:
                seen.add(name)
            steps = scenario.get("steps")
            if not isinstance(steps, list) or not steps:
                self.err("SP016", pointer(path, "steps"), "scenario needs a non-empty steps list")
                continue
            for j, step in enumerate(steps):
                self.check_scenario_step(pointer(path, "steps", j), step, node_index)

    def check_scenario_step(
        self, path: str, step: Any, node_index: dict[str, tuple[str, dict[str, Any]]]
    ) -> None:
        if not isinstance(step, dict):
            self.err("SP016", path, "step must be an object")
            return
        keys = [k for k in ("cmd", "event", "tap", "set", "expect") if k in step]
        if len(keys) != 1:
            self.err("SP016", path, "step needs exactly one of cmd/event/tap/set/expect")
            return
        key = keys[0]
        if key == "cmd":
            if step[key] not in self.command_names:
                self.err("SP016", pointer(path, "cmd"), f"unknown command {step[key]!r}")
        elif key == "event":
            if step[key] not in self.event_names:
                self.err("SP016", pointer(path, "event"), f"unknown event {step[key]!r}")
        elif key == "tap":
            if step[key] not in node_index:
                self.err("SP016", pointer(path, "tap"), f"unknown widget {step[key]!r}")
        elif key == "set":
            if step[key] not in node_index:
                self.err("SP016", pointer(path, "set"), f"unknown widget {step[key]!r}")
            if "value" not in step or not is_int(step["value"]):
                self.err("SP016", pointer(path, "value"), "set needs an integer value")
        else:
            expect = step[key]
            if not isinstance(expect, dict):
                self.err("SP016", pointer(path, "expect"), "expect must be an object")
                return
            for ekey in expect:
                if ekey not in ("subject", "screen", "widget", "value", "text"):
                    self.err("SP016", pointer(path, "expect", ekey), f"unknown expect key {ekey!r}")
            if "subject" in expect:
                if expect["subject"] not in self.subject_names:
                    self.err("SP016", pointer(path, "expect", "subject"), f"unknown subject {expect['subject']!r}")
                if "value" not in expect:
                    self.err("SP016", pointer(path, "expect"), "subject expectation needs value")
            if "screen" in expect and expect["screen"] not in self.screen_ids:
                self.err("SP016", pointer(path, "expect", "screen"), f"unknown screen {expect['screen']!r}")
            if "widget" in expect and expect["widget"] not in node_index:
                self.err("SP016", pointer(path, "expect", "widget"), f"unknown widget {expect['widget']!r}")
            if not any(k in expect for k in ("subject", "screen", "widget")):
                self.err("SP016", pointer(path, "expect"), "expect needs subject, screen or widget")

    def check_shots(self) -> None:
        shots = self.spec.get("shots", [])
        if not isinstance(shots, list):
            self.err("SP017", "/shots", "shots must be a list")
            return
        if not shots:
            self.warn("SP017", "/shots", "no shots declared: approval needs at least one render")
        seen: set[str] = set()
        for i, shot in enumerate(shots):
            path = f"/shots/{i}"
            if not isinstance(shot, dict):
                self.err("SP017", path, "shot must be an object")
                continue
            name = shot.get("name")
            if not isinstance(name, str) or not ID_RE.match(name):
                self.err("SP017", pointer(path, "name"), f"shot name {name!r} must match [a-z][a-z0-9_]*")
            elif name in seen:
                self.err("SP017", pointer(path, "name"), f"duplicate shot name {name!r}")
            else:
                seen.add(name)
            screen = shot.get("screen")
            if not isinstance(screen, str) or screen not in self.screen_ids:
                self.err("SP017", pointer(path, "screen"), f"unknown screen {screen!r}")
            setmap = shot.get("set", {})
            if not isinstance(setmap, dict):
                self.err("SP017", pointer(path, "set"), "shot.set must be an object")
                continue
            for key, value in setmap.items():
                if key not in self.subject_names:
                    self.err("SP017", pointer(path, "set", key), f"unknown subject {key!r}")
                elif not isinstance(value, (int, bool, str)):
                    self.err("SP017", pointer(path, "set", key), "shot value must be int/bool/string")

    def check_questions(self) -> None:
        questions = self.spec.get("open_questions", [])
        if not isinstance(questions, list):
            self.err("SP018", "/open_questions", "open_questions must be a list")
            return
        seen: set[str] = set()
        for i, question in enumerate(questions):
            path = f"/open_questions/{i}"
            if not isinstance(question, dict):
                self.err("SP018", path, "open question must be an object")
                continue
            qid = question.get("id")
            if not isinstance(qid, str) or not qid:
                self.err("SP018", pointer(path, "id"), "question id is required")
            elif qid in seen:
                self.err("SP018", pointer(path, "id"), f"duplicate question id {qid!r}")
            else:
                seen.add(qid)
            if question.get("severity", "normal") not in ("blocking", "normal"):
                self.err("SP018", pointer(path, "severity"), "severity must be blocking or normal")
            status = question.get("status", "open")
            if status not in ("open", "answered", "assumed"):
                self.err("SP018", pointer(path, "status"), "status must be open/answered/assumed")
            if status == "answered" and not question.get("answer"):
                self.err("SP018", pointer(path, "answer"), "answered question needs an answer")
            if status == "assumed" and not (question.get("answer") or question.get("assumption")):
                self.err("SP018", pointer(path, "answer"), "assumed question needs the assumption")
            if question.get("severity") == "blocking" and status != "answered":
                self.warn(
                    "GATE001",
                    path,
                    f"blocking question {qid!r} is not answered",
                    "approval will refuse until it is answered",
                )


def validate(spec: Any, project: Project | None = None) -> IssueList:
    """Validate a prototype spec.  Returns errors and warnings (never raises)."""
    if not isinstance(spec, dict):
        issues = IssueList()
        issues.error("SP001", "/", "prototype spec must be a JSON object")
        return issues
    return _Ctx(spec, project).run()


def load_and_validate(project: Project) -> tuple[dict[str, Any], IssueList]:
    spec = project.load_spec()
    return spec, validate(spec, project)
