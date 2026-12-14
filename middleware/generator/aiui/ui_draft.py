"""Turn ingested evidence into a first AIUI-UI-MARKUP v1 draft.

The grill stage starts from whatever the user handed over: reference images,
notes, an HTML prototype, a Figma document or an existing LVGL/SquaareLine C
export.  This module converts that evidence into a *draft* ``design/*.ui.xml``
that the markup frontend (:mod:`aiui.ui_markup`) either accepts outright or
rejects with actionable ``UIxxx`` diagnostics.

Design rules
------------

* **Never hand-write IR.**  The only thing produced here is markup text; the
  canonical IR is always obtained by compiling that text through
  :func:`aiui.ui_markup.compile_markup` (workstream A).  The existing
  source-level importers are reused for C/Figma input, their IR is translated
  back into markup and then re-compiled, so the draft is guaranteed to be a
  legal v1 document unless the caller edits it.
* **Unknown input is a diagnostic, not an exception.**  Every unsupported or
  missing input becomes a :class:`DraftIssue` with a stable ``DRAFTxxx`` code
  and a hint; the function still returns a compiling draft.  Likewise a source
  importer failure degrades to a placeholder screen instead of raising.
* **Deterministic.**  No timestamps, no absolute paths, stable ordering.  The
  same project evidence produces byte-identical markup (the only files it
  writes are the existing importer artifacts under ``design/imports/``).
* **Python standard library only**, no network.

Public API
----------

``draft_from_evidence(project, *, name=None, width=None, height=None,
write=False, output=None) -> Draft``
    Build a draft from ``design/evidence.json`` (plus the input files it
    points at).  Returns a :class:`Draft` with ``.markup``, the compiler
    ``.diagnostics``, draft-level ``.issues`` and helpers to save it.

``Draft.save(project, path=None) -> Path``
    Write the markup to ``design/draft.ui.xml`` (or ``path``) and return it.

Draft issue codes
-----------------

``DRAFT001`` evidence file missing (run ``aiui design ingest``)
``DRAFT002`` evidence file unreadable / malformed
``DRAFT003`` evidence has no items
``DRAFT004`` unsupported input kind (ignored, placeholder kept)
``DRAFT005`` evidence points at a missing input file
``DRAFT006`` source importer failed (placeholder kept)
``DRAFT007`` compile frontend raised unexpectedly (defensive)
"""

from __future__ import annotations

import json
import re
import xml.sax.saxutils as _xml
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from . import importers, ui_markup, ui_vocab
from .errors import AIUIError
from .jsonio import read_json
from .paths import Project

__all__ = ["Draft", "DraftIssue", "draft_from_evidence"]

DRAFT_FILENAME = "draft.ui.xml"
DEFAULT_WIDTH = 480
DEFAULT_HEIGHT = 480

#: Evidence kinds with a dedicated adapter.  ``file`` and anything unknown are
#: reported as ``DRAFT004`` but do not abort the draft.
SUPPORTED_KINDS = ("lvgl-c", "html", "image", "note", "figma")

_ID_RE = ui_markup.ID_RE
_NAME_RE = ui_markup.NAME_RE
_HEX_RE = ui_markup.COLOR_RE

DEFAULT_COLORS: tuple[tuple[str, str], ...] = (
    ("bg", "#F5F1E8"),
    ("text", "#25211C"),
    ("muted", "#6B6258"),
    ("accent", "#E96B3A"),
    ("accent_ink", "#FFFFFF"),
)
DEFAULT_FONTS: tuple[tuple[str, int], ...] = (
    ("body", 16),
    ("title", 28),
)
DEFAULT_RADIUS: tuple[tuple[str, int], ...] = (("card", 12),)
DEFAULT_SPACE: tuple[tuple[str, int], ...] = (("sm", 8), ("md", 16))

#: IR style key -> markup style attribute (inverse of ``ui_vocab.STYLE_ATTRS``).
IR_STYLE_ATTR: dict[str, str] = {
    key: attr for attr, keys in ui_vocab.STYLE_ATTRS.items() for key in keys
}
STYLE_COLORS = ui_markup.STYLE_COLORS
STYLE_OPACITIES = ui_markup.STYLE_OPACITIES
STYLE_INTS = ui_markup.STYLE_INTS
STYLE_SPACES = ui_markup.STYLE_SPACES
EVENT_ATTR = ui_markup.EVENT_TO_ATTR

#: Node types that can emit a click and get a placeholder command.
_CLICK_TYPES = ("button",)
#: Node types that carry a numeric/boolean value subject.
_VALUE_PROPS = {
    "slider": "value",
    "arc": "value",
    "bar": "value",
    "dropdown": "selected",
    "roller": "selected",
    "switch": "checked",
    "checkbox": "checked",
}


# ---------------------------------------------------------------------------
# Result objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DraftIssue:
    """One draft-level finding (not a markup-frontend diagnostic)."""

    severity: str
    code: str
    message: str
    hint: str = ""
    source: str = ""

    def as_dict(self) -> dict[str, Any]:
        out = {
            "severity": self.severity,
            "code": self.code,
            "message": self.message,
        }
        if self.hint:
            out["hint"] = self.hint
        if self.source:
            out["source"] = self.source
        return out


@dataclass
class Draft:
    """A generated markup draft plus everything needed to judge it."""

    name: str
    width: int
    height: int
    markup: str
    diagnostics: ui_markup.Diagnostics
    issues: list[DraftIssue] = field(default_factory=list)
    sources: dict[str, int] = field(default_factory=dict)
    screens: list[str] = field(default_factory=list)
    ir: dict[str, Any] | None = None

    # -- queries ---------------------------------------------------------
    def ok(self) -> bool:
        """True when the draft compiles with zero errors."""
        return not self.diagnostics.has_errors()

    @property
    def text(self) -> str:
        """The markup text (alias for ``.markup``)."""
        return self.markup

    def __str__(self) -> str:
        return self.markup

    @property
    def error_count(self) -> int:
        return len(self.diagnostics.errors)

    @property
    def warning_count(self) -> int:
        return len(self.diagnostics.warnings)

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok(),
            "name": self.name,
            "display": {"width": self.width, "height": self.height},
            "sources": dict(self.sources),
            "screens": list(self.screens),
            "issues": [issue.as_dict() for issue in self.issues],
            "diagnostics": self.diagnostics.as_list(),
            "markup": self.markup,
        }

    # -- persistence -----------------------------------------------------
    def save(self, project: Project, path: str | Path | None = None) -> Path:
        target = Path(path) if path is not None else project.design_dir / DRAFT_FILENAME
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(self.markup, encoding="utf-8", newline="\n")
        return target


# ---------------------------------------------------------------------------
# Small rendering helpers
# ---------------------------------------------------------------------------


