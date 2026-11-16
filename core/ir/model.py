"""IR v1 model: typed, validated, self-contained project description.

Design rules (see ARCHITECTURE.md §1.2):
  * ``project.json`` is the ONLY source of truth.
  * ``props`` is the editable current state; ``source_props`` is the read-only
    snapshot taken at import time. UI fine-tuning edits ``props``; the
    generator diffs the two into ``view_overrides.c``. The imported C tree is
    never modified.
  * A new import always creates a NEW project. No merge, no write-back.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

IR_VERSION = 1
SCHEMA_PATH = Path(__file__).with_name("schema.json")
REGISTRY_PATH = Path(__file__).with_name("widgets.json")

_CTYPES = {"float", "int", "bool", "string"}
_POLICIES = {"DEL", "HIDE"}
_EVENTS = {"CLICKED", "VALUE_CHANGED", "PRESSED", "RELEASED"}
_INPUT_KINDS = {"button", "switch", "knob", "slider", "sensor"}
_OUTPUT_KINDS = {"value", "bool", "screen", "widget"}
_ORIGINS = {"aidogui", "guider", "user", "io", "eez"}
_DISPLAY_PROPS = {"text", "selected", "options"}
_ASSET_KINDS = {"image"}
_FONT_KINDS = {"builtin", "file"}
_TOOLS = {"aidogui", "guider", "editor", "manual"}


def load_widget_registry() -> dict[str, Any]:
    """Load the LVGL-aligned component type registry (editor + generator)."""
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))


def normalize_widget_class(raw: str) -> str:
    """``lv_btn_create`` / ``btn`` / ``img`` -> registry type name."""
    reg = load_widget_registry()
    name = (raw or "").strip().lower()
    if name.startswith("lv_"):
        name = name[3:]
    if name.endswith("_create"):
        name = name[:-7]
    if name in reg["types"]:
        return name
    return reg["class_aliases"].get(name, "unknown")


@dataclass
class DemoInfo:
    """Which parts of the example are demo code.

    A generated MVP ships the bench animation (a drifting speed, a wall
    clock, a software dimmer) so the example moves. On a real device those
    parts are replaced by the product's own signals, so the upper computer
    (the IO console) can switch them off and rebuild - the project then runs
    purely on externally supplied values.
    """

    simulation: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {"simulation": bool(self.simulation)}

    @classmethod
    def from_dict(cls, d: dict[str, Any] | None) -> DemoInfo:
        if not isinstance(d, dict):
            return cls()
        return cls(simulation=bool(d.get("simulation", True)))


@dataclass
class SourceInfo:
    tool: str = "aidogui"
    path: str = ""
    imported_at: str = ""
    lvgl_version: str = ""
    color_depth: int = 16
    checksum: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "path": self.path,
            "imported_at": self.imported_at,
            "lvgl_version": self.lvgl_version,
            "color_depth": self.color_depth,
            "checksum": self.checksum,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> SourceInfo:
        return cls(
            tool=d.get("tool", "aidogui"),
            path=d.get("path", ""),
            imported_at=d.get("imported_at", ""),
            lvgl_version=d.get("lvgl_version", ""),
            color_depth=int(d.get("color_depth", 16)),
            checksum=d.get("checksum", ""),
        )


@dataclass
class Widget:
    id: str
    type: str = "unknown"
    parent: str = "root"
    label: str = ""
    props: dict[str, Any] = field(default_factory=dict)
    source_props: dict[str, Any] = field(default_factory=dict)
    styles: dict[str, dict[str, Any]] = field(default_factory=dict)
    editable: bool = True

    def overrides(self) -> dict[str, Any]:
        """Properties changed by the user relative to the imported snapshot."""
        return {k: v for k, v in self.props.items()
                if k in self.source_props and v != self.source_props[k]}

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": self.type,
            "parent": self.parent,
            "label": self.label,
            "props": dict(self.props),
            "source_props": dict(self.source_props),
            "styles": {k: dict(v) for k, v in (self.styles or {}).items()},
            "editable": self.editable,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Widget:
        return cls(
            id=d["id"],
            type=d.get("type", "unknown"),
            parent=d.get("parent", "root"),
            label=d.get("label", ""),
            props=dict(d.get("props", {})),
            source_props=dict(d.get("source_props", {})),
            styles={k: dict(v) for k, v in (d.get("styles", {}) or {}).items()},
            editable=bool(d.get("editable", True)),
        )


@dataclass
class Screen:
    id: str
    title: str = ""
    bootstrap: bool = False
    widgets: list[Widget] = field(default_factory=list)
    menu: MenuSpec | None = None
    bg_color: str = ""

    def widget(self, wid: str) -> Widget | None:
        return next((w for w in self.widgets if w.id == wid), None)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "title": self.title,
            "bootstrap": self.bootstrap,
            "widgets": [w.to_dict() for w in self.widgets],
        }
        if self.bg_color:
            out["bg_color"] = self.bg_color
        if self.menu is not None:
            out["menu"] = self.menu.to_dict()
        return out

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Screen:
        menu = d.get("menu")
        return cls(
            id=d["id"],
            title=d.get("title", ""),
            bootstrap=bool(d.get("bootstrap", False)),
            widgets=[Widget.from_dict(w) for w in d.get("widgets", [])],
            menu=MenuSpec.from_dict(menu) if menu else None,
            bg_color=d.get("bg_color", ""),
        )


@dataclass
class Command:
    id: str
    label: str = ""
    origin: str = "aidogui"

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "label": self.label, "origin": self.origin}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Command:
        return cls(id=d["id"], label=d.get("label", ""), origin=d.get("origin", "aidogui"))


@dataclass
class Binding:
    screen: str
    widget: str
    command: str
    event: str = "CLICKED"

    def to_dict(self) -> dict[str, Any]:
        return {"screen": self.screen, "widget": self.widget,
                "command": self.command, "event": self.event}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Binding:
        return cls(screen=d["screen"], widget=d["widget"],
                   command=d["command"], event=d.get("event", "CLICKED"))


@dataclass
class Flow:
    from_screen: str
    on: str
    to: str
    policy: str = "DEL"
    param: str | None = None
    widget: str = ""
    origin: str = "aidogui"

    def to_dict(self) -> dict[str, Any]:
        return {
            "from": self.from_screen, "on": self.on, "to": self.to,
            "policy": self.policy, "param": self.param,
            "widget": self.widget, "origin": self.origin,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Flow:
        return cls(
            from_screen=d["from"], on=d["on"], to=d["to"],
            policy=d.get("policy", "DEL"), param=d.get("param"),
            widget=d.get("widget", ""), origin=d.get("origin", "aidogui"),
        )

    @property
    def param_key(self) -> str:
        return (self.param or "").partition("=")[0].strip()

    @property
    def param_val(self) -> str:
        return (self.param or "").partition("=")[2].strip()


@dataclass
class DisplayBind:
    """Model field -> widget property.

    The View half of the MVP loop: which widget shows which model field.
    ``prop`` names the widget property to update ("text", "selected",
    "options"); ``ctype`` is the model field's type, so the generator can
    pick the right LVGL setter.

    ``format``/``scale``/``offset``/``values`` describe HOW the number is
    rendered - the plain "%d" of a raw field is useless on an embedded menu
    ("+3 dB", "620 Hz", "ON"). They are optional: without them the generator
    keeps its historic behaviour.
    """
    screen: str
    widget: str
    field: str
    prop: str = "text"
    format: str = ""
    positive_format: str = ""
    scale: float | None = None
    offset: float | None = None
    values: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"screen": self.screen, "widget": self.widget,
                               "field": self.field, "prop": self.prop}
        if self.format:
            out["format"] = self.format
        if self.positive_format:
            out["positive_format"] = self.positive_format
        if self.scale is not None:
            out["scale"] = self.scale
        if self.offset is not None:
            out["offset"] = self.offset
        if self.values:
            out["values"] = list(self.values)
        return out

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> DisplayBind:
        return cls(screen=d["screen"], widget=d["widget"], field=d["field"],
                   prop=d.get("prop", "text"), format=d.get("format", ""),
                   positive_format=d.get("positive_format", ""),
                   scale=d.get("scale"), offset=d.get("offset"),
                   values=list(d.get("values", []) or []))


#: How a menu row behaves when the user pushes it.
MENU_ITEM_KINDS = ("plain", "nav", "toggle", "value")


@dataclass
class MenuItem:
    """One row of a scrollable menu screen.

    ``label``/``value`` are widget ids of the row text and the row value.
    ``kind`` says what PUSH does on that row:

    * ``plain``  - nothing (the value is a literal in the design file)
    * ``nav``    - go to the screen the ``command`` points at
    * ``toggle`` - enter adjust mode, UP/DOWN flip the boolean ``field``
    * ``value``  - enter adjust mode, UP/DOWN change ``field`` in
                   ``min..max`` by ``step``
    """
    label: str
    value: str = ""
    kind: str = "plain"
    command: str = ""
    field: str = ""
    min: int = 0
    max: int = 0
    step: int = 1

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"label": self.label}
        if self.value:
            out["value"] = self.value
        if self.kind and self.kind != "plain":
            out["kind"] = self.kind
        if self.command:
            out["command"] = self.command
        if self.field:
            out["field"] = self.field
        if self.kind == "value":
            out["min"] = self.min
            out["max"] = self.max
            out["step"] = self.step
        return out

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> MenuItem:
        return cls(label=d["label"], value=d.get("value", ""),
                   kind=d.get("kind", "plain"), command=d.get("command", ""),
                   field=d.get("field", ""), min=int(d.get("min", 0)),
                   max=int(d.get("max", 0)), step=int(d.get("step", 1)))


@dataclass
class MenuSpec:
    """The scrollable list of a screen.

    This is the piece an embedded menu needs and a plain widget tree cannot
    express: which widget is the focused row's frame, where the list starts,
    how tall a row is and how many rows fit - plus the per-row behaviour the
    Model needs (kind, bound field, min/max/step).
    """
    focus_field: str = ""
    scroll_field: str = ""
    adjust_field: str = ""
    frame_widget: str = ""
    x: int = 0
    y: int = 0
    row_height: int = 0
    visible_rows: int = 0
    # Which commands walk / activate the list. Empty means the convention
    # (UP / DOWN / PUSH / BACK), so a project that names its keys differently
    # only has to say so once.
    up_command: str = ""
    down_command: str = ""
    push_command: str = ""
    back_command: str = ""
    items: list[MenuItem] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.focus_field:
            out["focus_field"] = self.focus_field
        if self.scroll_field:
            out["scroll_field"] = self.scroll_field
        if self.adjust_field:
            out["adjust_field"] = self.adjust_field
        if self.frame_widget:
            out["frame_widget"] = self.frame_widget
        if self.x:
            out["x"] = self.x
        if self.y:
            out["y"] = self.y
        if self.row_height:
            out["row_height"] = self.row_height
        if self.visible_rows:
            out["visible_rows"] = self.visible_rows
        if self.up_command:
            out["up_command"] = self.up_command
        if self.down_command:
            out["down_command"] = self.down_command
        if self.push_command:
            out["push_command"] = self.push_command
        if self.back_command:
            out["back_command"] = self.back_command
        out["items"] = [i.to_dict() for i in self.items]
        return out

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> MenuSpec:
        return cls(focus_field=d.get("focus_field", ""),
                   scroll_field=d.get("scroll_field", ""),
                   adjust_field=d.get("adjust_field", ""),
                   frame_widget=d.get("frame_widget", ""),
                   x=int(d.get("x", 0)), y=int(d.get("y", 0)),
                   row_height=int(d.get("row_height", 0)),
                   visible_rows=int(d.get("visible_rows", 0)),
                   up_command=d.get("up_command", ""),
                   down_command=d.get("down_command", ""),
                   push_command=d.get("push_command", ""),
                   back_command=d.get("back_command", ""),
                   items=[MenuItem.from_dict(i) for i in d.get("items", [])])


@dataclass
class Font:
    """A font used by the design.

    ``kind`` is "builtin" (LVGL's own font, e.g. lv_font_montserrat_20) or
    "file" (a converted font file shipped with the project).
    """
    name: str
    kind: str = "builtin"
    symbol: str = ""
    size: int = 0
    file: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind, "symbol": self.symbol,
                "size": self.size, "file": self.file}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Font:
        return cls(name=d["name"], kind=d.get("kind", "builtin"),
                   symbol=d.get("symbol", ""), size=int(d.get("size", 0)),
                   file=d.get("file", ""))


@dataclass
class Asset:
    """A binary resource imported from the source design (image, font…).

    The IR keeps the REFERENCE, not the payload: ``file`` is relative to the
    project's ``ui/`` folder, ``symbol`` is the C symbol the generated code
    uses.
    """
    name: str
    kind: str = "image"
    symbol: str = ""
    file: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "kind": self.kind,
                "symbol": self.symbol, "file": self.file}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Asset:
        return cls(name=d["name"], kind=d.get("kind", "image"),
                   symbol=d.get("symbol", ""), file=d.get("file", ""))


@dataclass
class Field:
    name: str
    ctype: str = "float"
    init: Any = 0
    keyed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "ctype": self.ctype,
                "init": self.init, "keyed": self.keyed}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Field:
        return cls(name=d["name"], ctype=d.get("ctype", "float"),
                   init=d.get("init", 0), keyed=bool(d.get("keyed", False)))


@dataclass
class InputSpec:
    id: str
    kind: str
    label: str = ""
    bind: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "label": self.label, "bind": dict(self.bind)}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> InputSpec:
        return cls(id=d["id"], kind=d["kind"], label=d.get("label", ""),
                   bind=dict(d.get("bind", {})))


@dataclass
class OutputSpec:
    id: str
    kind: str
    label: str = ""
    bind: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "label": self.label, "bind": dict(self.bind)}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> OutputSpec:
        return cls(id=d["id"], kind=d["kind"], label=d.get("label", ""),
                   bind=dict(d.get("bind", {})))


@dataclass
class IRProject:
    project: str
    source: SourceInfo = field(default_factory=SourceInfo)
    display: dict[str, Any] = field(default_factory=lambda: {"width": 320, "height": 280, "color_depth": 16})
    screens: list[Screen] = field(default_factory=list)
    commands: list[Command] = field(default_factory=list)
    bindings: list[Binding] = field(default_factory=list)
    flows: list[Flow] = field(default_factory=list)
    display_binds: list[DisplayBind] = field(default_factory=list)
    assets: list[Asset] = field(default_factory=list)
    fonts: list[Font] = field(default_factory=list)
    fields: list[Field] = field(default_factory=list)
    inputs: list[InputSpec] = field(default_factory=list)
    outputs: list[OutputSpec] = field(default_factory=list)
    layout: dict[str, list[float]] = field(default_factory=dict)
    notes: str = ""
    demo: DemoInfo = field(default_factory=DemoInfo)
    ir_version: int = IR_VERSION

    # -- persistence -------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "ir_version": self.ir_version,
            "project": self.project,
            "display": dict(self.display),
            "source": self.source.to_dict(),
            "screens": [s.to_dict() for s in self.screens],
            "commands": [c.to_dict() for c in self.commands],
            "bindings": [b.to_dict() for b in self.bindings],
            "flows": [f.to_dict() for f in self.flows],
            "displayBinds": [d.to_dict() for d in self.display_binds],
            "assets": [a.to_dict() for a in self.assets],
            "fonts": [f.to_dict() for f in self.fonts],
            "fields": [f.to_dict() for f in self.fields],
            "inputs": [i.to_dict() for i in self.inputs],
            "outputs": [o.to_dict() for o in self.outputs],
            "layout": {k: list(v) for k, v in self.layout.items()},
            "demo": self.demo.to_dict(),
            "notes": self.notes,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> IRProject:
        if int(d.get("ir_version", 0)) != IR_VERSION:
            raise ValueError(f"unsupported ir_version: {d.get('ir_version')} (expected {IR_VERSION})")
        return cls(
            ir_version=IR_VERSION,
            project=d["project"],
            source=SourceInfo.from_dict(d.get("source", {})),
            display=dict(d.get("display", {"width": 320, "height": 280, "color_depth": 16})),
            screens=[Screen.from_dict(s) for s in d.get("screens", [])],
            commands=[Command.from_dict(c) for c in d.get("commands", [])],
            bindings=[Binding.from_dict(b) for b in d.get("bindings", [])],
            flows=[Flow.from_dict(f) for f in d.get("flows", [])],
            display_binds=[DisplayBind.from_dict(x) for x in d.get("displayBinds", [])],
            assets=[Asset.from_dict(x) for x in d.get("assets", [])],
            fonts=[Font.from_dict(x) for x in d.get("fonts", [])],
            fields=[Field.from_dict(f) for f in d.get("fields", [])],
            inputs=[InputSpec.from_dict(i) for i in d.get("inputs", [])],
            outputs=[OutputSpec.from_dict(o) for o in d.get("outputs", [])],
            layout={k: list(v) for k, v in d.get("layout", {}).items()},
            demo=DemoInfo.from_dict(d.get("demo")),
            notes=d.get("notes", ""),
        )

    @classmethod
    def load(cls, path: Path | str) -> IRProject:
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def save(self, path: Path | str) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False) + "\n",
                     encoding="utf-8")
        return p

    # -- lookups -----------------------------------------------------------
    @property
    def bootstrap(self) -> str:
        for s in self.screens:
            if s.bootstrap:
                return s.id
        return self.screens[0].id if self.screens else ""

    def screen(self, sid: str) -> Screen | None:
        return next((s for s in self.screens if s.id == sid), None)

    @property
    def screen_ids(self) -> list[str]:
        return [s.id for s in self.screens]

    @property
    def command_ids(self) -> list[str]:
        return [c.id for c in self.commands]

    def all_overrides(self) -> list[tuple[str, Widget, dict[str, Any]]]:
        """(screen_id, widget, changed_props) for every user fine-tuning."""
        out: list[tuple[str, Widget, dict[str, Any]]] = []
        for s in self.screens:
            for w in s.widgets:
                diff = w.overrides()
                if diff:
                    out.append((s.id, w, diff))
        return out

    # -- validation --------------------------------------------------------
    def validate(self) -> list[str]:
        """Structural + referential validation. Returns a list of errors (empty = OK).

        ``core/ir/schema.json`` is the normative shape; this validator is
        dependency-free so the toolchain stays zero-install. If ``jsonschema``
        happens to be installed it is used as an additional strict check.
        """
        errors: list[str] = []
        d = self.to_dict()

        if self.ir_version != IR_VERSION:
            errors.append(f"ir_version must be {IR_VERSION}")
        if not self.project or not self.project[0].isalnum():
            errors.append("project must be a valid identifier")
        if not self.screens:
            errors.append("at least one screen is required")
        if self.source.tool not in _TOOLS:
            errors.append(f"source.tool invalid: {self.source.tool}")
        if int(self.display.get("width", 0)) < 1 or int(self.display.get("height", 0)) < 1:
            errors.append("display.width/height must be positive")

        sids = [s.id for s in self.screens]
        if len(set(sids)) != len(sids):
            errors.append("duplicate screen ids")
        boots = [s.id for s in self.screens if s.bootstrap]
        if len(boots) > 1:
            errors.append(f"multiple bootstrap screens: {boots}")
        for s in self.screens:
            wids = [w.id for w in s.widgets]
            if len(set(wids)) != len(wids):
                errors.append(f"duplicate widget ids in screen {s.id}")
            for w in s.widgets:
                if w.type not in load_widget_registry()["types"]:
                    errors.append(f"unknown widget type {w.type} at {s.id}.{w.id}")
                if w.parent != "root" and w.parent not in wids:
                    errors.append(f"unknown parent {w.parent} at {s.id}.{w.id}")

        cids = [c.id for c in self.commands]
        if len(set(cids)) != len(cids):
            errors.append("duplicate command ids")
        for c in self.commands:
            if not c.id or not c.id[0].isupper():
                errors.append(f"command id must be UPPER_SNAKE: {c.id}")
            if c.origin not in _ORIGINS:
                errors.append(f"command origin invalid: {c.origin}")

        for b in self.bindings:
            s = self.screen(b.screen)
            if not s:
                errors.append(f"binding references unknown screen {b.screen}")
            elif not s.widget(b.widget):
                errors.append(f"binding references unknown widget {b.screen}.{b.widget}")
            if b.command not in cids:
                errors.append(f"binding references unknown command {b.command}")
            if b.event not in _EVENTS:
                errors.append(f"binding event invalid: {b.event}")

        for f in self.flows:
            if f.from_screen not in sids:
                errors.append(f"flow.from unknown screen {f.from_screen}")
            if f.to not in sids:
                errors.append(f"flow.to unknown screen {f.to}")
            if f.on not in cids:
                errors.append(f"flow.on unknown command {f.on}")
            if f.policy not in _POLICIES:
                errors.append(f"flow.policy invalid: {f.policy}")

        for f in self.fields:
            if f.ctype not in _CTYPES:
                errors.append(f"field ctype invalid: {f.ctype}")

        field_names = {f.name for f in self.fields}
        for d in self.display_binds:
            s = self.screen(d.screen)
            if not s:
                errors.append(f"displayBind references unknown screen {d.screen}")
            elif not s.widget(d.widget):
                errors.append(
                    f"displayBind references unknown widget {d.screen}.{d.widget}")
            if d.field not in field_names:
                errors.append(f"displayBind references unknown field {d.field}")
            if d.prop not in _DISPLAY_PROPS:
                errors.append(f"displayBind prop invalid: {d.prop}")

        for s in self.screens:
            menu = s.menu
            if not menu:
                continue
            if not menu.items:
                errors.append(f"menu of screen {s.id} has no items")
            for name in (menu.focus_field, menu.scroll_field, menu.adjust_field):
                if name and name not in field_names:
                    errors.append(
                        f"menu of screen {s.id} references unknown field {name}")
            if menu.frame_widget and not s.widget(menu.frame_widget):
                errors.append(
                    f"menu of screen {s.id} references unknown frame widget "
                    f"{menu.frame_widget}")
            for item in menu.items:
                if item.kind not in MENU_ITEM_KINDS:
                    errors.append(
                        f"menu item kind invalid: {item.kind} ({s.id}.{item.label})")
                if not s.widget(item.label):
                    errors.append(
                        f"menu item references unknown widget {s.id}.{item.label}")
                if item.value and not s.widget(item.value):
                    errors.append(
                        f"menu item references unknown widget {s.id}.{item.value}")
                if item.command and item.command not in cids:
                    errors.append(
                        f"menu item references unknown command {item.command}")
                if item.field and item.field not in field_names:
                    errors.append(
                        f"menu item references unknown field {item.field}")
                if item.kind == "value" and item.max < item.min:
                    errors.append(
                        f"menu item max < min ({s.id}.{item.label})")

        asset_names = {a.name for a in self.assets}
        for a in self.assets:
            if a.kind not in _ASSET_KINDS:
                errors.append(f"asset kind invalid: {a.kind}")
            if not a.symbol:
                errors.append(f"asset {a.name} has no C symbol")

        font_names = {f.name for f in self.fonts}
        for f in self.fonts:
            if f.kind not in _FONT_KINDS:
                errors.append(f"font kind invalid: {f.kind}")
            if not f.symbol:
                errors.append(f"font {f.name} has no C symbol")
        for s in self.screens:
            for w in s.widgets:
                styles = w.styles or {}
                for state, props in styles.items():
                    font = props.get("text_font") if isinstance(props, dict) else None
                    if font and font not in font_names:
                        errors.append(
                            f"widget {s.id}.{w.id} references unknown font {font}")
                ref = w.props.get("image") if isinstance(w.props, dict) else None
                if ref and ref not in asset_names:
                    errors.append(
                        f"widget {s.id}.{w.id} references unknown asset {ref}")

        for i in self.inputs:
            if i.kind not in _INPUT_KINDS:
                errors.append(f"input kind invalid: {i.kind}")
        for o in self.outputs:
            if o.kind not in _OUTPUT_KINDS:
                errors.append(f"output kind invalid: {o.kind}")

        try:
            import jsonschema  # type: ignore
            schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
            for err in jsonschema.Draft202012Validator(schema).iter_errors(d):
                errors.append("schema: " + "/".join(str(x) for x in err.path) + ": " + err.message)
        except ImportError:
            pass
        return errors

    # -- legacy contract view (read-only projection) -----------------------
    def to_io_contract(self) -> dict[str, Any]:
        """Project IR into the existing ``io.json`` v2 shape consumed by the
        legacy Qt/Tk workbench and scripts. This is a one-way projection.
        """
        return {
            "version": 2,
            "project": self.project,
            "fields": [f.to_dict() for f in self.fields],
            "inputs": [i.to_dict() for i in self.inputs],
            "outputs": [o.to_dict() for o in self.outputs],
            "flows": [
                {
                    "from": f.from_screen, "on": f.on, "to": f.to,
                    "policy": f.policy, "src": f.origin, "widget": f.widget,
                    **({"param": f.param} if f.param else {}),
                }
                for f in self.flows
            ],
            "layout": {k: list(v) for k, v in self.layout.items()},
            "layout_v": 2,
            # Which parts of the example are demo code (see DemoInfo). The IO
            # console can flip this and rebuild: the project then runs only on
            # externally supplied values.
            "demo": self.demo.to_dict(),
        }


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
