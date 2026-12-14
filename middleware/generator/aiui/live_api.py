#!/usr/bin/env python3
"""LIVE-API v1 — localhost human console + JSON control surface for a live UI.

This module is the *server side* of ``middleware/docs/LIVE-API.md``.  It owns a
long-lived session around a device transport and exposes the documented HTTP
endpoints:

    GET  /api/status  /api/frame.png  /api/state  /api/tree
         /api/log     /api/perf       /api/coverage
    POST /api/send    /api/replay          /api/scenario/run
         /api/scenario/record              /api/screenshot
         /api/inspect /api/spec/apply      /api/reload
         /api/approve /api/close

Run it standalone (stdlib only, loopback only)::

    python3 -m middleware.generator.aiui.live_api --project <dir> --sim stub
    # -> live: http://127.0.0.1:<random-port>/

Design notes / integration points
---------------------------------
* The transport layer is injectable.  ``StubTransport`` runs the UI-MARKUP
  rules in-process ("sim-less" mode) and is what tests use.  Once workstream D
  ships the real loader/sim, it plugs in behind the same tiny interface
  (``state``, ``tree``, ``perf``, ``frame_png``, ``send``, ``sim_info``,
  ``reload_model``, ``close``) — see ``DevPanelTransport`` for the existing
  ``sim_sdl`` adapter.  ``LiveSession(transport=...)`` accepts any duck-typed
  object; ``LiveSession(transport_factory=...)`` is used when a reload has to
  rebuild the transport.
* Coverage is computed from the parsed markup/IR plus actions seen in this
  session and any recorded ``design/traces/*.json`` files passed via
  ``--trace`` / ``LiveSession(trace_files=[...])``; waivers are exposed through
  ``GET /api/coverage`` and recorded with the ``POST /api/coverage`` extension.
* The markup parser here is a *P0 fallback* for coverage/inspect/apply.  The
  authoritative markup frontend is owned by workstream A; ``model_loader`` can
  be injected to swap it.  The IR hashes (``spec_sha256`` / ``ui_bin_sha256`` /
  ``build_sha256``) are likewise computed from whatever artifacts exist until
  workstream B's compiler lands; ``hash_provider`` overrides them.
* **Inspector / write-back (workstream F).**  ``/api/inspect`` and
  ``/api/spec/apply`` delegate to :mod:`aiui.inspect` when that module is
  importable (the normal case): inspect returns the authoritative IR node,
  its screen and ``file:line:column``; spec/apply runs a validated atomic
  markup patch (nothing is written unless the result compiles) and then hot
  reloads.  ``LiveSession(inspector=..., spec_patcher=...)`` /
  ``start(..., inspector=..., spec_patcher=...)`` inject alternative
  providers; ``None`` (default) means "use :mod:`aiui.inspect` if present,
  else the P0 fallback above".  The shared dev-console assets in
  ``middleware/tooling/devpanel/static/`` are served additively at
  ``/console`` (``/`` keeps the self-contained console), and both consoles can
  click the frame, edit text/style/theme-token and show ``UIxxx`` diagnostics.
* Approval receipt writing/validation lives in ``ReceiptBackend``.  It is a
  small, self-contained helper so workstream I's receipt module can replace it
  via ``LiveSession(receipt_backend=...)``.  This module deliberately has no
  CLI/MCP approve entry point: ``POST /api/approve`` only accepts a non-empty
  human phrase from the console page served on ``/``.
* ``aiui panel`` (``middleware/tooling/devpanel``) is untouched; this server is
  additive.  ``devpanel.server.serve_live()`` is the one-line hook workstream G
  can use for an ``aiui live`` CLI command later.
* Tradeoff: ``GET /api/frame.png`` returns a still PNG.  An MJPEG/stream
  endpoint was deliberately not added in P1 — the frame endpoint is the
  bottleneck-free, contract-defined path and the console polls it.  A stream
  can be added as a backward-compatible extra endpoint later.

Python standard library only (3.10+).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import struct
import sys
import threading
import time
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Iterable
from urllib.parse import parse_qs, urlparse
from xml.etree import ElementTree as ET
from xml.parsers import expat

# --------------------------------------------------------------------------
# constants
# --------------------------------------------------------------------------

LIVE_API_VERSION = 1
MARKUP_VERSION = 1
LVGL_VERSION = "9.5.0"
RECEIPT_SCHEMA = "aiui.live_receipt/1"
TRACE_SCHEMA = "aiui.live_trace/1"
SESSION_TTL = timedelta(minutes=30)

LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}

ERROR_HTTP: dict[str, int] = {
    "LIVE_NO_SESSION": 410,
    "LIVE_BAD_REQUEST": 400,
    "LIVE_COMPILE": 422,
    "LIVE_RELOAD": 500,
    "LIVE_SIM": 503,
    "LIVE_SCREENSHOT": 500,
    "LIVE_SCENARIO": 422,
    "LIVE_COVERAGE": 422,
    "LIVE_APPROVE": 400,
    "LIVE_INTERNAL": 500,
}

SEND_KINDS = ("cmd", "event", "tap", "set", "state", "screen")
STEP_KEYS = ("cmd", "event", "tap", "set", "state", "screen", "expect")

INTERACTIVE_TAGS = {
    "button", "slider", "arc", "bar", "switch", "checkbox", "dropdown", "roller",
}
CONTAINER_TAGS = {"obj", "col", "row", "abs"}
WIDGET_TAGS = {
    "label", "button", "image", "slider", "arc", "bar", "switch", "checkbox",
    "dropdown", "roller", "led", "line",
}
ALL_TAGS = CONTAINER_TAGS | WIDGET_TAGS

STYLE_ATTRS = {
    "bg", "bg-opacity", "text-color", "text-opacity", "border-color",
    "border-width", "border-opacity", "radius", "pad", "pad-x", "pad-y",
    "opacity", "font", "text-align", "letter-space", "line-space",
    "shadow-width", "shadow-color", "shadow-opacity",
}
LAYOUT_ATTRS = {
    "id", "flex", "gap", "pad", "pad-x", "pad-y", "align-main", "align-cross",
    "size", "x", "y", "w", "h", "style",
}
BIND_ATTRS = {"bind", "prop", "fmt"}
EVENT_ATTRS = {"cmd", "event", "on"}
WIDGET_ATTRS: dict[str, set[str]] = {
    "label": {"text"},
    "button": {"text"},
    "image": {"src"},
    "slider": {"min", "max", "value"},
    "arc": {"min", "max", "value"},
    "bar": {"min", "max", "value"},
    "switch": {"checked"},
    "checkbox": {"checked", "text"},
    "dropdown": {"options", "selected"},
    "roller": {"options", "selected"},
    "led": {"color"},
    "line": {"points"},
}
COMMON_ATTRS = LAYOUT_ATTRS | STYLE_ATTRS | BIND_ATTRS | EVENT_ATTRS

ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")
SHOT_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


# --------------------------------------------------------------------------
# errors / small helpers
# --------------------------------------------------------------------------


class LiveError(Exception):
    """A LIVE-API error; converts to the documented ``{ok:false,error:...}``."""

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
        self.http_status = http_status or ERROR_HTTP.get(code, 400)

    def payload(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.hint:
            error["hint"] = self.hint
        if self.details is not None:
            error["details"] = self.details
        return {"ok": False, "error": error}


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / (path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def write_json(path: Path, payload: Any) -> None:
    atomic_write(path, (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def parse_scalar(text: str) -> Any:
    lowered = text.strip().lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def parse_set_spec(value: Any) -> dict[str, Any]:
    """``{"a":1}`` or ``"a:1,b:true"`` -> dict."""
    if value is None:
        return {}
    if isinstance(value, dict):
        return {str(k): v for k, v in value.items()}
    if isinstance(value, str):
        result: dict[str, Any] = {}
        for part in value.split(","):
            part = part.strip()
            if not part:
                continue
            if ":" not in part:
                raise LiveError(
                    "LIVE_BAD_REQUEST",
                    f"bad set entry {part!r}",
                    "use k:v,k:v (e.g. target_c:24,child_lock:false)",
                )
            key, raw = part.split(":", 1)
            result[key.strip()] = parse_scalar(raw)
        return result
    raise LiveError("LIVE_BAD_REQUEST", "set must be an object or 'k:v,k:v' string")


def values_equal(expected: Any, actual: Any) -> bool:
    if isinstance(expected, bool) or isinstance(actual, bool):
        try:
            return bool(expected) == bool(actual)
        except Exception:  # noqa: BLE001
            return expected == actual
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)):
        return float(expected) == float(actual)
    return expected == actual


def png_dimensions(data: bytes) -> tuple[int, int]:
    if not data.startswith(PNG_SIGNATURE) or len(data) < 24:
        raise LiveError("LIVE_SCREENSHOT", "frame is not a PNG", "check the simulator SNAP reply")
    width, height = struct.unpack(">II", data[16:24])
    return int(width), int(height)


def solid_png(width: int, height: int, rgb: tuple[int, int, int] = (15, 20, 24)) -> bytes:
    """Tiny dependency-free PNG used by the sim-less stub transport."""

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + tag
            + payload
            + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)
        )

    row = b"\x00" + bytes(rgb) * int(width)
    raw = row * int(height)
    ihdr = struct.pack(">IIBBBBB", int(width), int(height), 8, 2, 0, 0, 0)
    return (
        PNG_SIGNATURE
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def _coerce_subject_value(kind: str, value: Any) -> Any:
    if kind == "bool":
        if isinstance(value, str):
            return value.strip().lower() in ("1", "true", "yes", "on")
        return bool(value)
    if kind == "int":
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0
    if kind == "string":
        return "" if value is None else str(value)
    return value


def _parse_fmt(fmt: str, value: Any) -> str:
    try:
        return fmt % (value,)
    except (TypeError, ValueError):
        return str(value)


def _project_rel(project: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(project.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _safe_project_path(project: Path, raw: str, *, suffix: str = ".json") -> Path:
    """Resolve a user-supplied relative path, refusing escapes outside project."""

    if not raw or not isinstance(raw, str):
        raise LiveError("LIVE_BAD_REQUEST", "path must be a non-empty string")
    candidate = Path(raw)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise LiveError(
            "LIVE_BAD_REQUEST",
            f"path must stay inside the project: {raw!r}",
            "use a relative path like design/traces/live-1.json",
        )
    if suffix and candidate.suffix.lower() != suffix:
        raise LiveError("LIVE_BAD_REQUEST", f"path must end with {suffix}: {raw!r}")
    target = (project / candidate).resolve()
    try:
        target.relative_to(project.resolve())
    except ValueError:
        raise LiveError("LIVE_BAD_REQUEST", f"path escapes the project: {raw!r}") from None
    return target


# --------------------------------------------------------------------------
# UI-MARKUP model (P0 fallback parser; A owns the authoritative frontend)
# --------------------------------------------------------------------------


class _El:
    """Raw XML element with source position, built by expat."""

    __slots__ = ("tag", "attrs", "children", "parent", "line", "column")

    def __init__(
        self,
        tag: str,
        attrs: dict[str, str],
        parent: "_El | None",
        line: int,
        column: int,
    ) -> None:
        self.tag = tag
        self.attrs = attrs
        self.children: list[_El] = []
        self.parent = parent
        self.line = line
        self.column = column

    def iter(self) -> Iterable["_El"]:
        yield self
        for child in self.children:
            yield from child.iter()


def _parse_xml(text: str, source: str) -> _El:
    parser = expat.ParserCreate()
    holder: dict[str, _El] = {}
    stack: list[_El] = []

    def start(name: str, attrs: dict[str, str]) -> None:
        parent = stack[-1] if stack else None
        el = _El(name, dict(attrs), parent, parser.CurrentLineNumber, parser.CurrentColumnNumber + 1)
        if parent is not None:
            parent.children.append(el)
        else:
            holder["root"] = el
        stack.append(el)

    def end(name: str) -> None:
        stack.pop()

    parser.StartElementHandler = start
    parser.EndElementHandler = end
    try:
        parser.Parse(text, True)
    except expat.ExpatError as exc:
        raise LiveError(
            "LIVE_COMPILE",
            f"markup XML error: {exc}",
            "fix the markup and reload",
            details=[
                _diag("error", "UI001", source, exc.lineno or 1, 1, "", str(exc),
                      "check XML syntax near this line")
            ],
        ) from None
    if "root" not in holder:
        raise LiveError(
            "LIVE_COMPILE",
            "markup is empty",
            "design/app.ui.xml must have a <ui> root",
            details=[_diag("error", "UI001", source, 1, 1, "", "empty document", "add a <ui> root")],
        )
    return holder["root"]


def _diag(
    severity: str,
    code: str,
    file: str,
    line: int,
    column: int,
    path: str,
    message: str,
    hint: str = "",
) -> dict[str, Any]:
    return {
        "severity": severity,
        "code": code,
        "file": file,
        "line": int(line),
        "column": int(column),
        "path": path,
        "message": message,
        "hint": hint,
    }


@dataclass
class WidgetNode:
    name: str
    tag: str
    attrs: dict[str, Any]
    parent: str | None
    children: list[str]
    screen: str
    line: int
    column: int
    node: int
    widget_id: str = ""
    synthetic: bool = False

    @property
    def rect(self) -> list[int] | None:
        rect = self.attrs.get("_rect")
        return list(rect) if rect else None


@dataclass
class ScreenModel:
    id: str
    root: str
    widgets: list[str] = field(default_factory=list)
    child_names: list[str] = field(default_factory=list)
    line: int = 1
    column: int = 1


@dataclass
class UiModel:
    path: Path
    rel_path: str
    raw: str
    sha256: str
    name: str = ""
    width: int = 480
    height: int = 480
    color_depth: int = 16
    language: str = "en"
    screens: dict[str, ScreenModel] = field(default_factory=dict)
    screen_order: list[str] = field(default_factory=list)
    widgets: dict[str, WidgetNode] = field(default_factory=dict)
    subjects: dict[str, dict[str, Any]] = field(default_factory=dict)
    commands: list[str] = field(default_factory=list)
    events: list[str] = field(default_factory=list)
    rules: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    nav: dict[str, str] = field(default_factory=dict)
    scenarios: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    shots: list[dict[str, Any]] = field(default_factory=list)
    tokens: dict[str, dict[str, Any]] = field(default_factory=dict)
    diagnostics: list[dict[str, Any]] = field(default_factory=list)

    def screen_index(self, screen_id: str) -> int:
        try:
            return self.screen_order.index(screen_id)
        except ValueError:
            return 0


def _theme_tokens(root: _El) -> dict[str, dict[str, Any]]:
    tokens: dict[str, dict[str, Any]] = {"color": {}, "font": {}, "radius": {}, "space": {}}
    for el in root.children:
        if el.tag != "theme":
            continue
        for child in el.children:
            name = child.attrs.get("name")
            if not name:
                continue
            if child.tag in tokens:
                tokens[child.tag][name] = dict(child.attrs)
    return tokens


def _space_value(tokens: dict[str, dict[str, Any]], raw: Any, default: int = 0) -> int:
    if raw is None:
        return default
    text = str(raw).strip()
    if text in tokens.get("space", {}):
        try:
            return int(tokens["space"][text].get("value", default))
        except (TypeError, ValueError):
            return default
    try:
        return int(text)
    except ValueError:
        return default


def _widget_name(el: _El, index: int) -> tuple[str, str]:
    widget_id = el.attrs.get("id", "")
    if widget_id:
        return widget_id, widget_id
    return f"{el.tag}_{index}", ""


def _build_model(root: _El, path: Path, raw: str, rel_path: str) -> UiModel:
    if root.tag != "ui":
        raise LiveError(
            "LIVE_COMPILE",
            f"markup root must be <ui>, got <{root.tag}>",
            "design/app.ui.xml must have a <ui> root",
            details=[_diag("error", "UI002", rel_path, root.line, root.column, "",
                          f"unknown root element <{root.tag}>", "use <ui version='1' ...>")],
        )

    model = UiModel(path=path, rel_path=rel_path, raw=raw, sha256=sha256_text(raw))
    model.name = root.attrs.get("name", "")
    try:
        model.width = int(root.attrs.get("width", 480))
        model.height = int(root.attrs.get("height", 480))
    except ValueError:
        pass
    model.color_depth = int(root.attrs.get("color-depth", 16) or 16)
    model.language = root.attrs.get("language", "en")
    model.tokens = _theme_tokens(root)

    # contract elements
    for section in root.children:
        if section.tag == "subjects":
            for el in section.children:
                if el.tag != "subject":
                    continue
                name = el.attrs.get("name", "")
                if not name:
                    continue
                model.subjects[name] = {
                    "name": name,
                    "type": el.attrs.get("type", "int"),
                    "init": parse_scalar(el.attrs.get("init", "0")),
                    "min": parse_scalar(el.attrs["min"]) if "min" in el.attrs else None,
                    "max": parse_scalar(el.attrs["max"]) if "max" in el.attrs else None,
                    "unit": el.attrs.get("unit", ""),
                }
        elif section.tag == "commands":
            for el in section.children:
                if el.tag == "command" and el.attrs.get("name"):
                    model.commands.append(el.attrs["name"])
        elif section.tag == "events":
            for el in section.children:
                if el.tag == "event" and el.attrs.get("name"):
                    model.events.append(el.attrs["name"])

    # screens / widget tree
    node_counter = 0
    screen_elements: list[_El] = []
    for section in root.children:
        if section.tag == "screens":
            screen_elements.extend(el for el in section.children if el.tag == "screen")
    for screen_el in screen_elements:
        screen_id = screen_el.attrs.get("id", "")
        if not screen_id:
            continue
        screen = ScreenModel(id=screen_id, root=f"{screen_id}_root", line=screen_el.line,
                             column=screen_el.column)
        model.screens[screen_id] = screen
        model.screen_order.append(screen_id)
        if len(screen_el.children) != 1:
            model.diagnostics.append(
                _diag("error", "UI009", rel_path, screen_el.line, screen_el.column,
                      f"/screens/{screen_id}", "a <screen> must have exactly one child element",
                      "wrap the screen content in one <col>/<row>/<abs> container")
            )
        root_widget = WidgetNode(
            name=screen.root, tag="obj", attrs={"_layout": "abs", "_rect": [0, 0, model.width, model.height]},
            parent=None, children=[], screen=screen_id, line=screen_el.line,
            column=screen_el.column, node=node_counter, synthetic=True,
        )
        node_counter += 1
        model.widgets[screen.root] = root_widget
        screen.widgets.append(screen.root)
        for child in screen_el.children:
            name = _register_widget(child, screen, model, root_widget.name, node_counter)
            if name is not None:
                root_widget.children.append(name)
                screen.child_names.append(name)
        model.widgets[screen.root] = root_widget

    # rules
    for section in root.children:
        if section.tag != "rules":
            continue
        for rule_el in section.children:
            if rule_el.tag != "rule":
                continue
            on = rule_el.attrs.get("on", "")
            actions = []
            for set_el in rule_el.children:
                if set_el.tag != "set":
                    continue
                action: dict[str, Any] = {
                    "target": set_el.attrs.get("target", ""),
                    "op": set_el.attrs.get("op", "set"),
                }
                if "value" in set_el.attrs:
                    action["value"] = parse_scalar(set_el.attrs["value"])
                if "value-from" in set_el.attrs:
                    action["value_from"] = set_el.attrs["value-from"]
                actions.append(action)
            model.rules.setdefault(on, []).extend(actions)

    # nav
    for section in root.children:
        if section.tag != "nav":
            continue
        for go_el in section.children:
            if go_el.tag == "go" and go_el.attrs.get("cmd"):
                model.nav[go_el.attrs["cmd"]] = go_el.attrs.get("screen", "")

    # scenarios
    for section in root.children:
        if section.tag != "scenarios":
            continue
        for scenario_el in section.children:
            if scenario_el.tag != "scenario":
                continue
            name = scenario_el.attrs.get("name", "")
            if name:
                model.scenarios[name] = [
                    step for step in (_scenario_step(el, model) for el in scenario_el.children)
                    if step is not None
                ]

    # shots
    for section in root.children:
        if section.tag != "shots":
            continue
        for shot_el in section.children:
            if shot_el.tag != "shot" or not shot_el.attrs.get("name"):
                continue
            model.shots.append({
                "name": shot_el.attrs["name"],
                "screen": shot_el.attrs.get("screen", model.screen_order[0] if model.screen_order else ""),
                "set": parse_set_spec(shot_el.attrs.get("set")),
            })

    model.diagnostics.extend(_compile_checks(model, rel_path))
    return model


def _register_widget(
    el: _El, screen: ScreenModel, model: UiModel, parent_name: str, node_counter: int
) -> str | None:
    index = len(screen.widgets)
    name, widget_id = _widget_name(el, index)
    if name in model.widgets:
        suffix = 2
        candidate = f"{name}_{suffix}"
        while candidate in model.widgets:
            suffix += 1
            candidate = f"{name}_{suffix}"
        name = candidate
    node = WidgetNode(
        name=name,
        tag=el.tag,
        attrs=dict(el.attrs),
        parent=parent_name,
        children=[],
        screen=screen.id,
        line=el.line,
        column=el.column,
        node=node_counter,
        widget_id=widget_id,
    )
    model.widgets[name] = node
    screen.widgets.append(name)
    for child in el.children:
        child_name = _register_widget(child, screen, model, name, node_counter + 1)
        if child_name is not None:
            node.children.append(child_name)
    return name


def _scenario_step(el: _El, model: UiModel) -> dict[str, Any] | None:
    if el.tag == "cmd":
        step: dict[str, Any] = {"cmd": el.attrs.get("name", "")}
        if "arg" in el.attrs:
            step["arg"] = parse_scalar(el.attrs["arg"])
        return step
    if el.tag == "event":
        step = {"event": el.attrs.get("name", "")}
        if "arg" in el.attrs:
            step["arg"] = parse_scalar(el.attrs["arg"])
        return step
    if el.tag == "tap":
        return {"tap": el.attrs.get("widget", "")}
    if el.tag == "set":
        step = {"set": el.attrs.get("widget", "")}
        if "value" in el.attrs:
            step["value"] = parse_scalar(el.attrs["value"])
        return step
    if el.tag == "screen":
        return {"screen": el.attrs.get("screen", "")}
    if el.tag == "expect":
        expect: dict[str, Any] = {}
        for key in ("subject", "screen", "widget"):
            if key in el.attrs:
                expect[key] = el.attrs[key]
        if "value" in el.attrs:
            raw = el.attrs["value"]
            subject = expect.get("subject")
            subject_kind = model.subjects.get(subject or "", {}).get("type", "string")
            expect["value"] = _coerce_subject_value(subject_kind, raw)
        if "text" in el.attrs:
            expect["text"] = el.attrs["text"]
        return {"expect": expect}
    return None


def _compile_checks(model: UiModel, rel_path: str) -> list[dict[str, Any]]:
    """Minimal UIxxx checks so ``spec/apply`` can be atomic and honest.

    The authoritative compiler (workstream A/B) owns the full diagnostic set;
    this covers the vocabulary, id uniqueness and reference integrity needed by
    the console so it never persists obviously broken markup.
    """

    diagnostics: list[dict[str, Any]] = list(model.diagnostics)
    seen_ids: dict[str, WidgetNode] = {}
    font_tokens = set(model.tokens.get("font", {}))
    color_tokens = set(model.tokens.get("color", {}))
    space_tokens = set(model.tokens.get("space", {}))
    radius_tokens = set(model.tokens.get("radius", {}))

    for screen_id in model.screen_order:
        screen = model.screens[screen_id]
        for name in screen.widgets:
            node = model.widgets[name]
            path = f"/screens/{screen_id}/widgets/{name}"
            if node.synthetic:
                continue
            tag = node.tag
            if tag not in ALL_TAGS:
                diagnostics.append(_diag("error", "UI002", rel_path, node.line, node.column,
                                         path, f"unknown element <{tag}>",
                                         "use a documented UI-MARKUP v1 element"))
                continue
            allowed = COMMON_ATTRS | WIDGET_ATTRS.get(tag, set())
            for attr in node.attrs:
                if attr.startswith("_"):
                    continue
                if attr not in allowed:
                    diagnostics.append(_diag("error", "UI003", rel_path, node.line, node.column,
                                             path, f"<{tag}> does not allow attribute {attr!r}",
                                             "see middleware/docs/UI-MARKUP.md §4"))
            if node.widget_id:
                if node.widget_id in seen_ids:
                    diagnostics.append(_diag("error", "UI006", rel_path, node.line, node.column,
                                             path, f"duplicate id {node.widget_id!r}",
                                             "ids must be globally unique"))
                else:
                    seen_ids[node.widget_id] = node
                if not ID_RE.match(node.widget_id):
                    diagnostics.append(_diag("error", "UI005", rel_path, node.line, node.column,
                                             path, f"invalid id {node.widget_id!r}",
                                             "ids look like [a-z][a-z0-9_]*"))
            elif tag in INTERACTIVE_TAGS:
                diagnostics.append(_diag("error", "UI004", rel_path, node.line, node.column,
                                         path, f"<{tag}> requires an id",
                                         "add id=\"...\" so traces/shots can reference it"))
            if tag in CONTAINER_TAGS and "flex" in node.attrs and tag in ("col", "row"):
                diagnostics.append(_diag("warning", "UI009", rel_path, node.line, node.column,
                                         path, f"<{tag}> already implies flex",
                                         "remove the flex attribute"))
            bind = node.attrs.get("bind")
            if bind and bind not in model.subjects:
                diagnostics.append(_diag("error", "UI007", rel_path, node.line, node.column,
                                         path, f"unknown subject {bind!r}",
                                         "declare it under <subjects>"))
            cmd = node.attrs.get("cmd")
            if cmd and cmd not in model.commands:
                diagnostics.append(_diag("error", "UI007", rel_path, node.line, node.column,
                                         path, f"unknown command {cmd!r}",
                                         "declare it under <commands>"))
            event = node.attrs.get("event")
            if event and event not in model.events:
                diagnostics.append(_diag("error", "UI007", rel_path, node.line, node.column,
                                         path, f"unknown event {event!r}",
                                         "declare it under <events>"))
            if tag == "switch" and event and node.attrs.get("bind"):
                if node.attrs.get("prop") not in (None, "checked"):
                    diagnostics.append(_diag("error", "UI011", rel_path, node.line, node.column,
                                             path, "switch bind prop must be 'checked'",
                                             "use prop=\"checked\""))
            font = node.attrs.get("font")
            if font and font_tokens and font not in font_tokens:
                diagnostics.append(_diag("warning", "UI007", rel_path, node.line, node.column,
                                         path, f"unknown font token {font!r}",
                                         "declare it under <theme><font>"))
            for attr, value, known in (
                ("bg", node.attrs.get("bg"), color_tokens),
                ("text-color", node.attrs.get("text-color"), color_tokens),
                ("bg", node.attrs.get("bg"), color_tokens),
                ("radius", node.attrs.get("radius"), radius_tokens),
                ("pad", node.attrs.get("pad"), space_tokens),
                ("gap", node.attrs.get("gap"), space_tokens),
                ("pad-x", node.attrs.get("pad-x"), space_tokens),
                ("pad-y", node.attrs.get("pad-y"), space_tokens),
            ):
                if value is not None and known and str(value) not in known:
                    diagnostics.append(_diag("warning", "UI030", rel_path, node.line, node.column,
                                             path, f"literal {value!r} for {attr}",
                                             "prefer a theme token"))

    # rules / nav
    for on, actions in model.rules.items():
        if not (on.startswith("cmd:") or on.startswith("event:")):
            diagnostics.append(_diag("error", "UI005", rel_path, 1, 1, "/rules",
                                     f"bad rule trigger {on!r}", "use cmd:NAME or event:NAME"))
            continue
        kind, name = on.split(":", 1)
        declared = model.commands if kind == "cmd" else model.events
        if name not in declared:
            diagnostics.append(_diag("error", "UI007", rel_path, 1, 1, "/rules",
                                     f"rule references unknown {kind} {name!r}",
                                     "declare it under the contract sections"))
        for action in actions:
            target = action.get("target", "")
            if target not in model.subjects:
                diagnostics.append(_diag("error", "UI007", rel_path, 1, 1, "/rules",
                                         f"rule writes unknown subject {target!r}",
                                         "declare it under <subjects>"))
            if action.get("op") not in ("set", "add", "toggle", "clamp"):
                diagnostics.append(_diag("error", "UI005", rel_path, 1, 1, "/rules",
                                         f"bad rule op {action.get('op')!r}",
                                         "use set/add/toggle/clamp"))
    for cmd, screen in model.nav.items():
        if cmd not in model.commands:
            diagnostics.append(_diag("error", "UI007", rel_path, 1, 1, "/nav",
                                     f"nav references unknown command {cmd!r}", "declare it"))
        if screen not in model.screens:
            diagnostics.append(_diag("error", "UI007", rel_path, 1, 1, "/nav",
                                     f"nav references unknown screen {screen!r}", "declare it"))

    # scenarios / shots
    declared_widgets = set(model.widgets)
    for scenario_name, steps in model.scenarios.items():
        for step in steps:
            if "cmd" in step and step["cmd"] not in model.commands:
                diagnostics.append(_diag("error", "UI007", rel_path, 1, 1, f"/scenarios/{scenario_name}",
                                         f"scenario references unknown command {step['cmd']!r}", "declare it"))
            if "event" in step and step["event"] not in model.events:
                diagnostics.append(_diag("error", "UI007", rel_path, 1, 1, f"/scenarios/{scenario_name}",
                                         f"scenario references unknown event {step['event']!r}", "declare it"))
            for key in ("tap", "set"):
                if step.get(key) and step[key] not in declared_widgets:
                    diagnostics.append(_diag("error", "UI007", rel_path, 1, 1, f"/scenarios/{scenario_name}",
                                             f"scenario references unknown widget {step[key]!r}", "declare it"))
            expect = step.get("expect") or {}
            if expect.get("screen") and expect["screen"] not in model.screens:
                diagnostics.append(_diag("error", "UI007", rel_path, 1, 1, f"/scenarios/{scenario_name}",
                                         f"scenario expects unknown screen {expect['screen']!r}", "declare it"))
            if expect.get("subject") and expect["subject"] not in model.subjects:
                diagnostics.append(_diag("error", "UI007", rel_path, 1, 1, f"/scenarios/{scenario_name}",
                                         f"scenario expects unknown subject {expect['subject']!r}", "declare it"))
    for shot in model.shots:
        if shot.get("screen") and shot["screen"] not in model.screens:
            diagnostics.append(_diag("error", "UI007", rel_path, 1, 1, "/shots",
                                     f"shot references unknown screen {shot['screen']!r}", "declare it"))
    diagnostics.sort(key=lambda d: (d["line"], d["column"], d["code"]))
    return diagnostics


def compile_markup(text: str, path: Path, rel_path: str | None = None) -> UiModel:
    rel = rel_path or path.name
    root = _parse_xml(text, rel)
    model = _build_model(root, path, text, rel)
    return model


def errors_only(diagnostics: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [d for d in diagnostics if d.get("severity") == "error"]


# --------------------------------------------------------------------------
# spec/apply — structured, atomic markup edits
# --------------------------------------------------------------------------

def _et_find(root: ET.Element, node_id: str) -> ET.Element | None:
    for el in root.iter():
        if isinstance(el.tag, str) and el.get("id") == node_id:
            return el
    return None


def _et_parent_map(root: ET.Element) -> dict[ET.Element, ET.Element]:
    return {child: parent for parent in root.iter() for child in list(parent)}


def _resolve_target(root: ET.Element, node_id: str, model: UiModel | None = None) -> ET.Element:
    if not node_id:
        raise LiveError("LIVE_BAD_REQUEST", "op is missing 'node'", "pass the widget id to edit")
    el = _et_find(root, node_id)
    if el is not None:
        return el
    if model is not None and node_id.endswith("_root"):
        screen_id = node_id[: -len("_root")]
        if screen_id in model.screens:
            found = _et_find(root, screen_id)
            if found is not None:
                return found
    raise LiveError(
        "LIVE_BAD_REQUEST",
        f"unknown node id {node_id!r}",
        "GET /api/tree to list widget names",
        details={"node": node_id},
    )


def apply_spec_ops(
    raw: str, ops: list[dict[str, Any]], model: UiModel
) -> tuple[str, UiModel]:
    """Apply v1 structured ops; returns new text + compiled model.

    Raises ``LIVE_BAD_REQUEST`` for malformed ops and ``LIVE_COMPILE`` with
    ``details.diagnostics[]`` when the result would not compile (the caller
    keeps the old markup untouched).
    """

    if not isinstance(ops, list) or not ops:
        raise LiveError("LIVE_BAD_REQUEST", "ops must be a non-empty list", "see LIVE-API.md §3 /api/spec/apply")
    xml_parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    try:
        root = ET.fromstring(raw, parser=xml_parser)
    except ET.ParseError as exc:
        raise LiveError("LIVE_COMPILE", f"markup XML error: {exc}", "fix the markup before applying ops",
                        details=[_diag("error", "UI001", model.rel_path, 1, 1, "", str(exc),
                                       "check XML syntax")]) from None

    for index, op in enumerate(ops):
        if not isinstance(op, dict):
            raise LiveError("LIVE_BAD_REQUEST", f"op[{index}] must be an object")
        kind = op.get("op")
        node_id = str(op.get("node", ""))
        el = _resolve_target(root, node_id, model) if kind in {
            "set-attr", "remove-attr", "set-style", "remove-node", "move-node",
            "set-bind", "set-event", "add-node",
        } else None
        if kind == "set-attr":
            assert el is not None
            name = op.get("name")
            if not name:
                raise LiveError("LIVE_BAD_REQUEST", f"op[{index}] set-attr requires 'name'")
            el.set(str(name), str(op.get("value", "")))
        elif kind == "remove-attr":
            assert el is not None
            name = op.get("name")
            if not name or str(name) not in el.attrib:
                raise LiveError("LIVE_BAD_REQUEST", f"op[{index}] remove-attr: {name!r} not present")
            del el.attrib[str(name)]
        elif kind == "set-style":
            assert el is not None
            name = str(op.get("name", ""))
            if name not in STYLE_ATTRS:
                raise LiveError(
                    "LIVE_COMPILE", f"op[{index}] unknown style property {name!r}",
                    "see UI-MARKUP.md §4.8 for the style property list",
                    details=[_diag("error", "UI003", model.rel_path, 1, 1, "", f"unknown style {name!r}",
                                   "use a documented style key")],
                )
            el.set(name, str(op.get("value", "")))
        elif kind == "add-node":
            parent_id = op.get("node") or op.get("parent")
            parent = _resolve_target(root, str(parent_id or ""), model)
            tag = str(op.get("element") or op.get("tag") or "")
            if tag not in ALL_TAGS:
                raise LiveError("LIVE_BAD_REQUEST", f"op[{index}] add-node: unknown element {tag!r}")
            child = ET.SubElement(parent, tag)
            for key, value in (op.get("attrs") or {}).items():
                child.set(str(key), str(value))
        elif kind == "remove-node":
            assert el is not None
            parents = _et_parent_map(root)
            parent = parents.get(el)
            if parent is None:
                raise LiveError("LIVE_BAD_REQUEST", f"op[{index}] cannot remove the root element")
            parent.remove(el)
        elif kind == "move-node":
            assert el is not None
            parents = _et_parent_map(root)
            old_parent = parents.get(el)
            new_parent = _resolve_target(root, str(op.get("parent", "")), model)
            if old_parent is None:
                raise LiveError("LIVE_BAD_REQUEST", f"op[{index}] cannot move the root element")
            old_parent.remove(el)
            index = op.get("index")
            if isinstance(index, int) and 0 <= index <= len(new_parent):
                new_parent.insert(index, el)
            else:
                new_parent.append(el)
        elif kind == "set-bind":
            assert el is not None
            subject = op.get("subject") or op.get("bind")
            prop = op.get("prop")
            if not subject or not prop:
                raise LiveError("LIVE_BAD_REQUEST", f"op[{index}] set-bind requires subject and prop")
            el.set("bind", str(subject))
            el.set("prop", str(prop))
            if op.get("fmt"):
                el.set("fmt", str(op["fmt"]))
            else:
                el.attrib.pop("fmt", None)
        elif kind == "set-event":
            assert el is not None
            has_cmd = "cmd" in op
            has_event = "event" in op
            if has_cmd == has_event:
                raise LiveError("LIVE_BAD_REQUEST", f"op[{index}] set-event requires exactly one of cmd/event")
            if has_cmd:
                el.set("cmd", str(op["cmd"]))
                el.attrib.pop("event", None)
            else:
                el.set("event", str(op["event"]))
                el.attrib.pop("cmd", None)
            if op.get("on"):
                el.set("on", str(op["on"]))
        else:
            raise LiveError(
                "LIVE_BAD_REQUEST",
                f"op[{index}] unknown op {kind!r}",
                "v1 ops: set-attr remove-attr set-style add-node remove-node move-node set-bind set-event",
            )

    ET.indent(root, space="  ")
    new_text = ET.tostring(root, encoding="unicode")
    if not new_text.endswith("\n"):
        new_text += "\n"
    new_model = compile_markup(new_text, model.path, model.rel_path)
    problems = errors_only(new_model.diagnostics)
    if problems:
        raise LiveError(
            "LIVE_COMPILE",
            "markup edit does not compile",
            "fix the diagnostics and retry; the markup was left untouched",
            details=problems,
        )
    return new_text, new_model


# --------------------------------------------------------------------------
# transports
# --------------------------------------------------------------------------


class Transport:
    """Minimal transport interface; D's real sim plugs in here."""

    def state(self) -> dict[str, Any]:  # pragma: no cover - interface
        raise NotImplementedError

    def tree(self) -> dict[str, Any]:  # pragma: no cover - interface
        raise NotImplementedError

    def perf(self) -> dict[str, Any]:  # pragma: no cover - interface
        raise NotImplementedError

    def frame_png(self) -> bytes:  # pragma: no cover - interface
        raise NotImplementedError

    def send(self, kind: str, name: str, value: Any) -> dict[str, Any]:  # pragma: no cover
        raise NotImplementedError

    def sim_info(self) -> dict[str, Any]:
        return {"running": True, "pid": 0, "fps": 60.0}

    def take_effects(self) -> list[dict[str, Any]]:
        return []

    def load_model(self, model: UiModel) -> None:  # pragma: no cover - optional
        raise NotImplementedError

    def close(self) -> None:  # pragma: no cover - optional
        pass