def _clean_text(value: Any, *, limit: int = 160) -> str:
    """Single-line, XML-attribute-safe text (no controls, no newlines)."""
    text = "" if value is None else str(value)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\r\n\t]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[: max(0, limit - 1)].rstrip() + "…"
    return text


def _attr(value: Any) -> str:
    """Render an XML attribute value (always quoted)."""
    return _xml.quoteattr(_clean_text(value, limit=400))


def _comment(text: str) -> str:
    body = re.sub(r"\s+", " ", str(text)).strip()
    body = body.replace("--", "- -")
    while body.endswith("-"):
        body = body[:-1] + " -"
    return f"<!-- {body} -->"


def _slug(value: Any, *, fallback: str = "draft", limit: int = 32) -> str:
    text = re.sub(r"[^a-z0-9_]+", "_", str(value or "").strip().lower())
    text = re.sub(r"_+", "_", text).strip("_")
    if not text or not text[0].isalpha():
        text = fallback + ("_" + text if text else "")
    return text[:limit].rstrip("_") or fallback


def _read_text(path: Path, *, limit: int = 8000) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")[:limit]
    except OSError:
        return ""


def _extract_visible_text(html: str) -> list[str]:
    """Very small, deterministic text scrape for an HTML reference draft."""
    out: list[str] = []

    def strip_tags(chunk: str) -> str:
        chunk = re.sub(r"<[^>]+>", " ", chunk)
        chunk = _xml.unescape(chunk)
        return _clean_text(chunk, limit=120)

    title = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    if title:
        text = strip_tags(title.group(1))
        if text:
            out.append(text)
    for match in re.finditer(
        r"<(h[1-3]|button|a)\b[^>]*>(.*?)</\1\s*>", html, re.I | re.S
    ):
        text = strip_tags(match.group(2))
        if text and text not in out:
            out.append(text)
        if len(out) >= 8:
            break
    return out


