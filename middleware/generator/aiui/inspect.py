#!/usr/bin/env python3
"""AIUI click-to-inspect / structured-edit engine for ``design/*.ui.xml``.

This module is the *inspector half* of the LIVE-API v1 contract
(:mod:`middleware/docs/LIVE-API.md` §3 ``/api/inspect`` and
``/api/spec/apply``):  it maps a hit-tested widget name back to the canonical
IR node compiled by :mod:`aiui.ui_markup` (workstream A), exposes the node's
``props``/``style``/``bind``/``events`` plus its **source location**
(``file:line:column``), and applies structured edit ops to the markup as an
**atomic patch**:

    read bytes -> apply ops -> validate with ``ui_markup.compile_markup``
    -> only then write (tmp + os.replace) -> report diagnostics + hashes

On any error the file is left *byte-identical*: nothing is written until the
final markup compiles with zero errors.  Attribute-level ops are surgical byte
edits (comments/formatting/whitespace of the original file are preserved), so a
console edit produces a one-line diff instead of a reformatted file.

Why a local source locator?
---------------------------
The authoritative markup frontend (``ui_markup``) deliberately does not expose
its internal ``_Element`` source positions, and workstream F must not modify it.
This module therefore re-parses the same bytes with :mod:`xml.parsers.expat`
and rebuilds the same deterministic node-id assignment used by the compiler
(``<screen>_root`` / ``<screen>_content`` / ``<parent>_<index>``).  The mapping
is only used for *editing/locating*; the compiled IR remains the single source
of truth for values and validation.  If workstream A later exposes an element
locator (``compile_markup(..., with_locations=True)``), this file can delegate
to it and drop its private locator.

Public API
==========

``load_document(path, *, project=None)``
    Parse + compile a markup file and index every IR node (id, screen, source
    line/column, props/style/bind/events).  Cached by content hash.
    Raises :class:`InspectError` (``LIVE_COMPILE`` with ``details[]``) when the
    markup does not compile.

``inspect_node(path, node, *, project=None)``
    Hit-test widget name (or IR node id) -> :class:`Document` payload with
    contract fields ``ok/node/id/type/screen/rect/props/style/bind/events/
    source`` plus additive ``markup`` (raw attrs, style attrs, theme tokens)
    used by the console editor.

``inspect_hit(path, widget, *, project=None)``
    Same, taking a ``{"name", "screen", "rect", "node", "line", "column"}``
    dict (the ``/api/tree`` widget entry).  Unknown/unlabeled widgets are
    resolved through the compiler's deterministic synthetic ids and the
    fallback model's ``<tag>_<index>`` names.

``inspect_session_hit(session, widget, *, screen_id="", rect=None)``
    Adapter used by ``live_api``: duck-types ``session.project`` and
    ``session.markup_path``; the PIL-free console calls this through the
    ``inspector=`` hook (see ``live_api.LiveSession``).

``apply_ops(path, ops, *, project=None, write=True)``
    Apply ``set-attr`` / ``remove-attr`` / ``set-style`` / ``set-bind`` /
    ``set-event`` / ``set-token`` / ``add-node`` / ``remove-node`` /
    ``move-node`` ops.  Returns::

        {"ok": true, "changed": true, "spec_sha256": "...",
         "ir_sha256": "...", "diagnostics": [],
         "reload": {"ok": true, "ms": 12, "reason": "spec-apply"}}

    ``spec_sha256`` is the sha256 of the *new markup bytes* (same definition as
    ``live_api``'s ``/api/status.spec_sha256``); ``diagnostics`` holds the
    non-error (warning) findings.  Errors raise :class:`InspectError` with
    code ``LIVE_BAD_REQUEST`` (malformed op/target) or ``LIVE_COMPILE``
    (validation failed) and ``details`` = the markup frontend diagnostics
    (``UIxxx`` with ``file``/``line``/``column``/``hint``).

The module is Python-standard-library only (3.10+) and never runs git.
"""

from __future__ import annotations

import hashlib
import os
import stat
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping
from xml.etree import ElementTree as ET
from xml.parsers import expat as _expat

from . import ui_markup, ui_vocab
from .paths import Project

__all__ = [
    "DEFAULT_MARKUP",
    "Document",
    "InspectError",
    "NodeRecord",
    "SourceElement",
    "SourceTree",
    "apply_ops",
    "apply_ops_to_bytes",
    "inspect_hit",
    "inspect_node",
    "inspect_session_hit",
    "load_document",
    "parse_source",
]

#: Conventional project-relative markup path (same default as ``live_api``).
DEFAULT_MARKUP = Path("design") / "app.ui.xml"

INSPECT_VERSION = 1

_OPS = (
    "set-attr",
    "remove-attr",
    "set-style",
    "set-bind",
    "set-event",
    "set-token",
    "add-node",
    "remove-node",
    "move-node",
)
_ATTR_OPS = frozenset({"set-attr", "remove-attr", "set-style", "set-bind", "set-event"})

_TAG_TO_TYPE: dict[str, str] = dict(ui_vocab.NODE_TAGS)
_NODE_TAGS = frozenset(ui_vocab.NODE_TAGS)
_CONTAINER_TAGS = frozenset(ui_markup.CONTAINER_TAGS)
_STYLE_ATTRS = frozenset(ui_markup.STYLE_ATTRS)
_ID_RE = ui_markup.ID_RE

_WHITESPACE = (b" ", b"\t", b"\r", b"\n")

#: Canonical IR style key -> markup attribute (``text_color`` -> ``text-color``).
_STYLE_KEY_TO_ATTR: dict[str, str] = {}
for _attr, _keys in ui_vocab.STYLE_ATTRS.items():
    for _key in _keys:
        _STYLE_KEY_TO_ATTR.setdefault(_key, _attr)