class StubTransport(Transport):
    """In-process, sim-less transport that executes UI-MARKUP rules.

    This is *not* a pixel-accurate LVGL simulator — it is a deterministic
    contract implementation used for tests and for ``--sim stub`` development
    before workstream D's real loader lands.  It understands subjects, rules,
    nav, two-way bindings, tree synthesis and still-PNG frames.
    """

    def __init__(self, model: UiModel) -> None:
        self.model = model
        self.screen_index = 0
        self.subjects: dict[str, Any] = {}
        self.widget_values: dict[str, Any] = {}
        self.seq = 0
        self.closed = False
        self.effects: list[dict[str, Any]] = []
        self._frame_cache: dict[tuple[int, int], bytes] = {}
        self.load_model(model)

    # -- model / state ---------------------------------------------------
    def load_model(self, model: UiModel) -> None:
        old: dict[str, Any] | None = None
        if getattr(self, "model", None) is not None and getattr(self, "subjects", None):
            old = dict(self.subjects)
        self.model = model
        fresh: dict[str, Any] = {}
        for name, desc in model.subjects.items():
            kind = desc.get("type", "int")
            init = desc.get("init", 0)
            fresh[name] = _coerce_subject_value(kind, init)
            if old is not None and name in old:
                fresh[name] = _coerce_subject_value(kind, old[name])
        self.subjects = fresh
        self.screen_index = min(self.screen_index, max(0, len(model.screen_order) - 1))
        self.effects = []
        self._frame_cache.clear()

    def screen_id(self) -> str:
        if not self.model.screen_order:
            return ""
        index = max(0, min(self.screen_index, len(self.model.screen_order) - 1))
        return self.model.screen_order[index]

    def state(self) -> dict[str, Any]:
        return {
            "screen": self.screen_id(),
            "screen_index": self.screen_index,
            "subjects": dict(self.subjects),
            "seq": self.seq,
        }

    # -- action handling -------------------------------------------------
    def _subject_kind(self, name: str) -> str:
        return self.model.subjects.get(name, {}).get("type", "string")

    def _set_subject(self, name: str, value: Any) -> None:
        if name not in self.model.subjects:
            return
        desc = self.model.subjects[name]
        value = _coerce_subject_value(desc.get("type", "int"), value)
        if desc.get("min") is not None:
            try:
                value = max(desc["min"], value)
            except TypeError:
                pass
        if desc.get("max") is not None:
            try:
                value = min(desc["max"], value)
            except TypeError:
                pass
        self.subjects[name] = value

    def _apply_rules(self, trigger: str, arg: Any) -> None:
        for action in self.model.rules.get(trigger, []):
            target = action.get("target", "")
            op = action.get("op", "set")
            current = self.subjects.get(target)
            if op == "set":
                value = action.get("value")
                if "value_from" in action:
                    value = arg if action["value_from"] == "arg" else current
                self._set_subject(target, value)
            elif op == "add":
                value = action.get("value", 0)
                if "value_from" in action and action["value_from"] == "arg":
                    value = arg
                try:
                    self._set_subject(target, current + value)
                except TypeError:
                    pass
            elif op == "toggle":
                self._set_subject(target, not bool(current))
            elif op == "clamp":
                self._set_subject(target, current)

    def _emit(self, kind: str, name: str, value: Any) -> None:
        self.effects.append({"kind": kind, "name": name, "value": value})

    def _widget(self, name: str) -> WidgetNode | None:
        return self.model.widgets.get(name)

    def _fire_widget(self, widget: WidgetNode, value: Any) -> None:
        """Two-way binding: write the bound subject first, then emit the event."""
        bind = widget.attrs.get("bind")
        prop = widget.attrs.get("prop")
        if bind and prop == "value":
            self._set_subject(bind, value)
        if bind and prop == "checked":
            self._set_subject(bind, value)
        if widget.attrs.get("cmd"):
            self._apply_rules("cmd:" + str(widget.attrs["cmd"]), value)
            self._emit("cmd", str(widget.attrs["cmd"]), value)
        event = widget.attrs.get("event")
        if event:
            arg = value
            if widget.attrs.get("prop") == "checked":
                arg = int(bool(self.subjects.get(str(widget.attrs.get("bind")), value))) \
                    if widget.attrs.get("bind") else int(bool(value))
            self._apply_rules("event:" + str(event), arg)
            self._emit("event", str(event), arg)

    def send(self, kind: str, name: str, value: Any) -> dict[str, Any]:
        if self.closed:
            raise LiveError("LIVE_SIM", "sim-less transport is closed", "restart the live session")
        self.effects = []
        self.seq += 1
        if kind == "cmd":
            self._apply_rules("cmd:" + name, value)
            nav = self.model.nav.get(name)
            if nav and nav in self.model.screens:
                self.screen_index = self.model.screen_order.index(nav)
        elif kind == "event":
            self._apply_rules("event:" + name, value)
        elif kind == "tap":
            widget = self._widget(name)
            if widget is None:
                raise LiveError("LIVE_SIM", f"unknown widget {name!r}", "GET /api/tree for names")
            if widget.attrs.get("prop") == "checked" and widget.attrs.get("bind"):
                new_value = not bool(self.subjects.get(str(widget.attrs["bind"])))
                self._fire_widget(widget, new_value)
            else:
                self._fire_widget(widget, int(value or 0))
        elif kind == "set":
            widget = self._widget(name)
            if widget is None:
                raise LiveError("LIVE_SIM", f"unknown widget {name!r}", "GET /api/tree for names")
            self._fire_widget(widget, value)
        elif kind == "state":
            self._set_subject(name, value)
        elif kind == "screen":
            screen = str(name)
            if screen not in self.model.screens:
                raise LiveError("LIVE_SIM", f"unknown screen {screen!r}",
                                "GET /api/tree for screens")
            self.screen_index = self.model.screen_order.index(screen)
        return self.state()

    def take_effects(self) -> list[dict[str, Any]]:
        effects, self.effects = self.effects, []
        return effects

    # -- read-only views -------------------------------------------------
    def _space(self, raw: Any, default: int = 0) -> int:
        return _space_value(self.model.tokens, raw, default)

    def _layout(self, node: WidgetNode, rect: list[int]) -> None:
        node.attrs["_rect"] = list(rect)
        children = [self.model.widgets[name] for name in node.children if name in self.model.widgets]
        if not children:
            return
        pad = self._space(node.attrs.get("pad"), 0)
        gap = self._space(node.attrs.get("gap"), 0)
        if node.tag == "col":
            x, y = rect[0] + pad, rect[1] + pad
            width = max(1, rect[2] - 2 * pad)
            for child in children:
                height = self._default_height(child)
                self._layout(child, [x, y, width, height])
                y += height + gap
        elif node.tag == "row":
            x, y = rect[0] + pad, rect[1] + pad
            height = max(1, rect[3] - 2 * pad)
            for child in children:
                width = self._default_width(child)
                self._layout(child, [x, y, width, height])
                x += width + gap
        elif node.tag == "abs":
            for child in children:
                try:
                    child_rect = [
                        rect[0] + int(child.attrs.get("x", 0)),
                        rect[1] + int(child.attrs.get("y", 0)),
                        int(child.attrs.get("w", rect[2])),
                        int(child.attrs.get("h", rect[3])),
                    ]
                except (TypeError, ValueError):
                    child_rect = list(rect)
                self._layout(child, child_rect)
        else:
            for child in children:
                self._layout(child, list(rect))

    def _explicit_size(self, node: WidgetNode) -> tuple[int | None, int | None]:
        raw = node.attrs.get("size")
        if raw:
            parts = str(raw).replace(",", " ").split()
            try:
                width = int(parts[0]) if parts else None
                height = int(parts[1]) if len(parts) > 1 else None
                return width, height
            except ValueError:
                pass
        if node.tag == "abs":
            try:
                return int(node.attrs.get("w", 0)) or None, int(node.attrs.get("h", 0)) or None
            except (TypeError, ValueError):
                pass
        return None, None

    def _default_height(self, node: WidgetNode) -> int:
        width, height = self._explicit_size(node)
        if height:
            return height
        if node.tag in ("row", "col", "obj"):
            return 40
        if node.tag in ("button",):
            return 40
        if node.tag in ("slider", "arc", "bar", "switch", "checkbox", "dropdown", "roller"):
            return 24
        return 24

    def _default_width(self, node: WidgetNode) -> int:
        width, height = self._explicit_size(node)
        if width:
            return width
        if node.tag == "button":
            return 64
        if node.tag in ("slider", "arc", "bar", "dropdown", "roller"):
            return 96
        if node.tag in ("switch", "checkbox"):
            return 48
        text = str(node.attrs.get("text", "") or "")
        return max(24, 8 * len(text) + 16)

    def tree(self) -> dict[str, Any]:
        screens = []
        for screen_id in self.model.screen_order:
            screen = self.model.screens[screen_id]
            root = self.model.widgets[screen.root]
            self._layout(root, [0, 0, self.model.width, self.model.height])
            widgets = []
            for name in screen.widgets:
                if name == screen.root:
                    continue
                node = self.model.widgets[name]
                rect = node.attrs.get("_rect") or [0, 0, 0, 0]
                entry: dict[str, Any] = {
                    "name": name,
                    "type": node.tag,
                    "parent": node.parent or screen.root,
                    "children": list(node.children),
                    "rect": [int(v) for v in rect],
                    "node": node.node,
                }
                if node.attrs.get("text") is not None:
                    entry["text"] = str(node.attrs.get("text"))
                if node.attrs.get("bind"):
                    entry["bind"] = str(node.attrs.get("bind"))
                if node.attrs.get("prop"):
                    entry["prop"] = str(node.attrs.get("prop"))
                widgets.append(entry)
            screens.append({"id": screen_id, "root": screen.root, "widgets": widgets})
        return {"ok": True, "screens": screens}

    def perf(self) -> dict[str, Any]:
        return {
            "ok": True,
            "heap_used": 19128,
            "heap_free": 8363208,
            "frame_p50_us": 900,
            "frame_p95_us": 1400,
            "fps": 60.0,
        }

    def frame_png(self) -> bytes:
        key = (self.screen_index, self.model.width, self.model.height)
        if key not in self._frame_cache:
            palettes = [(15, 20, 24), (24, 15, 30), (12, 24, 22), (28, 22, 12)]
            self._frame_cache[key] = solid_png(
                self.model.width, self.model.height, palettes[self.screen_index % len(palettes)]
            )
        return self._frame_cache[key]

    def sim_info(self) -> dict[str, Any]:
        return {"running": not self.closed, "pid": 0, "fps": 60.0}

    def close(self) -> None:
        self.closed = True


