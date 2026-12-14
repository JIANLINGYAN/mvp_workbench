"""AIUI-UI-MARKUP v1 frontend: parse, validate and compile markup to canonical IR.

``design/*.ui.xml`` is the declarative source of truth for the aiui runtime UI
(see ``middleware/docs/UI-MARKUP.md``).  This module is the frontend half of the
runtime-UI-data pipeline: it parses the XML *with source positions* using
:mod:`xml.parsers.expat`, validates it against the curated LVGL 9.5.0
vocabulary in :mod:`aiui.ui_vocab`, and compiles it into the canonical IR model
consumed by :mod:`aiui.spec` (``prototype.spec.json`` v1).  The binary compiler
(workstream B) consumes that IR; this module never writes generated artifacts.

Public API
==========

``parse_markup(path, *, project=None, validate_ir=True)``
    Parse + validate + compile one markup file.  Returns ``(ir, diagnostics)``.
    ``ir`` is the canonical IR dict (``None`` only when the XML itself is
    malformed, i.e. someone must fix the file first); ``diagnostics`` is a
    :class:`Diagnostics` collection.  ``project`` enables design-relative file
    existence checks (theme font files / assets) and relative diagnostic paths.

``compile_markup(source, *, project=None, source_name=None, base_dir=None,
validate_ir=True)``
    Same pipeline but ``source`` may be a filesystem path *or* markup text.
    This is the function other workstreams should call; ``source`` starting
    with ``<`` is treated as markup text, everything else as a path.
    ``base_dir`` overrides the directory used to resolve ``file="..."`` refs
    (default: ``project.design_dir`` or the markup file's directory).

``validate_markup(path, *, project=None)``
    Convenience wrapper returning only the :class:`Diagnostics`.

``canonical_ir_hash(ir)``
    SHA-256 of the canonical (sorted, compact) JSON of the IR.  Same markup ->
    same hash; used by approvals/receipts.

Diagnostics
-----------

Every finding is a :class:`Diagnostic` with the documented shape::

    {"severity": "error", "code": "UI004", "file": "design/app.ui.xml",
     "line": 42, "column": 7, "path": "/screens/0/root/children/2",
     "message": "button requires id", "hint": "add id=\\"btn_plus\\""}

``line``/``column`` are 1-based; ``column`` points at the offending attribute
name when the diagnostic is attribute-scoped, otherwise at the element's ``<``.
``path`` is a structural JSON pointer into the markup (``/screens/0/root/...``).
Error codes are ``UI001``..``UI012`` from :data:`aiui.ui_vocab.ERROR_CODES`;
literal theme values produce the documented warning ``UI030``.  After the markup
compiles, the resulting IR is also run through :func:`aiui.spec.validate` and
its ``SPxxx``/``GATE001`` findings are merged with the same shape (``file`` is
the markup file, ``line``/``column`` mapped back to the source element).

Compilation conventions (canonical IR)
--------------------------------------

* Every ``<screen>`` must have exactly one direct child.  The child is wrapped
  in an implicit, full-display absolute ``obj`` root (``<screen-id>_root``), as
  required by ``spec.validate``.  Extra direct children are ``UI009``.
* Stable ids: widgets require ``id`` (``UI004``); containers (``obj``/``col``/
  ``row``/``abs``) may omit it and get a deterministic id derived from the
  screen/parent (``<screen>_content`` / ``<parent>_<index>``).
* ``col``/``row`` -> flex layout; ``<abs>`` -> ``pos``/``size``; ``<obj>``
  needs ``flex="row|column"`` or explicit ``x y w h``.  A screen's single child
  may omit coordinates.  Children of an absolute container must be positioned.
* A leaf inside a flex parent may omit layout (the flex parent flows it) or
  give ``size="W H"`` -> absolute layout with ``pos=[0,0]`` (size only).
* ``pad`` on a flex container becomes ``layout.pad`` (integer); elsewhere it is
  the ``pad_all`` style.  Theme tokens are preserved as token names in
  ``style`` (as ``spec.validate`` expects) and resolved to integers in layout.
* ``space-evenly`` is LVGL-valid but not representable in canonical IR v1, so
  it is rejected as ``UI008`` (use ``space-around`` for now).
* P1 syntax (``<components>``, ``<use>``, ``<styles>``, ``<include>``, named
  ``style=`` refs, per-node ``<event>`` children) is recognised but rejected as
  ``UI008`` until implemented.
* The IR is byte-for-byte deterministic: declaration order is preserved where
  it is semantic, ids are derived structurally, and no paths/timestamps are
  embedded.  ``canonical_ir_hash`` is therefore stable across runs.

The module is Python-standard-library only (3.10+) and never mutates
``spec.py`` or the curated tables in ``ui_vocab.py``.
"""

from __future__ import annotations

import bisect
import re
import xml.parsers.expat as _expat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from . import PROTO_VERSION
from . import spec as spec_mod
from . import ui_vocab
from .errors import AIUIError
from .hashing import sha256_value
from .paths import Project

__all__ = [
    "Diagnostic",
    "Diagnostics",
    "parse_markup",
    "compile_markup",
    "validate_markup",
    "canonical_ir_hash",
]

#: Root element name / document sections.
ROOT_TAG = "ui"
SECTION_TAGS: tuple[str, ...] = (
    "theme",
    "assets",
    "subjects",
    "commands",
    "events",
    "screens",
    "rules",
    "nav",
    "scenarios",
    "shots",
    "questions",
)

#: P1 syntax the grammar freezes but the P0 compiler does not implement yet.
P1_ELEMENTS: frozenset[str] = frozenset(
    {"components", "component", "param", "use", "styles", "include"}
)

#: Structural elements plus the node tags; used for "known element, wrong place".
THEME_KEYS: dict[str, str] = {
    "color": "colors",
    "font": "fonts",
    "radius": "radius",
    "space": "space",
}
NODE_TAGS = frozenset(ui_vocab.NODE_TAGS)
CONTAINER_TAGS = frozenset({"obj", "col", "row", "abs", "button"})
LEAF_WIDGET_ATTRS: dict[str, frozenset[str]] = {
    "obj": frozenset(),
    "col": frozenset(),
    "row": frozenset(),
    "abs": frozenset(),
    "label": frozenset({"text"}),
    "button": frozenset({"text"}),
    "image": frozenset({"src"}),
    "slider": frozenset({"min", "max", "value"}),
    "arc": frozenset({"min", "max", "value"}),
    "bar": frozenset({"min", "max", "value"}),
    "switch": frozenset({"checked"}),
    "checkbox": frozenset({"text", "checked"}),
    "dropdown": frozenset({"options", "selected"}),
    "roller": frozenset({"options", "selected", "visible-rows"}),
    "led": frozenset({"color"}),
    "line": frozenset({"points"}),
}

EDGE_ATTRS: frozenset[str] = frozenset({"id", "size", "style", "bind", "prop", "fmt", "cmd", "event", "on"})
LAYOUT_ATTRS: frozenset[str] = frozenset({"flex", "gap", "align-main", "align-cross", "x", "y", "w", "h"})
STYLE_ATTRS: frozenset[str] = frozenset(ui_vocab.STYLE_ATTRS)
COMMON_NODE_ATTRS: frozenset[str] = EDGE_ATTRS | STYLE_ATTRS

#: Markup ``on`` attribute -> canonical IR event name.
ATTR_TO_EVENT: dict[str, str] = {attr: ir for ir, attr in ui_vocab.SPEC_EVENT_TO_ATTR.items()}
EVENT_TO_ATTR: dict[str, str] = dict(ui_vocab.SPEC_EVENT_TO_ATTR)

#: Default markup ``on`` attribute when ``cmd``/``event`` is used without ``on``.
DEFAULT_EVENT: dict[str, str] = {
    "obj": "click",
    "label": "click",
    "button": "click",
    "image": "click",
    "slider": "value-changed",
    "arc": "value-changed",
    "bar": "value-changed",
    "switch": "checked",
    "checkbox": "checked",
    "dropdown": "value-changed",
    "roller": "value-changed",
}

#: Style attribute families used by the value validators.
STYLE_COLORS = frozenset({"bg", "text-color", "border-color", "shadow-color"})
STYLE_OPACITIES = frozenset(
    {"bg-opacity", "text-opacity", "border-opacity", "opacity", "shadow-opacity"}
)
STYLE_INTS = frozenset({"border-width", "letter-space", "line-space", "shadow-width"})
STYLE_SPACES = frozenset({"pad", "pad-x", "pad-y"})

COLOR_RE = spec_mod.COLOR_RE
ID_RE = spec_mod.ID_RE
NAME_RE = spec_mod.NAME_RE
TOKEN_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
INT_RE = re.compile(r"^[+-]?\d+$")
SIZE_RE = re.compile(r"^\s*(\d+)\s+(\d+)\s*$")
LANG_RE = re.compile(r"^[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]{1,8})*$")

MARKUP_VERSION = str(ui_vocab.MARKUP_VERSION)


def _lvgl_version() -> str:
    try:
        return ui_vocab.manifest_version()
    except ValueError:  # pragma: no cover - manifest is committed and tested
        return ".".join(str(part) for part in ui_vocab.PINNED_VERSION)


LVGL_VERSION = _lvgl_version()

#: Every attribute name the vocabulary knows about.  Used to distinguish
#: ``UI003`` (unknown attribute) from ``UI011`` (known, but unsupported here).
ALL_KNOWN_ATTRS: frozenset[str] = frozenset(
    {
        # <ui>
        "version",
        "lvgl",
        "name",
        "width",
        "height",
        "color-depth",
        "input",
        "language",
        # <theme>
        "value",
        "file",
        "builtin",
        "size",
        "weight",
        # <assets>
        "path",
        "origin",
        "license",
        "kind",
        # contract
        "type",
        "init",
        "min",
        "max",
        "unit",
        "values",
        "storage",
        "max-len",
        "exposed",
        "arg",
        # nodes / edges
        "id",
        "style",
        "bind",
        "prop",
        "fmt",
        "cmd",
        "event",
        "on",
        "text",
        "src",
        "checked",
        "options",
        "selected",
        "visible-rows",
        "color",
        "points",
        "flex",
        "gap",
        "align-main",
        "align-cross",
        "x",
        "y",
        "w",
        "h",
        # rules / nav / scenarios / shots / questions
        "target",
        "op",
        "value-from",
        "screen",
        "widget",
        "subject",
        "set",
        "severity",
        "status",
        "question",
        "answer",
        "assumption",
    }
    | STYLE_ATTRS
)

#: All element names known to the grammar (used for context diagnostics).
KNOWN_ELEMENTS: frozenset[str] = frozenset(
    {
        "ui",
        "theme",
        "assets",
        "subjects",
        "subject",
        "commands",
        "command",
        "events",
        "event",
        "screens",
        "screen",
        "rules",
        "rule",
        "set",
        "nav",
        "go",
        "scenarios",
        "scenario",
        "cmd",
        "tap",
        "expect",
        "shots",
        "shot",
        "questions",
        "question",
        "color",
        "font",
        "radius",
        "space",
        "image",
        "icon",
    }
    | set(ui_vocab.NODE_TAGS)
    | set(P1_ELEMENTS)
)

#: Section element -> allowed attribute names.
ROOT_ATTRS: frozenset[str] = frozenset(
    {"version", "lvgl", "name", "width", "height", "color-depth", "input", "language"}
)
THEME_COLOR_ATTRS: frozenset[str] = frozenset({"name", "value"})
THEME_FONT_ATTRS: frozenset[str] = frozenset({"name", "file", "builtin", "size", "weight"})
THEME_NUM_ATTRS: frozenset[str] = frozenset({"name", "value"})
ASSET_ATTRS: frozenset[str] = frozenset({"id", "path", "origin", "license", "kind"})
SUBJECT_ATTRS: frozenset[str] = frozenset(
    {"name", "type", "init", "min", "max", "unit", "values", "storage", "max-len", "exposed"}
)
COMMAND_ATTRS: frozenset[str] = frozenset({"name", "arg", "exposed"})
EVENT_ATTRS_EL: frozenset[str] = frozenset({"name", "arg", "exposed"})
SCREEN_ATTRS: frozenset[str] = frozenset({"id"})
RULE_ATTRS: frozenset[str] = frozenset({"on"})
RULE_SET_ATTRS: frozenset[str] = frozenset({"target", "op", "value", "value-from"})
GO_ATTRS: frozenset[str] = frozenset({"cmd", "screen"})
SCENARIO_ATTRS: frozenset[str] = frozenset({"name"})
SCENARIO_CMD_ATTRS: frozenset[str] = frozenset({"name"})
SCENARIO_EVENT_ATTRS: frozenset[str] = frozenset({"name", "arg"})
SCENARIO_TAP_ATTRS: frozenset[str] = frozenset({"widget"})
SCENARIO_SET_ATTRS: frozenset[str] = frozenset({"widget", "value"})
SCENARIO_EXPECT_ATTRS: frozenset[str] = frozenset({"subject", "screen", "widget", "value", "text"})
SHOT_ATTRS: frozenset[str] = frozenset({"name", "screen", "set"})
QUESTION_ATTRS: frozenset[str] = frozenset(
    {"id", "severity", "status", "question", "answer", "assumption", "options"}
)