del _attr, _keys, _key

_THEME_TOKEN_TAGS = ("color", "font", "radius", "space")


# ---------------------------------------------------------------------------
# errors
# ---------------------------------------------------------------------------


class InspectError(Exception):
    """An inspector/patch failure shaped like a LIVE-API error payload.

    ``code`` is one of the LIVE-API error codes the endpoints document
    (``LIVE_BAD_REQUEST`` for malformed ops/targets, ``LIVE_COMPILE`` when the
    patched markup fails validation) so ``live_api`` can re-raise it 1:1.
    """

    _HTTP = {"LIVE_BAD_REQUEST": 400, "LIVE_COMPILE": 422, "LIVE_INTERNAL": 500}

    def __init__(
        self,
        code: str,
        message: str,
        hint: str = "",
        details: Any = None,
        http_status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
        self.details = details
        self.http_status = http_status or self._HTTP.get(code, 400)

    def payload(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.hint:
            error["hint"] = self.hint
        if self.details is not None:
            error["details"] = self.details
        return {"ok": False, "error": error}


def _bad_request(message: str, hint: str = "", details: Any = None) -> InspectError:
    return InspectError("LIVE_BAD_REQUEST", message, hint, details=details)


def _compile_error(diagnostics: list[dict[str, Any]], message: str = "markup edit does not compile") -> InspectError:
    return InspectError(
        "LIVE_COMPILE",
        message,
        "fix the diagnostics and retry; the markup was left unchanged",
        details=diagnostics,
    )


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def display_path(path: str | Path, project: Project | None = None) -> str:
    """Project-relative display path (identical to the markup frontend's rule)."""
    resolved = Path(path).expanduser().resolve()
    if project is not None:
        try:
            return resolved.relative_to(project.root).as_posix()
        except ValueError:
            pass
    return str(path)


def atomic_write_bytes(path: Path, data: bytes) -> None:
    """Write ``data`` atomically (same-directory tmp + ``os.replace``)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / (path.name + ".aiui-inspect.tmp")
    try:
        mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else None
        tmp.write_bytes(data)
        if mode is not None:
            os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:  # pragma: no cover - best effort cleanup
                pass


def _decode_markup(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _compile_error(
            [
                {
                    "severity": "error",
                    "code": "UI001",
                    "file": "<markup>",
                    "line": 1,
                    "column": 1,
                    "path": "/",
                    "message": f"markup is not valid UTF-8: {exc}",
                    "hint": "design/*.ui.xml must be UTF-8",
                }
            ],
            "markup is not valid UTF-8",
        ) from None


def _escape_attr(value: str, quote: str) -> str:
    out = value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if quote == "'":
        return out.replace("'", "&apos;")
    return out.replace('"', "&quot;")


# ---------------------------------------------------------------------------
# local source locator (expat + byte offsets)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AttrSpan:
    """Byte offsets of one attribute inside the original markup bytes."""

    name_start: int
    name_end: int
    value_start: int  # first byte inside the quotes
    value_end: int  # closing quote byte (== value_start for valueless attrs)
    end: int  # first byte after the attribute (after the closing quote)
    quote: str = '"'


@dataclass
class SourceElement:
    """One XML element with its source location and start-tag spans."""

    tag: str
    attrs: dict[str, str]
    line: int
    column: int
    start_byte: int
    end_byte: int  # first byte after the start tag (past '>')
    self_closing: bool = False
    attr_spans: dict[str, AttrSpan] = field(default_factory=dict)
    parent: "SourceElement | None" = None
    children: list["SourceElement"] = field(default_factory=list)
    index: int = 0  # position among the parent's element children

    def attr(self, name: str, default: Any = None) -> Any:
        return self.attrs.get(name, default)

    def path(self) -> list[int]:
        """Element-only child-index path from the document root (root = ``[]``)."""
        path: list[int] = []
        node: SourceElement | None = self
        while node is not None and node.parent is not None:
            path.append(node.index)
            node = node.parent
        path.reverse()
        return path


class _LineIndex:
    """UTF-8 bytes -> 1-based (line, column) translator (same rule as A)."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.starts: list[int] = [0]
        offset = 0
        while True:
            idx = data.find(b"\n", offset)
            if idx < 0:
                break
            self.starts.append(idx + 1)
            offset = idx + 1

    def position(self, offset: int) -> tuple[int, int]:
        import bisect

        offset = max(0, min(offset, len(self.data)))
        line = bisect.bisect_right(self.starts, offset)
        start = self.starts[line - 1]
        column = len(self.data[start:offset].decode("utf-8", errors="replace")) + 1
        return line, column


def _scan_start_tag(data: bytes, start: int) -> tuple[int, bool]:
    """Return ``(end_byte, self_closing)`` for the start tag at ``start``."""
    size = len(data)
    i = start + 1
    while i < size:
        char = data[i : i + 1]
        if char in (b'"', b"'"):
            quote = char
            i += 1
            while i < size and data[i : i + 1] != quote:
                i += 1
            i += 1
            continue
        if char == b">":
            return i + 1, data[i - 1 : i] == b"/"
        i += 1
    raise _compile_error(
        [
            {
                "severity": "error",
                "code": "UI001",
                "file": "<markup>",
                "line": 1,
                "column": 1,
                "path": "/",
                "message": "unterminated start tag",
                "hint": "check the markup XML syntax",
            }
        ],
        "unterminated start tag",
    )


def _scan_attribute_spans(data: bytes, start: int, end: int) -> dict[str, AttrSpan]:
    """Scan the attributes of the start tag ``data[start:end]``."""
    spans: dict[str, AttrSpan] = {}
    i = start + 1
    size = len(data)
    # skip the tag name
    while i < end and data[i : i + 1] not in b" \t\r\n/>":
        i += 1
    while i < end:
        while i < end and data[i : i + 1] in b" \t\r\n":
            i += 1
        if i >= end or data[i : i + 1] in b"/>":
            break
        name_start = i
        while i < end and data[i : i + 1] not in b" \t\r\n=/>":
            i += 1
        name_end = i
        name = data[name_start:name_end].decode("utf-8", errors="replace")
        while i < end and data[i : i + 1] in b" \t\r\n":
            i += 1
        quote = '"'
        if i < end and data[i : i + 1] == b"=":
            i += 1
            while i < end and data[i : i + 1] in b" \t\r\n":
                i += 1
            if i < end and data[i : i + 1] in (b'"', b"'"):
                quote = data[i : i + 1].decode()
                i += 1
                value_start = i
                while i < size and data[i : i + 1] != data[value_start - 1 : value_start]:
                    i += 1
                value_end = i
                i += 1  # past the closing quote
                spans[name] = AttrSpan(name_start, name_end, value_start, value_end, i, quote)
                continue
        spans[name] = AttrSpan(name_start, name_end, i, i, i, quote)
    return spans


def parse_source(data: bytes, file: str = "<markup>") -> SourceElement:
    """Parse markup bytes into a :class:`SourceElement` tree with positions."""
    line_index = _LineIndex(data)
    parser = _expat.ParserCreate()
    parser.ordered_attributes = True
    try:  # noqa: SIM105 - keep old/exotic expat builds working
        parser.SetParamEntityParsing(_expat.XML_PARAM_ENTITY_PARSING_NEVER)
    except Exception:  # pragma: no cover
        pass
    parser.ExternalEntityRefHandler = lambda *args: 1  # noqa: ARG005 - refuse XXE

    root_holder: dict[str, SourceElement] = {}
    stack: list[SourceElement] = []

    def start(name: str, ordered: list[str]) -> None:  # noqa: ANN001
        offset = int(parser.CurrentByteIndex)
        line, column = line_index.position(offset)
        attrs = {ordered[i]: ordered[i + 1] for i in range(0, len(ordered) - 1, 2)}
        end_byte, self_closing = _scan_start_tag(data, offset)
        parent = stack[-1] if stack else None
        element = SourceElement(
            tag=name,
            attrs=attrs,
            line=line,
            column=column,
            start_byte=offset,
            end_byte=end_byte,
            self_closing=self_closing,
            attr_spans=_scan_attribute_spans(data, offset, end_byte),
            parent=parent,
            index=len(parent.children) if parent is not None else 0,
        )
        if parent is not None:
            parent.children.append(element)
        else:
            root_holder["root"] = element
        stack.append(element)

    def end(name: str) -> None:  # noqa: ARG001
        if stack:
            stack.pop()

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    try:
        parser.Parse(data, True)
    except _expat.ExpatError as exc:
        line = max(1, int(getattr(exc, "lineno", 1) or 1))
        column = max(1, int(getattr(exc, "offset", 0) or 0) + 1)
        message = _expat.ErrorString(exc.code) if hasattr(exc, "code") else str(exc)
        raise _compile_error(
            [
                {
                    "severity": "error",
                    "code": "UI001",
                    "file": file,
                    "line": line,
                    "column": column,
                    "path": "/",
                    "message": f"malformed XML: {message}",
                    "hint": "fix the XML syntax near this line",
                }
            ],
            "markup XML is malformed",
        ) from None
    root = root_holder.get("root")
    if root is None:
        raise _compile_error(
            [
                {
                    "severity": "error",
                    "code": "UI001",
                    "file": file,
                    "line": 1,
                    "column": 1,
                    "path": "/",
                    "message": "markup file is empty",
                    "hint": "add a <ui> root element",
                }
            ],
            "markup file is empty",
        )
    return root


class SourceTree:
    """Source elements + the compiler's deterministic node-id assignment.

    The id assignment mirrors ``ui_markup._Compiler`` for *valid* markup:
    explicit ids win; otherwise a screen's single container becomes
    ``<screen>_content`` and nested containers become ``<parent>_<index>``
    (collision suffix ``_2``, ``_3``, ...).  Screen roots are
    ``<screen>_root`` (with ``_`` appended on collision).  This lets the
    inspector resolve hit-test names without re-running the compiler for every
    edit op; the final patch still validates through ``ui_markup``.
    """

    def __init__(self, data: bytes, file: str = "<markup>") -> None:
        self.data = data
        self.file = file
        self.root = parse_source(data, file)
        self.elements: list[SourceElement] = []
        self.node_ids: dict[str, SourceElement] = {}
        self.screen_of: dict[str, str] = {}
        self.screens: list[tuple[str, SourceElement]] = []
        self.screen_elements: dict[str, SourceElement] = {}
        self.tokens: dict[tuple[str, str], SourceElement] = {}
        self.alias_candidates: dict[str, list[tuple[SourceElement, str]]] = {}
        self.by_position: dict[tuple[int, int], SourceElement] = {}
        self._index_elements(self.root)
        self._collect_screens()
        self._assign_node_ids()
        self._assign_aliases()

    # -- indexing --------------------------------------------------------
    def _index_elements(self, element: SourceElement) -> None:
        self.elements.append(element)
        self.by_position.setdefault((element.line, element.column), element)
        for child in element.children:
            self._index_elements(child)

    def _collect_screens(self) -> None:
        if self.root.tag != "ui":
            return
        screens = next((c for c in self.root.children if c.tag == "screens"), None)
        if screens is not None:
            for child in screens.children:
                if child.tag != "screen":
                    continue
                screen_id = str(child.attrs.get("id", "")).strip()
                if not _ID_RE.match(screen_id):
                    continue
                if screen_id in self.screen_elements:
                    continue
                self.screens.append((screen_id, child))
                self.screen_elements[screen_id] = child
        theme = next((c for c in self.root.children if c.tag == "theme"), None)
        if theme is not None:
            for token in theme.children:
                if token.tag not in _THEME_TOKEN_TAGS:
                    continue
                name = str(token.attrs.get("name", "")).strip()
                if name:
                    self.tokens[(token.tag, name)] = token

    def _assign_node_ids(self) -> None:
        # 1) explicit ids first (the compiler collects them before synthesising)
        def collect(element: SourceElement, screen_id: str) -> None:
            for child in element.children:
                if child.tag in _NODE_TAGS:
                    raw = child.attrs.get("id")
                    if raw is not None:
                        value = raw.strip()
                        if _ID_RE.match(value) and value not in self.node_ids:
                            self.node_ids[value] = child
                            self.screen_of[value] = screen_id
                collect(child, screen_id)

        for screen_id, screen in self.screens:
            collect(screen, screen_id)

        # 2) implicit screen roots + synthetic container ids
        for screen_id, screen in self.screens:
            root_id = f"{screen_id}_root"
            while root_id in self.node_ids:
                root_id += "_"
            self.node_ids[root_id] = screen
            self.screen_of[root_id] = screen_id
            if screen.children:
                self._assign_node(screen.children[0], screen_id, root_id, 0, True)

    def _assign_node(
        self,
        element: SourceElement,
        screen_id: str,
        parent_id: str,
        child_index: int,
        is_screen_child: bool,
    ) -> str | None:
        tag = element.tag
        if tag not in _NODE_TAGS:
            return None
        node_type = _TAG_TO_TYPE[tag]
        raw = element.attrs.get("id")
        if raw is not None and _ID_RE.match(raw.strip()):
            node_id = raw.strip()
        else:
            if is_screen_child and node_type == "obj":
                base = f"{screen_id}_content"
            else:
                base = f"{parent_id}_{child_index}"
            node_id = base
            suffix = 2
            while node_id in self.node_ids:
                node_id = f"{base}_{suffix}"
                suffix += 1
            self.node_ids[node_id] = element
        self.screen_of.setdefault(node_id, screen_id)
        if tag in _CONTAINER_TAGS:
            next_index = 0
            for child in element.children:
                if child.tag == "event" or child.tag not in _NODE_TAGS:
                    continue
                self._assign_node(child, screen_id, node_id, next_index, False)
                next_index += 1
        return node_id

    def _assign_aliases(self) -> None:
        """Mirror the P0 fallback model's ``<tag>_<index>`` widget names.

        ``live_api``'s fallback parser (and workstream D's sim tree) name
        unlabeled widgets ``<tag>_<n>`` with ``n`` the document-order index in
        the screen (screen root = 0).  Aliases let the inspector resolve those
        hit-test names to the compiler's synthetic ids.
        """

        def walk(element: SourceElement, counter: int, screen_id: str) -> int:
            for child in element.children:
                if child.tag == "event":
                    continue
                index = counter
                counter += 1
                if not child.attrs.get("id"):
                    alias = f"{child.tag}_{index}"
                    self.alias_candidates.setdefault(alias, []).append((child, screen_id))
                counter = walk(child, counter, screen_id)
            return counter

        for screen_id, screen in self.screens:
            walk(screen, 1, screen_id)

    # -- lookups ---------------------------------------------------------
    def by_hit_name(self, name: str, screen: str | None = None) -> SourceElement | None:
        """Resolve an IR node id, screen root or fallback widget name."""
        text = str(name or "").strip()
        if not text:
            return None
        element = self.node_ids.get(text)
        if element is not None:
            return element
        candidates = self.alias_candidates.get(text)
        if candidates:
            if screen:
                for candidate, owner in candidates:
                    if owner == screen:
                        return candidate
            return candidates[0][0]
        if text.endswith("_root"):
            screen = self.screen_elements.get(text[: -len("_root")])
            if screen is not None:
                return screen
        # a screen id itself maps to its implicit root
        screen = self.screen_elements.get(text)
        if screen is not None:
            return screen
        return None

    def by_source_hint(self, line: Any, column: Any) -> SourceElement | None:
        try:
            key = (int(line), int(column))
        except (TypeError, ValueError):
            return None
        element = self.by_position.get(key)
        if element is not None:
            return element
        for candidate in self.elements:
            if candidate.line == key[0]:
                return candidate
        return None


# ---------------------------------------------------------------------------
# compiled document (IR + source index)
# ---------------------------------------------------------------------------


@dataclass
class NodeRecord:
    """One canonical-IR node joined with its markup source element."""

    id: str
    type: str
    screen: str
    ir: dict[str, Any]
    source: SourceElement | None
    ordinal: int
    path: str

    @property
    def line(self) -> int:
        return self.source.line if self.source is not None else 0

    @property
    def column(self) -> int:
        return self.source.column if self.source is not None else 0


def _compile_bytes(
    data: bytes,
    path: Path,
    project: Project | None,
) -> tuple[dict[str, Any] | None, Any, str]:
    """Compile markup bytes through the authoritative frontend."""
    text = _decode_markup(data)
    rel = display_path(path, project)
    base = project.design_dir if project is not None else Path(path).expanduser().resolve().parent
    compile_text = text[1:] if text.startswith("\ufeff") else text
    ir, diagnostics = ui_markup.compile_markup(
        compile_text, project=project, source_name=rel, base_dir=base
    )
    return ir, diagnostics, rel


class Document:
    """A compiled markup file indexed for inspection and editing."""

    def __init__(self, data: bytes, path: Path, *, project: Project | None = None) -> None:
        self.data = data
        self.path = Path(path)
        self.project = project
        self.file = display_path(self.path, project)
        self.sha256 = sha256_bytes(data)
        self.ir, diagnostics, rel = _compile_bytes(data, self.path, project)
        self.file = rel
        self.diagnostics: list[dict[str, Any]] = diagnostics.as_list()
        errors = [item for item in self.diagnostics if item.get("severity") == "error"]
        if self.ir is None or errors:
            raise _compile_error(
                errors or self.diagnostics,
                "markup does not compile",
            )
        self.tree = SourceTree(data, rel)
        self.records: list[NodeRecord] = []
        self.by_id: dict[str, NodeRecord] = {}
        self.records_by_element: dict[int, NodeRecord] = {}
        self._build_records()
        self.theme = dict(self.ir.get("theme") or {})

    # -- indexing --------------------------------------------------------
    def _build_records(self) -> None:
        for index, screen in enumerate(self.ir.get("screens") or []):
            screen_id = str(screen.get("id", ""))
            root = screen.get("root") or {}
            self._build_record(root, screen_id, f"/screens/{index}/root")

    def _build_record(self, node: dict[str, Any], screen_id: str, path: str) -> None:
        node_id = str(node.get("id", ""))
        element = self.tree.node_ids.get(node_id)
        record = NodeRecord(
            id=node_id,
            type=str(node.get("type", "")),
            screen=screen_id,
            ir=node,
            source=element,
            ordinal=len(self.records),
            path=path,
        )
        self.records.append(record)
        self.by_id[node_id] = record
        if element is not None:
            self.records_by_element[id(element)] = record
        for index, child in enumerate(node.get("children") or []):
            self._build_record(child, screen_id, f"{path}/children/{index}")

    # -- lookups ---------------------------------------------------------
    def resolve(
        self,
        name: Any,
        *,
        source_hint: tuple[Any, Any] | None = None,
        screen: str | None = None,
    ) -> NodeRecord:
        """Map a hit-test widget name / IR node id to a :class:`NodeRecord`."""
        text = str(name or "").strip()
        if not text:
            raise _bad_request("a widget name or node id is required", "GET /api/tree to list widgets")
        record = self.by_id.get(text)
        if record is not None:
            return record
        element = self.tree.by_hit_name(text, screen)
        if element is not None:
            record = self.records_by_element.get(id(element))
            if record is not None:
                return record
        if source_hint is not None:
            element = self.tree.by_source_hint(*source_hint)
            if element is not None:
                record = self.records_by_element.get(id(element))
                if record is not None:
                    return record
        # a widget from another screen with a colliding fallback name: try to
        # match on the screen's node ids only.
        if screen:
            record = self.by_id.get(text)
            if record is not None and record.screen == screen:
                return record
        raise _bad_request(
            f"unknown node id {text!r}",
            "GET /api/tree to list widget names; ids come from design/*.ui.xml",
            details={"node": text},
        )

    def resolve_source(self, name: Any) -> SourceElement:
        """Resolve a node reference to its *source element* (for patch ops)."""
        text = str(name or "").strip()
        element = self.tree.by_hit_name(text) if text else None
        if element is None:
            rec = self.by_id.get(text)
            element = rec.source if rec is not None else None
        if element is None:
            raise _bad_request(
                f"unknown node id {str(name or '')!r}",
                "GET /api/tree to list widget names",
                details={"node": str(name or "")},
            )
        return element

    # -- payloads --------------------------------------------------------
    def source_payload(self, record: NodeRecord) -> dict[str, Any]:
        source = record.source
        return {
            "file": self.file,
            "line": source.line if source is not None else 0,
            "column": source.column if source is not None else 0,
        }

    def node_payload(
        self,
        record: NodeRecord,
        *,
        node: Any = None,
        rect: Any = None,
        screen: str | None = None,
    ) -> dict[str, Any]:
        """Build the documented ``/api/inspect`` payload for one node."""
        source = record.source
        attrs = dict(source.attrs) if source is not None else {}
        style_attrs = {attr: attrs[attr] for attr in _STYLE_ATTRS if attr in attrs}
        try:
            node_value = int(node) if node is not None else record.ordinal
        except (TypeError, ValueError):
            node_value = record.ordinal
        try:
            rect_value = [int(part) for part in rect] if rect is not None else []
        except (TypeError, ValueError):
            rect_value = []
        return {
            "ok": True,
            "node": node_value,
            "id": record.id,
            "type": record.type,
            "screen": screen or record.screen,
            "rect": rect_value,
            "props": dict(record.ir.get("props") or {}),
            "style": dict(record.ir.get("style") or {}),
            "bind": dict(record.ir["bind"]) if record.ir.get("bind") else None,
            "events": [dict(event) for event in record.ir.get("events") or []],
            "source": self.source_payload(record),
            # additive fields for the console editor (not part of the v1 min set)
            "markup": {
                "tag": source.tag if source is not None else "",
                "attrs": attrs,
                "style_attrs": style_attrs,
                "style_attr_by_key": dict(_STYLE_KEY_TO_ATTR),
                "theme": self.theme_payload(),
            },
        }

    def theme_payload(self) -> dict[str, Any]:
        theme = self.theme
        return {
            "colors": dict(theme.get("colors") or {}),
            "fonts": dict(theme.get("fonts") or {}),
            "radius": dict(theme.get("radius") or {}),
            "space": dict(theme.get("space") or {}),
        }

    def inspect_hit(
        self,
        widget: Mapping[str, Any],
        *,
        screen: str | None = None,
        rect: Any = None,
    ) -> dict[str, Any]:
        """Inspect the widget entry returned by ``GET /api/tree``."""
        name = widget.get("name") or widget.get("id") or widget.get("node_id") or ""
        line = widget.get("line")
        column = widget.get("column")
        hint = (line, column) if line not in (None, 0) else None
        record = self.resolve(name, source_hint=hint, screen=screen or widget.get("screen"))
        payload = self.node_payload(
            record,
            node=widget.get("node"),
            rect=rect if rect is not None else widget.get("rect"),
            screen=screen or widget.get("screen"),
        )
        payload["markup"]["tag"] = payload["markup"].get("tag") or record.type
        return payload


# ---------------------------------------------------------------------------
# document cache / convenience API
# ---------------------------------------------------------------------------

_DOC_CACHE: "dict[tuple[str, str, str], Document]" = {}
_DOC_CACHE_LOCK = threading.Lock()
_DOC_CACHE_MAX = 8


def _document_for_bytes(
    data: bytes,
    path: Path,
    project: Project | None,
) -> Document:
    key = (str(Path(path).expanduser().resolve()), sha256_bytes(data),
           str(project.root) if project is not None else "")
    with _DOC_CACHE_LOCK:
        cached = _DOC_CACHE.get(key)
        if cached is not None:
            return cached
    document = Document(data, Path(path), project=project)
    with _DOC_CACHE_LOCK:
        _DOC_CACHE[key] = document
        while len(_DOC_CACHE) > _DOC_CACHE_MAX:
            _DOC_CACHE.pop(next(iter(_DOC_CACHE)))
    return document


def load_document(
    path: str | Path | None = None,
    *,
    project: Project | str | Path | None = None,
) -> Document:
    """Parse + compile + index a markup file (content-hash cached)."""
    if path is None:
        root = project.root if isinstance(project, Project) else (
            Path(project).expanduser().resolve() if project is not None else None
        )
        path = (root / DEFAULT_MARKUP) if root is not None else DEFAULT_MARKUP
    markup_path = Path(path).expanduser()
    if not markup_path.is_file():
        raise _bad_request(
            f"markup not found: {markup_path}",
            "pass the project markup file (design/app.ui.xml)",
        )
    resolved_project = project if isinstance(project, Project) else (
        Project.at(project) if project is not None else None
    )
    data = markup_path.read_bytes()
    return _document_for_bytes(data, markup_path, resolved_project)


def inspect_node(
    path: str | Path,
    node: str,
    *,
    project: Project | str | Path | None = None,
) -> dict[str, Any]:
    """Inspect one node by hit-test widget name or IR node id."""
    resolved_project = project if isinstance(project, Project) else (
        Project.at(project) if project is not None else None
    )
    document = load_document(path, project=resolved_project)
    record = document.resolve(node)
    return document.node_payload(record)


def inspect_hit(
    path: str | Path,
    widget: Mapping[str, Any],
    *,
    project: Project | str | Path | None = None,
    rect: Any = None,
) -> dict[str, Any]:
    """Inspect the ``/api/tree`` widget entry that was hit-tested."""
    resolved_project = project if isinstance(project, Project) else (
        Project.at(project) if project is not None else None
    )
    document = load_document(path, project=resolved_project)
    return document.inspect_hit(widget, rect=rect)


def inspect_session_hit(
    session: Any,
    widget: Mapping[str, Any],
    *,
    screen_id: str = "",
    rect: Any = None,
) -> dict[str, Any]:
    """``live_api`` adapter: inspect a hit widget for a live session object.

    Duck-types ``session.project`` (project root) and ``session.markup_path``;
    falls back to the session's fallback model (``session.model.widgets``) for
    source hints when the widget name is a synthetic ``<tag>_<index>`` alias.
    """
    project_root = getattr(session, "project", None)
    project = Project.at(project_root) if project_root is not None else None
    markup_path = getattr(session, "markup_path", None)
    if markup_path is None:
        if project is None:
            raise _bad_request("live session has no markup path")
        markup_path = project.root / DEFAULT_MARKUP
    payload = dict(widget or {})
    if screen_id:
        payload.setdefault("screen", screen_id)
    if rect is not None:
        payload["rect"] = rect
    if not payload.get("line"):
        model = getattr(session, "model", None)
        widgets = getattr(model, "widgets", None) or {}
        fallback = widgets.get(str(payload.get("name", "")))
        if fallback is not None:
            payload.setdefault("line", getattr(fallback, "line", None))
            payload.setdefault("column", getattr(fallback, "column", None))
            if not payload.get("screen"):
                payload["screen"] = getattr(fallback, "screen", "")
    document = load_document(markup_path, project=project)
    return document.inspect_hit(payload, screen=payload.get("screen"), rect=rect)


# ---------------------------------------------------------------------------
# structured patch ops
# ---------------------------------------------------------------------------


def _splice_attrs(
    data: bytes,
    element: SourceElement,
    set_attrs: Mapping[str, str],
    remove_attrs: Iterable[str],
) -> bytes:
    """Apply attribute set/remove edits to one start tag, preserving layout."""
    splices: list[tuple[int, int, bytes]] = []
    for name in remove_attrs:
        span = element.attr_spans.get(name)
        if span is None:
            continue
        start = span.name_start
        while start > 0 and data[start - 1 : start] in _WHITESPACE:
            start -= 1
        splices.append((start, span.end, b""))
    insertions: list[bytes] = []
    for name, value in set_attrs.items():
        span = element.attr_spans.get(name)
        if span is not None:
            splices.append(
                (span.value_start, span.value_end, _escape_attr(value, span.quote).encode("utf-8"))
            )
        else:
            insertions.append(
                b" "
                + name.encode("utf-8")
                + b'="'
                + _escape_attr(value, '"').encode("utf-8")
                + b'"'
            )
    splices.sort(key=lambda splice: splice[0], reverse=True)
    insert_at = element.end_byte - (2 if element.self_closing else 1)
    previous_start = len(data) + 1
    for start, end, replacement in splices:
        if end > previous_start:  # pragma: no cover - overlapping spans are a bug
            raise InspectError("LIVE_INTERNAL", "overlapping markup edit spans")
        if start < insert_at:  # this splice is before the start-tag close
            insert_at += len(replacement) - (end - start)
        data = data[:start] + replacement + data[end:]
        previous_start = start
    if insertions:
        data = data[:insert_at] + b"".join(insertions) + data[insert_at:]
    return data


def _attr_edits(kind: str, op: Mapping[str, Any], index: int) -> tuple[dict[str, str], set[str]]:
    if kind == "set-attr":
        name = op.get("name")
        if not name:
            raise _bad_request(f"op[{index}] set-attr requires 'name'")
        if not isinstance(name, str) or not name.strip():
            raise _bad_request(f"op[{index}] set-attr 'name' must be a string")
        return ({name.strip(): str(op.get("value", ""))}, set())
    if kind == "remove-attr":
        name = op.get("name")
        if not name or not isinstance(name, str):
            raise _bad_request(f"op[{index}] remove-attr requires 'name'")
        return ({}, {name.strip()})
    if kind == "set-style":
        name = str(op.get("name") or "").strip()
        if not name:
            raise _bad_request(f"op[{index}] set-style requires 'name'")
        attr = name if name in _STYLE_ATTRS else _STYLE_KEY_TO_ATTR.get(name, name)
        return ({attr: str(op.get("value", ""))}, set())
    if kind == "set-bind":
        subject = op.get("subject") or op.get("bind")
        prop = op.get("prop")
        if not subject or not prop:
            raise _bad_request(
                f"op[{index}] set-bind requires 'subject' and 'prop'",
                'e.g. {"op":"set-bind","node":"temp_value","subject":"target_c","prop":"text"}',
            )
        set_attrs = {"bind": str(subject), "prop": str(prop)}
        remove_attrs: set[str] = set()
        if op.get("fmt"):
            set_attrs["fmt"] = str(op["fmt"])
        else:
            remove_attrs.add("fmt")
        return set_attrs, remove_attrs
    if kind == "set-event":
        has_cmd = "cmd" in op
        has_event = "event" in op
        if has_cmd == has_event:
            raise _bad_request(
                f"op[{index}] set-event requires exactly one of 'cmd' / 'event'",
                'e.g. {"op":"set-event","node":"btn_plus","cmd":"TEMP_UP"}',
            )
        set_attrs = {}
        remove_attrs = set()
        if has_cmd:
            set_attrs["cmd"] = str(op["cmd"])
            remove_attrs.add("event")
        else:
            set_attrs["event"] = str(op["event"])
            remove_attrs.add("cmd")
        if op.get("on"):
            set_attrs["on"] = str(op["on"])
        return set_attrs, remove_attrs
    raise _bad_request(f"op[{index}] {kind!r} is not an attribute op")  # pragma: no cover


def _token_element(tree: SourceTree, op: Mapping[str, Any], index: int) -> SourceElement:
    name = str(op.get("name") or op.get("token") or "").strip()
    if not name:
        raise _bad_request(f"op[{index}] set-token requires 'name'")
    kind = op.get("kind") or op.get("token_kind")
    candidates = [
        element
        for (token_kind, token_name), element in tree.tokens.items()
        if token_name == name and (not kind or token_kind == str(kind))
    ]
    if not candidates:
        raise _bad_request(
            f"unknown theme token {name!r}",
            "declare it under <theme> or pass kind=color|font|radius|space",
            details={"token": name},
        )
    if len(candidates) > 1:
        raise _bad_request(
            f"ambiguous theme token {name!r}; pass 'kind'",
            "kind=color|font|radius|space",
            details={"token": name},
        )
    return candidates[0]


def _et_at(root: ET.Element, path: Iterable[int]) -> ET.Element:
    node = root
    for index in path:
        children = [child for child in node if isinstance(child.tag, str)]
        node = children[index]
    return node


def _structural_edit(data: bytes, tree: SourceTree, op: Mapping[str, Any], index: int) -> bytes:
    """Apply add/remove/move-node to the XML tree (comments preserved)."""
    kind = str(op.get("op"))
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    root = ET.fromstring(data, parser=parser)

    if kind == "add-node":
        parent_source = tree.by_hit_name(str(op.get("node") or op.get("parent") or ""))
        if parent_source is None:
            raise _bad_request(
                f"op[{index}] add-node: unknown parent {op.get('node') or op.get('parent')!r}"
            )
        tag = str(op.get("element") or op.get("tag") or "").strip()
        if tag not in _NODE_TAGS:
            raise _bad_request(
                f"op[{index}] add-node: unknown element {tag!r}",
                "use one of: " + ", ".join(sorted(_NODE_TAGS)),
            )
        attrs = op.get("attrs") or {}
        if not isinstance(attrs, dict):
            raise _bad_request(f"op[{index}] add-node 'attrs' must be an object")
        parent = _et_at(root, parent_source.path())
        child = ET.Element(tag)
        for name, value in attrs.items():
            child.set(str(name), str(value))
        parent.append(child)
    elif kind == "remove-node":
        target_source = tree.by_hit_name(str(op.get("node") or ""))
        if target_source is None:
            raise _bad_request(f"op[{index}] remove-node: unknown node {op.get('node')!r}")
        path = target_source.path()
        if not path:
            raise _bad_request(f"op[{index}] cannot remove the document root")
        parent = _et_at(root, path[:-1])
        children = [child for child in parent if isinstance(child.tag, str)]
        parent.remove(children[path[-1]])
    elif kind == "move-node":
        target_source = tree.by_hit_name(str(op.get("node") or ""))
        if target_source is None:
            raise _bad_request(f"op[{index}] move-node: unknown node {op.get('node')!r}")
        parent_source = tree.by_hit_name(str(op.get("parent") or ""))
        if parent_source is None:
            raise _bad_request(f"op[{index}] move-node: unknown parent {op.get('parent')!r}")
        path = target_source.path()
        if not path:
            raise _bad_request(f"op[{index}] cannot move the document root")
        old_parent = _et_at(root, path[:-1])
        moving = [child for child in old_parent if isinstance(child.tag, str)][path[-1]]
        old_parent.remove(moving)
        destination = _et_at(root, parent_source.path())
        position = op.get("index")
        element_children = [child for child in destination if isinstance(child.tag, str)]
        if isinstance(position, int) and 0 <= position < len(element_children):
            all_children = list(destination)
            destination.insert(all_children.index(element_children[position]), moving)
        else:
            destination.append(moving)
    else:  # pragma: no cover - guarded by _OPS
        raise _bad_request(f"op[{index}] unknown structural op {kind!r}")

    body = ET.tostring(root, encoding="unicode")
    preamble = data[: tree.root.start_byte]
    last = data.rfind(b">")
    postamble = data[last + 1 :] if last >= 0 else b""
    return preamble + body.encode("utf-8") + postamble


def _apply_op(
    data: bytes,
    op: Mapping[str, Any],
    index: int,
) -> bytes:
    kind = str(op.get("op"))
    tree = SourceTree(data, "<markup>")
    if kind in _ATTR_OPS:
        name = op.get("node")
        if not name:
            raise _bad_request(f"op[{index}] {kind} requires 'node'")
        element = tree.by_hit_name(str(name))
        if element is None:
            raise _bad_request(
                f"op[{index}] {kind}: unknown node id {name!r}",
                "GET /api/tree to list widget names",
                details={"node": str(name)},
            )
        set_attrs, remove_attrs = _attr_edits(kind, op, index)
        if kind == "remove-attr":
            missing = [name for name in remove_attrs if name not in element.attrs]
            if missing:
                raise _bad_request(
                    f"op[{index}] remove-attr: {missing[0]!r} is not present on {element.attrs.get('id') or kind!r}",
                    "only existing attributes can be removed",
                )
        return _splice_attrs(data, element, set_attrs, remove_attrs)
    if kind == "set-token":
        element = _token_element(tree, op, index)
        field = str(op.get("field") or "value").strip() or "value"
        if "value" not in op:
            raise _bad_request(f"op[{index}] set-token requires 'value'")
        return _splice_attrs(data, element, {field: str(op["value"])}, set())
    if kind in ("add-node", "remove-node", "move-node"):
        return _structural_edit(data, tree, op, index)
    raise _bad_request(
        f"op[{index}] unknown op {kind!r}",
        "v1 ops: " + " ".join(_OPS),
    )


def _warning_key(item: Any) -> tuple[Any, ...]:
    return (
        item.code,
        item.file,
        item.line,
        item.column,
        item.path,
        item.message,
    )


def apply_ops_to_bytes(
    data: bytes,
    path: str | Path,
    ops: list[dict[str, Any]],
    *,
    project: Project | str | Path | None = None,
    write: bool = False,
) -> dict[str, Any]:
    """Apply structured ops atomically; see :func:`apply_ops`."""
    started = time.perf_counter()
    markup_path = Path(path).expanduser()
    resolved_project = project if isinstance(project, Project) else (
        Project.at(project) if project is not None else None
    )
    if not isinstance(ops, list) or not ops:
        raise _bad_request(
            "ops must be a non-empty list",
            "see middleware/docs/LIVE-API.md §3 /api/spec/apply",
        )
    original = data
    for index, op in enumerate(ops):
        if not isinstance(op, dict):
            raise _bad_request(f"op[{index}] must be an object")
        if not op.get("op"):
            raise _bad_request(f"op[{index}] is missing 'op'")
        data = _apply_op(data, op, index)

    ir, diagnostics, rel = _compile_bytes(data, markup_path, resolved_project)
    errors = [item.as_dict() for item in diagnostics.errors]
    if ir is None or errors:
        raise _compile_error(errors or diagnostics.as_list())
    # Only report warnings introduced by this patch (the baseline fixture may
    # already carry spec warnings such as SP010); errors are always fatal.
    _ir_before, diagnostics_before, _rel = _compile_bytes(original, markup_path, resolved_project)
    baseline = {_warning_key(item) for item in diagnostics_before.warnings}
    introduced = [item.as_dict() for item in diagnostics.warnings if _warning_key(item) not in baseline]
    changed = data != original
    if write and changed:
        atomic_write_bytes(markup_path, data)
    elapsed = int((time.perf_counter() - started) * 1000)
    return {
        "ok": True,
        "changed": changed,
        "ops": len(ops),
        "file": rel,
        "bytes": len(data),
        "spec_sha256": sha256_bytes(data),
        "ir_sha256": ui_markup.canonical_ir_hash(ir),
        "diagnostics": introduced,
        "reload": {
            "ok": True,
            "ms": elapsed,
            "reason": "spec-apply",
            "changed": changed,
            "count": 1,
        },
    }


def apply_ops(
    path: str | Path,
    ops: list[dict[str, Any]],
    *,
    project: Project | str | Path | None = None,
    write: bool = True,
) -> dict[str, Any]:
    """Apply structured edit ops to ``path`` as one atomic, validated patch.

    Nothing is written unless *all* ops apply and the resulting markup compiles
    with zero errors; on failure :class:`InspectError` carries the UIxxx
    diagnostics (file/line/column/hint) and the file is byte-identical.
    """
    markup_path = Path(path).expanduser()
    if not markup_path.is_file():
        raise _bad_request(
            f"markup not found: {markup_path}",
            "pass the project markup file (design/app.ui.xml)",
        )
    resolved_project = project if isinstance(project, Project) else (
        Project.at(project) if project is not None else None
    )
    data = markup_path.read_bytes()
    return apply_ops_to_bytes(
        data, markup_path, ops, project=resolved_project, write=write
    )