def _html_title(html: str, fallback: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    if match:
        text = _clean_text(_xml.unescape(re.sub(r"<[^>]+>", " ", match.group(1))), limit=80)
        if text:
            return text
    return fallback


def _heading_from_text(text: str, fallback: str) -> str:
    for raw in str(text or "").splitlines():
        line = raw.strip().lstrip("#").strip()
        if line:
            return _clean_text(line, limit=80)
    return fallback


# ---------------------------------------------------------------------------
# Theme accumulator
# ---------------------------------------------------------------------------


class _Theme:
    """Collects deterministic theme tokens; resolves literals to tokens."""

    def __init__(self) -> None:
        self.colors: dict[str, str] = {}
        self.fonts: dict[str, dict[str, Any]] = {}
        self.radius: dict[str, int] = {}
        self.space: dict[str, int] = {}
        for name, value in DEFAULT_COLORS:
            self.colors[name] = value
        for name, size in DEFAULT_FONTS:
            self.fonts[name] = {"builtin": "Montserrat", "size": size}
        for name, value in DEFAULT_RADIUS:
            self.radius[name] = value
        for name, value in DEFAULT_SPACE:
            self.space[name] = value
        self._notes: list[str] = []

    # -- generic ---------------------------------------------------------
    @staticmethod
    def _unique(name: str, used: Iterable[str]) -> str:
        used_set = set(used)
        if name not in used_set:
            return name
        index = 2
        while f"{name}_{index}" in used_set:
            index += 1
        return f"{name}_{index}"

    def _add_color(self, name: str, value: str) -> str:
        if name not in self.colors:
            self.colors[name] = value
        return name

    # -- resolution ------------------------------------------------------
    def color_token(self, raw: Any) -> str | None:
        value = _clean_text(raw, limit=32)
        if not value:
            return None
        if value in self.colors:
            return value
        if _HEX_RE.match(value):
            wanted = value.upper()
            for name, existing in self.colors.items():
                if existing.upper() == wanted:
                    return name
            name = self._unique("c_" + value.lstrip("#").lower(), self.colors)
            return self._add_color(name, wanted)
        return None

    def radius_token(self, value: int) -> str:
        for name, existing in self.radius.items():
            if existing == value:
                return name
        name = self._unique(f"r{max(0, int(value))}", self.radius)
        self.radius[name] = max(0, int(value))
        return name

    def space_token(self, value: int) -> str:
        for name, existing in self.space.items():
            if existing == value:
                return name
        name = self._unique(f"s{max(0, int(value))}", self.space)
        self.space[name] = max(0, int(value))
        return name

    def font_token(self, raw: Any) -> str | None:
        value = _clean_text(raw, limit=48)
        return value if value in self.fonts else None

    def add_spec_theme(self, spec: dict[str, Any] | None) -> None:
        if not isinstance(spec, dict):
            return
        theme = spec.get("theme") or {}
        if not isinstance(theme, dict):
            return
        for name, value in (theme.get("colors") or {}).items():
            if isinstance(name, str) and isinstance(value, str) and _HEX_RE.match(value):
                self._add_color(name, value.upper())
        for name, desc in (theme.get("fonts") or {}).items():
            if not isinstance(name, str) or not isinstance(desc, dict) or name in self.fonts:
                continue
            built: dict[str, Any] = {"size": int(desc.get("size") or 16)}
            if isinstance(desc.get("weight"), int):
                built["weight"] = desc["weight"]
            if isinstance(desc.get("file"), str) and desc["file"]:
                built["file"] = desc["file"]
            elif isinstance(desc.get("builtin"), str) and desc["builtin"]:
                built["builtin"] = desc["builtin"]
            else:
                built["builtin"] = "Montserrat"
                if isinstance(desc.get("family"), str) and desc["family"]:
                    self._notes.append(
                        f"font {name!r}: family {desc['family']!r} replaced by builtin Montserrat"
                    )
            self.fonts[name] = built
        for kind, target in (("radius", self.radius), ("space", self.space)):
            for name, value in (theme.get(kind) or {}).items():
                if isinstance(name, str) and isinstance(value, int) and name not in target:
                    target[name] = value

    # -- output ----------------------------------------------------------
    def render(self) -> list[str]:
        lines = ["  <theme>"]
        for name, value in self.colors.items():
            lines.append(f"    <color name={_attr(name)} value={_attr(value)}/>")
        for name, desc in self.fonts.items():
            attrs = [f"name={_attr(name)}"]
            if desc.get("file"):
                attrs.append(f"file={_attr(desc['file'])}")
            else:
                attrs.append(f"builtin={_attr(desc.get('builtin') or 'Montserrat')}")
            attrs.append(f"size={_attr(int(desc.get('size') or 16))}")
            if desc.get("weight"):
                attrs.append(f"weight={_attr(int(desc['weight']))}")
            lines.append(f"    <font {' '.join(attrs)}/>")
        for name, value in self.radius.items():
            lines.append(f"    <radius name={_attr(name)} value={_attr(int(value))}/>")
        for name, value in self.space.items():
            lines.append(f"    <space name={_attr(name)} value={_attr(int(value))}/>")
        lines.append("  </theme>")
        return lines


# ---------------------------------------------------------------------------
# The builder
# ---------------------------------------------------------------------------


class _Builder:
    """Builds one markup document from evidence + importer IR."""

    def __init__(self, *, name: str, width: int, height: int) -> None:
        self.name = name
        self.width = width
        self.height = height
        self.theme = _Theme()
        self.header_comments: list[str] = []
        self.issues: list[DraftIssue] = []
        self.notes: list[str] = []
        self.subjects: list[dict[str, Any]] = []
        self.commands: list[dict[str, Any]] = []
        self.events: list[dict[str, Any]] = []
        self.rules: list[dict[str, Any]] = []
        self.questions: list[dict[str, Any]] = []
        self.assets: list[dict[str, str]] = []
        self.screens: list[tuple[str, list[str]]] = []
        self.shots: list[dict[str, Any]] = []
        self._contract: dict[str, str] = {}
        self._question_ids: set[str] = set()
        self._question_texts: set[str] = set()
        self._screen_ids: set[str] = set()
        self._plans: dict[str, dict[str, Any]] = {}
        self._shot_names: set[str] = set()

    # -- contracts -------------------------------------------------------
    def _contract_name(self, base: str, want: str) -> str:
        candidate = re.sub(r"[^A-Za-z0-9_]", "_", base).strip("_") or want
        if not candidate or not candidate[0].isalpha():
            candidate = want + "_" + candidate
        if not _NAME_RE.match(candidate):
            candidate = want + "_" + _slug(candidate)
        name = candidate
        index = 2
        while name.casefold() in self._contract:
            name = f"{candidate}_{index}"
            index += 1
        self._contract[name.casefold()] = want
        return name

    def add_spec_contract(self, spec: dict[str, Any] | None) -> None:
        """Preserve contract entries the source importer already recovered."""
        if not isinstance(spec, dict):
            return
        for subject in spec.get("subjects") or []:
            if not isinstance(subject, dict) or not isinstance(subject.get("name"), str):
                continue
            name = str(subject["name"])
            if _NAME_RE.match(name) and name.casefold() not in self._contract:
                self._contract[name.casefold()] = "subject"
                self.subjects.append(dict(subject))
        for command in spec.get("commands") or []:
            if not isinstance(command, dict) or not isinstance(command.get("name"), str):
                continue
            name = str(command["name"])
            if _NAME_RE.match(name) and name.casefold() not in self._contract:
                self._contract[name.casefold()] = "command"
                self.commands.append(dict(command))
        for event in spec.get("events") or []:
            if not isinstance(event, dict) or not isinstance(event.get("name"), str):
                continue
            name = str(event["name"])
            if _NAME_RE.match(name) and name.casefold() not in self._contract:
                self._contract[name.casefold()] = "event"
                self.events.append(dict(event))
        for question in spec.get("open_questions") or []:
            if isinstance(question, dict):
                self.add_question(
                    _slug(question.get("id") or "q", fallback="q"),
                    _clean_text(question.get("question"), limit=240)
                    or "Imported source has an open design question",
                    severity=str(question.get("severity") or "normal"),
                    status=str(question.get("status") or "open"),
                    answer=_clean_text(question.get("answer"), limit=240) or None,
                )

    def add_question(
        self,
        question_id: str,
        question: str,
        *,
        severity: str = "normal",
        status: str = "open",
        answer: str | None = None,
    ) -> None:
        text = _clean_text(question, limit=240) or "TODO"
        if text.casefold() in self._question_texts:
            return
        base = _slug(question_id, fallback="q")
        candidate = base
        index = 2
        while candidate in self._question_ids:
            candidate = f"{base}_{index}"
            index += 1
        self._question_ids.add(candidate)
        self._question_texts.add(text.casefold())
        item: dict[str, Any] = {
            "id": candidate,
            "severity": "blocking" if severity == "blocking" else "normal",
            "status": status if status in ("open", "answered", "assumed") else "open",
            "question": text,
        }
        if answer:
            item["answer"] = _clean_text(answer, limit=240)
        self.questions.append(item)

    def _plan_widgets(self, node: dict[str, Any]) -> None:
        """Synthesise placeholder contract edges for recovered widgets."""
        node_id = node.get("id")
        typ = node.get("type")
        has_edges = bool(node.get("bind")) or bool(node.get("events"))
        plan: dict[str, Any] = {}
        if isinstance(node_id, str) and _ID_RE.match(node_id) and not has_edges:
            if typ in _CLICK_TYPES:
                command = self._contract_name("CMD_" + node_id.upper(), "command")
                self.commands.append({"name": command, "arg": "none", "exposed": True})
                plan["cmd"] = command
            elif typ in _VALUE_PROPS:
                subject = self._contract_name("state_" + node_id, "subject")
                props = node.get("props") or {}
                if typ in ("switch", "checkbox"):
                    subject_type = "bool"
                    init: Any = bool(props.get("checked", False))
                else:
                    subject_type = "int"
                    init = int(props.get("value", props.get("selected", 0)) or 0)
                entry: dict[str, Any] = {"name": subject, "type": subject_type, "init": init}
                if subject_type == "int":
                    low = props.get("min")
                    high = props.get("max")
                    if typ in ("dropdown", "roller"):
                        options = props.get("options") or []
                        low, high = 0, max(0, len(options) - 1)
                    if isinstance(low, int):
                        entry["min"] = low
                    if isinstance(high, int):
                        entry["max"] = high
                    if entry.get("min") is not None and init < entry["min"]:
                        entry["init"] = entry["min"]
                    if entry.get("max") is not None and entry["init"] > entry["max"]:
                        entry["init"] = entry["max"]
                self.subjects.append(entry)
                event = self._contract_name("EVT_" + node_id.upper(), "event")
                self.events.append({"name": event, "arg": "int", "exposed": True})
                plan["bind"] = {"subject": subject, "prop": _VALUE_PROPS[typ], "event": event}
                self.rules.append(
                    {
                        "on": {"kind": "event", "name": event},
                        "do": [{"target": subject, "op": "set", "value_from": "arg"}],
                    }
                )
        if plan:
            self._plans[node_id] = plan
        for child in node.get("children") or []:
            if isinstance(child, dict):
                self._plan_widgets(child)

    # -- styles / layout rendering --------------------------------------
    def _style_attrs(self, node: dict[str, Any]) -> list[str]:
        style = node.get("style")
        if not isinstance(style, dict):
            return []
        attrs: list[str] = []
        emitted: set[str] = set()
        for key, value in style.items():
            attr = IR_STYLE_ATTR.get(key)
            if attr is None or attr in emitted:
                continue
            rendered = self._style_value(attr, value)
            if rendered is None:
                continue
            emitted.add(attr)
            attrs.append(f"{attr}={_attr(rendered)}")
        return attrs

    def _style_value(self, attr: str, value: Any) -> Any:
        if attr in STYLE_COLORS:
            return self.theme.color_token(value)
        if attr == "font":
            return self.theme.font_token(value)
        if attr == "radius":
            if isinstance(value, int):
                return self.theme.radius_token(value)
            if isinstance(value, str) and value in self.theme.radius:
                return value
            return None
        if attr in STYLE_SPACES:
            if isinstance(value, int):
                return self.theme.space_token(value)
            if isinstance(value, str) and value in self.theme.space:
                return value
            return None
        if attr in STYLE_OPACITIES or attr in STYLE_INTS:
            return int(value) if isinstance(value, (int, float)) else value
        if isinstance(value, (str, int, float, bool)):
            return value
        return None

    def _layout_attrs(self, node: dict[str, Any], tag: str) -> list[str]:
        layout = node.get("layout")
        if not isinstance(layout, dict):
            return []
        attrs: list[str] = []
        if tag in ("col", "row"):
            gap = layout.get("gap")
            if isinstance(gap, int):
                attrs.append(f"gap={_attr(self.theme.space_token(gap))}")
            pad = layout.get("pad")
            if isinstance(pad, int):
                attrs.append(f"pad={_attr(self.theme.space_token(pad))}")
            if layout.get("align_main"):
                attrs.append(f"align-main={_attr(str(layout['align_main']).replace('_', '-'))}")
            if layout.get("align_cross"):
                attrs.append(f"align-cross={_attr(str(layout['align_cross']).replace('_', '-'))}")
            size = layout.get("size")
            if isinstance(size, list) and len(size) == 2:
                attrs.append(f"size={_attr(f'{int(size[0])} {int(size[1])}')}")
            return attrs
        if layout.get("type") == "abs":
            pos = layout.get("pos") or [0, 0]
            size = layout.get("size") or [self.width, self.height]
            if isinstance(pos, list) and len(pos) == 2 and isinstance(size, list) and len(size) == 2:
                attrs.extend(
                    [
                        f"x={_attr(int(pos[0]))}",
                        f"y={_attr(int(pos[1]))}",
                        f"w={_attr(max(1, int(size[0])))}",
                        f"h={_attr(max(1, int(size[1])))}",
                    ]
                )
        return attrs

    def _node_attrs(self, node: dict[str, Any], tag: str) -> list[str]:
        attrs: list[str] = []
        node_id = node.get("id")
        if isinstance(node_id, str) and _ID_RE.match(node_id):
            attrs.append(f"id={_attr(node_id)}")
        attrs.extend(self._layout_attrs(node, tag))
        attrs.extend(self._style_attrs(node))
        attrs.extend(self._props_attrs(node, tag))
        attrs.extend(self._edge_attrs(node))
        return attrs

    def _props_attrs(self, node: dict[str, Any], tag: str) -> list[str]:
        props = node.get("props") or {}
        if not isinstance(props, dict):
            return []
        attrs: list[str] = []
        if tag in ("label", "button", "checkbox"):
            text = props.get("text")
            if isinstance(text, str) and text:
                attrs.append(f"text={_attr(text)}")
            if tag == "checkbox":
                checked = props.get("checked")
                if isinstance(checked, bool):
                    attrs.append(f"checked={_attr('true' if checked else 'false')}")
        if tag in ("slider", "arc", "bar"):
            for key in ("min", "max", "value"):
                if isinstance(props.get(key), int):
                    attrs.append(f"{key}={_attr(props[key])}")
        if tag == "switch":
            checked = props.get("checked")
            if isinstance(checked, bool):
                attrs.append(f"checked={_attr('true' if checked else 'false')}")
        if tag in ("dropdown", "roller"):
            options = props.get("options")
            if isinstance(options, list) and options:
                attrs.append(f"options={_attr(','.join(_clean_text(o, limit=40) for o in options))}")
            if isinstance(props.get("selected"), int):
                attrs.append(f"selected={_attr(props['selected'])}")
            if tag == "roller" and isinstance(props.get("visible_rows"), int):
                attrs.append(f"visible-rows={_attr(props['visible_rows'])}")
        if tag == "led":
            color = props.get("color")
            if color:
                attrs.append(f"color={_attr(color)}")
        if tag == "line" and props.get("points"):
            points = props["points"]
            if isinstance(points, list):
                try:
                    text = " ".join(f"{int(p[0])},{int(p[1])}" for p in points if len(p) == 2)
                except (TypeError, ValueError):
                    text = ""
                if text:
                    attrs.append(f"points={_attr(text)}")
        return attrs

    def _edge_attrs(self, node: dict[str, Any]) -> list[str]:
        node_id = node.get("id")
        bind = node.get("bind")
        if isinstance(bind, dict) and isinstance(bind.get("subject"), str):
            attrs = [f"bind={_attr(bind['subject'])}"]
            if bind.get("prop"):
                attrs.append(f"prop={_attr(bind['prop'])}")
            if bind.get("fmt"):
                attrs.append(f"fmt={_attr(bind['fmt'])}")
            return attrs
        events = node.get("events")
        if isinstance(events, list) and events:
            edge = events[0]
            if isinstance(edge, dict):
                on = EVENT_ATTR.get(str(edge.get("on") or ""))
                attrs = []
                if on:
                    attrs.append(f"on={_attr(on)}")
                if isinstance(edge.get("cmd"), str):
                    attrs.append(f"cmd={_attr(edge['cmd'])}")
                elif isinstance(edge.get("event"), str):
                    attrs.append(f"event={_attr(edge['event'])}")
                return attrs
        plan = self._plans.get(node_id) if isinstance(node_id, str) else None
        if not isinstance(plan, dict):
            return []
        if plan.get("cmd"):
            return [f"cmd={_attr(plan['cmd'])}"]
        binding = plan.get("bind")
        if isinstance(binding, dict):
            attrs = [
                f"bind={_attr(binding['subject'])}",
                f"prop={_attr(binding['prop'])}",
            ]
            if binding.get("event"):
                attrs.append(f"event={_attr(binding['event'])}")
            return attrs
        return []

    # -- screens ---------------------------------------------------------
    def _tag_for(self, node: dict[str, Any]) -> str:
        typ = node.get("type") if isinstance(node.get("type"), str) else "obj"
        layout = node.get("layout") if isinstance(node.get("layout"), dict) else {}
        if typ == "obj":
            if layout.get("type") == "flex":
                return "row" if layout.get("dir") == "row" else "col"
            return "abs" if node.get("children") else "obj"
        return typ if typ in ui_vocab.NODE_TAGS else "obj"

    def _emit_node(self, node: dict[str, Any], indent: int) -> list[str]:
        tag = self._tag_for(node)
        attrs = self._node_attrs(node, tag)
        pad = " " * indent
        head = f"{pad}<{tag}" + ((" " + " ".join(attrs)) if attrs else "") + ">"
        children = [c for c in (node.get("children") or []) if isinstance(c, dict)]
        if not children:
            return [head[:-1] + "/>"]
        lines = [head]
        for child in children:
            lines.extend(self._emit_node(child, indent + 2))
        lines.append(f"{pad}</{tag}>")
        return lines

    def add_spec_screens(self, spec: dict[str, Any] | None) -> int:
        """Translate importer IR screens into markup and contract placeholders."""
        if not isinstance(spec, dict):
            return 0
        screens = [s for s in (spec.get("screens") or []) if isinstance(s, dict)]
        if not screens:
            return 0
        self.add_spec_contract(spec)
        self.theme.add_spec_theme(spec)
        for index, screen in enumerate(screens):
            root = screen.get("root")
            if not isinstance(root, dict):
                continue
            screen_id = _slug(screen.get("id"), fallback=f"screen_{len(self.screens) + 1}")
            screen_id = self._unique_screen_id(screen_id)
            self._plan_widgets(root)
            body = ["    <screen id=" + _attr(screen_id) + ">"]
            body.append(
                "      "
                + _comment(
                    "Imported source: recovered geometry/text only; events and assets need review."
                )
            )
            body.extend(self._emit_node(root, 6))
            body.append("    </screen>")
            self.screens.append((screen_id, body))
            self._add_shot(screen_id)
        return len(screens)

    def _unique_screen_id(self, base: str) -> str:
        candidate = base
        index = 2
        while candidate in self._screen_ids:
            candidate = f"{base}_{index}"
            index += 1
        self._screen_ids.add(candidate)
        return candidate

    def _add_shot(self, screen_id: str) -> None:
        name = f"{screen_id}_idle"
        if name in self._shot_names:
            return
        self._shot_names.add(name)
        self.shots.append({"name": name, "screen": screen_id})

    def add_placeholder_screen(
        self,
        *,
        screen_id: str,
        title: str,
        body_lines: list[str],
        comments: list[str],
        todo: list[str] | None = None,
    ) -> str:
        """Emit a flex column placeholder screen with a title + TODO content."""
        screen_id = self._unique_screen_id(_slug(screen_id, fallback="home"))
        lines = ["    <screen id=" + _attr(screen_id) + ">"]
        lines.extend(f"      {_comment(text)}" for text in comments)
        lines.append('      <col pad="md" gap="md">')
        lines.append(
            "        <label id="
            + _attr(f"{screen_id}_title")
            + f" text={_attr(title or 'Draft screen')} font=\"title\" text-color=\"text\"/>"
        )
        for line in body_lines:
            lines.append(f"        {line}")
        for index, text in enumerate(todo or [], start=1):
            lines.append(
                "        <label id="
                + _attr(f"{screen_id}_todo_{index}")
                + f" text={_attr('TODO: ' + text)} font=\"body\" text-color=\"muted\"/>"
            )
        lines.append("      </col>")
        lines.append("    </screen>")
        self.screens.append((screen_id, lines))
        self._add_shot(screen_id)
        return screen_id

    # -- evidence adapters ----------------------------------------------
    def add_lvgl_c(self, project: Project, items: list[dict[str, Any]]) -> int:
        """Reuse the source-level C importer, then translate its IR to markup."""
        imported = 0
        for item in items:
            raw = item.get("path")
            if not isinstance(raw, str) or not raw:
                self.issues.append(
                    DraftIssue(
                        "warning",
                        "DRAFT005",
                        "lvgl-c evidence item has no path",
                        "re-run `aiui design ingest` so evidence.json records the source path",
                    )
                )
                continue
            path = (project.root / raw).resolve()
            if not path.exists():
                self.issues.append(
                    DraftIssue(
                        "warning",
                        "DRAFT005",
                        f"lvgl-c evidence file not found: {raw}",
                        "restore the file or re-run `aiui design ingest`",
                        source=raw,
                    )
                )
                continue
            source_dir = path if path.is_dir() else path.parent
            try:
                report = importers.import_lvgl_c(
                    project,
                    source_dir,
                    name="imported",
                    width=self.width,
                    height=self.height,
                )
                spec_path = Path(report["spec"])
                spec = json.loads(spec_path.read_text(encoding="utf-8"))
            except AIUIError as exc:
                self.issues.append(
                    DraftIssue(
                        "warning",
                        "DRAFT006",
                        f"LVGL C importer could not read {raw}: {exc.message}",
                        exc.hint or "check the exporter naming/init convention",
                        source=raw,
                    )
                )
                continue
            except (OSError, ValueError, KeyError) as exc:
                self.issues.append(
                    DraftIssue(
                        "warning",
                        "DRAFT006",
                        f"LVGL C importer failed for {raw}: {exc}",
                        "re-export from the IDE, then re-run the draft",
                        source=raw,
                    )
                )
                continue
            imported += self.add_spec_screens(spec)
        return imported

    def add_figma(self, project: Project, items: list[dict[str, Any]]) -> int:
        """Reuse the Figma document converter for a local document export."""
        imported = 0
        for item in items:
            raw = item.get("path")
            if not isinstance(raw, str) or not raw:
                self.issues.append(
                    DraftIssue(
                        "warning",
                        "DRAFT004",
                        "figma evidence has no local document path",
                        "export the Figma page JSON and ingest it, or use `aiui import figma`",
                    )
                )
                continue
            path = project.root / raw
            if not path.is_file():
                self.issues.append(
                    DraftIssue(
                        "warning",
                        "DRAFT005",
                        f"figma document not found: {raw}",
                        "export the page JSON into the project and re-run `aiui design ingest`",
                        source=raw,
                    )
                )
                continue
            try:
                document = json.loads(path.read_text(encoding="utf-8"))
                spec = importers.figma_document_to_spec(
                    document,
                    name="imported",
                    width=self.width,
                    height=self.height,
                )
            except AIUIError as exc:
                self.issues.append(
                    DraftIssue(
                        "warning",
                        "DRAFT006",
                        f"Figma importer failed for {raw}: {exc.message}",
                        exc.hint or "export the page/frame with absolute bounding boxes",
                        source=raw,
                    )
                )
                continue
            except (OSError, ValueError) as exc:
                self.issues.append(
                    DraftIssue(
                        "warning",
                        "DRAFT006",
                        f"Figma document unreadable for {raw}: {exc}",
                        "export the page JSON again",
                        source=raw,
                    )
                )
                continue
            imported += self.add_spec_screens(spec)
        return imported

    def add_html(self, project: Project, items: list[dict[str, Any]]) -> int:
        """One basic screen from a foreign HTML reference + a review question."""
        item = items[0]
        raw = item.get("path") if isinstance(item.get("path"), str) else ""
        html = _read_text(project.root / raw) if raw else ""
        extracted = item.get("extracted") if isinstance(item.get("extracted"), dict) else {}
        title = _html_title(html, str(extracted.get("title") or "") or "HTML reference")
        visible = _extract_visible_text(html) if html else [title]
        if not visible:
            visible = [title]
        body: list[str] = []
        seen = set()
        for index, text in enumerate(visible[1:8], start=1):
            key = text.casefold()
            if key in seen:
                continue
            seen.add(key)
            body.append(
                "<label id="
                + _attr(f"html_{_slug(text, fallback='text', limit=20)}")
                + f" text={_attr(text)} font=\"body\" text-color=\"text\"/>"
            )
        elements = extracted.get("elements") if isinstance(extracted.get("elements"), dict) else {}
        body.append(
            "<label id=\"html_note\" text="
            + _attr(
                "Placeholder from an HTML reference "
                f"({elements.get('buttons', 0)} button(s), {elements.get('inputs', 0)} input(s)): "
                "replace with LVGL widgets."
            )
            + " font=\"body\" text-color=\"muted\"/>"
        )
        screen_id = self.add_placeholder_screen(
            screen_id=_slug(title, fallback="home"),
            title=title,
            body_lines=body,
            comments=[
                f"HTML reference: {raw or 'evidence item ' + str(item.get('id') or '?')}",
                "Foreign HTML is pixel/behaviour reference only; rebuild the layout with LVGL widgets.",
            ],
            todo=["Wire each recovered control to a subject/command", "Confirm display size and touch model"],
        )
        self.add_question(
            "q_html_states",
            "这个 HTML 参考里哪些状态/屏幕要纳入 MVP？",
            severity="blocking",
        )
        self.add_question(
            "q_html_assets",
            "HTML 里的图片/字体素材如何交付（文件、许可证）？",
            severity="normal",
        )
        return 1

    def add_image_note(self, project: Project, images: list[dict], notes: list[dict]) -> int:
        """Placeholder screen seeded by the notes + reference-image metadata."""
        note_excerpt = ""
        note_path = ""
        for item in notes:
            raw = item.get("path") if isinstance(item.get("path"), str) else ""
            extracted = item.get("extracted") if isinstance(item.get("extracted"), dict) else {}
            excerpt = extracted.get("excerpt")
            if not isinstance(excerpt, str) or not excerpt.strip():
                excerpt = _read_text(project.root / raw, limit=2000) if raw else ""
            if excerpt.strip():
                note_excerpt = excerpt
                note_path = raw
                break
        title = _heading_from_text(note_excerpt, "Draft screen")
        body: list[str] = []
        image_paths: list[str] = []
        for index, item in enumerate(images, start=1):
            raw = item.get("path") if isinstance(item.get("path"), str) else ""
            extracted = item.get("extracted") if isinstance(item.get("extracted"), dict) else {}
            dims = extracted.get("dimensions")
            size_text = f" {dims[0]}×{dims[1]}" if isinstance(dims, list) and len(dims) == 2 else ""
            image_paths.append(f"{raw or 'image ' + str(index)}{size_text}")
            dimensions = f" {dims[0]}×{dims[1]}" if isinstance(dims, list) and len(dims) == 2 else ""
            body.append(
                "<label id="
                + _attr(f"image_{index}_placeholder")
                + f" text={_attr(f'IMAGE REFERENCE {index}{dimensions} — reproduce as LVGL widgets')}"
                + " font=\"body\" text-color=\"muted\"/>"
            )
        text_lines = [
            line.strip().lstrip("#").strip()
            for line in (note_excerpt or "").splitlines()
            if line.strip()
        ][1:6]
        for index, text in enumerate(text_lines, start=1):
            body.append(
                "<label id="
                + _attr(f"note_{index}")
                + f" text={_attr(text)} font=\"body\" text-color=\"text\"/>"
            )
        if not body:
            body.append(
                '<label id="note_placeholder" text="Empty draft: add the real layout here"'
                ' font="body" text-color="muted"/>'
            )
        comments = []
        if note_path:
            comments.append(f"Notes: {note_path}")
        for image_path in image_paths:
            comments.append(f"Reference image: {image_path}")
        if not comments:
            comments.append("Draft placeholder: no readable text was recovered from the evidence")
        self.add_placeholder_screen(
            screen_id="home",
            title=title,
            body_lines=body,
            comments=comments,
            todo=[
                "Replace placeholder labels with the real LVGL layout",
                "Confirm every interaction and its command/event",
            ],
        )
        self.add_question(
            "q_image_layout",
            "参考图的布局/尺寸如何落到目标屏幕？(元素坐标与分辨率)",
            severity="blocking",
        )
        self.add_question(
            "q_image_states",
            "参考图对应哪些屏幕/状态，是否需要导航？",
            severity="blocking",
        )
        self.add_question(
            "q_image_interactions",
            "图中哪些元素可点击/可拖动，分别触发什么命令或事件？",
            severity="blocking",
        )
        return 1

    # -- top-level assembly ---------------------------------------------
    def prepare(self) -> None:
        """Guarantee the theme invariants the frontend requires."""
        if not self.theme.fonts:
            self.theme.fonts["body"] = {"builtin": "Montserrat", "size": 16}

    def render(self) -> str:
        self.prepare()
        lines: list[str] = []
        lines.append(
            "<ui version="
            + _attr(ui_markup.MARKUP_VERSION)
            + " lvgl="
            + _attr(ui_markup.LVGL_VERSION)
            + " name="
            + _attr(self.name)
            + " width="
            + _attr(self.width)
            + " height="
            + _attr(self.height)
            + ' color-depth="16" input="touch" language="en">'
        )
        lines.append("")
        lines.append(
            "  <!-- AIUI UI-MARKUP v1 draft generated by aiui.ui_draft.draft_from_evidence()."
        )
        lines.append(
            "       Placeholders and TODO questions are intentional: edit this markup,"
        )
        lines.append(
            "       never hand-edit or hand-write the compiled IR. -->"
        )
        for note in self.header_comments:
            lines.append(f"  {_comment(note)}")
        lines.append("")
        lines.extend(self.theme.render())
        lines.append("")
        if self.assets:
            lines.append("  <assets>")
            for asset in self.assets:
                parts = [f"id={_attr(asset['id'])}"]
                if asset.get("path"):
                    parts.append(f"path={_attr(asset['path'])}")
                if asset.get("origin"):
                    parts.append(f"origin={_attr(asset['origin'])}")
                if asset.get("license"):
                    parts.append(f"license={_attr(asset['license'])}")
                lines.append(f"    <image {' '.join(parts)}/>")
            lines.append("  </assets>")
            lines.append("")
        if self.subjects:
            lines.append("  <subjects>")
            for subject in self.subjects:
                parts = [f"name={_attr(subject['name'])}", f"type={_attr(subject['type'])}"]
                for key in ("init", "min", "max", "unit", "max-len"):
                    value = subject.get(key)
                    if isinstance(value, (int, str)) and not isinstance(value, bool):
                        attr = key if key != "max_len" else "max-len"
                        parts.append(f"{attr}={_attr(value)}")
                if subject.get("exposed") is False:
                    parts.append('exposed="false"')
                lines.append(f"    <subject {' '.join(parts)}/>")
            lines.append("  </subjects>")
            lines.append("")
        if self.commands:
            lines.append("  <commands>")
            for command in self.commands:
                parts = [f"name={_attr(command['name'])}"]
                if command.get("arg") and command["arg"] != "none":
                    parts.append(f"arg={_attr(command['arg'])}")
                if command.get("exposed") is False:
                    parts.append('exposed="false"')
                lines.append(f"    <command {' '.join(parts)}/>")
            lines.append("  </commands>")
            lines.append("")
        if self.events:
            lines.append("  <events>")
            for event in self.events:
                parts = [f"name={_attr(event['name'])}"]
                if event.get("arg") and event["arg"] != "none":
                    parts.append(f"arg={_attr(event['arg'])}")
                if event.get("exposed") is False:
                    parts.append('exposed="false"')
                lines.append(f"    <event {' '.join(parts)}/>")
            lines.append("  </events>")
            lines.append("")
        if self.screens:
            lines.append("  <screens>")
            for _screen_id, body in self.screens:
                lines.extend(body)
                lines.append("")
            lines.append("  </screens>")
            lines.append("")
        if self.rules:
            lines.append("  <rules>")
            for rule in self.rules:
                on = rule["on"]
                rule_on = "{}:{}".format(on["kind"], on["name"])
                lines.append(f"    <rule on={_attr(rule_on)}>")
                for op in rule["do"]:
                    parts = [f"target={_attr(op['target'])}", f"op={_attr(op['op'])}"]
                    if "value" in op:
                        value = op["value"]
                        if isinstance(value, bool):
                            value = "true" if value else "false"
                        parts.append(f"value={_attr(value)}")
                    elif "value_from" in op:
                        parts.append(f"value-from={_attr(op['value_from'])}")
                    lines.append(f"      <set {' '.join(parts)}/>")
                lines.append("    </rule>")
            lines.append("  </rules>")
            lines.append("")
        if self.shots:
            lines.append("  <shots>")
            for shot in self.shots:
                lines.append(f"    <shot name={_attr(shot['name'])} screen={_attr(shot['screen'])}/>")
            lines.append("  </shots>")
            lines.append("")
        if self.questions:
            lines.append("  <questions>")
            for question in self.questions:
                parts = [
                    f"id={_attr(question['id'])}",
                    f"severity={_attr(question['severity'])}",
                    f"status={_attr(question['status'])}",
                ]
                if question.get("question"):
                    parts.append(f"question={_attr(question['question'])}")
                if question.get("answer"):
                    parts.append(f"answer={_attr(question['answer'])}")
                lines.append(f"    <question {' '.join(parts)}/>")
            lines.append("  </questions>")
            lines.append("")
        lines.append("</ui>")
        lines.append("")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Evidence loading / classification
# ---------------------------------------------------------------------------


def _load_evidence(project: Project) -> tuple[list[dict[str, Any]], list[DraftIssue]]:
    issues: list[DraftIssue] = []
    path = project.evidence_path
    if not path.is_file():
        issues.append(
            DraftIssue(
                "warning",
                "DRAFT001",
                f"no evidence file at {project.rel(path)}",
                "run `aiui design ingest --project <dir> <inputs>` first; a bare skeleton draft was produced",
            )
        )
        return [], issues
    try:
        data = read_json(path, what="evidence")
    except AIUIError as exc:
        issues.append(
            DraftIssue(
                "warning",
                "DRAFT002",
                f"evidence file is unreadable: {exc.message}",
                exc.hint or "fix or regenerate design/evidence.json",
            )
        )
        return [], issues
    if not isinstance(data, dict):
        issues.append(
            DraftIssue(
                "warning",
                "DRAFT002",
                "evidence file must be a JSON object with an items[] list",
                "regenerate it with `aiui design ingest`",
            )
        )
        return [], issues
    items = data.get("items")
    if not isinstance(items, list):
        issues.append(
            DraftIssue(
                "warning",
                "DRAFT002",
                "evidence object has no items[] list",
                "regenerate it with `aiui design ingest`",
            )
        )
        return [], issues
    clean = [item for item in items if isinstance(item, dict)]
    if not clean:
        issues.append(
            DraftIssue(
                "warning",
                "DRAFT003",
                "evidence has no items to draft from",
                "ingest at least one image/note/HTML/C input",
            )
        )
    return clean, issues


def _sort_key(item: dict[str, Any]) -> tuple[str, str, str]:
    return (
        str(item.get("path") or ""),
        str(item.get("kind") or ""),
        str(item.get("id") or ""),
    )


def _group(items: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {kind: [] for kind in SUPPORTED_KINDS}
    for item in items:
        kind = item.get("kind")
        if isinstance(kind, str) and kind in grouped:
            grouped[kind].append(item)
        elif kind == "file" or isinstance(kind, str):
            continue
    for kind in grouped:
        grouped[kind].sort(key=_sort_key)
    return grouped


def _question_seed_text(item: dict[str, Any]) -> list[str]:
    raw = item.get("questions")
    if not isinstance(raw, list):
        return []
    out = []
    for question in raw:
        if isinstance(question, str):
            text = _clean_text(question, limit=200)
            if text:
                out.append(text)
    return out


def _display_from_project(project: Project, width: int | None, height: int | None) -> tuple[int, int, str | None]:
    if width is not None and height is not None:
        return max(64, int(width)), max(64, int(height)), None
    if project.spec_path.is_file():
        try:
            spec = project.load_spec()
        except AIUIError:
            spec = None
        if isinstance(spec, dict):
            display = (spec.get("meta") or {}).get("display") or {}
            spec_name = (spec.get("meta") or {}).get("name")
            if isinstance(display.get("width"), int) and isinstance(display.get("height"), int):
                return (
                    int(width if width is not None else display["width"]),
                    int(height if height is not None else display["height"]),
                    spec_name if isinstance(spec_name, str) else None,
                )
    return (
        max(64, int(width if width is not None else DEFAULT_WIDTH)),
        max(64, int(height if height is not None else DEFAULT_HEIGHT)),
        None,
    )


def _populate_questions(
    builder: _Builder,
    items: list[dict[str, Any]],
    grouped: dict[str, list[dict[str, Any]]],
    recovered: int,
) -> None:
    """Report unsupported inputs and seed the draft's TODO questions."""
    # Anything we cannot interpret is reported, never raised.
    for item in items:
        kind = item.get("kind")
        if isinstance(kind, str) and kind in SUPPORTED_KINDS:
            continue
        label = kind if isinstance(kind, str) and kind else "unknown"
        builder.issues.append(
            DraftIssue(
                "warning",
                "DRAFT004",
                f"unsupported input kind {label!r} ignored by the draft adapter",
                "supported: image, note, html, lvgl-c, figma; convert the file or describe it in a note",
                source=str(item.get("path") or ""),
            )
        )

    # Evidence questions become open markup questions (deterministic order).
    for item in sorted(items, key=_sort_key):
        for index, text in enumerate(_question_seed_text(item)):
            builder.add_question(
                f"q_{_slug(item.get('kind') or 'input', fallback='input', limit=12)}_"
                f"{_slug(item.get('id') or index, fallback='item', limit=12)}",
                text,
            )

    if not builder.screens:
        builder.add_placeholder_screen(
            screen_id="home",
            title="Draft screen",
            body_lines=[
                '<label id="draft_hint" text="No supported input was recovered; start this layout here"'
                ' font="body" text-color="muted"/>'
            ],
            comments=[
                "Fallback skeleton: the evidence had no image/note/HTML/LVGL-C/Figma input"
                " this draft could interpret."
            ],
            todo=["Add the real screen content", "Declare subjects/commands/events in the grill"],
        )
        builder.add_question(
            "q_inputs",
            "目标屏幕长什么样？请提供图片/HTML/既有工程或文字描述。",
            severity="blocking",
        )

    if recovered:
        if "q_interactions" not in builder._question_ids:
            builder.add_question(
                "q_interactions",
                f"C/Figma 导入恢复了 {recovered} 个屏幕：每个按钮对应什么命令？"
                "每个滑杆/开关写哪个 subject？占位 contract 请确认或改名。",
                severity="blocking",
            )
        if "q_fonts" not in builder._question_ids:
            builder.add_question(
                "q_fonts",
                "原工程的字体文件在哪里？没有的话是否接受内置 Montserrat？",
            )
        if "q_assets" not in builder._question_ids:
            builder.add_question(
                "q_assets",
                "原工程的图片/图标如何处理（提供文件 / 程序化生成 / 文字替代）？",
            )

    for item in grouped["note"]:
        builder.add_question(
            f"q_note_{_slug(item.get('id') or '1', fallback='note', limit=16)}",
            "笔记里的描述是否都已覆盖？还有哪些屏幕/状态/边界情况？",
        )


def _compile_draft(
    project: Project, markup: str, builder: _Builder
) -> tuple[ui_markup.Diagnostics, dict[str, Any] | None]:
    """Compile the draft through the A frontend; never let it raise."""
    try:
        ir, diagnostics = ui_markup.compile_markup(
            markup,
            project=project,
            source_name=f"design/{DRAFT_FILENAME}",
        )
        return diagnostics, ir
    except Exception as exc:  # noqa: BLE001 - defensive: the API must not raise
        diagnostics = ui_markup.Diagnostics()
        diagnostics.error(
            "DRAFT007",
            f"design/{DRAFT_FILENAME}",
            1,
            1,
            "/",
            f"markup frontend raised unexpectedly: {exc}",
            "this is an aiui bug; report it with the draft markup",
        )
        builder.issues.append(
            DraftIssue(
                "error",
                "DRAFT007",
                f"markup frontend raised unexpectedly: {exc}",
                "report the generated markup + traceback to the aiui maintainers",
            )
        )
        return diagnostics, None


def draft_from_evidence(
    project: Project,
    *,
    name: str | None = None,
    width: int | None = None,
    height: int | None = None,
    write: bool = False,
    output: str | Path | None = None,
) -> Draft:
    """Build a first AIUI-UI-MARKUP draft from the project's evidence.

    See the module docstring for the contract.  The returned markup is compiled
    through :func:`aiui.ui_markup.compile_markup` before it is handed back, so
    ``draft.diagnostics`` always reflects workstream A's verdict.
    """
    project.ensure_layout()
    items, issues = _load_evidence(project)
    grouped = _group(items)
    display_width, display_height, spec_name = _display_from_project(project, width, height)

    builder = _Builder(
        name=_clean_text(name or spec_name or "draft", limit=80) or "draft",
        width=display_width,
        height=display_height,
    )
    builder.issues.extend(issues)
    if project.spec_path.is_file():
        # An existing spec is the strongest evidence for display/theme tokens.
        try:
            builder.theme.add_spec_theme(project.load_spec())
        except AIUIError as exc:
            builder.issues.append(
                DraftIssue(
                    "warning",
                    "DRAFT002",
                    f"existing prototype.spec.json is unreadable: {exc.message}",
                    "fix the spec or re-run `aiui design new`",
                )
            )
    builder.header_comments.append(
        "input kinds: "
        + ", ".join(f"{kind} x{len(grouped[kind])}" for kind in SUPPORTED_KINDS if grouped[kind])
        if any(grouped[kind] for kind in SUPPORTED_KINDS)
        else "input kinds: none"
    )

    imported_c = builder.add_lvgl_c(project, grouped["lvgl-c"])
    imported_figma = builder.add_figma(project, grouped["figma"])
    recovered = imported_c + imported_figma
    if grouped["html"]:
        builder.add_html(project, grouped["html"])
    if not recovered and not grouped["html"] and (grouped["image"] or grouped["note"]):
        builder.add_image_note(project, grouped["image"], grouped["note"])

    _populate_questions(builder, items, grouped, recovered)
    markup = builder.render()
    diagnostics, ir = _compile_draft(project, markup, builder)
    draft = Draft(
        name=builder.name,
        width=builder.width,
        height=builder.height,
        markup=markup,
        diagnostics=diagnostics,
        issues=builder.issues,
        sources={kind: len(grouped[kind]) for kind in SUPPORTED_KINDS if grouped[kind]},
        screens=[screen_id for screen_id, _body in builder.screens],
        ir=ir,
    )
    if write:
        draft.save(project, output)
    return draft