RESERVED_SUBJECTS = spec_mod.RESERVED_SUBJECTS
RESERVED_EVENTS = spec_mod.RESERVED_EVENTS
SUBJECT_TYPES = ui_vocab.SUBJECT_TYPES
FLEX_DIRS = ui_vocab.FLEX_DIRS
FLEX_MAIN = ui_vocab.FLEX_MAIN
FLEX_CROSS = ui_vocab.FLEX_CROSS

_MISSING = object()


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Diagnostic:
    """One markup-frontend finding (stable codes, source position included)."""

    severity: str
    code: str
    file: str
    line: int
    column: int
    path: str
    message: str
    hint: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity,
            "code": self.code,
            "file": self.file,
            "line": self.line,
            "column": self.column,
            "path": self.path,
            "message": self.message,
            "hint": self.hint,
        }

    def format(self) -> str:
        where = f"{self.file}:{self.line}:{self.column}"
        tail = f" ({self.hint})" if self.hint else ""
        return f"{where}: {self.severity} {self.code}: {self.message}{tail}"


class Diagnostics:
    """Ordered collection of :class:`Diagnostic` findings with stable helpers."""

    def __init__(self) -> None:
        self.items: list[Diagnostic] = []
        self._seen: set[tuple[Any, ...]] = set()

    # -- construction ----------------------------------------------------
    def add(
        self,
        severity: str,
        code: str,
        file: str,
        line: int,
        column: int,
        path: str,
        message: str,
        hint: str = "",
    ) -> Diagnostic:
        key = (severity, code, file, line, column, path, message)
        if key in self._seen:
            return self.items[-1] if self.items else Diagnostic(
                severity, code, file, line, column, path, message, hint
            )
        self._seen.add(key)
        item = Diagnostic(severity, code, file, line, column, path, message, hint)
        self.items.append(item)
        return item

    def error(self, code: str, file: str, line: int, column: int, path: str, message: str, hint: str = "") -> Diagnostic:
        return self.add("error", code, file, line, column, path, message, hint)

    def warning(self, code: str, file: str, line: int, column: int, path: str, message: str, hint: str = "") -> Diagnostic:
        return self.add("warning", code, file, line, column, path, message, hint)

    def extend(self, other: "Diagnostics") -> None:
        for item in other.items:
            self.add(
                item.severity,
                item.code,
                item.file,
                item.line,
                item.column,
                item.path,
                item.message,
                item.hint,
            )

    # -- queries ---------------------------------------------------------
    @property
    def errors(self) -> list[Diagnostic]:
        return [i for i in self.items if i.severity == "error"]

    @property
    def warnings(self) -> list[Diagnostic]:
        return [i for i in self.items if i.severity == "warning"]

    def has_errors(self) -> bool:
        return any(i.severity == "error" for i in self.items)

    def codes(self) -> list[str]:
        return [i.code for i in self.items]

    def first_error(self) -> Diagnostic | None:
        return next((i for i in self.items if i.severity == "error"), None)

    def as_list(self) -> list[dict[str, Any]]:
        return [i.as_dict() for i in self.items]

    def summary(self) -> dict[str, Any]:
        return {"errors": len(self.errors), "warnings": len(self.warnings), "items": self.as_list()}

    def __iter__(self) -> Iterator[Diagnostic]:
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)

    def __bool__(self) -> bool:
        return bool(self.items)


# ---------------------------------------------------------------------------
# Parsing (expat with source positions)
# ---------------------------------------------------------------------------


class _Source:
    """UTF-8 markup bytes plus a byte-offset -> (line, column) translator."""

    def __init__(self, data: bytes, file: str) -> None:
        self.data = data
        self.file = file
        self._line_start_bytes: list[int] = [0]
        offset = 0
        while True:
            idx = data.find(b"\n", offset)
            if idx < 0:
                break
            self._line_start_bytes.append(idx + 1)
            offset = idx + 1

    def position(self, byte_offset: int) -> tuple[int, int]:
        byte_offset = max(0, min(byte_offset, len(self.data)))
        line = bisect.bisect_right(self._line_start_bytes, byte_offset)
        start = self._line_start_bytes[line - 1]
        column = len(self.data[start:byte_offset].decode("utf-8", errors="replace")) + 1
        return line, column

    def line_text(self, line: int) -> str:
        start = self._line_start_bytes[line - 1]
        end = self._line_start_bytes[line] - 1 if line < len(self._line_start_bytes) else len(self.data)
        return self.data[start:end].decode("utf-8", errors="replace")


@dataclass
class _Element:
    tag: str
    attrs: dict[str, str]
    file: str
    line: int
    column: int
    path: str
    byte_offset: int = 0
    parent: "_Element | None" = field(default=None, repr=False, compare=False)
    children: list["_Element"] = field(default_factory=list, repr=False, compare=False)
    attr_positions: dict[str, tuple[int, int]] = field(default_factory=dict, repr=False)

    def attr(self, name: str, default: Any = None) -> Any:
        return self.attrs.get(name, default)

    def has(self, name: str) -> bool:
        return name in self.attrs


def _attribute_positions(data: bytes, tag_start: int) -> dict[str, int]:
    """Return attribute-name -> byte offset for the start tag at ``tag_start``."""
    size = len(data)
    i = tag_start
    if i >= size or data[i : i + 1] != b"<":
        return {}
    i += 1
    while i < size and data[i : i + 1] not in b" \t\r\n/>":
        i += 1
    positions: dict[str, int] = {}
    while i < size:
        char = data[i : i + 1]
        if char in b" \t\r\n":
            i += 1
            continue
        if char in b"/>":
            break
        name_start = i
        while i < size and data[i : i + 1] not in b" \t\r\n=/>":
            i += 1
        name = data[name_start:i].decode("utf-8", errors="replace")
        while i < size and data[i : i + 1] in b" \t\r\n":
            i += 1
        if i < size and data[i : i + 1] == b"=":
            i += 1
            while i < size and data[i : i + 1] in b" \t\r\n":
                i += 1
            if i < size and data[i : i + 1] in b"'\"":
                quote = data[i : i + 1]
                i += 1
                while i < size and data[i : i + 1] != quote:
                    i += 1
                i += 1
        if name:
            positions[name] = name_start
    return positions


def _child_path(parent: _Element | None, tag: str, index: int) -> str:
    """Structural JSON-pointer path assigned to a new element."""
    if parent is None:
        return "/"
    path = parent.path
    ptag = parent.tag
    if ptag == ROOT_TAG:
        return "/" + tag
    if ptag == "theme":
        key = THEME_KEYS.get(tag)
        return f"/theme/{key}/{index}" if key else f"/theme/children/{index}"
    if ptag == "assets":
        return f"/assets/{index}"
    if ptag in ("subjects", "commands", "events"):
        return f"/{ptag}/{index}"
    if ptag == "screens":
        return f"/screens/{index}" if tag == "screen" else f"/screens/children/{index}"
    if ptag == "screen":
        screen_no = path.rsplit("/", 1)[-1]
        return f"/screens/{screen_no}/root"
    if ptag == "rules":
        return f"/rules/{index}"
    if ptag == "rule":
        return f"{path}/do/{index}"
    if ptag == "nav":
        return f"/nav/{index}"
    if ptag == "scenarios":
        return f"/scenarios/{index}"
    if ptag == "scenario":
        return f"{path}/steps/{index}"
    if ptag == "shots":
        return f"/shots/{index}"
    if ptag == "questions":
        return f"/questions/{index}"
    return f"{path}/children/{index}"


def _parse_xml(data: bytes, file: str) -> tuple[_Element | None, Diagnostics]:
    """Parse markup bytes into an element tree carrying source positions."""
    diags = Diagnostics()
    source = _Source(data, file)
    parser = _expat.ParserCreate()
    parser.ordered_attributes = True
    parser.buffer_text = True
    try:  # pragma: no branch - always available in CPython
        parser.SetParamEntityParsing(_expat.XML_PARAM_ENTITY_PARSING_NEVER)
    except Exception:  # pragma: no cover - very old/embedded expat
        pass
    parser.ExternalEntityRefHandler = lambda *args: 1  # noqa: ARG005 - refuse XXE

    root: _Element | None = None
    stack: list[_Element] = []
    pending_text: list[str] = []

    def start(name: str, ordered: list[str]) -> None:  # noqa: ANN001
        nonlocal root
        offset = parser.CurrentByteIndex
        line, column = source.position(offset)
        attrs: dict[str, str] = {}
        for i in range(0, len(ordered) - 1, 2):
            attrs[ordered[i]] = ordered[i + 1]
        parent = stack[-1] if stack else None
        index = len(parent.children) if parent is not None else 0
        element = _Element(
            tag=name,
            attrs=attrs,
            file=file,
            line=line,
            column=column,
            path=_child_path(parent, name, index),
            byte_offset=offset,
            parent=parent,
        )
        raw_positions = _attribute_positions(data, offset)
        element.attr_positions = {
            attr: source.position(byte_offset) for attr, byte_offset in raw_positions.items()
        }
        if parent is None:
            root = element
        else:
            parent.children.append(element)
        stack.append(element)

    def end(name: str) -> None:  # noqa: ARG001
        if stack:
            stack.pop()

    def chars(text: str) -> None:
        if text.strip():
            pending_text.append(text)
            offset = parser.CurrentByteIndex
            line, column = source.position(offset)
            path = stack[-1].path if stack else "/"
            diags.error(
                "UI002",
                file,
                line,
                column,
                path,
                "unexpected text content in markup",
                "AIUI-UI-MARKUP stores all values in attributes (no CSS/HTML text nodes)",
            )

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = chars
    try:
        parser.Parse(data, True)
    except _expat.ExpatError as exc:
        line = max(1, int(getattr(exc, "lineno", 1) or 1))
        offset = max(0, int(getattr(exc, "offset", 0) or 0))
        start_byte = source._line_start_bytes[line - 1] if line <= len(source._line_start_bytes) else 0
        column = len(data[start_byte : start_byte + offset].decode("utf-8", errors="replace")) + 1
        message = _expat.ErrorString(exc.code) if hasattr(exc, "code") else str(exc)
        detail = source.line_text(line).strip() if line <= len(source._line_start_bytes) else ""
        hint = f"offending line: {detail[:120]}" if detail else ""
        diags.error("UI001", file, line, column, "/", f"malformed XML: {message}", hint)
        return None, diags
    if root is None:
        diags.error("UI001", file, 1, 1, "/", "markup file is empty", "add a <ui> root element")
    return root, diags


# ---------------------------------------------------------------------------
# Compiler
# ---------------------------------------------------------------------------