class DevPanelTransport(Transport):
    """Adapter over the existing ``build/sim_sdl`` pipe client (devpanel).

    Workstream D's real loader/sim can either reuse this adapter or implement
    the same small interface.  ``rebuild_hook`` is called by ``reload_model`` so
    a project-specific compile/build step can run before the sim restarts.
    """

    def __init__(
        self,
        project: Path,
        model: UiModel,
        *,
        sim_path: Path | None = None,
        rebuild_hook: Callable[[], None] | None = None,
    ) -> None:
        self.project = Path(project).resolve()
        self.model = model
        self.rebuild_hook = rebuild_hook
        self.sim_path = Path(sim_path) if sim_path else self.project / "build" / "sim_sdl"
        self._client: Any = None
        self._lock = threading.RLock()
        self._frame_path = self.project / ".aiui" / "live" / "frame.png"
        self._seq = 0
        self._last_tree: dict[str, Any] | None = None
        if not self.sim_path.is_file():
            raise LiveError(
                "LIVE_SIM",
                f"simulator not built: {self.sim_path}",
                "run `aiui build` first, or start the live server with --sim stub",
            )
        self._ensure_client()

    def _ensure_client(self) -> Any:
        if self._client is None or self._client.proc.poll() is not None:
            from middleware.tooling.devpanel.client import SimClient

            self._client = SimClient(self.sim_path, self.project)
            self._client.tick(30)
        return self._client

    # -- adapters --------------------------------------------------------
    def screen_id(self) -> str:
        raw = self.state()
        return str(raw.get("screen", ""))

    def state(self) -> dict[str, Any]:
        with self._lock:
            client = self._ensure_client()
            try:
                raw = client.state()
            except Exception as exc:  # noqa: BLE001
                raise LiveError("LIVE_SIM", f"simulator state failed: {exc}", "check the simulator process") from None
            screen_index = int(raw.get("SCREEN", 0) or 0)
            subjects = {k: v for k, v in raw.items() if k != "SCREEN"}
            screen = ""
            if 0 <= screen_index < len(self.model.screen_order):
                screen = self.model.screen_order[screen_index]
            self._seq += 1
            return {"screen": screen, "screen_index": screen_index,
                    "subjects": subjects, "seq": self._seq}

    def tree(self) -> dict[str, Any]:
        with self._lock:
            client = self._ensure_client()
            try:
                raw = client.tree()
            except Exception as exc:  # noqa: BLE001
                raise LiveError("LIVE_SIM", f"simulator tree failed: {exc}", "check the simulator process") from None
            state = self.state()
            widgets: list[dict[str, Any]] = []
            root_name = str(raw.get("name", ""))

            def walk(node: dict[str, Any], parent: str, index: list[int]) -> None:
                index[0] += 1
                name = str(node.get("name") or f"{node.get('type', 'obj')}_{index[0]}")
                rect = [int(node.get(k, 0)) for k in ("x", "y", "w", "h")]
                widgets.append({
                    "name": name,
                    "type": str(node.get("type", "obj")),
                    "parent": parent,
                    "children": [],
                    "rect": rect,
                    "node": index[0],
                })
                for child in node.get("children") or []:
                    walk(child, name, index)
                if node.get("text") is not None:
                    widgets[-1]["text"] = str(node.get("text"))
                if node.get("value") is not None:
                    widgets[-1]["value"] = node.get("value")

            index = [0]
            for child in raw.get("children") or []:
                walk(child, root_name, index)
            payload = {"ok": True, "screens": [{"id": state["screen"], "root": root_name,
                                               "widgets": widgets}]}
            self._last_tree = payload
            return payload

    def perf(self) -> dict[str, Any]:
        with self._lock:
            client = self._ensure_client()
            try:
                raw = client.perf()
            except Exception as exc:  # noqa: BLE001
                raise LiveError("LIVE_SIM", f"simulator perf failed: {exc}", "check the simulator process") from None
        return {
            "ok": True,
            "heap_used": raw.get("heap_used", 0),
            "heap_free": raw.get("heap_free", 0),
            "frame_p50_us": raw.get("frame_p50_us", 0),
            "frame_p95_us": raw.get("frame_p95_us", 0),
            "fps": float(raw.get("fps", 0.0)),
        }

    def frame_png(self) -> bytes:
        with self._lock:
            client = self._ensure_client()
            target = self._frame_path
            try:
                client.snap(target)
            except Exception as exc:  # noqa: BLE001
                raise LiveError("LIVE_SCREENSHOT", f"simulator SNAP failed: {exc}",
                                "check the simulator process") from None
            if not target.is_file():
                raise LiveError("LIVE_SCREENSHOT", "simulator did not write the frame", "check SNAP support")
            return target.read_bytes()

    def send(self, kind: str, name: str, value: Any) -> dict[str, Any]:
        with self._lock:
            client = self._ensure_client()
            try:
                if kind == "cmd":
                    client.cmd(name, int(value or 0))
                elif kind == "event":
                    client.event(name, int(value or 0))
                elif kind == "tap":
                    client.tap(name)
                elif kind == "set":
                    client.set_widget(name, int(value or 0))
                elif kind == "state":
                    client.set_state(name, value)
                elif kind == "screen":
                    client.force_screen(name)
                else:
                    raise LiveError("LIVE_BAD_REQUEST", f"unknown send kind {kind!r}")
                client.tick(16)
            except LiveError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise LiveError("LIVE_SIM", f"simulator send failed: {exc}",
                                "check the simulator process") from None
        return self.state()

    def sim_info(self) -> dict[str, Any]:
        client = self._client
        running = bool(client is not None and client.proc.poll() is None)
        pid = int(client.proc.pid) if client is not None and client.proc.pid else 0
        fps = 0.0
        try:
            fps = float(self.perf().get("fps", 0.0))
        except LiveError:
            pass
        return {"running": running, "pid": pid, "fps": fps}

    def load_model(self, model: UiModel) -> None:
        self.reload_model(model)

    def reload_model(self, model: UiModel) -> None:
        self.model = model
        with self._lock:
            if self.rebuild_hook is not None:
                try:
                    self.rebuild_hook()
                except Exception as exc:  # noqa: BLE001
                    raise LiveError("LIVE_RELOAD", f"rebuild failed: {exc}",
                                    "fix the build and retry") from None
            if self._client is not None:
                try:
                    self._client.close()
                except Exception:  # noqa: BLE001
                    pass
                self._client = None
            self._ensure_client()

    def close(self) -> None:
        with self._lock:
            if self._client is not None:
                try:
                    self._client.close()
                except Exception:  # noqa: BLE001
                    pass
                self._client = None


