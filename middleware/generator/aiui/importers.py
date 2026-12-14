"""Importers: bring foreign LVGL code / references into the design stage.

The C importer is source-level and deliberately conservative: it reconstructs
the screens/widgets/absolute geometry/text/literal colours that generated IDE
code usually contains, then hands the agent a spec draft.  Events, assets and
business rules still need the grill; the report says so explicitly.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from . import design as design_mod
from .errors import AIUIError
from .jsonio import write_json, write_text
from .paths import Project
from .spec import validate

CREATE_RE = re.compile(r"\b(lv_\w+)_create\s*\(\s*([A-Za-z_]\w*)\s*\)")
VAR_RE = re.compile(r"\blv_obj_t\s*\*\s*([A-Za-z_]\w*)\s*(?:=|;)")
POS_RE = re.compile(r"\blv_obj_set_pos\s*\(\s*([A-Za-z_]\w*)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\)")
SIZE_RE = re.compile(r"\blv_obj_set_size\s*\(\s*([A-Za-z_]\w*)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\)")
TEXT_RE = re.compile(r"\blv_label_set_text\s*\(\s*([A-Za-z_]\w*)\s*,\s*\"((?:[^\"\\]|\\.)*)\"\s*\)")
CHECKBOX_TEXT_RE = re.compile(r"\blv_checkbox_set_text\s*\(\s*([A-Za-z_]\w*)\s*,\s*\"((?:[^\"\\]|\\.)*)\"\s*\)")
OPTIONS_RE = re.compile(r"\blv_(?:dropdown|roller)_set_options\s*\(\s*([A-Za-z_]\w*)\s*,\s*\"((?:[^\"\\]|\\.)*)\"")
COLOR_RE = re.compile(r"\blv_obj_set_style_(bg|text|border)_color\s*\(\s*([A-Za-z_]\w*)\s*,\s*lv_color_hex\s*\(\s*0x([0-9A-Fa-f]{6})\s*\)")
RADIUS_RE = re.compile(r"\blv_obj_set_style_radius\s*\(\s*([A-Za-z_]\w*)\s*,\s*(\d+)")
SCREEN_FN_RE = re.compile(r"\bvoid\s+(ui_\w+_screen_init)\s*\(")

TYPE_MAP = {
    "label": "label",
    "button": "button",
    "btn": "button",
    "image": "image",
    "img": "image",
    "cont": "obj",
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
    "obj": "obj",
    "container": "obj",
}


def _ident(name: str) -> str:
    out = re.sub(r"[^a-z0-9_]", "_", name.lower())
    out = re.sub(r"^ui_", "", out)
    out = re.sub(r"_+", "_", out).strip("_")
    if not out or not out[0].isalpha():
        out = "n_" + out
    return out


def _unescape(text: str) -> str:
    return text.replace("\\n", "\n").replace('\\"', '"').replace("\\\\", "\\")


def _count_nodes(screens: list[dict[str, Any]]) -> int:
    def walk(node: dict[str, Any]) -> int:
        return 1 + sum(walk(c) for c in node.get("children") or [])

    return sum(walk(s["root"]) for s in screens)


def import_lvgl_c(
    project: Project,
    src: Path,
    *,
    name: str | None = None,
    width: int = 480,
    height: int = 480,
    apply: bool = False,
) -> dict[str, Any]:
    if not src.is_dir():
        raise AIUIError("E_NOT_FOUND", f"source directory not found: {src}", "pass a directory containing IDE-generated C")
    files = [p for p in sorted(src.rglob("*")) if p.suffix.lower() in (".c", ".h") and p.is_file()]
    if not files:
        raise AIUIError("E_NOT_FOUND", f"no .c/.h files under {src}", "")
    code = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in files)

    # variable -> (widget kind, parent variable)
    creates: dict[str, tuple[str, str]] = {}
    for match in re.finditer(r"([A-Za-z_]\w*)\s*=\s*lv_(\w+)_create\s*\(\s*([A-Za-z_]\w*)\s*\)", code):
        var, kind, parent = match.group(1), match.group(2), match.group(3)
        creates[var] = (kind, parent)

    pos = {m.group(1): (int(m.group(2)), int(m.group(3))) for m in POS_RE.finditer(code)}
    size = {m.group(1): (int(m.group(2)), int(m.group(3))) for m in SIZE_RE.finditer(code)}
    text = {m.group(1): _unescape(m.group(2)) for m in TEXT_RE.finditer(code)}
    text.update({m.group(1): _unescape(m.group(2)) for m in CHECKBOX_TEXT_RE.finditer(code)})
    options = {m.group(1): _unescape(m.group(2)).split("\n") for m in OPTIONS_RE.finditer(code)}
    radii = {m.group(1): int(m.group(2)) for m in RADIUS_RE.finditer(code)}
    colors: dict[str, str] = {}
    styles: dict[str, dict[str, str]] = {}
    for kind, var, rgb in COLOR_RE.findall(code):
        token = "imported_" + rgb.lower()
        colors[token] = "#" + rgb.upper()
        styles.setdefault(var, {})[(kind + "_color")] = token

    roots: list[str] = []
    for var, (kind, parent) in creates.items():
        if parent in ("NULL", "nullptr", "0"):
            roots.append(var)
    if not roots:
        # Some exporters create screens with lv_obj_create(NULL); fall back to
        # every object that has no parent among the created vars.
        parents = {parent for _kind, parent in creates.values()}
        roots = [v for v in creates if v not in parents]
    if not roots:
        raise AIUIError("E_IMPORT", "could not find any screen roots in the C source", "check the exporter's naming/init convention")
    roots = roots[:8]

    def node_for(var: str, seen: set[str]) -> dict[str, Any]:
        kind, _parent = creates.get(var, ("obj", "NULL"))
        typ = TYPE_MAP.get(kind, "obj")
        nid = _ident(var)
        x, y = pos.get(var, (0, 0))
        w, h = size.get(var, (100, 40))
        node: dict[str, Any] = {
            "id": nid,
            "type": typ,
            "layout": {"type": "abs", "pos": [x, y], "size": [max(1, w), max(1, h)]},
            "style": styles.get(var, {}),
            "props": {},
            "children": [],
        }
        if typ in ("label", "button", "checkbox"):
            node["props"]["text"] = text.get(var, nid.replace("_", " ").title())
        if typ in ("dropdown", "roller") and var in options:
            node["props"]["options"] = options[var]
        if typ == "slider":
            node["props"].update({"min": 0, "max": 100, "value": 50})
        if radii.get(var) is not None:
            node["style"]["radius"] = radii[var]
        seen.add(var)
        for child, (ckind, cparent) in creates.items():
            if cparent == var and child not in seen:
                node["children"].append(node_for(child, seen))
        return node

    defaults = {"bg": "#F5F1E8", "ink": "#25211C", "accent": "#E96B3A", "accent_ink": "#FFFFFF"}
    for key, value in defaults.items():
        colors.setdefault(key, value)

    screens = []
    for index, root in enumerate(roots):
        kind, _ = creates[root]
        nid = _ident(root) or f"screen_{index + 1}"
        node = node_for(root, set())
        node["type"] = "obj"
        node["id"] = nid
        node["layout"] = {"type": "abs", "pos": [0, 0], "size": [width, height]}
        node.setdefault("style", {})
        node["style"].setdefault("bg_color", "bg")
        screens.append({"id": nid, "root": node})
    spec = {
        "proto_version": 1,
        "meta": {
            "name": name or project.root.name,
            "display": {"width": width, "height": height, "color_depth": 16},
            "input": "touch",
            "language": "en",
            "lvgl_target": "9.5.0",
        },
        "theme": {
            "colors": colors,
            "fonts": {"body": {"family": "Noto Sans", "size": 16}},
            "radius": {"card": 12, "pill": 999},
            "space": {"sm": 8, "md": 16},
        },
        "assets": [],
        "subjects": [],
        "commands": [],
        "events": [],
        "screens": screens,
        "nav": [],
        "rules": [],
        "scenarios": [],
        "shots": [{"name": f"{s['id']}_idle", "screen": s["id"], "set": {}} for s in screens],
        "open_questions": [
            {"id": "q_interactions", "severity": "blocking", "status": "open",
             "question": "每个按钮/滑杆/开关对应什么命令/事件？状态如何变化？"},
            {"id": "q_fonts", "severity": "normal", "status": "open", "question": "原工程的字体文件在哪里？"},
            {"id": "q_assets", "severity": "normal", "status": "open", "question": "原工程的图片/图标如何处理？"},
        ],
        "source": {"kind": "lvgl-c", "path": str(src)},
    }
    issues = validate(spec, project)
    out_dir = project.design_dir / "imports" / "lvgl-c"
    out_dir.mkdir(parents=True, exist_ok=True)
    spec_path = out_dir / f"{_ident(spec['meta']['name'])}.spec.json"
    write_json(spec_path, spec)
    report = {
        "ok": not issues.has_errors(),
        "source": str(src),
        "files": len(files),
        "screens": [s["id"] for s in screens],
        "nodes": _count_nodes(screens),
        "spec": str(spec_path),
        "issues": issues.as_list(),
        "limitations": [
            "source-level import: geometry/text/literal colours only",
            "events/callbacks are not recoverable; the grill must define them",
            "images/fonts are not imported (add them to design/assets)",
        ],
    }
    if apply:
        if project.spec_path.exists():
            raise AIUIError("E_EXISTS", "prototype.spec.json already exists", "use --no-apply and merge the draft")
        write_json(project.spec_path, spec)
        write_text(project.brief_path, design_mod.brief_template(spec))
        write_json(project.evidence_path, {"version": 1, "items": [], "suggested_questions": []})
        report["applied"] = True
    return report


# ---------------------------------------------------------------- Figma (P2)

def _figma_color(fills: Any) -> str | None:
    for fill in fills or []:
        if fill.get("type") == "SOLID" and fill.get("visible", True) is not False:
            c = fill.get("color") or {}
            r, g, b = (int(round(float(c.get(k, 0)) * 255)) for k in ("r", "g", "b"))
            a = fill.get("opacity", 1) * c.get("a", 1)
            if a < 0.999:
                return f"#{r:02X}{g:02X}{b:02X}{int(round(a * 255)):02X}"
            return f"#{r:02X}{g:02X}{b:02X}"
    return None


def figma_document_to_spec(document: dict[str, Any], *, name: str, width: int, height: int) -> dict[str, Any]:
    """Convert the subset of Figma nodes we can map losslessly to LVGL."""
    colors: dict[str, str] = {"bg": "#F5F1E8", "ink": "#25211C", "accent": "#E96B3A", "accent_ink": "#FFFFFF"}
    used_colors: dict[str, str] = {}
    font_tokens: dict[int, str] = {}

    def color_token(value: str | None) -> str | None:
        if not value:
            return None
        if value not in used_colors:
            token = "figma_" + value.lstrip("#").lower()
            used_colors[value] = token
            colors[token] = value
        return used_colors[value]

    def bbox(node: dict[str, Any], origin_x: float, origin_y: float) -> list[int] | None:
        box = node.get("absoluteBoundingBox") or node.get("absoluteRenderBounds")
        if not box:
            return None
        return [
            int(round(float(box.get("x", 0)) - origin_x)),
            int(round(float(box.get("y", 0)) - origin_y)),
            max(1, int(round(float(box.get("width", 1))))),
            max(1, int(round(float(box.get("height", 1))))),
        ]

    def style_for(node: dict[str, Any]) -> dict[str, Any]:
        style: dict[str, Any] = {}
        fill = _figma_color(node.get("fills"))
        token = color_token(fill)
        if token:
            style["bg_color"] = token
        radius = node.get("cornerRadius")
        if isinstance(radius, (int, float)) and radius:
            style["radius"] = int(round(radius))
        if node.get("type") == "TEXT":
            text_color = color_token(_figma_color(node.get("fills")))
            if text_color:
                style["text_color"] = text_color
            font_size = (node.get("style") or {}).get("fontSize")
            if isinstance(font_size, (int, float)):
                style["font_size_hint"] = int(round(font_size))
        return style

    def node_for(node: dict[str, Any], origin_x: float, origin_y: float) -> dict[str, Any] | None:
        typ = node.get("type")
        box = bbox(node, origin_x, origin_y)
        if box is None:
            return None
        nid = _ident(node.get("name") or node.get("id") or typ or "node")
        style = style_for(node)
        font_size = style.pop("font_size_hint", None)
        if typ == "TEXT":
            out = {
                "id": nid,
                "type": "label",
                "layout": {"type": "abs", "pos": box[:2], "size": box[2:]},
                "style": {k: v for k, v in style.items() if k in ("text_color",)},
                "props": {"text": node.get("characters", "")},
            }
            if font_size:
                token = f"figma_{font_size}"
                font_tokens[font_size] = token
                out["style"]["font"] = token
            return out
        if typ in ("RECTANGLE", "ELLIPSE", "VECTOR", "STAR", "POLYGON"):
            name = (node.get("name") or "").lower()
            out_type = "button" if ("button" in name or "btn" in name) else "obj"
            style["radius"] = style.get("radius", 999 if typ == "ELLIPSE" else 0)
            out = {
                "id": nid,
                "type": out_type,
                "layout": {"type": "abs", "pos": box[:2], "size": box[2:]},
                "style": style,
                "props": {},
                "children": [],
            }
            if out_type == "button":
                out["props"]["text"] = node.get("name", "")
            return out
        if typ in ("FRAME", "GROUP", "COMPONENT", "INSTANCE", "SECTION"):
            children = []
            for child in node.get("children") or []:
                converted = node_for(child, origin_x, origin_y)
                if converted:
                    children.append(converted)
            return {
                "id": nid,
                "type": "obj",
                "layout": {"type": "abs", "pos": box[:2], "size": box[2:]},
                "style": style,
                "props": {},
                "children": children,
            }
        return None

    def find_frames(node: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if node.get("type") == "FRAME" and node.get("absoluteBoundingBox"):
            out.append(node)
            return out
        for child in node.get("children") or []:
            out.extend(find_frames(child))
        return out

    root = document.get("document") or document
    frames = find_frames(root)[:8]
    screens = []
    for index, frame in enumerate(frames):
        box = frame.get("absoluteBoundingBox") or {}
        origin_x, origin_y = float(box.get("x", 0)), float(box.get("y", 0))
        root_node = node_for(frame, origin_x, origin_y)
        if not root_node:
            continue
        root_node["type"] = "obj"
        root_node["id"] = _ident(frame.get("name") or f"screen_{index + 1}")
        root_node["layout"] = {"type": "abs", "pos": [0, 0], "size": [width, height]}
        root_node.setdefault("style", {})
        root_node["style"].setdefault("bg_color", "bg")
        screens.append({"id": root_node["id"], "root": root_node})
    if not screens:
        raise AIUIError("E_IMPORT", "no FRAME nodes found in Figma document", "export the page or select a frame")
    return {
        "proto_version": 1,
        "meta": {
            "name": name,
            "display": {"width": width, "height": height, "color_depth": 16},
            "input": "touch",
            "language": "en",
            "lvgl_target": "9.5.0",
        },
        "theme": {
            "colors": colors,
            "fonts": {
                "body": {"family": "Noto Sans", "size": 16},
                **{token: {"family": "Noto Sans", "size": size} for size, token in font_tokens.items()},
            },
            "radius": {"card": 12, "pill": 999},
            "space": {"sm": 8, "md": 16},
        },
        "assets": [],
        "subjects": [],
        "commands": [],
        "events": [],
        "screens": screens,
        "nav": [],
        "rules": [],
        "scenarios": [],
        "shots": [{"name": f"{s['id']}_idle", "screen": s["id"], "set": {}} for s in screens],
        "open_questions": [
            {"id": "q_interactions", "severity": "blocking", "status": "open",
             "question": "每个交互控件对应什么命令/事件？"},
            {"id": "q_fonts", "severity": "normal", "status": "open", "question": "Figma 字体是否有本地 TTF/许可？"},
            {"id": "q_assets", "severity": "normal", "status": "open", "question": "图片填充需要导出为 PNG 后放入 design/assets"},
        ],
        "source": {"kind": "figma", "path": "figma"},
    }


def fetch_figma(file_key: str, token: str) -> dict[str, Any]:
    import json as _json
    import urllib.request

    req = urllib.request.Request(
        f"https://api.figma.com/v1/files/{file_key}?depth=5",
        headers={"X-Figma-Token": token},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return _json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise AIUIError("E_FIGMA", f"Figma API failed: {exc}", "check FIGMA_TOKEN and the file key") from None


# ---------------------------------------------------------------- markup draft


def draft_from_evidence(project: Project, **kwargs: Any) -> Any:
    """Convenience re-export of :func:`aiui.ui_draft.draft_from_evidence`.

    The draft builder lives in its own module (it imports this one); the lazy
    import here keeps both import graphs acyclic while giving callers of the
    importer module a single entry point.
    """
    from . import ui_draft

    return ui_draft.draft_from_evidence(project, **kwargs)