class _Compiler:
    """Validate one parsed document and compile it into canonical IR."""

    def __init__(
        self,
        root: _Element,
        *,
        file: str,
        base_dir: Path | None,
        project: Project | None,
        validate_ir: bool,
        diags: Diagnostics,
    ) -> None:
        self.root = root
        self.file = file
        self.base_dir = base_dir
        self.project = project
        self.validate_ir = validate_ir
        self.diags = diags

        # theme
        self.colors: dict[str, str] = {}
        self.fonts: dict[str, dict[str, Any]] = {}
        self.radius: dict[str, int] = {}
        self.space: dict[str, int] = {}

        # contract
        self.assets: list[dict[str, Any]] = []
        self.asset_ids: set[str] = set()
        self.subjects: list[dict[str, Any]] = []
        self.subject_types: dict[str, str] = {}
        self.commands: list[dict[str, Any]] = []
        self.command_names: set[str] = set()
        self.events: list[dict[str, Any]] = []
        self.event_names: set[str] = set()
        self.event_args: dict[str, str] = {}
        self._contract_names: dict[str, str] = {}

        # screens / nodes
        self.screens: list[dict[str, Any]] = []
        self.screen_ids: set[str] = set()
        self.node_ids: dict[str, tuple[int, int, str]] = {}
        self.invalid_id_elements: set[int] = set()

        # other sections
        self.nav: list[dict[str, Any]] = []
        self.rules: list[dict[str, Any]] = []
        self.scenarios: list[dict[str, Any]] = []
        self.shots: list[dict[str, Any]] = []
        self.questions: list[dict[str, Any]] = []

        # root meta (defaults keep the IR well-shaped while errors are reported)
        self.name = "markup"
        self.width = 240
        self.height = 240
        self.color_depth = 16
        self.input = "touch"
        self.language = "en"

        # IR path -> source element (for mapping spec issues back to lines)
        self.origins: dict[str, _Element] = {}

    # -- diagnostics -----------------------------------------------------
    def _diag(
        self,
        code: str,
        element: _Element | None,
        message: str,
        hint: str = "",
        *,
        attr: str | None = None,
        severity: str = "error",
        path: str | None = None,
    ) -> Diagnostic:
        if element is None:
            line, column = 1, 1
            target_path = path or "/"
        else:
            target_path = path or element.path
            if attr is not None and attr in element.attr_positions:
                line, column = element.attr_positions[attr]
            else:
                line, column = element.line, element.column
        return self.diags.add(
            severity, code, self.file, line, column, target_path, message, hint
        )

    def _diag_at(
        self,
        code: str,
        path: str,
        line: int,
        column: int,
        message: str,
        hint: str = "",
        *,
        severity: str = "error",
    ) -> Diagnostic:
        return self.diags.add(severity, code, self.file, line, column, path, message, hint)

    def _check_attrs(self, element: _Element, allowed: frozenset[str] | set[str]) -> None:
        for name in element.attrs:
            if name in allowed:
                continue
            if name in ALL_KNOWN_ATTRS:
                self._diag(
                    "UI011",
                    element,
                    f"attribute {name!r} is not supported on <{element.tag}>",
                    "remove it or consult middleware/docs/UI-MARKUP.md §4",
                    attr=name,
                )
            else:
                self._diag(
                    "UI003",
                    element,
                    f"unknown attribute {name!r} on <{element.tag}>",
                    "attributes come from the curated vocabulary in UI-MARKUP.md §4",
                    attr=name,
                )

    # -- simple value parsers -------------------------------------------
    def _int_attr(
        self,
        element: _Element,
        name: str,
        *,
        positive: bool = False,
        nonnegative: bool = False,
        minimum: int | None = None,
        maximum: int | None = None,
    ) -> int | None:
        raw = element.attrs.get(name)
        if raw is None:
            return None
        stripped = raw.strip()
        if not INT_RE.match(stripped):
            self._diag("UI005", element, f"{name} must be an integer, got {raw!r}", attr=name)
            return None
        value = int(stripped)
        if positive and value <= 0:
            self._diag("UI005", element, f"{name} must be a positive integer, got {value}", attr=name)
            return None
        if nonnegative and value < 0:
            self._diag("UI005", element, f"{name} must be a non-negative integer, got {value}", attr=name)
            return None
        if minimum is not None and value < minimum:
            self._diag("UI005", element, f"{name} must be >= {minimum}, got {value}", attr=name)
            return None
        if maximum is not None and value > maximum:
            self._diag("UI005", element, f"{name} must be <= {maximum}, got {value}", attr=name)
            return None
        return value

    def _bool_attr(
        self,
        element: _Element,
        name: str,
        *,
        default: bool | None = None,
    ) -> bool | None:
        if name not in element.attrs:
            return default
        raw = element.attrs[name].strip().lower()
        if raw in ("true", "1", "yes"):
            return True
        if raw in ("false", "0", "no"):
            return False
        self._diag(
            "UI005",
            element,
            f"{name} must be true or false, got {element.attrs[name]!r}",
            attr=name,
        )
        return default

    def _bool_value(self, element: _Element, attr: str, raw: str) -> bool | None:
        low = raw.strip().lower()
        if low in ("true", "1", "yes"):
            return True
        if low in ("false", "0", "no"):
            return False
        self._diag("UI005", element, f"{attr} must be true or false, got {raw!r}", attr=attr)
        return None

    def _typed_scalar(
        self, element: _Element, attr: str, subject_type: str, raw: str
    ) -> Any:
        if subject_type == "int":
            if not INT_RE.match(raw.strip()):
                self._diag("UI005", element, f"{attr} must be an integer, got {raw!r}", attr=attr)
                return _MISSING
            return int(raw.strip())
        if subject_type == "bool":
            parsed = self._bool_value(element, attr, raw)
            return _MISSING if parsed is None else parsed
        return raw

    def _resolve_int_layout(self, element: _Element, attr: str) -> int | None:
        """Resolve a layout integer that may reference a theme ``space`` token."""
        raw = element.attrs.get(attr)
        if raw is None:
            return None
        stripped = raw.strip()
        if stripped in self.space:
            return self.space[stripped]
        if INT_RE.match(stripped):
            value = int(stripped)
            if value < 0:
                self._diag("UI005", element, f"{attr} must be >= 0, got {value}", attr=attr)
                return None
            self._diag(
                "UI030",
                element,
                f"literal {attr} {value} bypasses theme.space tokens",
                'add a <space name="..."/> token and reference it',
                attr=attr,
                severity="warning",
            )
            return value
        self._diag(
            "UI007",
            element,
            f"unknown theme.space token {stripped!r} for {attr}",
            "declare it under <theme><space .../>",
            attr=attr,
        )
        return None

    def _parse_size(self, element: _Element) -> list[int] | None:
        raw = element.attrs.get("size")
        if raw is None:
            return None
        match = SIZE_RE.match(raw)
        if not match:
            self._diag(
                "UI005",
                element,
                f'size must be "W H" with positive integers, got {raw!r}',
                attr="size",
            )
            return None
        width, height = int(match.group(1)), int(match.group(2))
        if width <= 0 or height <= 0:
            self._diag("UI005", element, f"size must be positive, got {raw!r}", attr="size")
            return None
        return [width, height]

    def _design_rel(self, rel: Any) -> Path | None:
        if not isinstance(rel, str) or not rel:
            return None
        path = Path(rel)
        if path.is_absolute() or ".." in path.parts:
            return None
        if self.base_dir is None:
            return None
        return self.base_dir / path

    def _check_design_file(self, element: _Element, attr: str, kind: str) -> None:
        raw = element.attrs.get(attr)
        if raw is None or not raw.strip():
            return
        path = Path(raw)
        if path.is_absolute() or ".." in path.parts:
            self._diag(
                "UI005",
                element,
                f"{attr} must be a path relative to design/ without '..', got {raw!r}",
                attr=attr,
            )
            return
        target = self._design_rel(raw)
        if target is not None and not target.is_file():
            self._diag(
                "UI007",
                element,
                f"{kind} file not found: design/{raw}",
                "drop the file under design/ or fix the relative path",
                attr=attr,
            )

    # ==================================================================
    # Root / sections
    # ==================================================================
    def run(self) -> tuple[dict[str, Any], Diagnostics]:
        root = self.root
        if root.tag != ROOT_TAG:
            self._diag(
                "UI002",
                root,
                f"document root must be <{ROOT_TAG}>, got <{root.tag}>",
                "AIUI-UI-MARKUP files start with <ui version=\"1\" lvgl=\"9.5.0\" ...>",
            )
            return self._assemble_ir(), self.diags

        self._check_attrs(root, ROOT_ATTRS)
        self._check_root_attrs(root)

        sections: dict[str, _Element] = {}
        for child in root.children:
            tag = child.tag
            if tag in SECTION_TAGS:
                if tag in sections:
                    self._diag(
                        "UI012",
                        child,
                        f"duplicate <{tag}> section",
                        f"merge both <{tag}> sections into one",
                    )
                else:
                    sections[tag] = child
            elif tag in P1_ELEMENTS:
                self._diag(
                    "UI008",
                    child,
                    f"<{tag}> is P1 syntax and is not implemented in the P0 compiler",
                    "remove it and use the frozen P0 vocabulary",
                )
            elif tag in KNOWN_ELEMENTS:
                self._diag(
                    "UI002",
                    child,
                    f"<{tag}> is not allowed directly under <{ROOT_TAG}>",
                    "put it in its parent section (theme/assets/subjects/screens/...)",
                )
            else:
                self._diag(
                    "UI002",
                    child,
                    f"unknown element <{tag}>",
                    "see middleware/docs/UI-MARKUP.md §4 for the element vocabulary",
                )

        self._compile_theme(sections.get("theme"))
        self._compile_assets(sections.get("assets"))
        self._compile_contracts(
            sections.get("subjects"), sections.get("commands"), sections.get("events")
        )
        self._compile_screens(sections.get("screens"))
        self._compile_nav(sections.get("nav"))
        self._compile_rules(sections.get("rules"))
        self._compile_scenarios(sections.get("scenarios"))
        self._compile_shots(sections.get("shots"))
        self._compile_questions(sections.get("questions"))

        ir = self._assemble_ir()
        if self.validate_ir:
            self._merge_spec_issues(ir)
        return ir, self.diags

    # -- <ui> -------------------------------------------------------------
    def _check_root_attrs(self, root: _Element) -> None:
        for required in ("version", "lvgl", "name", "width", "height", "color-depth", "input"):
            if required not in root.attrs:
                self._diag(
                    "UI004",
                    root,
                    f"<{ROOT_TAG}> requires {required}",
                    f'add {required}="..." to the root element',
                )
        if "version" in root.attrs:
            version = root.attrs["version"].strip()
            if version != MARKUP_VERSION:
                self._diag(
                    "UI010",
                    root,
                    f"markup version {version!r} is not supported (expected {MARKUP_VERSION})",
                    "regenerate the file for AIUI-UI-MARKUP v1",
                    attr="version",
                )
        if "lvgl" in root.attrs:
            lvgl = root.attrs["lvgl"].strip()
            if lvgl != LVGL_VERSION:
                self._diag(
                    "UI010",
                    root,
                    f"lvgl version {lvgl!r} does not match the pinned {LVGL_VERSION}",
                    "this component targets LVGL 9.5.0 only; 9.6 / Pro XML features are not available",
                    attr="lvgl",
                )
        if "name" in root.attrs:
            name = root.attrs["name"].strip()
            if not name:
                self._diag("UI005", root, "name must be a non-empty string", attr="name")
            else:
                self.name = name
        for key in ("width", "height"):
            if key == "width":
                value = self._int_attr(root, "width", minimum=64, maximum=4096)
                if value is not None:
                    self.width = value
            else:
                value = self._int_attr(root, "height", minimum=64, maximum=4096)
                if value is not None:
                    self.height = value
        if "color-depth" in root.attrs:
            depth = self._int_attr(root, "color-depth")
            if depth is not None:
                if depth not in (16, 24, 32):
                    self._diag(
                        "UI005",
                        root,
                        f"color-depth must be 16, 24 or 32, got {depth}",
                        "RGB565 (16) is the typical panel format; 24/32 need more RAM",
                        attr="color-depth",
                    )
                else:
                    self.color_depth = depth
        if "input" in root.attrs:
            mode = root.attrs["input"].strip()
            if mode not in spec_mod.INPUT_MODES:
                self._diag(
                    "UI005",
                    root,
                    f"input must be one of {sorted(spec_mod.INPUT_MODES)}, got {mode!r}",
                    attr="input",
                )
            elif mode != "touch":
                self._diag(
                    "UI008",
                    root,
                    f"input {mode!r} is not available in this MVP (touch only)",
                    "use input=\"touch\"; encoder/keys come later",
                    attr="input",
                )
                self.input = mode
            else:
                self.input = "touch"
        if "language" in root.attrs:
            language = root.attrs["language"].strip()
            if not LANG_RE.match(language):
                self._diag(
                    "UI005",
                    root,
                    f"language must be a BCP-47-like tag, got {language!r}",
                    attr="language",
                )
            else:
                self.language = language

    # -- <theme> ----------------------------------------------------------
    def _compile_theme(self, element: _Element | None) -> None:
        if element is None:
            self._diag_at(
                "UI004",
                "/theme",
                self.root.line,
                self.root.column,
                "missing required <theme> section",
                "declare colors/fonts/radius/space tokens under <theme>",
            )
            return
        for child in element.children:
            if child.tag == "color":
                self._theme_color(child)
            elif child.tag == "font":
                self._theme_font(child)
            elif child.tag in ("radius", "space"):
                self._theme_numeric(child, child.tag)
            elif child.tag in P1_ELEMENTS:
                self._diag("UI008", child, f"<{child.tag}> is P1 syntax", "remove it")
            elif child.tag in KNOWN_ELEMENTS:
                self._diag("UI002", child, f"<{child.tag}> is not allowed inside <theme>")
            else:
                self._diag("UI002", child, f"unknown element <{child.tag}>")
        requirements = (
            ("colors", "color", "theme colors"),
            ("fonts", "font", "theme font"),
            ("radius", "radius", "theme radius"),
            ("space", "space", "theme space"),
        )
        values = {"colors": self.colors, "fonts": self.fonts, "radius": self.radius, "space": self.space}
        for key, tag, label in requirements:
            if not values[key]:
                self._diag(
                    "UI004",
                    element,
                    f"theme needs at least one <{tag}> token ({label} is empty)",
                    f"add a <{tag} name=\"...\" .../> under <theme> and reference it",
                    path=f"/theme/{key}",
                )

    def _theme_color(self, element: _Element) -> None:
        self._check_attrs(element, THEME_COLOR_ATTRS)
        name = element.attr("name")
        if name is None:
            self._diag("UI004", element, "<color> requires name")
            return
        name = name.strip()
        if not TOKEN_RE.match(name):
            self._diag("UI005", element, f"color token name {name!r} is invalid", attr="name")
            return
        if name in self.colors:
            self._diag("UI006", element, f"duplicate color token {name!r}", attr="name")
            return
        value = element.attr("value")
        if value is None:
            self._diag("UI004", element, "<color> requires value")
            return
        value = value.strip()
        if not COLOR_RE.match(value):
            self._diag(
                "UI005",
                element,
                f"color value must be #RRGGBB or #RRGGBBAA, got {value!r}",
                attr="value",
            )
            return
        self.colors[name] = value
        self.origins[f"/theme/colors/{name}"] = element

    def _theme_font(self, element: _Element) -> None:
        self._check_attrs(element, THEME_FONT_ATTRS)
        name = element.attr("name")
        if name is None:
            self._diag("UI004", element, "<font> requires name")
            return
        name = name.strip()
        if not TOKEN_RE.match(name):
            self._diag("UI005", element, f"font token name {name!r} is invalid", attr="name")
            return
        if name in self.fonts:
            self._diag("UI006", element, f"duplicate font token {name!r}", attr="name")
            return
        sources = [key for key in ("file", "builtin") if key in element.attrs]
        if not sources:
            self._diag(
                "UI004",
                element,
                "<font> requires file=... or builtin=...",
                'e.g. builtin="Montserrat" or file="assets/fonts/NotoSans.woff"',
            )
            return
        if len(sources) > 1:
            self._diag(
                "UI012",
                element,
                "<font> takes exactly one of file / builtin",
                "drop one of the attributes",
                attr=sources[1],
            )
            return
        size = self._int_attr(element, "size", minimum=6, maximum=200)
        if size is None:
            if "size" not in element.attrs:
                self._diag("UI004", element, "<font> requires size")
            return
        desc: dict[str, Any] = {"size": size}
        weight = self._int_attr(element, "weight", minimum=1, maximum=1000)
        if weight is not None:
            desc["weight"] = weight
        if sources[0] == "file":
            raw = element.attrs["file"].strip()
            if not raw:
                self._diag("UI004", element, "<font file=...> must not be empty", attr="file")
                return
            desc["file"] = raw
            self._check_design_file(element, "file", "font")
        else:
            raw = element.attrs["builtin"].strip()
            if not raw:
                self._diag("UI004", element, "<font builtin=...> must not be empty", attr="builtin")
                return
            desc["builtin"] = raw
        self.fonts[name] = desc
        self.origins[f"/theme/fonts/{name}"] = element

    def _theme_numeric(self, element: _Element, kind: str) -> None:
        self._check_attrs(element, THEME_NUM_ATTRS)
        target = self.radius if kind == "radius" else self.space
        name = element.attr("name")
        if name is None:
            self._diag("UI004", element, f"<{kind}> requires name")
            return
        name = name.strip()
        if not TOKEN_RE.match(name):
            self._diag("UI005", element, f"{kind} token name {name!r} is invalid", attr="name")
            return
        if name in target:
            self._diag("UI006", element, f"duplicate {kind} token {name!r}", attr="name")
            return
        value = self._int_attr(element, "value", nonnegative=True)
        if value is None:
            if "value" not in element.attrs:
                self._diag("UI004", element, f"<{kind}> requires value")
            return
        target[name] = value
        self.origins[f"/theme/{kind}/{name}"] = element

    # -- <assets> ---------------------------------------------------------
    def _compile_assets(self, element: _Element | None) -> None:
        if element is None:
            return
        for child in element.children:
            if child.tag not in ("image", "icon", "font"):
                if child.tag in P1_ELEMENTS:
                    self._diag("UI008", child, f"<{child.tag}> is P1 syntax", "remove it")
                elif child.tag in KNOWN_ELEMENTS:
                    self._diag(
                        "UI002",
                        child,
                        f"<{child.tag}> is not allowed inside <assets> (use image/icon/font)",
                    )
                else:
                    self._diag("UI002", child, f"unknown element <{child.tag}>")
                continue
            self._check_attrs(child, ASSET_ATTRS)
            asset_id = child.attr("id")
            if asset_id is None:
                self._diag("UI004", child, "<asset> requires id")
                continue
            asset_id = asset_id.strip()
            if not ID_RE.match(asset_id):
                self._diag(
                    "UI005",
                    child,
                    f"asset id {asset_id!r} must match [a-z][a-z0-9_]*",
                    attr="id",
                )
                continue
            if asset_id in self.asset_ids:
                self._diag("UI006", child, f"duplicate asset id {asset_id!r}", attr="id")
                continue
            raw_path = child.attr("path")
            if raw_path is None:
                self._diag("UI004", child, "<asset> requires path")
                continue
            raw_path = raw_path.strip()
            if not raw_path:
                self._diag("UI005", child, "asset path must not be empty", attr="path")
                continue
            if Path(raw_path).is_absolute() or ".." in Path(raw_path).parts:
                self._diag(
                    "UI005",
                    child,
                    f"asset path must be relative to design/ without '..', got {raw_path!r}",
                    attr="path",
                )
                continue
            kind = child.attr("kind")
            if kind is not None and kind.strip() != child.tag:
                self._diag(
                    "UI005",
                    child,
                    f"asset kind {kind!r} does not match element <{child.tag}>",
                    "kind is derived from the element name; drop the attribute",
                    attr="kind",
                )
            origin = child.attr("origin", "imported")
            if origin not in ("imported", "user", "generated"):
                self._diag(
                    "UI005",
                    child,
                    f"asset origin must be imported/user/generated, got {origin!r}",
                    attr="origin",
                )
                origin = "imported"
            asset: dict[str, Any] = {"id": asset_id, "kind": child.tag, "path": raw_path}
            asset["origin"] = origin
            license_note = child.attr("license")
            if license_note is not None:
                asset["license"] = license_note
            self._check_design_file(child, "path", "asset")
            self.asset_ids.add(asset_id)
            self.assets.append(asset)
            self.origins[f"/assets/{len(self.assets) - 1}"] = child

    # -- contract (subjects/commands/events) ------------------------------
    def _compile_contracts(
        self,
        subjects: _Element | None,
        commands: _Element | None,
        events: _Element | None,
    ) -> None:
        if subjects is not None:
            for child in subjects.children:
                if child.tag == "subject":
                    self._subject(child)
                elif child.tag in P1_ELEMENTS:
                    self._diag("UI008", child, f"<{child.tag}> is P1 syntax", "remove it")
                elif child.tag in KNOWN_ELEMENTS:
                    self._diag("UI002", child, f"<{child.tag}> is not allowed inside <subjects>")
                else:
                    self._diag("UI002", child, f"unknown element <{child.tag}>")
        if commands is not None:
            for child in commands.children:
                if child.tag == "command":
                    self._command(child)
                elif child.tag in P1_ELEMENTS:
                    self._diag("UI008", child, f"<{child.tag}> is P1 syntax", "remove it")
                elif child.tag in KNOWN_ELEMENTS:
                    self._diag("UI002", child, f"<{child.tag}> is not allowed inside <commands>")
                else:
                    self._diag("UI002", child, f"unknown element <{child.tag}>")
        if events is not None:
            for child in events.children:
                if child.tag == "event":
                    self._event(child)
                elif child.tag in P1_ELEMENTS:
                    self._diag("UI008", child, f"<{child.tag}> is P1 syntax", "remove it")
                elif child.tag in KNOWN_ELEMENTS:
                    self._diag("UI002", child, f"<{child.tag}> is not allowed inside <events>")
                else:
                    self._diag("UI002", child, f"unknown element <{child.tag}>")

    def _contract_name(self, element: _Element, kind: str) -> str | None:
        name = element.attr("name")
        if name is None:
            self._diag("UI004", element, f"<{kind}> requires name")
            return None
        name = name.strip()
        if not NAME_RE.match(name):
            self._diag(
                "UI005",
                element,
                f"{kind} name {name!r} must match [A-Za-z][A-Za-z0-9_]*",
                attr="name",
            )
            return None
        reserved = RESERVED_SUBJECTS if kind == "subject" else RESERVED_EVENTS if kind == "event" else set()
        if name.upper() in reserved:
            self._diag(
                "UI005",
                element,
                f"{name!r} is a reserved {kind} name",
                "the generator appends it itself",
                attr="name",
            )
            return None
        key = name.casefold()
        if key in self._contract_names:
            other = self._contract_names[key]
            self._diag(
                "UI006",
                element,
                f"duplicate contract name {name!r} (already a {other})",
                "subjects, commands and events share one global namespace",
                attr="name",
            )
            return None
        self._contract_names[key] = kind
        return name

    def _subject(self, element: _Element) -> None:
        self._check_attrs(element, SUBJECT_ATTRS)
        name = self._contract_name(element, "subject")
        typ = element.attr("type")
        if typ not in SUBJECT_TYPES:
            if typ is None:
                self._diag("UI004", element, "<subject> requires type")
            else:
                self._diag(
                    "UI005",
                    element,
                    f"subject type must be one of {list(SUBJECT_TYPES)}, got {typ!r}",
                    attr="type",
                )
            return
        if name is None:
            return
        subject: dict[str, Any] = {"name": name, "type": typ}
        if typ == "int":
            init = self._int_attr(element, "init")
            subject["init"] = init if init is not None else 0
            for bound in ("min", "max"):
                value = self._int_attr(element, bound)
                if value is not None:
                    subject[bound] = value
            lo = subject.get("min")
            hi = subject.get("max")
            if lo is not None and hi is not None and lo > hi:
                self._diag("UI005", element, f"min ({lo}) > max ({hi})", attr="max")
            init_value = subject["init"]
            if lo is not None and init_value < lo:
                self._diag(
                    "UI005",
                    element,
                    f"init {init_value} is below min {lo}",
                    attr="init",
                )
            if hi is not None and init_value > hi:
                self._diag(
                    "UI005",
                    element,
                    f"init {init_value} is above max {hi}",
                    attr="init",
                )
            if "values" in element.attrs:
                values = [item.strip() for item in element.attrs["values"].split(",")]
                if not values or any(not item for item in values):
                    self._diag(
                        "UI005",
                        element,
                        'values must be a comma-separated list of non-empty strings, e.g. "Heat,Cool"',
                        attr="values",
                    )
                else:
                    subject["values"] = values
                    if not (0 <= init_value < len(values)):
                        self._diag(
                            "UI005",
                            element,
                            f"init {init_value} is outside values[0..{len(values) - 1}]",
                            attr="init",
                        )
            for unsupported in ("max-len",):
                if unsupported in element.attrs:
                    self._diag(
                        "UI011",
                        element,
                        f"{unsupported} is not supported on an int subject",
                        attr=unsupported,
                    )
        elif typ == "bool":
            init = self._bool_attr(element, "init", default=False)
            subject["init"] = bool(init)
            for unsupported in ("min", "max", "values", "max-len", "unit"):
                if unsupported in element.attrs:
                    self._diag(
                        "UI011",
                        element,
                        f"{unsupported} is not supported on a bool subject",
                        attr=unsupported,
                    )
        else:  # string
            subject["init"] = element.attr("init", "")
            if "max-len" in element.attrs:
                max_len = self._int_attr(element, "max-len", minimum=1, maximum=256)
                if max_len is not None:
                    subject["max_len"] = max_len
            for unsupported in ("min", "max", "values"):
                if unsupported in element.attrs:
                    self._diag(
                        "UI011",
                        element,
                        f"{unsupported} is not supported on a string subject",
                        attr=unsupported,
                    )
        if "unit" in element.attrs and typ != "bool":
            subject["unit"] = element.attrs["unit"]
        if "storage" in element.attrs:
            storage = element.attrs["storage"].strip()
            if storage not in ("flash", "ram"):
                self._diag(
                    "UI005",
                    element,
                    f"storage must be flash or ram, got {storage!r}",
                    attr="storage",
                )
            else:
                subject["storage"] = storage
        exposed = self._bool_attr(element, "exposed", default=True)
        subject["exposed"] = bool(exposed)
        self.subject_types[name] = typ
        self.subjects.append(subject)
        self.origins[f"/subjects/{len(self.subjects) - 1}"] = element

    def _command(self, element: _Element) -> None:
        self._check_attrs(element, COMMAND_ATTRS)
        name = self._contract_name(element, "command")
        if name is None:
            return
        arg = element.attr("arg", "none").strip()
        if arg not in ("none", "int"):
            self._diag("UI005", element, f"command arg must be none or int, got {arg!r}", attr="arg")
            arg = "none"
        exposed = self._bool_attr(element, "exposed", default=True)
        self.command_names.add(name)
        self.commands.append({"name": name, "arg": arg, "exposed": bool(exposed)})
        self.origins[f"/commands/{len(self.commands) - 1}"] = element

    def _event(self, element: _Element) -> None:
        self._check_attrs(element, EVENT_ATTRS_EL)
        name = self._contract_name(element, "event")
        if name is None:
            return
        arg = element.attr("arg", "none").strip()
        if arg not in ("none", "int"):
            self._diag("UI005", element, f"event arg must be none or int, got {arg!r}", attr="arg")
            arg = "none"
        exposed = self._bool_attr(element, "exposed", default=True)
        self.event_names.add(name)
        self.event_args[name] = arg
        self.events.append({"name": name, "arg": arg, "exposed": bool(exposed)})
        self.origins[f"/events/{len(self.events) - 1}"] = element

    # -- screens / nodes ---------------------------------------------------
    def _compile_screens(self, element: _Element | None) -> None:
        if element is None:
            self._diag_at(
                "UI004",
                "/screens",
                self.root.line,
                self.root.column,
                "missing required <screens> section",
                "declare at least one <screen id=\"home\"><col .../></screen>",
            )
            return
        screen_elements: list[_Element] = []
        for child in element.children:
            if child.tag != "screen":
                if child.tag in P1_ELEMENTS:
                    self._diag("UI008", child, f"<{child.tag}> is P1 syntax", "remove it")
                elif child.tag in KNOWN_ELEMENTS:
                    self._diag("UI002", child, f"<{child.tag}> is not allowed inside <screens>")
                else:
                    self._diag("UI002", child, f"unknown element <{child.tag}>")
                continue
            self._check_attrs(child, SCREEN_ATTRS)
            screen_elements.append(child)
        if not screen_elements:
            self._diag(
                "UI004",
                element,
                "<screens> needs at least one <screen>",
                "declare <screen id=\"home\"><col .../></screen>",
            )
            return

        # Screen ids first: nav/scenario references and node ids need them.
        valid_screens: list[_Element] = []
        for screen in screen_elements:
            screen_id = screen.attr("id")
            if screen_id is None:
                self._diag("UI004", screen, "<screen> requires id")
                continue
            screen_id = screen_id.strip()
            if not ID_RE.match(screen_id):
                self._diag(
                    "UI005",
                    screen,
                    f"screen id {screen_id!r} must match [a-z][a-z0-9_]*",
                    attr="id",
                )
                continue
            if screen_id in self.screen_ids:
                self._diag("UI006", screen, f"duplicate screen id {screen_id!r}", attr="id")
                continue
            self.screen_ids.add(screen_id)
            valid_screens.append(screen)

        # Explicit node ids: global uniqueness before synthesising container ids.
        for screen in valid_screens:
            self._collect_node_ids(screen)

        # Implicit root ids may collide with an explicit node id.
        for screen in valid_screens:
            screen_id = screen.attr("id", "").strip()
            root_id = f"{screen_id}_root"
            if root_id in self.node_ids:
                self._diag(
                    "UI006",
                    screen,
                    f"implicit screen root id {root_id!r} collides with a node id",
                    f'rename the node using id="{root_id}" or choose another screen id',
                )

        for index, screen in enumerate(valid_screens):
            node = self._screen(screen, index)
            if node is not None:
                self.screens.append(node)

    def _collect_node_ids(self, screen: _Element) -> None:
        def walk(element: _Element) -> None:
            for child in element.children:
                if child.tag in NODE_TAGS:
                    raw = child.attr("id")
                    if raw is not None:
                        value = raw.strip()
                        if not ID_RE.match(value):
                            self._diag(
                                "UI005",
                                child,
                                f"id {value!r} must match [a-z][a-z0-9_]*",
                                attr="id",
                            )
                            self.invalid_id_elements.add(id(child))
                        elif value in self.node_ids:
                            first_line = self.node_ids[value][0]
                            self._diag(
                                "UI006",
                                child,
                                f"duplicate node id {value!r}",
                                f"already used at line {first_line}; ids must be unique across all screens",
                                attr="id",
                            )
                        else:
                            self.node_ids[value] = (child.line, child.column, child.path)
                walk(child)

        walk(screen)

    def _screen(self, element: _Element, index: int) -> dict[str, Any] | None:
        screen_id = element.attr("id", "").strip()
        ir_path = f"/screens/{index}"
        self.origins[ir_path] = element
        root_id = f"{screen_id}_root"
        while root_id in self.node_ids:
            root_id += "_"
        self.node_ids.setdefault(root_id, (element.line, element.column, ir_path))
        display_size = [self.width, self.height]
        if len(element.children) != 1:
            if not element.children:
                self._diag(
                    "UI009",
                    element,
                    f"<screen id=\"{screen_id}\"> needs exactly one direct child, found none",
                    "wrap the content in <col>/<row>/<abs>",
                )
            else:
                self._diag(
                    "UI009",
                    element.children[1],
                    f"<screen id=\"{screen_id}\"> needs exactly one direct child, found {len(element.children)}",
                    "P1 will consider multi-root/layer stacking; for now wrap everything in one container",
                )
        root: dict[str, Any] = {
            "id": root_id,
            "type": "obj",
            "layout": {"type": "abs", "pos": [0, 0], "size": list(display_size)},
        }
        self.origins[f"{ir_path}/root"] = element
        if element.children:
            child = element.children[0]
            child_path = f"{ir_path}/root/children/0"
            compiled = self._node(
                child,
                screen_id=screen_id,
                screen_index=index,
                ir_path=child_path,
                parent_layout="root",
                parent_ir_id=root_id,
                child_index=0,
                is_screen_child=True,
            )
            if compiled is not None:
                root["children"] = [compiled]
        return {"id": screen_id, "root": root}

    # -- one node ----------------------------------------------------------
    def _node_allowed_attrs(self, tag: str, node_type: str) -> frozenset[str] | set[str]:
        allowed: set[str] = set(COMMON_NODE_ATTRS)
        if tag in ("obj", "col", "row", "abs"):
            allowed |= {"flex", "gap", "align-main", "align-cross", "x", "y", "w", "h"}
        else:  # leaf widget (button is a container but not a layout container)
            allowed |= {"x", "y", "w", "h"}
        allowed |= LEAF_WIDGET_ATTRS[node_type]
        return allowed

    def _node_id(
        self,
        element: _Element,
        node_type: str,
        *,
        screen_id: str,
        parent_ir_id: str,
        child_index: int,
        is_screen_child: bool,
    ) -> str:
        raw = element.attr("id")
        if raw is not None and id(element) not in self.invalid_id_elements:
            value = raw.strip()
            if ID_RE.match(value):
                self.node_ids.setdefault(value, (element.line, element.column, element.path))
                return value
        required = node_type != "obj" or element.tag == "button"
        if required:
            self._diag(
                "UI004",
                element,
                f"<{element.tag}> requires id",
                f'add id="{screen_id}_widget"',
            )
        if is_screen_child and node_type == "obj":
            base = f"{screen_id}_content"
        else:
            base = f"{parent_ir_id}_{child_index}"
        candidate = base
        suffix = 2
        while candidate in self.node_ids:
            candidate = f"{base}_{suffix}"
            suffix += 1
        self.node_ids[candidate] = (element.line, element.column, element.path)
        return candidate

    def _node(
        self,
        element: _Element,
        *,
        screen_id: str,
        screen_index: int,
        ir_path: str,
        parent_layout: str,
        parent_ir_id: str,
        child_index: int,
        is_screen_child: bool,
    ) -> dict[str, Any] | None:
        tag = element.tag
        if tag not in NODE_TAGS:
            if tag in P1_ELEMENTS:
                self._diag("UI008", element, f"<{tag}> is P1 syntax and is not compiled in P0")
            else:
                self._diag("UI002", element, f"unknown element <{tag}>")
            return None
        node_type = ui_vocab.NODE_TAGS[tag]
        self.origins[ir_path] = element
        self._check_attrs(element, self._node_allowed_attrs(tag, node_type))

        if "style" in element.attrs:
            self._diag(
                "UI008",
                element,
                "named styles (style=\"...\") are P1 syntax and are not compiled in P0",
                "inline the style attributes for now",
                attr="style",
            )

        node_id = self._node_id(
            element,
            node_type,
            screen_id=screen_id,
            parent_ir_id=parent_ir_id,
            child_index=child_index,
            is_screen_child=is_screen_child,
        )

        layout, layout_kind = self._layout(
            element, tag, parent_layout=parent_layout, is_screen_child=is_screen_child
        )
        style = self._style(element, layout_kind)
        props = self._props(element, node_type)
        bind = self._bind(element, node_type)
        event = self._event_edge(element, node_type)

        node: dict[str, Any] = {"id": node_id, "type": node_type}
        if layout is not None:
            node["layout"] = layout
        if style:
            node["style"] = style
        if props:
            node["props"] = props
        if bind is not None:
            node["bind"] = bind
        if event is not None:
            node["events"] = [event]

        children: list[dict[str, Any]] = []
        containers = set(CONTAINER_TAGS)
        for child in element.children:
            if child.tag == "event":
                self._diag(
                    "UI008",
                    child,
                    "per-node <event> children are P1 syntax",
                    "use the node cmd=/event=/on= attributes",
                )
                continue
            if tag not in containers:
                if child.tag in NODE_TAGS:
                    self._diag(
                        "UI011",
                        child,
                        f"<{tag}> cannot contain children",
                        "wrap the child in <obj>/<col>/<row>",
                    )
                else:
                    self._diag("UI002", child, f"unknown element <{child.tag}>")
                continue
            child_ir_path = f"{ir_path}/children/{len(children)}"
            compiled = self._node(
                child,
                screen_id=screen_id,
                screen_index=screen_index,
                ir_path=child_ir_path,
                parent_layout=layout_kind,
                parent_ir_id=node_id,
                child_index=len(children),
                is_screen_child=False,
            )
            if compiled is not None:
                children.append(compiled)
        if children:
            node["children"] = children
        return node

    # -- layout ------------------------------------------------------------
    def _layout(
        self,
        element: _Element,
        tag: str,
        *,
        parent_layout: str,
        is_screen_child: bool,
    ) -> tuple[dict[str, Any] | None, str]:
        attrs = element.attrs
        has_coords = any(key in attrs for key in ("x", "y", "w", "h"))
        display_size = [self.width, self.height]

        if tag == "col" or tag == "row":
            direction = "column" if tag == "col" else "row"
            if "flex" in attrs:
                desired = attrs["flex"].strip()
                if desired != direction:
                    self._diag(
                        "UI009",
                        element,
                        f"<{tag}> is a flex {direction} container but flex={desired!r} conflicts",
                        "drop the flex attribute on <col>/<row>",
                        attr="flex",
                    )
            if has_coords:
                first = next(key for key in ("x", "y", "w", "h") if key in attrs)
                self._diag(
                    "UI009",
                    element,
                    f"<{tag}> is a flex container; x/y/w/h conflict with flex layout",
                    "put the container inside <abs> and use size=... or use abs positions there",
                    attr=first,
                )
            return self._flex_layout(element, direction, default_size=display_size if is_screen_child else None), "flex"

        if tag == "abs":
            for conflict in ("flex", "gap", "align-main", "align-cross"):
                if conflict in attrs:
                    self._diag(
                        "UI009",
                        element,
                        f"<abs> cannot combine {conflict!r} with absolute layout",
                        "use <col>/<row> for flex layout",
                        attr=conflict,
                    )
            return self._abs_layout(element, is_screen_child=is_screen_child), "abs"

        if tag == "obj":
            if "flex" in attrs:
                desired = attrs["flex"].strip()
                if desired not in ("row", "column"):
                    self._diag(
                        "UI005",
                        element,
                        f"flex must be row or column, got {desired!r}",
                        attr="flex",
                    )
                    desired = "column"
                if has_coords:
                    first = next(key for key in ("x", "y", "w", "h") if key in attrs)
                    self._diag(
                        "UI009",
                        element,
                        "<obj> cannot combine flex=... with x/y/w/h",
                        "choose flex layout or absolute layout",
                        attr=first,
                    )
                return self._flex_layout(element, desired, default_size=display_size if is_screen_child else None), "flex"
            if has_coords or is_screen_child:
                return self._abs_layout(element, is_screen_child=is_screen_child), "abs"
            self._diag(
                "UI009",
                element,
                "<obj> needs a layout: flex=\"row|column\" or explicit x y w h",
                "use <col>/<row> or <abs>, or add flex=/coordinates",
            )
            return None, "none"

        # leaf widget (button included): size-only -> abs at 0,0; coordinates
        # -> abs; nothing -> the parent flows it.
        if "size" in attrs and not has_coords:
            size = self._parse_size(element)
            if size is not None:
                return {"type": "abs", "pos": [0, 0], "size": size}, "abs"
            return None, "none"
        if has_coords:
            return self._coords_layout(element), "abs"
        if parent_layout == "abs" and not is_screen_child:
            self._diag(
                "UI004",
                element,
                f"child of an absolute container requires x y w h",
                'position the widget with x="..." y="..." w="..." h="..."',
            )
        return None, "none"

    def _flex_layout(
        self,
        element: _Element,
        direction: str,
        *,
        default_size: list[int] | None,
    ) -> dict[str, Any]:
        layout: dict[str, Any] = {"type": "flex", "dir": direction}
        gap = self._resolve_int_layout(element, "gap")
        if gap is not None:
            layout["gap"] = gap
        pad = self._resolve_int_layout(element, "pad")
        if pad is not None:
            layout["pad"] = pad
        if "align-main" in element.attrs:
            raw = element.attrs["align-main"].strip()
            if raw not in FLEX_MAIN:
                self._diag(
                    "UI005",
                    element,
                    f"align-main must be one of {sorted(FLEX_MAIN)}, got {raw!r}",
                    attr="align-main",
                )
            elif raw == "space-evenly":
                self._diag(
                    "UI008",
                    element,
                    "align-main=\"space-evenly\" has no canonical IR v1 representation",
                    "use space-around / space-between for now (LVGL supports evenly via 9.5 but IR v1 does not)",
                    attr="align-main",
                )
            else:
                layout["align_main"] = raw.replace("-", "_")
        if "align-cross" in element.attrs:
            raw = element.attrs["align-cross"].strip()
            if raw not in FLEX_CROSS:
                self._diag(
                    "UI005",
                    element,
                    f"align-cross must be one of {sorted(FLEX_CROSS)}, got {raw!r}",
                    attr="align-cross",
                )
            else:
                layout["align_cross"] = raw
        size = self._parse_size(element)
        if size is not None:
            layout["size"] = size
        elif default_size is not None:
            layout["size"] = list(default_size)
        return layout

    def _abs_layout(self, element: _Element, *, is_screen_child: bool) -> dict[str, Any]:
        resolved: dict[str, int] = {}
        defaults = {"x": 0, "y": 0, "w": self.width, "h": self.height}
        positive = {"w", "h"}
        for key in ("x", "y", "w", "h"):
            if key in element.attrs:
                value = self._int_attr(element, key, positive=key in positive)
                if value is None:
                    if key in positive:
                        value = max(1, defaults[key])
                    else:
                        value = defaults[key]
                resolved[key] = value
            elif is_screen_child:
                resolved[key] = defaults[key]
            else:
                self._diag(
                    "UI004",
                    element,
                    f"absolute layout requires {key}",
                    'add x y w h attributes (e.g. x="0" y="0" w="240" h="120")',
                )
                resolved[key] = defaults[key]
        return {"type": "abs", "pos": [resolved["x"], resolved["y"]], "size": [resolved["w"], resolved["h"]]}

    def _coords_layout(self, element: _Element) -> dict[str, Any]:
        resolved: dict[str, int] = {}
        defaults = {"x": 0, "y": 0, "w": 100, "h": 24}
        for key in ("x", "y", "w", "h"):
            if key not in element.attrs:
                self._diag(
                    "UI004",
                    element,
                    f"absolute position requires {key}",
                    'x y w h must be given together (w/h positive)',
                )
                resolved[key] = defaults[key]
                continue
            value = self._int_attr(element, key, positive=key in ("w", "h"))
            resolved[key] = defaults[key] if value is None else value
        return {"type": "abs", "pos": [resolved["x"], resolved["y"]], "size": [resolved["w"], resolved["h"]]}

    # -- style -------------------------------------------------------------
    def _style(self, element: _Element, layout_kind: str) -> dict[str, Any]:
        style: dict[str, Any] = {}
        for attr, keys in ui_vocab.STYLE_ATTRS.items():
            if attr not in element.attrs:
                continue
            if attr == "pad" and layout_kind == "flex":
                continue  # consumed as flex layout padding
            value = self._style_value(element, attr)
            if value is _MISSING:
                continue
            for key in keys:
                style[key] = value
        return style

    def _style_value(self, element: _Element, attr: str) -> Any:
        raw = element.attrs[attr].strip()
        if attr in STYLE_COLORS:
            if raw in self.colors:
                return raw
            if COLOR_RE.match(raw):
                self._diag(
                    "UI030",
                    element,
                    f"literal color {raw} bypasses theme color tokens",
                    f"add it to <theme><color> and reference the token",
                    attr=attr,
                    severity="warning",
                )
                return raw
            self._diag(
                "UI007",
                element,
                f"unknown theme color token {raw!r}",
                "declare it under <theme><color .../>",
                attr=attr,
            )
            return _MISSING
        if attr in STYLE_OPACITIES:
            if not INT_RE.match(raw):
                self._diag("UI005", element, f"{attr} must be an integer 0..255", attr=attr)
                return _MISSING
            value = int(raw)
            if not (0 <= value <= 255):
                self._diag("UI005", element, f"{attr} must be 0..255, got {value}", attr=attr)
                return _MISSING
            return value
        if attr in STYLE_INTS:
            if not INT_RE.match(raw):
                self._diag("UI005", element, f"{attr} must be a non-negative integer", attr=attr)
                return _MISSING
            value = int(raw)
            if value < 0:
                self._diag("UI005", element, f"{attr} must be >= 0, got {value}", attr=attr)
                return _MISSING
            return value
        if attr == "radius":
            if raw in self.radius:
                return raw
            if INT_RE.match(raw):
                value = int(raw)
                if value < 0:
                    self._diag("UI005", element, f"radius must be >= 0, got {value}", attr=attr)
                    return _MISSING
                self._diag(
                    "UI030",
                    element,
                    f"literal radius {value} bypasses theme.radius tokens",
                    "add a <radius name=\"...\"/> token",
                    attr=attr,
                    severity="warning",
                )
                return value
            self._diag(
                "UI007",
                element,
                f"unknown theme.radius token {raw!r}",
                "declare it under <theme><radius .../>",
                attr=attr,
            )
            return _MISSING
        if attr in STYLE_SPACES:
            if raw in self.space:
                return raw
            if INT_RE.match(raw):
                value = int(raw)
                if value < 0:
                    self._diag("UI005", element, f"{attr} must be >= 0, got {value}", attr=attr)
                    return _MISSING
                self._diag(
                    "UI030",
                    element,
                    f"literal {attr} {value} bypasses theme.space tokens",
                    "add a <space name=\"...\"/> token",
                    attr=attr,
                    severity="warning",
                )
                return value
            self._diag(
                "UI007",
                element,
                f"unknown theme.space token {raw!r}",
                "declare it under <theme><space .../>",
                attr=attr,
            )
            return _MISSING
        if attr == "font":
            if raw in self.fonts:
                return raw
            self._diag(
                "UI007",
                element,
                f"unknown theme.font token {raw!r}",
                "declare it under <theme><font .../>",
                attr=attr,
            )
            return _MISSING
        if attr == "text-align":
            if raw not in spec_mod.ALIGN_VALUES:
                self._diag(
                    "UI005",
                    element,
                    f"text-align must be one of {sorted(spec_mod.ALIGN_VALUES)}, got {raw!r}",
                    attr=attr,
                )
                return _MISSING
            return raw
        return raw

    # -- props -------------------------------------------------------------
    def _props(self, element: _Element, node_type: str) -> dict[str, Any]:
        attrs = element.attrs
        props: dict[str, Any] = {}
        if node_type in ("label", "button", "checkbox") and "text" in attrs:
            props["text"] = attrs["text"]
        if node_type == "image" and "src" in attrs:
            src = attrs["src"].strip()
            if src not in self.asset_ids:
                self._diag(
                    "UI007",
                    element,
                    f"unknown asset id {src!r}",
                    "declare it under <assets> and reference the same id",
                    attr="src",
                )
            else:
                props["src"] = src
        if node_type in ("slider", "arc", "bar"):
            for key in ("min", "max", "value"):
                value = self._int_attr(element, key)
                if value is not None:
                    props[key] = value
            if "min" in props and "max" in props and props["min"] > props["max"]:
                self._diag("UI005", element, f"min ({props['min']}) > max ({props['max']})", attr="max")
        if node_type in ("switch", "checkbox"):
            checked = self._bool_attr(element, "checked")
            if checked is not None:
                props["checked"] = checked
        if node_type in ("dropdown", "roller"):
            if "options" in attrs:
                options = [item.strip() for item in attrs["options"].split(",")]
                if not options or any(not item for item in options):
                    self._diag(
                        "UI005",
                        element,
                        'options must be a comma-separated list of non-empty labels, e.g. "Heat,Cool"',
                        attr="options",
                    )
                else:
                    props["options"] = options
            selected = self._int_attr(element, "selected", nonnegative=True)
            if selected is not None:
                props["selected"] = selected
                if "options" in props and selected >= len(props["options"]):
                    self._diag(
                        "UI005",
                        element,
                        f"selected {selected} is outside options[0..{len(props['options']) - 1}]",
                        attr="selected",
                    )
        if node_type == "roller":
            visible_rows = self._int_attr(element, "visible-rows", positive=True)
            if visible_rows is not None:
                props["visible_rows"] = visible_rows
        if node_type == "led" and "color" in attrs:
            raw = attrs["color"].strip()
            if raw in self.colors:
                props["color"] = raw
            elif COLOR_RE.match(raw):
                self._diag(
                    "UI030",
                    element,
                    f"literal led color {raw} bypasses theme color tokens",
                    "add a <color name=\"...\"/> token",
                    attr="color",
                    severity="warning",
                )
                props["color"] = raw
            else:
                self._diag(
                    "UI007",
                    element,
                    f"unknown theme color token {raw!r} for led color",
                    "declare it under <theme><color .../>",
                    attr="color",
                )
        if node_type == "line" and "points" in attrs:
            points = self._parse_points(element, attrs["points"])
            if points is not None:
                props["points"] = points
        return props

    def _parse_points(self, element: _Element, raw: str) -> list[list[int]] | None:
        points: list[list[int]] = []
        for token in raw.replace(";", " ").split():
            parts = token.split(",")
            if len(parts) != 2 or not all(INT_RE.match(part.strip()) for part in parts):
                self._diag(
                    "UI005",
                    element,
                    f'points must look like "x,y x,y ...", got {raw!r}',
                    attr="points",
                )
                return None
            points.append([int(parts[0].strip()), int(parts[1].strip())])
        if len(points) < 2:
            self._diag("UI005", element, "line needs at least two points", attr="points")
            return None
        return points

    # -- bind --------------------------------------------------------------
    def _bind(self, element: _Element, node_type: str) -> dict[str, Any] | None:
        attrs = element.attrs
        has_bind = "bind" in attrs
        has_prop = "prop" in attrs
        has_fmt = "fmt" in attrs
        if not has_bind:
            if has_prop or has_fmt:
                self._diag(
                    "UI011",
                    element,
                    "prop/fmt are only valid together with bind",
                    'add bind="<subject>" or drop prop/fmt',
                    attr="prop" if has_prop else "fmt",
                )
            return None
        if not has_prop:
            self._diag(
                "UI004",
                element,
                "bind requires prop",
                'add prop="text" / prop="value" / prop="checked" ...',
                attr="bind",
            )
            return None
        subject = attrs["bind"].strip()
        prop = attrs["prop"].strip()
        allowed = ui_vocab.BIND_PROPS.get(node_type, set())
        if prop not in allowed:
            self._diag(
                "UI011",
                element,
                f"<{element.tag}> cannot bind {prop!r}",
                "allowed: " + (", ".join(sorted(allowed)) or "(none)"),
                attr="prop",
            )
        if subject not in self.subject_types:
            self._diag(
                "UI007",
                element,
                f"unknown subject {subject!r}",
                "declare it under <subjects>",
                attr="bind",
            )
        bind: dict[str, Any] = {"subject": subject, "prop": prop}
        if has_fmt:
            if prop in ("hidden", "disabled"):
                self._diag(
                    "UI011",
                    element,
                    f"{prop} binding does not take fmt",
                    attr="fmt",
                )
            else:
                bind["fmt"] = attrs["fmt"]
        return bind

    # -- event -------------------------------------------------------------
    def _event_edge(self, element: _Element, node_type: str) -> dict[str, Any] | None:
        attrs = element.attrs
        has_cmd = "cmd" in attrs
        has_event = "event" in attrs
        has_on = "on" in attrs
        if has_cmd and has_event:
            self._diag(
                "UI012",
                element,
                "a node has both cmd= and event=; use exactly one",
                "commands and events are distinct targets",
            )
            return None
        if not has_cmd and not has_event:
            if has_on:
                self._diag(
                    "UI004",
                    element,
                    "on= requires cmd= or event=",
                    "specify what the gesture triggers",
                    attr="on",
                )
            return None
        on_attr = attrs.get("on", "").strip() or DEFAULT_EVENT.get(node_type)
        if on_attr is None:
            self._diag(
                "UI011",
                element,
                f"<{element.tag}> cannot emit events",
                "led/line are display-only in the curated vocabulary",
            )
            return None
        if on_attr not in ui_vocab.EVENT_ATTRS:
            self._diag(
                "UI011",
                element,
                f"event {on_attr!r} is not available in LVGL 9.5.0's curated subset",
                "allowed: " + ", ".join(sorted(ui_vocab.EVENT_ATTRS)),
                attr="on",
            )
            return None
        ir_on = ATTR_TO_EVENT[on_attr]
        allowed_events = spec_mod.NODE_EVENTS.get(node_type, set())
        if ir_on not in allowed_events:
            self._diag(
                "UI011",
                element,
                f"<{element.tag}> cannot emit {on_attr!r}",
                "allowed: " + (", ".join(sorted(allowed_events)) or "(none)"),
                attr="on",
            )
            return None
        edge: dict[str, Any] = {"on": ir_on}
        if has_cmd:
            name = attrs["cmd"].strip()
            if name not in self.command_names:
                self._diag(
                    "UI007",
                    element,
                    f"unknown command {name!r}",
                    "declare it under <commands>",
                    attr="cmd",
                )
            edge["cmd"] = name
        else:
            name = attrs["event"].strip()
            if name not in self.event_names:
                self._diag(
                    "UI007",
                    element,
                    f"unknown event {name!r}",
                    "declare it under <events>",
                    attr="event",
                )
            edge["event"] = name
        return edge

    # -- rules -------------------------------------------------------------
    def _compile_rules(self, element: _Element | None) -> None:
        if element is None:
            return
        for child in element.children:
            if child.tag != "rule":
                if child.tag in P1_ELEMENTS:
                    self._diag("UI008", child, f"<{child.tag}> is P1 syntax", "remove it")
                elif child.tag in KNOWN_ELEMENTS:
                    self._diag("UI002", child, f"<{child.tag}> is not allowed inside <rules>")
                else:
                    self._diag("UI002", child, f"unknown element <{child.tag}>")
                continue
            self._check_attrs(child, RULE_ATTRS)
            rule = self._rule(child)
            if rule is not None:
                index = len(self.rules)
                self.origins[f"/rules/{index}"] = child
                do_index = 0
                for set_element in child.children:
                    if set_element.tag == "set":
                        self.origins[f"/rules/{index}/do/{do_index}"] = set_element
                        do_index += 1
                self.rules.append(rule)

    def _rule(self, element: _Element) -> dict[str, Any] | None:
        attrs = element.attrs
        if "on" not in attrs:
            self._diag("UI004", element, "<rule> requires on")
            return None
        raw = attrs["on"].strip()
        if ":" not in raw:
            self._diag(
                "UI005",
                element,
                f'rule on must look like "cmd:NAME" or "event:NAME", got {raw!r}',
                attr="on",
            )
            return None
        kind, name = raw.split(":", 1)
        kind, name = kind.strip(), name.strip()
        if kind not in ("cmd", "event"):
            self._diag("UI005", element, f"rule on prefix must be cmd or event, got {kind!r}", attr="on")
            return None
        known = self.command_names if kind == "cmd" else self.event_names
        if name not in known:
            self._diag(
                "UI007",
                element,
                f"unknown {kind} {name!r} in rule on",
                f"declare it under <{kind}s>",
                attr="on",
            )
        ops: list[dict[str, Any]] = []
        for child in element.children:
            if child.tag != "set":
                if child.tag in P1_ELEMENTS:
                    self._diag("UI008", child, f"<{child.tag}> is P1 syntax", "remove it")
                elif child.tag in KNOWN_ELEMENTS:
                    self._diag("UI002", child, f"<{child.tag}> is not allowed inside <rule>")
                else:
                    self._diag("UI002", child, f"unknown element <{child.tag}>")
                continue
            op = self._rule_op(child)
            if op is not None:
                ops.append(op)
        if not ops:
            self._diag(
                "UI004",
                element,
                "<rule> needs at least one <set> operation",
                "add a <set target=\"subject\" op=\"...\"/>",
            )
            return None
        return {"on": {kind: name}, "do": ops}

    def _rule_op(self, element: _Element) -> dict[str, Any] | None:
        self._check_attrs(element, RULE_SET_ATTRS)
        attrs = element.attrs
        target = attrs.get("target", "").strip()
        if not target:
            self._diag("UI004", element, "<set> requires target", 'e.g. target="target_c"')
            return None
        if target not in self.subject_types:
            self._diag(
                "UI007",
                element,
                f"unknown subject {target!r}",
                "declare it under <subjects>",
                attr="target",
            )
            return None
        kind = attrs.get("op", "set").strip()
        if kind not in ("set", "add", "toggle", "clamp"):
            self._diag("UI005", element, f"op must be set/add/toggle/clamp, got {kind!r}", attr="op")
            return None
        has_value = "value" in attrs
        has_from = "value-from" in attrs
        subject_type = self.subject_types.get(target)
        if kind in ("toggle", "clamp"):
            if has_value or has_from:
                self._diag(
                    "UI012",
                    element,
                    f"{kind} works on the subject itself and takes no value",
                    "drop value / value-from",
                    attr="value" if has_value else "value-from",
                )
            if kind == "toggle" and subject_type != "bool":
                self._diag("UI011", element, "toggle needs a bool subject", attr="op")
            if kind == "clamp" and subject_type != "int":
                self._diag("UI011", element, "clamp needs an int subject", attr="op")
        else:
            if has_value and has_from:
                self._diag(
                    "UI012",
                    element,
                    "set/add take exactly one of value / value-from",
                    "drop one of them",
                    attr="value-from",
                )
            elif not has_value and not has_from:
                self._diag(
                    "UI004",
                    element,
                    f"{kind} needs value=... or value-from=arg|current",
                    'e.g. value="1" or value-from="arg"',
                )
            if kind == "add" and subject_type != "int":
                self._diag("UI011", element, "add needs an int subject", attr="op")
        op: dict[str, Any] = {"target": target, "op": kind}
        if has_value:
            raw = attrs["value"]
            typed = self._typed_scalar(element, "value", subject_type or "string", raw)
            if typed is not _MISSING:
                op["value"] = typed
        elif has_from:
            value_from = attrs["value-from"].strip()
            if value_from not in ("arg", "current"):
                self._diag(
                    "UI005",
                    element,
                    f"value-from must be arg or current, got {value_from!r}",
                    attr="value-from",
                )
            else:
                op["value_from"] = value_from
        return op

    # -- nav ---------------------------------------------------------------
    def _compile_nav(self, element: _Element | None) -> None:
        if element is None:
            return
        for child in element.children:
            if child.tag != "go":
                if child.tag in P1_ELEMENTS:
                    self._diag("UI008", child, f"<{child.tag}> is P1 syntax", "remove it")
                elif child.tag in KNOWN_ELEMENTS:
                    self._diag("UI002", child, f"<{child.tag}> is not allowed inside <nav>")
                else:
                    self._diag("UI002", child, f"unknown element <{child.tag}>")
                continue
            self._check_attrs(child, GO_ATTRS)
            missing = False
            cmd = child.attr("cmd")
            screen = child.attr("screen")
            if cmd is None:
                self._diag("UI004", child, "<go> requires cmd")
                missing = True
            if screen is None:
                self._diag("UI004", child, "<go> requires screen")
                missing = True
            if missing:
                continue
            cmd = cmd.strip()
            screen = screen.strip()
            if cmd not in self.command_names:
                self._diag("UI007", child, f"unknown command {cmd!r}", attr="cmd")
            if screen not in self.screen_ids:
                self._diag("UI007", child, f"unknown screen {screen!r}", attr="screen")
            self.origins[f"/nav/{len(self.nav)}"] = child
            self.nav.append({"cmd": cmd, "screen": screen})

    # -- scenarios ---------------------------------------------------------
    def _compile_scenarios(self, element: _Element | None) -> None:
        if element is None:
            return
        seen: set[str] = set()
        for child in element.children:
            if child.tag != "scenario":
                if child.tag in P1_ELEMENTS:
                    self._diag("UI008", child, f"<{child.tag}> is P1 syntax", "remove it")
                elif child.tag in KNOWN_ELEMENTS:
                    self._diag("UI002", child, f"<{child.tag}> is not allowed inside <scenarios>")
                else:
                    self._diag("UI002", child, f"unknown element <{child.tag}>")
                continue
            self._check_attrs(child, SCENARIO_ATTRS)
            name = child.attr("name")
            if name is None:
                self._diag("UI004", child, "<scenario> requires name")
                continue
            name = name.strip()
            if not name:
                self._diag("UI005", child, "scenario name must not be empty", attr="name")
                continue
            if name in seen:
                self._diag("UI006", child, f"duplicate scenario name {name!r}", attr="name")
                continue
            seen.add(name)
            steps: list[dict[str, Any]] = []
            for step in child.children:
                compiled = self._scenario_step(step)
                if compiled is not None:
                    self.origins[f"/scenarios/{len(self.scenarios)}/steps/{len(steps)}"] = step
                    steps.append(compiled)
            if not steps:
                self._diag(
                    "UI004",
                    child,
                    f"scenario {name!r} needs at least one step",
                    "add <cmd> / <event> / <tap> / <set> / <expect> children",
                )
                continue
            self.origins[f"/scenarios/{len(self.scenarios)}"] = child
            self.scenarios.append({"name": name, "steps": steps})

    def _scenario_step(self, step: _Element) -> dict[str, Any] | None:
        tag = step.tag
        if tag == "cmd":
            self._check_attrs(step, SCENARIO_CMD_ATTRS)
            name = step.attr("name")
            if name is None:
                self._diag("UI004", step, "<cmd> step requires name")
                return None
            name = name.strip()
            if name not in self.command_names:
                self._diag("UI007", step, f"unknown command {name!r}", attr="name")
            return {"cmd": name}
        if tag == "event":
            self._check_attrs(step, SCENARIO_EVENT_ATTRS)
            name = step.attr("name")
            if name is None:
                self._diag("UI004", step, "<event> step requires name")
                return None
            name = name.strip()
            if name not in self.event_names:
                self._diag("UI007", step, f"unknown event {name!r}", attr="name")
            step_ir: dict[str, Any] = {"event": name}
            if "arg" in step.attrs:
                arg = self._int_attr(step, "arg")
                if arg is not None:
                    if self.event_args.get(name) == "none":
                        self._diag(
                            "UI011",
                            step,
                            f"event {name!r} takes no arg",
                            "declare arg=\"int\" on the event or drop the arg",
                            attr="arg",
                        )
                    else:
                        step_ir["arg"] = arg
            return step_ir
        if tag == "tap":
            self._check_attrs(step, SCENARIO_TAP_ATTRS)
            widget = step.attr("widget")
            if widget is None:
                self._diag("UI004", step, "<tap> step requires widget")
                return None
            widget = widget.strip()
            if widget not in self.node_ids:
                self._diag("UI007", step, f"unknown widget {widget!r}", attr="widget")
            return {"tap": widget}
        if tag == "set":
            self._check_attrs(step, SCENARIO_SET_ATTRS)
            widget = step.attr("widget")
            if widget is None:
                self._diag("UI004", step, "<set> step requires widget")
                return None
            widget = widget.strip()
            if widget not in self.node_ids:
                self._diag("UI007", step, f"unknown widget {widget!r}", attr="widget")
            value = self._int_attr(step, "value")
            if value is None:
                if "value" not in step.attrs:
                    self._diag("UI004", step, "<set> step requires an integer value", 'e.g. value="25"')
                    return None
                return None
            return {"set": widget, "value": value}
        if tag == "expect":
            expect = self._scenario_expect(step)
            return {"expect": expect} if expect is not None else None
        if tag in P1_ELEMENTS:
            self._diag("UI008", step, f"<{tag}> is P1 syntax", "remove it")
            return None
        self._diag("UI002", step, f"unknown scenario step <{tag}>")
        return None

    def _scenario_expect(self, element: _Element) -> dict[str, Any] | None:
        self._check_attrs(element, SCENARIO_EXPECT_ATTRS)
        attrs = element.attrs
        primaries = [key for key in ("subject", "screen", "widget") if key in attrs]
        if not primaries:
            self._diag(
                "UI004",
                element,
                "<expect> needs subject=, screen= or widget=",
                "state what should be true after the step",
            )
            return None
        if len(primaries) > 1:
            self._diag(
                "UI012",
                element,
                f"<expect> takes one of subject/screen/widget, got {primaries}",
                "split the expectations",
                attr=primaries[1],
            )
            return None
        key = primaries[0]
        value = attrs[key].strip()
        if not value:
            self._diag("UI005", element, f"{key} must not be empty", attr=key)
            return None
        expect: dict[str, Any]
        if key == "subject":
            if value not in self.subject_types:
                self._diag("UI007", element, f"unknown subject {value!r}", attr="subject")
            expect = {"subject": value}
            if "value" not in attrs:
                self._diag("UI004", element, "subject expectation needs value=", attr="subject")
                return expect
            typed = self._typed_scalar(element, "value", self.subject_types.get(value, "string"), attrs["value"])
            if typed is not _MISSING:
                expect["value"] = typed
            if "text" in attrs:
                self._diag("UI011", element, "subject expectation does not take text=", attr="text")
        elif key == "screen":
            if value not in self.screen_ids:
                self._diag("UI007", element, f"unknown screen {value!r}", attr="screen")
            expect = {"screen": value}
            for extra in ("value", "text"):
                if extra in attrs:
                    self._diag("UI011", element, f"screen expectation does not take {extra}=", attr=extra)
        else:
            if value not in self.node_ids:
                self._diag("UI007", element, f"unknown widget {value!r}", attr="widget")
            expect = {"widget": value}
            if "value" in attrs:
                raw = attrs["value"]
                if not INT_RE.match(raw.strip()):
                    self._diag("UI005", element, f"widget expectation value must be an integer, got {raw!r}", attr="value")
                else:
                    expect["value"] = int(raw.strip())
            elif "text" in attrs:
                expect["text"] = attrs["text"]
            else:
                self._diag(
                    "UI004",
                    element,
                    "widget expectation needs value= or text=",
                    "assert the resulting text or numeric state",
                    attr="widget",
                )
        return expect

    # -- shots -------------------------------------------------------------
    def _compile_shots(self, element: _Element | None) -> None:
        if element is None:
            return
        seen: set[str] = set()
        for child in element.children:
            if child.tag != "shot":
                if child.tag in P1_ELEMENTS:
                    self._diag("UI008", child, f"<{child.tag}> is P1 syntax", "remove it")
                elif child.tag in KNOWN_ELEMENTS:
                    self._diag("UI002", child, f"<{child.tag}> is not allowed inside <shots>")
                else:
                    self._diag("UI002", child, f"unknown element <{child.tag}>")
                continue
            self._check_attrs(child, SHOT_ATTRS)
            name = child.attr("name")
            if name is None:
                self._diag("UI004", child, "<shot> requires name")
                continue
            name = name.strip()
            if not ID_RE.match(name):
                self._diag(
                    "UI005",
                    child,
                    f"shot name {name!r} must match [a-z][a-z0-9_]*",
                    attr="name",
                )
                continue
            if name in seen:
                self._diag("UI006", child, f"duplicate shot name {name!r}", attr="name")
                continue
            seen.add(name)
            screen = child.attr("screen")
            if screen is None:
                self._diag("UI004", child, "<shot> requires screen")
                continue
            screen = screen.strip()
            if screen not in self.screen_ids:
                self._diag("UI007", child, f"unknown screen {screen!r}", attr="screen")
            shot_set = self._shot_set(child)
            self.origins[f"/shots/{len(self.shots)}"] = child
            self.shots.append({"name": name, "screen": screen, "set": shot_set})

    def _shot_set(self, element: _Element) -> dict[str, Any]:
        raw = element.attr("set")
        if raw is None or not raw.strip():
            return {}
        result: dict[str, Any] = {}
        for pair in raw.split(","):
            pair = pair.strip()
            if not pair:
                continue
            if ":" not in pair:
                self._diag(
                    "UI005",
                    element,
                    f'shot set entries must look like "subject:value", got {pair!r}',
                    attr="set",
                )
                continue
            key, value = pair.split(":", 1)
            key, value = key.strip(), value.strip()
            if key not in self.subject_types:
                self._diag("UI007", element, f"unknown subject {key!r} in shot set", attr="set")
                continue
            typed = self._typed_scalar(element, "set", self.subject_types[key], value)
            if typed is not _MISSING:
                result[key] = typed
        return result

    # -- questions ---------------------------------------------------------
    def _compile_questions(self, element: _Element | None) -> None:
        if element is None:
            return
        seen: set[str] = set()
        for child in element.children:
            if child.tag != "question":
                if child.tag in P1_ELEMENTS:
                    self._diag("UI008", child, f"<{child.tag}> is P1 syntax", "remove it")
                elif child.tag in KNOWN_ELEMENTS:
                    self._diag("UI002", child, f"<{child.tag}> is not allowed inside <questions>")
                else:
                    self._diag("UI002", child, f"unknown element <{child.tag}>")
                continue
            self._check_attrs(child, QUESTION_ATTRS)
            question_id = child.attr("id")
            if question_id is None:
                self._diag("UI004", child, "<question> requires id")
                continue
            question_id = question_id.strip()
            if not question_id:
                self._diag("UI005", child, "question id must not be empty", attr="id")
                continue
            if question_id in seen:
                self._diag("UI006", child, f"duplicate question id {question_id!r}", attr="id")
                continue
            seen.add(question_id)
            severity = child.attr("severity", "normal").strip()
            if severity not in ("blocking", "normal"):
                self._diag(
                    "UI005",
                    child,
                    f"question severity must be blocking or normal, got {severity!r}",
                    attr="severity",
                )
                severity = "normal"
            status = child.attr("status", "open").strip()
            if status not in ("open", "answered", "assumed"):
                self._diag(
                    "UI005",
                    child,
                    f"question status must be open/answered/assumed, got {status!r}",
                    attr="status",
                )
                status = "open"
            answer = child.attr("answer")
            assumption = child.attr("assumption")
            if status == "answered" and (answer is None or not answer.strip()):
                self._diag(
                    "UI004",
                    child,
                    "answered question needs answer=",
                    "record what was decided",
                    attr="answer",
                )
            if status == "assumed" and not ((answer and answer.strip()) or (assumption and assumption.strip())):
                self._diag(
                    "UI004",
                    child,
                    "assumed question needs answer= or assumption=",
                    "record the assumption explicitly",
                    attr="answer",
                )
            question: dict[str, Any] = {
                "id": question_id,
                "severity": severity,
                "status": status,
            }
            if "question" in child.attrs:
                question["question"] = child.attrs["question"]
            if answer is not None:
                question["answer"] = answer
            if assumption is not None:
                question["assumption"] = assumption
            if "options" in child.attrs:
                options = [item.strip() for item in child.attrs["options"].split(",")]
                question["options"] = [item for item in options if item]
            self.origins[f"/open_questions/{len(self.questions)}"] = child
            self.questions.append(question)

    # ==================================================================
    # IR assembly / spec merge
    # ==================================================================
    def _assemble_ir(self) -> dict[str, Any]:
        return {
            "proto_version": PROTO_VERSION,
            "meta": {
                "name": self.name,
                "display": {
                    "width": self.width,
                    "height": self.height,
                    "color_depth": self.color_depth,
                },
                "input": self.input,
                "language": self.language,
                "lvgl_target": LVGL_VERSION,
                "touch": {
                    "tap": True,
                    "long_press": False,
                    "swipe": False,
                    "multi_touch": False,
                },
            },
            "theme": {
                "colors": dict(self.colors),
                "fonts": dict(self.fonts),
                "radius": dict(self.radius),
                "space": dict(self.space),
            },
            "assets": list(self.assets),
            "subjects": list(self.subjects),
            "commands": list(self.commands),
            "events": list(self.events),
            "screens": list(self.screens),
            "nav": list(self.nav),
            "rules": list(self.rules),
            "scenarios": list(self.scenarios),
            "shots": list(self.shots),
            "open_questions": list(self.questions),
        }

    def _origin_for(self, path: str) -> _Element | None:
        current = path
        while current and current != "/":
            element = self.origins.get(current)
            if element is not None:
                return element
            current = current.rsplit("/", 1)[0]
        return None

    def _merge_spec_issues(self, ir: dict[str, Any]) -> None:
        try:
            issues = spec_mod.validate(ir, self.project)
        except Exception as exc:  # pragma: no cover - validator is total by design
            self._diag_at(
                "UI001",
                "/",
                1,
                1,
                f"internal canonical-IR validation failed: {exc}",
                "this is an aiui bug; report it with the markup file",
            )
            return
        for issue in issues.issues:
            element = self._origin_for(issue.path)
            if element is not None:
                line, column = element.line, element.column
            else:
                line, column = 1, 1
            self.diags.add(
                issue.severity,
                issue.code,
                self.file,
                line,
                column,
                issue.path,
                issue.message,
                issue.hint,
            )


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def _display_path(path: Path, project: Project | None) -> str:
    resolved = path.resolve()
    if project is not None:
        try:
            return str(resolved.relative_to(project.root))
        except ValueError:
            pass
    return str(path)