def build_transport(
    project: Path, model: UiModel, sim: str = "auto", *, sim_path: Path | None = None
) -> Transport:
    if sim == "stub":
        return StubTransport(model)
    if sim in ("auto", "real"):
        candidate = Path(sim_path) if sim_path else Path(project) / "build" / "sim_sdl"
        if candidate.is_file():
            return DevPanelTransport(Path(project), model, sim_path=candidate)
        if sim == "real":
            raise LiveError("LIVE_SIM", f"simulator not built: {candidate}",
                            "run `aiui build` or use --sim stub")
    return StubTransport(model)


# --------------------------------------------------------------------------
# receipt helper (I's receipt module can replace this via receipt_backend=)
# --------------------------------------------------------------------------


class ReceiptBackend:
    """Small receipt writer/validator for ``design/approved/receipt.json``.

    Workstream I owns the real receipt module; this class delegates to
    :mod:`aiui.receipt` lazily when it is importable (the normal case), and
    keeps the original self-contained checks as a fallback so the console never
    breaks if the module is absent.  ``LiveSession`` binds its project so
    validation can also check the screenshot/trace evidence files.
    """

    REQUIRED = {
        "schema", "spec_sha256", "ui_bin_sha256", "build_sha256", "markup_version",
        "lvgl_version", "screens", "coverage", "trace", "phrase", "reviewer",
        "channel", "session", "created_at",
    }

    def __init__(self, project: str | Path | None = None) -> None:
        self.project = Path(project).expanduser().resolve() if project is not None else None

    def _delegate(self, project: str | Path | None = None) -> Any:
        try:
            from . import receipt as receipt_mod  # workstream I; lazy to avoid import cycles
        except Exception:  # noqa: BLE001 - the fallback below stays usable standalone
            return None
        return receipt_mod.ReceiptBackend(project=project or self.project)

    def validate(self, receipt: dict[str, Any]) -> list[str]:
        delegate = self._delegate()
        if delegate is not None:
            return delegate.validate(receipt)
        problems: list[str] = []
        if not isinstance(receipt, dict):
            return ["receipt must be an object"]
        if receipt.get("schema") != RECEIPT_SCHEMA:
            problems.append(f"unknown receipt schema {receipt.get('schema')!r}")
        missing = sorted(self.REQUIRED - set(receipt))
        if missing:
            problems.append("missing receipt fields: " + ", ".join(missing))
        for key in ("spec_sha256", "ui_bin_sha256", "build_sha256"):
            value = receipt.get(key)
            if not (isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value)):
                problems.append(f"{key} must be a lowercase sha256 hex string")
        if not str(receipt.get("phrase", "")).strip():
            problems.append("phrase must be non-empty")
        if not str(receipt.get("reviewer", "")).strip():
            problems.append("reviewer must be non-empty")
        if receipt.get("channel") != "live-console":
            problems.append("channel must be 'live-console'")
        screens = receipt.get("screens")
        if not isinstance(screens, list) or not screens:
            problems.append("screens must be a non-empty list")
        else:
            for shot in screens:
                if not isinstance(shot, dict) or not shot.get("reviewed"):
                    problems.append("every screen shot must be reviewed")
                    break
                if not re.fullmatch(r"[0-9a-f]{64}", str(shot.get("shot_sha256", ""))):
                    problems.append("shot_sha256 must be a sha256 hex string")
                    break
        trace = receipt.get("trace")
        if not isinstance(trace, dict) or not str(trace.get("file", "")):
            problems.append("trace.file is required")
        elif not re.fullmatch(r"[0-9a-f]{64}", str(trace.get("sha256", ""))):
            problems.append("trace.sha256 must be a sha256 hex string")
        coverage = receipt.get("coverage")
        if not isinstance(coverage, dict):
            problems.append("coverage is required")
        else:
            for key in ("interactive_widgets", "exercised", "commands", "events", "scenarios"):
                if not isinstance(coverage.get(key), int):
                    problems.append(f"coverage.{key} must be an integer")
        session = receipt.get("session")
        if not isinstance(session, dict) or not str(session.get("id", "")):
            problems.append("session.id is required")
        if not str(receipt.get("created_at", "")).strip():
            problems.append("created_at is required")
        return problems

    def write(self, project: Path, receipt: dict[str, Any]) -> tuple[str, str]:
        delegate = self._delegate(Path(project))
        if delegate is not None:
            return delegate.write(Path(project), receipt)
        target = Path(project) / "design" / "approved" / "receipt.json"
        payload = (json.dumps(receipt, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        atomic_write(target, payload)
        return _project_rel(Path(project), target), sha256_bytes(payload)


# --------------------------------------------------------------------------
# the live session
# --------------------------------------------------------------------------


class LiveSession:
    """One live session: markup model + transport + trace/coverage/receipt state."""

    def __init__(
        self,
        project: str | Path,
        *,
        markup_path: str | Path | None = None,
        transport: Transport | None = None,
        transport_factory: Callable[[UiModel], Transport] | None = None,
        sim: str = "auto",
        sim_path: str | Path | None = None,
        model_loader: Callable[[Path, str], UiModel] | None = None,
        hash_provider: Callable[[Path, UiModel], dict[str, str]] | None = None,
        receipt_backend: ReceiptBackend | None = None,
        allow_remote: bool = False,
        session_id: str | None = None,
        started_at: str | None = None,
        trace_files: list[str | Path] | None = None,
        inspector: Callable[["LiveSession", dict[str, Any], str, list[int]], dict[str, Any]] | None = None,
        spec_patcher: Callable[["LiveSession", Path, list[dict[str, Any]]], dict[str, Any]] | None = None,
    ) -> None:
        self.project = Path(project).expanduser().resolve()
        self.allow_remote = allow_remote
        self.markup_path = Path(markup_path).resolve() if markup_path else self.project / "design" / "app.ui.xml"
        self.model_loader = model_loader
        self.hash_provider = hash_provider
        # Inspector/write-back hooks (workstream F).  ``None`` means "auto":
        # use aiui.inspect when importable, else keep the P0 fallback below.
        self.inspector = inspector
        self.spec_patcher = spec_patcher
        self.receipt_backend = receipt_backend or ReceiptBackend(project=self.project)
        self._transport_factory = transport_factory
        self._sim = sim
        self._sim_path = Path(sim_path) if sim_path else None
        self.lock = threading.RLock()
        self.closed = False
        self.seq = 0
        self.log_entries: list[dict[str, Any]] = []
        self.reload_info: dict[str, Any] = {"last_ms": 0, "ok": True, "count": 0}
        self.recorder: dict[str, Any] | None = None
        self.last_trace: dict[str, Any] | None = None
        self.waivers: list[dict[str, Any]] = []
        self._exercised: dict[str, dict[str, str]] = {}
        self._ran_scenarios: dict[str, str] = {}
        started = started_at or now_iso()
        self.session = {
            "id": session_id or self._make_session_id(started),
            "started_at": started,
            "pid": os.getpid(),
            "nonce": secrets.token_hex(16),
            "approved_at": "",
        }
        self._nonce_used = False
        if not self.markup_path.is_file():
            raise LiveError(
                "LIVE_COMPILE",
                f"markup not found: {self.markup_path}",
                "pass --markup <design/app.ui.xml> or create design/app.ui.xml",
            )
        self.model = self._load_model_from_disk()
        self.hashes = self._compute_hashes()
        self.transport: Transport = transport or self._make_transport(self.model)
        if self.hash_provider is not None:
            # The transport may have *built* the sandbox simulator while being
            # created (D's ``start_server`` builds the real sim in its factory,
            # after this session computed its first hash pass).  Recompute so
            # ``build_sha256`` / ``ui_bin_sha256`` describe the reviewed build
            # instead of the ``build-pending`` placeholder.
            self.hashes = self._compute_hashes()
        self.reload_info = {"last_ms": 0, "ok": True, "count": 0}
        for trace_file in trace_files or []:
            self.load_trace(trace_file)

    # -- construction helpers -------------------------------------------
    @staticmethod
    def _make_session_id(started_at: str) -> str:
        try:
            stamp = datetime.fromisoformat(started_at).strftime("%Y%m%d-%H%M%S")
        except ValueError:
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        return f"live-{stamp}-{secrets.token_hex(2)}"

    def _load_model_from_disk(self) -> UiModel:
        raw = read_text(self.markup_path)
        if self.model_loader is not None:
            model = self.model_loader(self.markup_path, raw)
            if not isinstance(model, UiModel):
                raise LiveError("LIVE_INTERNAL", "model_loader must return a UiModel")
            return model
        rel = _project_rel(self.project, self.markup_path)
        model = compile_markup(raw, self.markup_path, rel)
        problems = errors_only(model.diagnostics)
        if problems:
            raise LiveError(
                "LIVE_COMPILE",
                "markup does not compile",
                "fix the diagnostics below and restart/reload",
                details=problems,
            )
        return model

    def _make_transport(self, model: UiModel) -> Transport:
        if self._transport_factory is not None:
            return self._transport_factory(model)
        return build_transport(self.project, model, self._sim, sim_path=self._sim_path)

    def _compute_hashes(self) -> dict[str, str]:
        if self.hash_provider is not None:
            provided = self.hash_provider(self.project, self.model)
            return {
                "spec_sha256": str(provided.get("spec_sha256") or self.model.sha256),
                "ui_bin_sha256": str(provided.get("ui_bin_sha256") or sha256_bytes(b"ui-bin-pending")),
                "build_sha256": str(provided.get("build_sha256") or sha256_bytes(b"build-pending")),
            }
        spec_sha = sha256_text(self.model.raw)
        ui_bin = sha256_bytes(b"ui-bin-pending")
        for candidate in (
            self.project / ".aiui" / "live" / "ui.bin",
            self.project / "ui" / "ui.bin",
            self.project / "ui.bin",
            self.project / "build" / "ui.bin",
            self.project / "design" / "ui.bin",
        ):
            if candidate.is_file():
                ui_bin = sha256_file(candidate)
                break
        build_sha = sha256_bytes(b"build-pending")
        for candidate in (
            self.project / "build" / "sim_sdl",
            self.project / "build" / "libaiui_view.a",
        ):
            if candidate.is_file():
                build_sha = sha256_file(candidate)
                break
        return {"spec_sha256": spec_sha, "ui_bin_sha256": ui_bin, "build_sha256": build_sha}

    # -- lifecycle -------------------------------------------------------
    def require_open(self) -> None:
        if self.closed:
            raise LiveError(
                "LIVE_NO_SESSION",
                "live session is closed",
                "start a new `aiui live` session",
            )

    def status(self) -> dict[str, Any]:
        self.require_open()
        perf: dict[str, Any] = {}
        try:
            perf = self.transport.perf()
        except LiveError:
            pass
        sim = dict(self.transport.sim_info() or {})
        sim.setdefault("running", not self.closed)
        sim.setdefault("pid", 0)
        sim.setdefault("fps", perf.get("fps", 0.0))
        return {
            "ok": True,
            "session": {
                "id": self.session["id"],
                "started_at": self.session["started_at"],
                "pid": self.session["pid"],
            },
            "project": str(self.project),
            "stage": "live",
            "markup_version": MARKUP_VERSION,
            "lvgl_version": LVGL_VERSION,
            "spec_sha256": self.hashes["spec_sha256"],
            "ui_bin_sha256": self.hashes["ui_bin_sha256"],
            "build_sha256": self.hashes["build_sha256"],
            "reload": dict(self.reload_info),
            "sim": sim,
            "errors": [],
        }

    def close(self, *, save_trace: str | None = None) -> dict[str, Any]:
        with self.lock:
            if self.closed:
                return {"ok": True}
            if save_trace and self.recorder is not None:
                try:
                    self._stop_recording(save_trace)
                except LiveError:
                    pass
            try:
                self.transport.close()
            except Exception:  # noqa: BLE001
                pass
            self.closed = True
            return {"ok": True}

    # -- actions / log / coverage ---------------------------------------
    def _append_log(self, kind: str, name: str, *, arg: Any = None, value: Any = None,
                    synthetic: bool = False) -> dict[str, Any]:
        self.seq += 1
        entry: dict[str, Any] = {
            "seq": self.seq,
            "t": now_iso(),
            "kind": kind,
            "name": name,
        }
        if value is not None:
            entry["value"] = value
        elif arg is not None:
            entry["arg"] = arg
        if synthetic:
            entry["synthetic"] = True
        self.log_entries.append(entry)
        return entry

    def _mark(self, bucket: str, name: str, via: str) -> None:
        self._exercised.setdefault(bucket, {}).setdefault(name, via)

    def _interactive_widgets(self) -> list[WidgetNode]:
        result: list[WidgetNode] = []
        for screen_id in self.model.screen_order:
            screen = self.model.screens[screen_id]
            for name in screen.widgets:
                node = self.model.widgets[name]
                if node.synthetic:
                    continue
                if _is_interactive(node):
                    result.append(node)
        return result

    def _mark_action(self, kind: str, name: str, value: Any, via: str) -> None:
        if kind == "cmd":
            self._mark("commands", name, via)
        elif kind == "event":
            self._mark("events", name, via)
        elif kind in ("tap", "set"):
            self._mark("widgets", name, via)
            # A direct widget interaction also fires the cmd/event wired to the
            # widget.  The stub transport surfaces these through take_effects();
            # the real simulator transport reports only state, so mark them here
            # too (idempotent with effects-based marking; keeps coverage honest
            # for the real data-driven session).
            node = self.model.widgets.get(name)
            if node is not None:
                if node.attrs.get("cmd"):
                    self._mark("commands", str(node.attrs["cmd"]), via)
                if node.attrs.get("event"):
                    self._mark("events", str(node.attrs["event"]), via)
        # firing a command/event also exercises every widget wired to it
        if kind in ("cmd", "event"):
            for node in self._interactive_widgets():
                if node.attrs.get(kind) == name and node.widget_id:
                    self._mark("widgets", node.widget_id, via)

    def _record_step(self, kind: str, name: str, value: Any) -> None:
        if self.recorder is None:
            return
        if kind in ("cmd", "event"):
            step: dict[str, Any] = {kind: name}
            if value not in (None, 0, ""):
                step["arg"] = value
            self.recorder["steps"].append(step)
        elif kind == "state":
            self.recorder["steps"].append({"state": name, "value": value})
        elif kind == "screen":
            self.recorder["steps"].append({"screen": name})
        elif kind in ("tap", "set"):
            step = {kind: name}
            if kind == "set" and value is not None:
                step["value"] = value
            self.recorder["steps"].append(step)

    def send(self, kind: str, name: str, value: Any = 0, *, origin: str = "human") -> dict[str, Any]:
        self.require_open()
        with self.lock:
            kind, name, value = self._validate_send(kind, name, value)
            try:
                transport_state = self.transport.send(kind, name, value)
            except LiveError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise LiveError("LIVE_SIM", f"transport send failed: {exc}",
                                "check the simulator") from None
            via = "scenario" if origin == "scenario" else "trace"
            if kind == "state":
                self._append_log("state", name, value=value, synthetic=True)
            elif kind == "screen":
                self._append_log("screen", str(name))
            else:
                self._append_log(kind, name, arg=value)
            self._mark_action(kind, name, value, via)
            if origin == "human":
                self._record_step(kind, name, value)
            for effect in self.transport.take_effects():
                effect_kind = str(effect.get("kind", ""))
                effect_name = str(effect.get("name", ""))
                if effect_kind not in ("cmd", "event"):
                    continue
                self._append_log(effect_kind, effect_name, arg=effect.get("value"), synthetic=True)
                self._mark_action(effect_kind, effect_name, effect.get("value"), via)
            return {"ok": True, "state": self._state_from(transport_state)}

    def _validate_send(self, kind: Any, name: Any, value: Any) -> tuple[str, str, Any]:
        if not isinstance(kind, str) or kind not in SEND_KINDS:
            raise LiveError(
                "LIVE_BAD_REQUEST",
                f"kind must be one of {', '.join(SEND_KINDS)}",
                "see LIVE-API.md §3 /api/send",
                details={"kind": kind},
            )
        if not isinstance(name, str) or not name:
            raise LiveError("LIVE_BAD_REQUEST", "name must be a non-empty string",
                            "pass the command/event/widget/subject/screen name")
        if kind == "state":
            if not isinstance(value, (bool, int, float, str)):
                raise LiveError("LIVE_BAD_REQUEST", "state value must be a scalar")
        elif kind == "screen":
            value = name
        else:
            try:
                value = int(value or 0)
            except (TypeError, ValueError):
                raise LiveError("LIVE_BAD_REQUEST", f"value must be an integer for {kind}") from None
        return kind, name, value

    def _state_from(self, transport_state: dict[str, Any]) -> dict[str, Any]:
        state = dict(transport_state or {})
        return {
            "screen": state.get("screen", ""),
            "screen_index": int(state.get("screen_index", 0) or 0),
            "subjects": dict(state.get("subjects") or {}),
            "seq": self.seq,
        }

    def state(self) -> dict[str, Any]:
        self.require_open()
        with self.lock:
            transport_state = self.transport.state()
            payload = {"ok": True, **self._state_from(transport_state)}
            return payload

    def tree(self) -> dict[str, Any]:
        self.require_open()
        with self.lock:
            try:
                tree = self.transport.tree()
            except LiveError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise LiveError("LIVE_SIM", f"transport tree failed: {exc}", "check the simulator") from None
            payload = dict(tree or {})
            payload.setdefault("ok", True)
            payload.setdefault("screens", [])
            return payload

    def perf(self) -> dict[str, Any]:
        self.require_open()
        with self.lock:
            perf = dict(self.transport.perf() or {})
            perf.setdefault("ok", True)
            return perf

    def log(self, since: int = 0, limit: int = 200) -> dict[str, Any]:
        self.require_open()
        with self.lock:
            entries = [entry for entry in self.log_entries if int(entry["seq"]) > int(since)]
            if limit > 0:
                entries = entries[-int(limit):]
            return {"ok": True, "entries": entries}

    def frame_png(self, screen: str | None = None, overrides: dict[str, Any] | None = None) -> bytes:
        self.require_open()
        with self.lock:
            if screen:
                self.send("screen", screen, 0, origin="debug")
            for key, value in (overrides or {}).items():
                self.send("state", str(key), value, origin="debug")
            try:
                data = self.transport.frame_png()
            except LiveError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise LiveError("LIVE_SCREENSHOT", f"frame capture failed: {exc}",
                                "check the simulator SNAP support") from None
            png_dimensions(data)  # validates magic + IHDR
            return data

    def widget_value(self, name: str) -> Any:
        node = self.model.widgets.get(name)
        if node is None:
            return None
        state = self.state()["subjects"]
        bind = node.attrs.get("bind")
        if bind and bind in state:
            return state[bind]
        if "value" in node.attrs:
            return parse_scalar(str(node.attrs["value"]))
        if "checked" in node.attrs:
            return parse_scalar(str(node.attrs["checked"]))
        return node.attrs.get("text")

    def widget_text(self, name: str) -> str:
        node = self.model.widgets.get(name)
        if node is None:
            return ""
        state = self.state()["subjects"]
        bind = node.attrs.get("bind")
        if bind and node.attrs.get("prop") == "text" and bind in state:
            fmt = node.attrs.get("fmt")
            if fmt:
                return _parse_fmt(str(fmt), state[bind])
            return str(state[bind])
        if bind and bind in state:
            return str(state[bind])
        return str(node.attrs.get("text", ""))

    # -- replay / scenarios ---------------------------------------------
    def _check_expect(self, expect: dict[str, Any]) -> tuple[bool, Any, str]:
        if not isinstance(expect, dict) or not expect:
            return False, None, "expect must be a non-empty object"
        if "screen" in expect:
            actual = self.state()["screen"]
            ok = values_equal(str(expect["screen"]), str(actual))
            return ok, actual, "screen"
        if "subject" in expect:
            subjects = self.state()["subjects"]
            subject = str(expect["subject"])
            if subject not in subjects:
                return False, None, f"unknown subject {subject!r}"
            actual = subjects[subject]
            return values_equal(expect.get("value"), actual), actual, "subject"
        if "widget" in expect:
            widget = str(expect["widget"])
            if "text" in expect:
                actual = self.widget_text(widget)
                return values_equal(expect["text"], actual), actual, "widget.text"
            actual = self.widget_value(widget)
            return values_equal(expect.get("value"), actual), actual, "widget.value"
        return False, None, "expect needs subject/screen/widget"

    def _apply_step(self, step: dict[str, Any], origin: str) -> None:
        for key in STEP_KEYS:
            if key in step and key != "expect":
                value = step.get("arg", step.get("value", 0))
                if key == "screen":
                    self.send("screen", str(step[key]), 0, origin=origin)
                elif key in ("cmd", "event"):
                    self.send(key, str(step[key]), int(value or 0), origin=origin)
                elif key == "tap":
                    if step.get("screen"):
                        self.send("screen", str(step["screen"]), 0, origin=origin)
                    self.send("tap", str(step[key]), 0, origin=origin)
                elif key == "set":
                    if step.get("screen"):
                        self.send("screen", str(step["screen"]), 0, origin=origin)
                    self.send("set", str(step[key]), value, origin=origin)
                elif key == "state":
                    self.send("state", str(step[key]), step.get("value", 0), origin=origin)
                return
        raise LiveError("LIVE_BAD_REQUEST", f"unknown step {step!r}",
                        "use cmd/event/tap/set/state/screen/expect")

    def run_steps(self, steps: list[dict[str, Any]], *, origin: str = "replay") -> dict[str, Any]:
        if not isinstance(steps, list):
            raise LiveError("LIVE_BAD_REQUEST", "steps must be a list")
        checks = len(steps)
        failures: list[dict[str, Any]] = []
        actions: list[dict[str, Any]] = []
        for index, step in enumerate(steps):
            if not isinstance(step, dict) or not step:
                raise LiveError("LIVE_BAD_REQUEST", f"step[{index}] must be a non-empty object")
            if "expect" in step:
                ok, actual, what = self._check_expect(step["expect"])
                if not ok:
                    failures.append({
                        "index": index,
                        "expect": step["expect"],
                        "actual": actual,
                        "what": what,
                        "message": f"expect {what} failed",
                    })
            else:
                self._apply_step(step, origin)
                actions.append(step)
        return {
            "ok": True,
            "pass": not failures,
            "checks": checks,
            "failures": failures,
            "trace": {"steps": actions, "checks": checks, "failures": len(failures)},
        }

    def replay(self, steps: list[dict[str, Any]]) -> dict[str, Any]:
        self.require_open()
        with self.lock:
            return self.run_steps(steps, origin="replay")

    def scenario_run(self, name: str | None = None, steps: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        self.require_open()
        with self.lock:
            if name:
                if name not in self.model.scenarios:
                    known = ", ".join(sorted(self.model.scenarios)) or "(none)"
                    raise LiveError(
                        "LIVE_SCENARIO",
                        f"unknown scenario {name!r}",
                        f"declared scenarios: {known}",
                        details={"failures": [], "name": name, "known": sorted(self.model.scenarios)},
                    )
                steps = self.model.scenarios[name]
            if steps is None:
                raise LiveError("LIVE_BAD_REQUEST", "scenario/run needs name or steps")
            result = self.run_steps(steps, origin="scenario")
            if name:
                self._ran_scenarios.setdefault(name, "scenario")
                self._mark("scenarios", name, "scenario")
            if not result["pass"]:
                raise LiveError(
                    "LIVE_SCENARIO",
                    f"scenario failed: {len(result['failures'])} check(s)",
                    "inspect details.failures; run `aiui live scenario` after fixing",
                    details={"failures": result["failures"], "checks": result["checks"],
                             "trace": result["trace"]},
                )
            return result

    def scenario_record(self, action: str, save: str | None = None) -> dict[str, Any]:
        self.require_open()
        with self.lock:
            if action == "start":
                if self.recorder is not None:
                    return {"ok": True, "recording": True,
                            "started_at": self.recorder["started_at"], "steps": len(self.recorder["steps"])}
                self.recorder = {"started_at": now_iso(), "steps": []}
                return {"ok": True, "recording": True, "started_at": self.recorder["started_at"]}
            if action == "stop":
                if self.recorder is None:
                    raise LiveError("LIVE_BAD_REQUEST", "no recording in progress",
                                    "POST {\"action\":\"start\"} first")
                path = save or (
                    f"design/traces/live-{datetime.now().strftime('%Y%m%d-%H%M%S')}-"
                    f"{secrets.token_hex(2)}.json"
                )
                return self._stop_recording(path)
            raise LiveError("LIVE_BAD_REQUEST",
                            "action must be 'start' or 'stop'",
                            "see LIVE-API.md §3 /api/scenario/record")

    def _stop_recording(self, save: str) -> dict[str, Any]:
        assert self.recorder is not None
        target = _safe_project_path(self.project, save)
        steps = list(self.recorder["steps"])
        stopped_at = now_iso()
        trace = {
            "schema": TRACE_SCHEMA,
            "session": self.session["id"],
            "spec_sha256": self.hashes["spec_sha256"],
            "started_at": self.recorder["started_at"],
            "stopped_at": stopped_at,
            "steps": steps,
        }
        payload = (json.dumps(trace, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        atomic_write(target, payload)
        rel = _project_rel(self.project, target)
        record = {"file": rel, "sha256": sha256_bytes(payload), "steps": len(steps),
                  "started_at": trace["started_at"], "stopped_at": stopped_at}
        self.last_trace = record
        self.recorder = None
        return {"ok": True, **record}

    # -- screenshots / inspect / coverage -------------------------------
    def screenshot(self, name: str, screen: str | None = None,
                   set_values: dict[str, Any] | None = None,
                   reviewed: bool = True) -> dict[str, Any]:
        self.require_open()
        with self.lock:
            if not isinstance(name, str) or not SHOT_NAME_RE.match(name):
                raise LiveError("LIVE_BAD_REQUEST", "invalid shot name",
                                "use [A-Za-z0-9][A-Za-z0-9_.-]* (e.g. home_idle)")
            if screen:
                self.send("screen", screen, 0, origin="debug")
            for key, value in (set_values or {}).items():
                self.send("state", str(key), value, origin="debug")
            data = self.frame_png()
            width, height = png_dimensions(data)
            target = self.project / "design" / "shots" / f"{name}.png"
            atomic_write(target, data)
            digest = sha256_bytes(data)
            rel = _project_rel(self.project, target)
            index_path = self.project / "design" / "shots" / "index.json"
            index: dict[str, Any] = {}
            if index_path.is_file():
                try:
                    loaded = json.loads(index_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        index = loaded
                except json.JSONDecodeError:
                    index = {}
            shots = list(index.get("shots") or [])
            shots = [shot for shot in shots if shot.get("name") != name]
            shots.append({
                "name": name,
                "screen": screen or self.state()["screen"],
                "set": dict(set_values or {}),
                "file": target.name,
                "sha256": digest,
                "width": width,
                "height": height,
                "bytes": len(data),
                "reviewed": bool(reviewed),
                "created_at": now_iso(),
            })
            index.update({
                "spec_sha256": self.hashes["spec_sha256"],
                "ui_bin_sha256": self.hashes["ui_bin_sha256"],
                "build_sha256": self.hashes["build_sha256"],
                "width": self.model.width,
                "height": self.model.height,
                "shots": shots,
            })
            write_json(index_path, index)
            return {"ok": True, "file": rel, "sha256": digest,
                    "width": width, "height": height}

    def inspect(self, x: Any, y: Any) -> dict[str, Any]:
        self.require_open()
        try:
            px, py = int(x), int(y)
        except (TypeError, ValueError):
            raise LiveError("LIVE_BAD_REQUEST", "x and y must be integers") from None
        with self.lock:
            tree = self.tree()
            state = self.state()
            current = state["screen"]
            screens = sorted(tree.get("screens") or [],
                             key=lambda scr: 0 if scr.get("id") == current else 1)
            for screen in screens:
                widgets = list(screen.get("widgets") or [])
                for widget in reversed(widgets):
                    rect = widget.get("rect") or [0, 0, 0, 0]
                    if len(rect) != 4:
                        continue
                    if rect[0] <= px < rect[0] + rect[2] and rect[1] <= py < rect[1] + rect[3]:
                        return self._inspect_hit(widget, str(screen.get("id", "")), list(rect))
        raise LiveError(
            "LIVE_BAD_REQUEST",
            f"no widget at ({px}, {py})",
            "GET /api/tree and click inside a widget rect",
            details={"x": px, "y": py},
        )

    def _inspect_hit(self, widget: dict[str, Any], screen_id: str,
                     rect: list[int]) -> dict[str, Any]:
        provider = self.inspector if self.inspector is not None else default_inspector()
        if provider is not None:
            try:
                return provider(self, widget, screen_id, rect)
            except LiveError as exc:
                # Unknown fallback-only names keep the P0 behaviour; real
                # compile/session errors still surface.
                if exc.code != "LIVE_BAD_REQUEST":
                    raise
            except Exception:  # noqa: BLE001 - never break inspect on a provider bug
                pass
        name = str(widget.get("name", ""))
        node = self.model.widgets.get(name)
        style_keys = STYLE_ATTRS
        props: dict[str, Any] = {}
        style: dict[str, Any] = {}
        bind: dict[str, Any] | None = None
        events: list[dict[str, Any]] = []
        source = {"file": self.model.rel_path, "line": 0, "column": 0}
        if node is not None:
            for key, value in node.attrs.items():
                if key.startswith("_") or key in {"id", "bind", "prop", "fmt", "cmd", "event", "on"}:
                    continue
                if key in style_keys:
                    style[key] = value
                else:
                    props[key] = value
            if node.attrs.get("bind"):
                bind = {"subject": node.attrs.get("bind"), "prop": node.attrs.get("prop")}
                if node.attrs.get("fmt"):
                    bind["fmt"] = node.attrs.get("fmt")
            if node.attrs.get("cmd"):
                events.append({"on": node.attrs.get("on", _default_on(node.tag)), "cmd": node.attrs["cmd"]})
            if node.attrs.get("event"):
                events.append({"on": node.attrs.get("on", _default_on(node.tag)), "event": node.attrs["event"]})
            source = {"file": self.model.rel_path, "line": node.line, "column": node.column}
        return {
            "ok": True,
            "node": int(widget.get("node", 0)),
            "id": name,
            "type": str(widget.get("type", node.tag if node else "")),
            "screen": screen_id,
            "rect": rect,
            "props": props,
            "style": style,
            "bind": bind,
            "events": events,
            "source": source,
        }

    def coverage(self) -> dict[str, Any]:
        self.require_open()
        with self.lock:
            items: list[dict[str, Any]] = []
            exercised = 0
            widgets = self._interactive_widgets()
            for node in widgets:
                via = self._exercised.get("widgets", {}).get(node.widget_id)
                items.append({"kind": "widget", "id": node.widget_id, "screen": node.screen,
                              "exercised": via is not None, "via": via})
                exercised += 1 if via is not None else 0
            for name in self.model.commands:
                via = self._exercised.get("commands", {}).get(name)
                items.append({"kind": "command", "id": name, "exercised": via is not None, "via": via})
            for name in self.model.events:
                via = self._exercised.get("events", {}).get(name)
                items.append({"kind": "event", "id": name, "exercised": via is not None, "via": via})
            for name in self.model.scenarios:
                via = self._ran_scenarios.get(name)
                items.append({"kind": "scenario", "id": name, "exercised": via is not None, "via": via})
            return {
                "ok": True,
                "interactive_widgets": len(widgets),
                "exercised": exercised,
                "commands": len(self.model.commands),
                "events": len(self.model.events),
                "scenarios": len(self.model.scenarios),
                "items": items,
                "waivers": [dict(waiver) for waiver in self.waivers],
            }

    def _uncovered_items(self) -> list[dict[str, Any]]:
        coverage = self.coverage()
        waived = {(waiver.get("kind"), waiver.get("id")) for waiver in self.waivers}
        return [
            item for item in coverage["items"]
            if not item["exercised"] and (item["kind"], item["id"]) not in waived
        ]

    def add_waivers(self, waivers: Any, *, by: str = "human") -> dict[str, Any]:
        self.require_open()
        if not isinstance(waivers, list) or not waivers:
            raise LiveError("LIVE_BAD_REQUEST", "waivers must be a non-empty list")
        with self.lock:
            known = {(item["kind"], item["id"]) for item in self.coverage()["items"]}
            added: list[dict[str, Any]] = []
            for waiver in waivers:
                if not isinstance(waiver, dict):
                    raise LiveError("LIVE_BAD_REQUEST", "each waiver must be an object")
                kind = str(waiver.get("kind") or "widget")
                ident = str(waiver.get("id") or "")
                reason = str(waiver.get("reason") or "").strip()
                if (kind, ident) not in known:
                    raise LiveError(
                        "LIVE_BAD_REQUEST",
                        f"unknown coverage item {kind}:{ident}",
                        "GET /api/coverage for valid items",
                        details={"kind": kind, "id": ident},
                    )
                if not reason:
                    raise LiveError("LIVE_BAD_REQUEST",
                                    f"waiver {kind}:{ident} needs a reason",
                                    "the human confirms why the item is not exercised")
                record = {"kind": kind, "id": ident, "reason": reason, "by": by, "at": now_iso()}
                self.waivers = [w for w in self.waivers if (w.get("kind"), w.get("id")) != (kind, ident)]
                self.waivers.append(record)
                added.append(record)
            return {"ok": True, "waivers": [dict(w) for w in self.waivers], "added": added}

    def load_trace(self, path: str | Path) -> dict[str, Any]:
        """Load a recorded ``design/traces/*.json`` file into coverage only.

        Coverage is computed from the fixture/IR plus *recorded traces*; this is
        how a trace captured in an earlier session (or exported by the agent)
        counts toward approval coverage without re-running the steps.
        """

        self.require_open()
        trace_path = Path(path)
        if trace_path.is_absolute():
            try:
                trace_path.resolve().relative_to(self.project.resolve())
            except ValueError:
                raise LiveError("LIVE_BAD_REQUEST", f"trace outside the project: {path}") from None
        else:
            trace_path = _safe_project_path(self.project, str(path))
        if not trace_path.is_file():
            raise LiveError("LIVE_BAD_REQUEST", f"trace not found: {path}",
                            "record a trace under design/traces/ first")
        try:
            trace = json.loads(trace_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise LiveError("LIVE_BAD_REQUEST", f"trace is not JSON: {exc}") from None
        steps = trace.get("steps") if isinstance(trace, dict) else None
        if not isinstance(steps, list):
            raise LiveError("LIVE_BAD_REQUEST", "trace has no steps[] list")
        loaded = 0
        for step in steps:
            if not isinstance(step, dict) or "expect" in step:
                continue
            for kind in ("cmd", "event"):
                if kind in step:
                    self._mark_action(kind, str(step[kind]), step.get("arg", 0), "trace")
                    loaded += 1
                    break
            else:
                for kind in ("tap", "set"):
                    if kind in step:
                        self._mark_action(kind, str(step[kind]),
                                          step.get("value", 0), "trace")
                        loaded += 1
                        break
        return {"ok": True, "file": _project_rel(self.project, trace_path),
                "sha256": sha256_file(trace_path), "steps": len(steps), "loaded": loaded}

    # -- reload / spec apply --------------------------------------------
    def _reload_from_model(self, new_model: UiModel) -> dict[str, Any]:
        started = time.perf_counter()
        old_model = self.model
        self.model = new_model
        try:
            if hasattr(self.transport, "load_model"):
                self.transport.load_model(new_model)  # type: ignore[attr-defined]
            elif hasattr(self.transport, "reload_model"):
                self.transport.reload_model(new_model)  # type: ignore[attr-defined]
            elif hasattr(self.transport, "reload"):
                self.transport.reload()  # type: ignore[attr-defined]
        except LiveError:
            self.model = old_model
            raise
        except Exception as exc:  # noqa: BLE001
            self.model = old_model
            raise LiveError("LIVE_RELOAD", f"transport reload failed: {exc}",
                            "check the simulator/build, old UI kept") from None
        elapsed = int((time.perf_counter() - started) * 1000)
        self.hashes = self._compute_hashes()
        self.reload_info = {"last_ms": elapsed, "ok": True,
                            "count": int(self.reload_info.get("count", 0)) + 1}
        return {"ok": True, "reload": dict(self.reload_info), "spec_sha256": self.hashes["spec_sha256"]}

    def reload(self, reason: str = "manual") -> dict[str, Any]:
        self.require_open()
        with self.lock:
            started = time.perf_counter()
            raw = read_text(self.markup_path)
            try:
                new_model = compile_markup(raw, self.markup_path, self.model.rel_path)
                problems = errors_only(new_model.diagnostics)
                if problems:
                    raise LiveError("LIVE_RELOAD", "markup does not compile; old UI kept",
                                    "fix diagnostics and retry", details=problems)
                return self._reload_from_model(new_model)
            except LiveError as exc:
                elapsed = int((time.perf_counter() - started) * 1000)
                self.reload_info = {"last_ms": elapsed, "ok": False,
                                    "count": int(self.reload_info.get("count", 0))}
                if exc.code == "LIVE_COMPILE":
                    # a reload is a build/load failure, not a compile request
                    raise LiveError(
                        "LIVE_RELOAD",
                        "markup does not compile; old UI kept",
                        "fix diagnostics and retry",
                        details=exc.details,
                    ) from None
                raise

    def spec_apply(self, ops: list[dict[str, Any]]) -> dict[str, Any]:
        self.require_open()
        with self.lock:
            patcher = self.spec_patcher if self.spec_patcher is not None else default_spec_patcher()
            if patcher is not None:
                return self._spec_apply_via_patcher(patcher, ops)
            old_raw = self.model.raw
            old_model = self.model
            new_text, new_model = apply_spec_ops(old_raw, ops, old_model)
            atomic_write(self.markup_path, new_text.encode("utf-8"))
            try:
                result = self._reload_from_model(new_model)
            except LiveError:
                atomic_write(self.markup_path, old_raw.encode("utf-8"))
                self.model = old_model
                self.hashes = self._compute_hashes()
                raise
            return {
                "ok": True,
                "spec_sha256": result["spec_sha256"],
                "diagnostics": [d for d in new_model.diagnostics if d.get("severity") != "error"],
                "reload": {"ok": True, "ms": result["reload"]["last_ms"]},
            }

    def _spec_apply_via_patcher(
        self,
        patcher: Callable[["LiveSession", Path, list[dict[str, Any]]], dict[str, Any]],
        ops: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Run the atomic inspector patch, then hot-reload the transport.

        ``aiui.inspect.apply_ops`` writes only after the patched markup compiles
        with zero errors, so a compile failure never touches the file.  This
        bridge additionally reloads the session's fallback model/transport and
        restores the previous bytes if the transport reload fails (LIVE_RELOAD).
        """
        old_raw = self.model.raw
        old_model = self.model
        try:
            result = patcher(self, self.markup_path, ops)
        except LiveError:
            raise
        except Exception as exc:  # noqa: BLE001 - wrap unexpected patcher bugs
            raise LiveError("LIVE_INTERNAL", f"spec patch failed: {exc}",
                            "inspect the server log") from None
        try:
            raw = read_text(self.markup_path)
            new_model = compile_markup(raw, self.markup_path, self.model.rel_path)
        except LiveError as exc:
            atomic_write(self.markup_path, old_raw.encode("utf-8"))
            self.model = old_model
            self.hashes = self._compute_hashes()
            raise LiveError("LIVE_COMPILE", "markup edit does not compile; markup restored",
                            "fix the diagnostics and retry",
                            details=exc.details) from None
        problems = errors_only(new_model.diagnostics)
        if problems:
            atomic_write(self.markup_path, old_raw.encode("utf-8"))
            self.model = old_model
            self.hashes = self._compute_hashes()
            raise LiveError("LIVE_COMPILE", "markup edit does not compile; markup restored",
                            "fix the diagnostics and retry", details=problems)
        try:
            reload_result = self._reload_from_model(new_model)
        except LiveError:
            atomic_write(self.markup_path, old_raw.encode("utf-8"))
            self.model = old_model
            self.hashes = self._compute_hashes()
            raise
        return {
            "ok": True,
            "changed": bool(result.get("changed", True)),
            "spec_sha256": reload_result["spec_sha256"],
            "ir_sha256": result.get("ir_sha256"),
            "diagnostics": list(result.get("diagnostics") or []),
            "reload": {"ok": True, "ms": reload_result["reload"]["last_ms"],
                       "reason": "spec-apply",
                       "count": reload_result["reload"]["count"]},
        }

    # -- approval / receipt ---------------------------------------------
    def _shots_index(self) -> dict[str, Any]:
        path = self.project / "design" / "shots" / "index.json"
        if not path.is_file():
            return {}
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            return loaded if isinstance(loaded, dict) else {}
        except json.JSONDecodeError:
            return {}

    def _reviewed_screens(self) -> tuple[list[dict[str, Any]], list[str]]:
        index = self._shots_index()
        by_screen: dict[str, dict[str, Any]] = {}
        for shot in index.get("shots") or []:
            screen = str(shot.get("screen", ""))
            if screen and shot.get("reviewed"):
                by_screen[screen] = shot
        reviewed: list[dict[str, Any]] = []
        missing: list[str] = []
        for screen_id in self.model.screen_order:
            shot = by_screen.get(screen_id)
            if shot is None:
                missing.append(screen_id)
                continue
            shot_path = self.project / "design" / "shots" / str(shot.get("file", ""))
            if not shot_path.is_file():
                missing.append(screen_id)
                continue
            digest = sha256_file(shot_path)
            if shot.get("sha256") and digest != shot["sha256"]:
                missing.append(screen_id)
                continue
            reviewed.append({"id": screen_id, "shot_sha256": digest, "reviewed": True,
                             "file": _project_rel(self.project, shot_path)})
        return reviewed, missing

    def approve(self, body: dict[str, Any]) -> dict[str, Any]:
        self.require_open()
        with self.lock:
            phrase = body.get("phrase")
            if not isinstance(phrase, str) or not phrase.strip():
                raise LiveError(
                    "LIVE_APPROVE",
                    "a non-empty human phrase is required",
                    "the human types their approval words in the console; agents/MCP cannot approve",
                    details={"phrase": "required"},
                )
            phrase = phrase.strip()
            reviewer = body.get("reviewer")
            if reviewer is not None and (not isinstance(reviewer, str) or not reviewer.strip()):
                raise LiveError("LIVE_APPROVE", "reviewer must be non-empty",
                                "the console sends reviewer='human'")
            reviewer = (reviewer or "human").strip()
            checklist = body.get("checklist")
            if checklist is not None and not isinstance(checklist, list):
                raise LiveError("LIVE_APPROVE", "checklist must be a list of screen ids")
            if self._nonce_used:
                raise LiveError(
                    "LIVE_APPROVE",
                    "this session already issued a receipt",
                    "start a new live session; one receipt per session nonce",
                )
            try:
                started = datetime.fromisoformat(self.session["started_at"])
                now = datetime.now().astimezone()
                if started.tzinfo is None:
                    started = started.replace(tzinfo=now.tzinfo)
                if now - started > SESSION_TTL:
                    raise LiveError("LIVE_APPROVE", "live session expired",
                                    "restart `aiui live` and re-review")
            except ValueError:
                pass
            if body.get("waivers"):
                self.add_waivers(body["waivers"], by="human")
            index = self._shots_index()
            index_spec = index.get("spec_sha256")
            if index_spec and index_spec != self.hashes["spec_sha256"]:
                raise LiveError(
                    "LIVE_APPROVE",
                    "screenshots were taken from an older spec",
                    "retake the screenshots after the markup edit, then approve",
                    details={
                        "index_spec_sha256": index_spec,
                        "spec_sha256": self.hashes["spec_sha256"],
                    },
                )
            reviewed, missing = self._reviewed_screens()
            if missing:
                raise LiveError(
                    "LIVE_APPROVE",
                    "every screen needs a reviewed screenshot",
                    "take screenshots in the console and mark them reviewed",
                    details={"missing_screens": missing},
                )
            uncovered = self._uncovered_items()
            if uncovered:
                raise LiveError(
                    "LIVE_COVERAGE",
                    f"coverage incomplete: {len(uncovered)} item(s) not exercised",
                    "run the scenarios or record explicit waivers with the human's reason",
                    details={"uncovered": uncovered, "waivers": self.waivers},
                )
            trace = self.last_trace
            if not trace:
                raise LiveError(
                    "LIVE_APPROVE",
                    "a recorded trace is required",
                    "record the human interaction (scenario/record) before approving",
                    details={"trace": "required"},
                )
            trace_path = (self.project / str(trace["file"])).resolve()
            if not trace_path.is_file():
                raise LiveError("LIVE_APPROVE", "trace file is missing",
                                "record a new trace and retry")
            trace_sha = sha256_file(trace_path)
            if trace.get("sha256") and trace_sha != trace["sha256"]:
                raise LiveError("LIVE_APPROVE", "trace hash does not match the recorded file",
                                "the trace changed on disk; re-record it")
            coverage = self.coverage()
            approved_at = now_iso()
            receipt = {
                "schema": RECEIPT_SCHEMA,
                "spec_sha256": self.hashes["spec_sha256"],
                "ui_bin_sha256": self.hashes["ui_bin_sha256"],
                "build_sha256": self.hashes["build_sha256"],
                "markup_version": MARKUP_VERSION,
                "lvgl_version": LVGL_VERSION,
                "screens": reviewed,
                "coverage": {
                    "interactive_widgets": coverage["interactive_widgets"],
                    "exercised": coverage["exercised"],
                    "commands": coverage["commands"],
                    "events": coverage["events"],
                    "scenarios": coverage["scenarios"],
                    "waivers": [dict(w) for w in self.waivers],
                },
                "trace": {"file": trace["file"], "sha256": trace_sha, "steps": trace.get("steps", 0)},
                "phrase": phrase,
                "reviewer": reviewer,
                "channel": "live-console",
                "session": {
                    "id": self.session["id"],
                    "nonce": self.session["nonce"],
                    "started_at": self.session["started_at"],
                    "approved_at": approved_at,
                },
                "created_at": approved_at,
            }
            problems = self.receipt_backend.validate(receipt)
            if problems:
                raise LiveError("LIVE_APPROVE", "receipt validation failed",
                                "check the receipt helper (workstream I)",
                                details={"problems": problems})
            rel, digest = self.receipt_backend.write(self.project, receipt)
            self._nonce_used = True
            self.session["approved_at"] = approved_at
            return {"ok": True, "receipt": rel, "sha256": digest}

    # -- HTTP dispatch ---------------------------------------------------
    def handle_request(
        self,
        method: str,
        path: str,
        query: dict[str, list[str]] | None = None,
        body: dict[str, Any] | None = None,
    ) -> tuple[int, str, bytes]:
        """Route one request; returns ``(status, content_type, payload_bytes)``."""

        query = query or {}
        body = body if isinstance(body, dict) else {}
        try:
            with self.lock:
                return self._route(method, path, query, body)
        except LiveError as exc:
            return self._json_response(exc.payload(), exc.http_status)
        except Exception as exc:  # noqa: BLE001
            internal = LiveError("LIVE_INTERNAL", f"unexpected error: {exc}",
                                 "inspect the server log")
            return self._json_response(internal.payload(), internal.http_status)

    @staticmethod
    def _json_response(payload: dict[str, Any], status: int = 200) -> tuple[int, str, bytes]:
        return (status, "application/json; charset=utf-8",
                json.dumps(payload, ensure_ascii=False).encode("utf-8"))

    def _route(self, method: str, path: str, query: dict[str, list[str]],
               body: dict[str, Any]) -> tuple[int, str, bytes]:
        if path == "/" and method == "GET":
            return (200, "text/html; charset=utf-8", CONSOLE_HTML.encode("utf-8"))
        if path == "/api/close":
            if method != "POST":
                return self._json_response({"ok": False, "error": {
                    "code": "LIVE_BAD_REQUEST", "message": "use POST /api/close"}}, 400)
            if self.closed:
                return self._json_response({"ok": True})
            return self._json_response(self.close(save_trace=body.get("save")))
        if self.closed:
            raise LiveError("LIVE_NO_SESSION", "live session is closed", "start a new `aiui live` session")
        if method == "GET":
            if path in ("/console", "/console/", "/console/index.html"):
                asset = console_asset("index.html")
                if asset is not None:
                    return asset
            if path.startswith("/console/"):
                asset = console_asset(path[len("/console/"):])
                if asset is not None:
                    return asset
            if path == "/api/status":
                return self._json_response(self.status())
            if path == "/api/frame.png":
                screen = _query_one(query, "screen")
                overrides = parse_set_spec(_query_one(query, "set"))
                data = self.frame_png(screen=screen or None, overrides=overrides)
                return (200, "image/png", data)
            if path == "/api/state":
                return self._json_response(self.state())
            if path == "/api/tree":
                return self._json_response(self.tree())
            if path == "/api/log":
                try:
                    since = int(_query_one(query, "since") or 0)
                    limit = int(_query_one(query, "limit") or 200)
                except ValueError:
                    raise LiveError("LIVE_BAD_REQUEST", "since/limit must be integers") from None
                return self._json_response(self.log(since=since, limit=limit))
            if path == "/api/perf":
                return self._json_response(self.perf())
            if path == "/api/coverage":
                return self._json_response(self.coverage())
            raise LiveError("LIVE_BAD_REQUEST", f"unknown GET {path}",
                            "see middleware/docs/LIVE-API.md §3", http_status=404)
        if method == "POST":
            if path == "/api/send":
                kind = body.get("kind", "cmd")
                name = body.get("name", "")
                value = body.get("value", 0)
                if kind == "tap" and not name:
                    name = str(body.get("widget", ""))
                return self._json_response(self.send(kind, name, value))
            if path == "/api/replay":
                steps = body.get("steps")
                if steps is None:
                    raise LiveError("LIVE_BAD_REQUEST", "replay needs 'steps'",
                                    "pass a list of scenario steps")
                return self._json_response(self.replay(steps))
            if path == "/api/scenario/run":
                return self._json_response(self.scenario_run(body.get("name"), body.get("steps")))
            if path == "/api/scenario/record":
                return self._json_response(self.scenario_record(str(body.get("action", "")),
                                                               body.get("save")))
            if path == "/api/screenshot":
                return self._json_response(self.screenshot(
                    str(body.get("name", "")),
                    body.get("screen"),
                    parse_set_spec(body.get("set")),
                    reviewed=bool(body.get("reviewed", True)),
                ))
            if path == "/api/inspect":
                return self._json_response(self.inspect(body.get("x"), body.get("y")))
            if path == "/api/spec/apply":
                return self._json_response(self.spec_apply(body.get("ops")))
            if path == "/api/reload":
                return self._json_response(self.reload(str(body.get("reason", "manual"))))
            if path == "/api/approve":
                return self._json_response(self.approve(body))
            if path == "/api/coverage":
                # documented extension: record human waivers for uncovered items
                return self._json_response(self.add_waivers(body.get("waivers"),
                                                            by=str(body.get("by", "human"))))
            raise LiveError("LIVE_BAD_REQUEST", f"unknown POST {path}",
                            "see middleware/docs/LIVE-API.md §3", http_status=404)
        raise LiveError("LIVE_BAD_REQUEST", f"unsupported method {method}")


def _query_one(query: dict[str, list[str]], key: str) -> str:
    values = query.get(key) or []
    return values[0] if values else ""


def _is_interactive(node: WidgetNode) -> bool:
    if node.tag in INTERACTIVE_TAGS:
        return True
    if node.tag in ("label", "image") and (node.attrs.get("cmd") or node.attrs.get("event")):
        return True
    return False


def _default_on(tag: str) -> str:
    if tag in ("button", "label", "image"):
        return "click"
    if tag in ("slider", "arc", "bar", "dropdown", "roller"):
        return "value-changed"
    if tag in ("switch", "checkbox"):
        return "checked"
    return "click"


# --------------------------------------------------------------------------
# HTTP server
# --------------------------------------------------------------------------


def make_handler(session: LiveSession) -> type[BaseHTTPRequestHandler]:
    class LiveHandler(BaseHTTPRequestHandler):
        server_version = "aiui-live/1"

        def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
            pass

        def _send(self, status: int, content_type: str, payload: bytes) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            try:
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            status, ctype, payload = session.handle_request(
                "GET", parsed.path, parse_qs(parsed.query), None
            )
            self._send(status, ctype, payload)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
            try:
                body = json.loads(raw or b"{}")
            except json.JSONDecodeError:
                status, ctype, payload = LiveSession._json_response(
                    LiveError("LIVE_BAD_REQUEST", "invalid JSON body",
                              "send application/json").payload(), 400)
                self._send(status, ctype, payload)
                return
            if not isinstance(body, dict):
                status, ctype, payload = LiveSession._json_response(
                    LiveError("LIVE_BAD_REQUEST", "JSON body must be an object").payload(), 400)
                self._send(status, ctype, payload)
                return
            status, ctype, payload = session.handle_request(
                "POST", parsed.path, parse_qs(parsed.query), body
            )
            self._send(status, ctype, payload)

    return LiveHandler


class LiveServer:
    """HTTP wrapper around :class:`LiveSession` (loopback-only by default)."""

    def __init__(
        self,
        session: LiveSession,
        host: str = "127.0.0.1",
        port: int = 0,
        *,
        allow_remote: bool = False,
    ) -> None:
        if host not in LOOPBACK_HOSTS and not allow_remote:
            raise LiveError(
                "LIVE_BAD_REQUEST",
                f"refusing to bind non-loopback host {host!r}",
                "pass --allow-remote explicitly if you really need LAN access",
            )
        self.session = session
        self.host = host
        self.httpd = ThreadingHTTPServer((host, port), make_handler(session))
        self.httpd.daemon_threads = True
        self.port = int(self.httpd.server_address[1])
        self.url = f"http://{host}:{self.port}"
        self._thread: threading.Thread | None = None

    def start(self) -> "LiveServer":
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def serve_forever(self) -> None:
        self.httpd.serve_forever()

    def shutdown(self) -> None:
        try:
            self.httpd.shutdown()
        finally:
            try:
                self.httpd.server_close()
            finally:
                self.session.close()

    def __enter__(self) -> "LiveServer":
        return self.start()

    def __exit__(self, *exc: Any) -> None:
        self.shutdown()


# --------------------------------------------------------------------------
# workstream F integration (aiui.inspect): optional, additive hooks
# --------------------------------------------------------------------------

#: Static console assets shared with ``aiui panel`` (workstream F inspector UI).
CONSOLE_STATIC_DIR = Path(__file__).resolve().parents[2] / "tooling" / "devpanel" / "static"

_CONSOLE_ASSETS = {
    "index.html": "text/html; charset=utf-8",
    "app.js": "application/javascript; charset=utf-8",
    "style.css": "text/css; charset=utf-8",
    "AIUISans.woff": "font/woff",
}


def console_asset(name: str) -> tuple[int, str, bytes] | None:
    """Serve one ``middleware/tooling/devpanel/static`` asset (or ``None``)."""
    content_type = _CONSOLE_ASSETS.get(name)
    if content_type is None:
        return None
    target = CONSOLE_STATIC_DIR / name
    if not target.is_file():
        return None
    return 200, content_type, target.read_bytes()


def inspector_engine() -> Any:
    """Import ``aiui.inspect`` lazily; ``None`` keeps the P0 fallback alive."""
    try:
        from . import inspect as inspect_engine
    except Exception:  # pragma: no cover - only if the module is absent/broken
        return None
    return inspect_engine


def default_inspector() -> Callable[["LiveSession", dict[str, Any], str, list[int]], dict[str, Any]] | None:
    """Default ``/api/inspect`` delegate: authoritative IR + source locations."""
    engine = inspector_engine()
    if engine is None or not hasattr(engine, "inspect_session_hit"):  # pragma: no cover
        return None

    def hit_provider(session: "LiveSession", widget: dict[str, Any],
                     screen_id: str, rect: list[int]) -> dict[str, Any]:
        try:
            return engine.inspect_session_hit(session, widget, screen_id=screen_id, rect=rect)
        except engine.InspectError as exc:
            raise LiveError(exc.code, exc.message, exc.hint, details=exc.details) from None

    return hit_provider


def default_spec_patcher() -> Callable[["LiveSession", Path, list[dict[str, Any]]], dict[str, Any]] | None:
    """Default ``/api/spec/apply`` delegate: validated atomic markup patch."""
    engine = inspector_engine()
    if engine is None or not hasattr(engine, "apply_ops"):  # pragma: no cover
        return None

    def patch_provider(session: "LiveSession", markup_path: Path,
                       ops: list[dict[str, Any]]) -> dict[str, Any]:
        try:
            return engine.apply_ops(markup_path, ops, project=session.project, write=True)
        except engine.InspectError as exc:
            raise LiveError(exc.code, exc.message, exc.hint, details=exc.details) from None

    return patch_provider


def start(
    project: str | Path,
    *,
    markup_path: str | Path | None = None,
    host: str = "127.0.0.1",
    port: int = 0,
    sim: str = "auto",
    transport: Transport | None = None,
    transport_factory: Callable[[UiModel], Transport] | None = None,
    receipt_backend: ReceiptBackend | None = None,
    allow_remote: bool = False,
    trace_files: list[str | Path] | None = None,
    inspector: Callable[["LiveSession", dict[str, Any], str, list[int]], dict[str, Any]] | None = None,
    spec_patcher: Callable[["LiveSession", Path, list[dict[str, Any]]], dict[str, Any]] | None = None,
) -> LiveServer:
    """Create + start a live server (used by tests and ``devpanel.server``)."""

    session = LiveSession(
        project,
        markup_path=markup_path,
        transport=transport,
        transport_factory=transport_factory,
        sim=sim,
        receipt_backend=receipt_backend,
        allow_remote=allow_remote,
        trace_files=trace_files,
        inspector=inspector,
        spec_patcher=spec_patcher,
    )
    return LiveServer(session, host=host, port=port, allow_remote=allow_remote).start()


# --------------------------------------------------------------------------
# minimal human console (no build step, no external assets)
# --------------------------------------------------------------------------

CONSOLE_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>aiui live console</title>
<style>
  :root { color-scheme: dark; }
  body { font: 14px/1.4 system-ui, sans-serif; margin: 0; background: #0f1418; color: #f4f1ea; }
  header { padding: 10px 16px; background: #1b232b; display: flex; gap: 16px; align-items: baseline; }
  main { display: grid; grid-template-columns: 300px 1fr 320px; gap: 12px; padding: 12px; }
  section { background: #1b232b; border-radius: 8px; padding: 10px; overflow: auto; max-height: 88vh; }
  h2 { font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: #9aa4ad; margin: 0 0 8px; }
  img { width: 100%; image-rendering: pixelated; background: #000; border-radius: 6px; }
  input, select, button, textarea { font: inherit; background: #0f1418; color: inherit;
    border: 1px solid #35414c; border-radius: 6px; padding: 4px 6px; }
  button { cursor: pointer; background: #27323c; }
  button.primary { background: #ffb347; color: #1b232b; border-color: #ffb347; font-weight: 600; }
  .row { display: flex; gap: 6px; margin-bottom: 6px; flex-wrap: wrap; }
  pre { white-space: pre-wrap; font-size: 11px; color: #c8d0d8; margin: 0; }
  .hint { color: #9aa4ad; font-size: 12px; }
  .ok { color: #6fdc8c; } .bad { color: #ff6b6b; }
</style>
</head>
<body>
<header>
  <strong>aiui live</strong>
  <span id="session" class="hint">connecting…</span>
  <span id="hint" class="hint"></span>
</header>
<main>
  <section>
    <h2>Device</h2>
    <img id="frame" alt="live frame">
    <div class="row" style="margin-top:8px">
      <button onclick="reloadFrame()">refresh frame</button>
      <button onclick="shot()">screenshot</button>
    </div>
    <h2 style="margin-top:14px">Inspect <span id="inspect_where" class="hint"></span></h2>
    <pre id="inspect_json" class="hint" style="max-height:120px;overflow:auto">click the device frame to pick a widget</pre>
    <div class="row"><input id="edit_text" placeholder="label text" size="12">
      <button onclick="applyText()">set text</button></div>
    <div class="row"><input id="style_name" placeholder="style (font)" size="7">
      <input id="style_value" placeholder="title" size="7">
      <button onclick="applyStyle()">set style</button></div>
    <div class="row"><select id="token_name"><option value="">theme token…</option></select>
      <input id="token_value" placeholder="new value" size="8">
      <button onclick="applyToken()">set token</button></div>
    <pre id="edit_diag" class="hint"></pre>
    <h2 style="margin-top:14px">Send</h2>
    <div class="row">
      <select id="kind">
        <option>cmd</option><option>event</option><option>tap</option>
        <option>set</option><option>state</option><option>screen</option>
      </select>
      <input id="name" placeholder="TEMP_UP" size="10">
      <input id="value" placeholder="0" size="4">
      <button class="primary" onclick="send()">send</button>
    </div>
    <h2 style="margin-top:14px">Scenario</h2>
    <div class="row">
      <input id="scenario" placeholder="temp_buttons" size="10">
      <button onclick="runScenario()">run</button>
    </div>
    <div class="row">
      <button onclick="record('start')">record start</button>
      <button onclick="record('stop')">record stop</button>
    </div>
  </section>
  <section>
    <h2>State / tree / coverage</h2>
    <pre id="state">—</pre>
    <h2 style="margin-top:12px">Approval (human only)</h2>
    <div class="row"><input id="reviewer" value="human" size="8"></div>
    <div class="row"><textarea id="phrase" rows="2" placeholder="type your approval words here" style="width:100%"></textarea></div>
    <div class="row">
      <button class="primary" onclick="approve()">approve</button>
      <button onclick="addWaivers()">waive uncovered</button>
    </div>
    <pre id="approve">—</pre>
  </section>
  <section>
    <h2>Log</h2>
    <pre id="log">—</pre>
  </section>
</main>
<script>
var base = "";
function hint(t, ok) { var e = document.getElementById("hint"); e.textContent = t || "";
  e.className = ok === false ? "bad" : (ok ? "ok" : "hint"); }
function api(path, body) {
  var opts = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body) };
  return fetch(base + path, opts).then(function (r) { return r.json(); })
    .catch(function (e) { hint(String(e), false); return null; });
}
function render() {
  api("/api/status").then(function (s) {
    if (s && s.ok) { document.getElementById("session").textContent =
      "session " + s.session.id + " · spec " + s.spec_sha256.slice(0, 8) + " · " + s.project; }
  });
  api("/api/state").then(function (s) { if (s) document.getElementById("state").textContent = JSON.stringify(s, null, 2); });
  api("/api/log?limit=60").then(function (l) {
    if (l) document.getElementById("log").textContent = (l.entries || []).map(function (e) {
      return "#" + e.seq + " " + e.kind + " " + e.name + (e.arg !== undefined ? " " + e.arg : "")
        + (e.value !== undefined ? " = " + JSON.stringify(e.value) : "");
    }).join("\\n") || "—";
  });
}
function reloadFrame() { document.getElementById("frame").src = base + "/api/frame.png?t=" + Date.now(); }
function send() {
  api("/api/send", { kind: document.getElementById("kind").value,
    name: document.getElementById("name").value,
    value: document.getElementById("value").value }).then(function (r) {
    hint(r && r.ok ? "sent" : "send failed", r && r.ok); render(); reloadFrame();
  });
}
function runScenario() {
  api("/api/scenario/run", { name: document.getElementById("scenario").value }).then(function (r) {
    hint(r && r.ok ? "scenario passed" : "scenario failed", r && r.ok); render();
  });
}
function record(action) {
  api("/api/scenario/record", { action: action }).then(function (r) {
    hint(action + ": " + (r && r.ok ? "ok" : "failed"), r && r.ok); render();
  });
}
function shot() {
  var name = prompt("shot name", "home_idle"); if (!name) return;
  api("/api/screenshot", { name: name }).then(function (r) {
    hint(r && r.ok ? "saved " + r.file : "screenshot failed", r && r.ok); render();
  });
}
// -- click-to-inspect / structured edit (workstream F) ---------------------
var currentHit = null, lastInspect = null;
function diagnostics(p) {
  var e = (p && p.error) || {};
  if (e.details && e.details.length) {
    return (e.message || e.code || "apply failed") + "\\n" + e.details.map(function (d) {
      return (d.file || "?") + ":" + d.line + ":" + d.column + " " + d.code + ": " + d.message;
    }).join("\\n");
  }
  return (e.message || e.code || "apply failed") + (e.hint ? "\\n" + e.hint : "");
}
function renderInspect(hit, keepDiagnostics) {
  currentHit = hit;
  document.getElementById("inspect_where").textContent =
    hit.id + " · " + hit.screen + " · " + hit.source.file + ":" + hit.source.line + ":" + hit.source.column;
  document.getElementById("inspect_json").textContent =
    JSON.stringify({ props: hit.props, style: hit.style, bind: hit.bind, events: hit.events }, null, 2);
  var attrs = (hit.markup && hit.markup.attrs) || {};
  document.getElementById("edit_text").value = attrs.text == null ? "" : attrs.text;
  var sel = document.getElementById("token_name");
  sel.innerHTML = '<option value="">theme token…</option>';
  var theme = (hit.markup && hit.markup.theme) || {};
  [["color", "colors"], ["font", "fonts"], ["radius", "radius"], ["space", "space"]].forEach(function (pair) {
    Object.keys(theme[pair[1]] || {}).forEach(function (name) {
      var o = document.createElement("option"); o.value = pair[0] + ":" + name;
      o.textContent = pair[0] + "/" + name; sel.appendChild(o);
    });
  });
  if (!keepDiagnostics) document.getElementById("edit_diag").textContent = "";
}
function inspectAt(x, y, keepDiagnostics) {
  lastInspect = { x: x, y: y };
  api("/api/inspect", lastInspect).then(function (hit) {
    if (hit && hit.ok) { renderInspect(hit, keepDiagnostics); hint("inspecting " + hit.id, true); }
    else {
      currentHit = null;
      document.getElementById("inspect_json").textContent = "no widget at " + x + "," + y;
      hint((hit && hit.error && hit.error.message) || "nothing there", false);
    }
  });
}
function applyOps(ops) {
  api("/api/spec/apply", { ops: ops }).then(function (r) {
    var out = document.getElementById("edit_diag");
    if (!r || !r.ok) {
      out.textContent = diagnostics(r);
      out.className = "bad"; hint("apply rejected — markup untouched", false);
      return;
    }
    out.textContent = "reloaded in " + ((r.reload && r.reload.ms) || 0) + " ms · spec " +
      String(r.spec_sha256 || "").slice(0, 12);
    out.className = "ok"; hint("applied", true);
    render(); reloadFrame();
    if (lastInspect) inspectAt(lastInspect.x, lastInspect.y, true);
  });
}
function applyText() {
  if (!currentHit) { hint("click the frame first", false); return; }
  applyOps([{ op: "set-attr", node: currentHit.id, name: "text",
              value: document.getElementById("edit_text").value }]);
}
function applyStyle() {
  if (!currentHit) { hint("click the frame first", false); return; }
  var name = document.getElementById("style_name").value.trim();
  if (!name) { hint("enter a style attribute (e.g. font, text-color)", false); return; }
  applyOps([{ op: "set-style", node: currentHit.id, name: name,
              value: document.getElementById("style_value").value }]);
}
function applyToken() {
  var token = document.getElementById("token_name").value;
  if (!token) { hint("pick a token first", false); return; }
  var parts = token.split(":");
  applyOps([{ op: "set-token", name: parts[1], kind: parts[0],
              value: document.getElementById("token_value").value }]);
}
function addWaivers() {
  api("/api/coverage").then(function (c) {
    var uncovered = (c.items || []).filter(function (i) { return !i.exercised; });
    if (!uncovered.length) { hint("coverage complete", true); return; }
    var reason = prompt("waiver reason for " + uncovered.length + " item(s)", "reviewed visually in console");
    if (!reason) return;
    var waivers = uncovered.map(function (i) { return { kind: i.kind, id: i.id, reason: reason }; });
    api("/api/coverage", { waivers: waivers }).then(function (r) {
      hint(r && r.ok ? "waivers recorded" : "waiver failed", r && r.ok);
    });
  });
}
function approve() {
  var phrase = document.getElementById("phrase").value;
  api("/api/approve", { phrase: phrase, reviewer: document.getElementById("reviewer").value,
    checklist: [] }).then(function (r) {
    document.getElementById("approve").textContent = JSON.stringify(r, null, 2);
    hint(r && r.ok ? "receipt written" : "approval refused", r && r.ok);
  });
}
document.getElementById("frame").onclick = function (ev) {
  var img = document.getElementById("frame");
  var r = img.getBoundingClientRect();
  var x = Math.round((ev.clientX - r.left) * (img.naturalWidth / r.width));
  var y = Math.round((ev.clientY - r.top) * (img.naturalHeight / r.height));
  inspectAt(x, y);
};
render(); reloadFrame(); setInterval(render, 2000);
</script>
</body>
</html>
"""


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="AIUI LIVE-API v1 server (loopback human console + JSON control)"
    )
    parser.add_argument("--project", default=".", help="project directory")
    parser.add_argument("--markup", default=None, help="override design/app.ui.xml path")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0, help="0 = random port")
    parser.add_argument("--sim", choices=["auto", "stub", "real"], default="auto",
                        help="auto: use build/sim_sdl if built, else the in-process stub")
    parser.add_argument("--allow-remote", action="store_true",
                        help="permit binding a non-loopback --host (explicit opt-in)")
    parser.add_argument("--open", action="store_true", help="open the console in a browser")
    parser.add_argument("--trace", action="append", default=[],
                        help="recorded design/traces/*.json to count toward coverage (repeatable)")
    parser.add_argument("--receipt-timeout", type=int, default=30,
                        help="approval window in minutes (default 30)")
    args = parser.parse_args(argv)
    global SESSION_TTL
    SESSION_TTL = timedelta(minutes=max(1, args.receipt_timeout))

    try:
        server = start(
            Path(args.project).expanduser().resolve(),
            markup_path=Path(args.markup).expanduser().resolve() if args.markup else None,
            host=args.host,
            port=args.port,
            sim=args.sim,
            allow_remote=args.allow_remote,
            trace_files=args.trace,
        )
    except LiveError as exc:
        print(f"live: {exc.code}: {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"hint: {exc.hint}", file=sys.stderr)
        return 2
    session = server.session
    print(f"live: {server.url}/", flush=True)
    print(f"project: {session.project}", flush=True)
    print(f"markup:  {session.model.rel_path} "
          f"(sha256 {session.hashes['spec_sha256'][:12]}…)", flush=True)
    print(f"sim:     {type(session.transport).__name__}", flush=True)
    print("console: open the URL and type the human approval phrase to write a receipt",
          flush=True)
    if args.open:
        import webbrowser

        try:
            webbrowser.open(server.url + "/")
        except Exception:  # noqa: BLE001
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