def compile_markup(
    source: str | Path,
    *,
    project: Project | None = None,
    source_name: str | None = None,
    base_dir: str | Path | None = None,
    validate_ir: bool = True,
) -> tuple[dict[str, Any] | None, Diagnostics]:
    """Parse + validate + compile markup text or a ``design/*.ui.xml`` file.

    ``source`` starts with ``<`` for markup text, otherwise it is a path.
    Returns ``(ir, diagnostics)``; ``ir`` is ``None`` only for malformed XML.
    See the module docstring for the full contract.
    """
    path: Path | None = None
    if isinstance(source, Path):
        path = source
        data: bytes
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise AIUIError(
                "E_NOT_FOUND",
                f"cannot read markup file: {path} ({exc})",
                "pass an existing design/*.ui.xml file",
            ) from None
        file = source_name or _display_path(path, project)
        resolve_base = Path(base_dir) if base_dir is not None else (
            project.design_dir if project is not None else path.resolve().parent
        )
    elif isinstance(source, str):
        if source.lstrip().startswith("<"):
            data = source.encode("utf-8")
            file = source_name or "<markup>"
            resolve_base = Path(base_dir) if base_dir is not None else (
                project.design_dir if project is not None else None
            )
        else:
            path = Path(source)
            try:
                data = path.read_bytes()
            except OSError as exc:
                raise AIUIError(
                    "E_NOT_FOUND",
                    f"cannot read markup file: {path} ({exc})",
                    "pass an existing design/*.ui.xml file",
                ) from None
            file = source_name or _display_path(path, project)
            resolve_base = Path(base_dir) if base_dir is not None else (
                project.design_dir if project is not None else path.resolve().parent
            )
    else:
        raise TypeError(f"markup source must be str or pathlib.Path, got {type(source).__name__}")

    root, parse_diags = _parse_xml(data, file)
    if root is None:
        return None, parse_diags
    compiler = _Compiler(
        root,
        file=file,
        base_dir=resolve_base,
        project=project,
        validate_ir=validate_ir,
        diags=parse_diags,
    )
    return compiler.run()


def parse_markup(
    path: str | Path,
    *,
    project: Project | None = None,
    validate_ir: bool = True,
) -> tuple[dict[str, Any] | None, Diagnostics]:
    """Parse + validate + compile one markup file (see :func:`compile_markup`)."""
    return compile_markup(Path(path), project=project, validate_ir=validate_ir)


def validate_markup(path: str | Path, *, project: Project | None = None) -> Diagnostics:
    """Validate a markup file without exposing the compiled IR."""
    _ir, diagnostics = compile_markup(Path(path), project=project)
    return diagnostics


def canonical_ir_hash(ir: dict[str, Any]) -> str:
    """SHA-256 of the canonical (sorted, compact) JSON encoding of ``ir``."""
    return sha256_value(ir)
