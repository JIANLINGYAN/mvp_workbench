"""Human-origin approval receipts, build consistency and the static design audit.

This module owns the *content* of the approval gate introduced by LIVE-API v1
(``middleware/docs/LIVE-API.md`` §4).  It is used from three places:

* the live console (``live_api.LiveSession``) writes/validates the receipt
  through :class:`ReceiptBackend`, the adapter matching E's tiny
  ``validate(receipt) -> [str]`` / ``write(project, receipt) -> (rel, sha)``
  protocol;
* the CLI gate (``proto.approve``, ``extract``, ``gen``, ``lint``) validates the
  receipt, the deterministic artifacts and the approval ledger;
* the static completeness audit (``audit_model``) is shared by
  ``design check`` / ``design approve`` / ``lint`` / ``extract``.

Design truth
------------

A project is in **live mode** when it has ``design/*.ui.xml`` (UI-MARKUP v1).
The live artifact chain is::

    design/app.ui.xml --sha256--> receipt.spec_sha256
        --compile(A)+serialize(B)--> deterministic ui.bin --sha256--> receipt.ui_bin_sha256
        .aiui/live/build/aiui_live_sim --sha256--> receipt.build_sha256

``design approve --receipt <file>`` freezes ``design/approved/{app.ui.xml, ui.bin,
receipt.json}`` plus ``approval.json`` (receipt/build/coverage hashes).  It never
writes the legacy ``prototype.html`` and never requires it.

A project without markup is the **legacy HTML** path.  Legacy approvals created
before this module are still checked with the old HTML hash rules, but every
caller emits an explicit ``GATE_LEGACY`` warning telling the user to migrate.
No *new* approval can be created without a receipt: ``proto.approve`` always
requires one (and a receipt can only be validated against a live markup design).

Receipt evidence (all enforced here, in addition to LIVE-API §4)
----------------------------------------------------------------

* schema ``aiui.live_receipt/1``; phrase/reviewer non-empty; channel
  ``live-console``; markup/lvgl versions;
* ``spec_sha256`` equals sha256(design/app.ui.xml) and ``ui_bin_sha256`` equals
  the deterministic ``ui.bin`` compiled from that markup;
* ``build_sha256`` equals sha256(.aiui/live/build/aiui_live_sim) (the reviewed build);
  a placeholder ``build-pending``/``ui-bin-pending`` hash from a stub session is
  rejected as forged;
* every screen has a reviewed shot in ``design/shots/index.json``; the index
  carries the same spec/ui_bin/build hashes; shot bytes match both the index and
  the receipt (stale or swapped screenshots are rejected);
* the trace file exists under ``design/traces/``, matches its recorded sha256,
  was recorded against the same design (when it records ``spec_sha256``) and
  only references widgets/commands/events/subjects that exist;
* coverage: counts match the current design; every interactive widget, command
  and event is exercised by a scenario or the trace, or has an explicit waiver
  with a reason confirmed by a human (``by`` not empty / not an agent);
* session: nonce format, ``started_at <= approved_at``, session length and
  receipt age within the TTL (default 30 minutes, ``AIUI_RECEIPT_TTL_MINUTES``
  overrides for CLI checks), and nonce single-use through the approval ledger
  ``.aiui/receipt_ledger.json``.

Threat model (no cryptographic claim)
-------------------------------------

A receipt is **not** a cryptographic signature.  The gate is designed to stop
*accidental* and *agent self-approval*: there is no CLI/MCP command that mints a
receipt, ``--confirmation`` alone is rejected, stale/forged artifacts are
rejected by deterministic hashes, and every accepted receipt is recorded in the
ledger so it cannot be replayed.  A local process that can rewrite
``design/approved/*`` and ``.aiui/receipt_ledger.json`` with a hand-crafted
receipt can still forge a complete approval record; that is tampering with the
approval log, outside the scope of LIVE-API §6 ("对抗本机恶意进程不在范围内").
Keeping the ledger next to the approval and auditing the receipt + trace is what
makes such tampering visible.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

from .errors import AIUIError
from .hashing import sha256_bytes, sha256_file, sha256_text, sha256_value
from .jsonio import read_json
from .paths import Project

# ---------------------------------------------------------------------------
# constants
# ---------------------------------------------------------------------------

RECEIPT_SCHEMA = "aiui.live_receipt/1"
TRACE_SCHEMA = "aiui.live_trace/1"
MARKUP_VERSION = 1
LVGL_VERSION = "9.5.0"

LIVE_SIM_REL = ".aiui/live/build/aiui_live_sim"
RECEIPT_REL = "design/approved/receipt.json"
APPROVAL_REL = "design/approved/approval.json"
APPROVED_MARKUP_REL = "design/approved/app.ui.xml"
APPROVED_UI_BIN_REL = "design/approved/ui.bin"
SHOTS_INDEX_REL = "design/shots/index.json"
TRACE_DIR_REL = "design/traces"
LEDGER_REL = ".aiui/receipt_ledger.json"

#: Fallback values used by the live console when no real compiler/build ran.
#: A receipt carrying these is explicitly rejected by the gate.
PENDING_UI_BIN_SHA256 = sha256_bytes(b"ui-bin-pending")
PENDING_BUILD_SHA256 = sha256_bytes(b"build-pending")

DEFAULT_TTL_MINUTES = 30.0
#: Allowed skew between the receipt's ``created_at`` and ``session.approved_at``.
CREATED_AT_SKEW_SECONDS = 300.0
#: Allowed clock skew for a timestamp "in the future".
FUTURE_SKEW_SECONDS = 300.0

INTERACTIVE_TAGS = {
    "button", "slider", "arc", "bar", "switch", "checkbox", "dropdown", "roller",
}
PLACEHOLDER_RE = re.compile(
    r"\b(?:TODO|TBD|FIXME|XXX|WIP|Lorem ipsum|placeholder|coming soon|sample text)\b",
    re.I,
)
RULES_JS_RAW_RE = re.compile(r"<rules_js\b|rules_js\s*=")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
NONCE_RE = re.compile(r"^[0-9a-f]{16,128}$")
SCREEN_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")

#: lint issue codes for the static completeness audit (L020..L027).
AUDIT_WIDGET_COVERAGE = "L020"
AUDIT_SUBJECT_UNBOUND = "L021"
AUDIT_COMMAND_PRODUCER = "L022"
AUDIT_COMMAND_CONSUMER = "L023"
AUDIT_EVENT_PRODUCER = "L024"
AUDIT_EVENT_CONSUMER = "L025"
AUDIT_PLACEHOLDER = "L026"
AUDIT_RULES_JS = "L027"

LEGACY_CODE = "GATE_LEGACY"

#: Fields the receipt backend requires (kept in sync with E's protocol).
RECEIPT_REQUIRED = {
    "schema", "spec_sha256", "ui_bin_sha256", "build_sha256", "markup_version",
    "lvgl_version", "screens", "coverage", "trace", "phrase", "reviewer",
    "channel", "session", "created_at",
}
COVERAGE_INT_FIELDS = ("interactive_widgets", "exercised", "commands", "events", "scenarios")


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def now_iso() -> str:
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def _rel(project: Project | Path, path: Path) -> str:
    root = project.root if isinstance(project, Project) else Path(project)
    try:
        return str(Path(path).resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)


def _parse_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return parsed


def _ttl_minutes(value: float | None = None) -> float:
    if value is not None:
        return float(value)
    env = os.environ.get("AIUI_RECEIPT_TTL_MINUTES", "").strip()
    if env:
        try:
            return max(1.0, float(env))
        except ValueError:
            pass
    return DEFAULT_TTL_MINUTES


def legacy_warning() -> dict[str, str]:
    """The explicit warning attached to every accepted legacy HTML approval."""
    return {
        "code": LEGACY_CODE,
        "message": (
            "legacy HTML approval without a live console receipt; only the old "
            "HTML/spec hash checks were applied (no receipt, coverage or build proof)"
        ),
        "hint": (
            "migrate to the live flow: add design/app.ui.xml, run `aiui live`, "
            "let the human approve in the console, then run "
            "`aiui design approve --receipt design/approved/receipt.json`"
        ),
    }


# ---------------------------------------------------------------------------
# design source discovery (live = markup, legacy = HTML spec)
# ---------------------------------------------------------------------------


def markup_path(project: Project | str | Path) -> Path | None:
    """Locate the UI-MARKUP design source using the same order as ``aiui live``.

    ``design/app.ui.xml`` -> ``design/*.ui.xml`` (sorted) -> root
    ``app.ui.xml`` -> root ``*.ui.xml`` (sorted).  ``None`` means the project is
    on the legacy HTML path.
    """
    root = project.root if isinstance(project, Project) else Path(project).expanduser().resolve()
    design = root / "design"
    candidates: list[Path] = []
    if (design / "app.ui.xml").is_file():
        candidates.append(design / "app.ui.xml")
    elif design.is_dir():
        candidates.extend(sorted(design.glob("*.ui.xml")))
    if not candidates and (root / "app.ui.xml").is_file():
        candidates.append(root / "app.ui.xml")
    if not candidates:
        candidates.extend(sorted(root.glob("*.ui.xml")))
    return candidates[0].resolve() if candidates else None


def is_live_mode(project: Project | str | Path) -> bool:
    return markup_path(project) is not None


def _project(project: Project | str | Path) -> Project:
    return project if isinstance(project, Project) else Project.at(project)


def compile_live(project: Project | str | Path) -> dict[str, Any]:
    """Compile the live markup deterministically (A -> IR -> B -> ui.bin).

    Never raises for markup diagnostics: callers get ``errors`` (list of dicts)
    and can decide whether to report or raise.  The IR is ``None`` when the
    markup does not compile.
    """
    proj = _project(project)
    path = markup_path(proj)
    if path is None:
        return {
            "markup": None, "rel": "", "raw": "", "ir": None, "errors": [
                {"severity": "error", "code": "GATE_RECEIPT", "path": "design",
                 "message": "no design/*.ui.xml markup found",
                 "hint": "live approval is markup-first: create design/app.ui.xml"},
            ],
            "diagnostics": [], "markup_sha256": None, "ui_bin_sha256": None, "blob": None,
        }
    from . import ui_bin, ui_markup  # lazy: keep receipt import light and cycle-free

    raw_bytes = path.read_bytes()
    rel = _rel(proj, path)
    ir, diagnostics = ui_markup.compile_markup(
        raw_bytes.decode("utf-8"), source_name=rel, base_dir=path.parent,
    )
    diags = [d.as_dict() if hasattr(d, "as_dict") else dict(d) for d in diagnostics]
    errors = [d for d in diags if d.get("severity") == "error"]
    blob = None
    ui_bin_sha = None
    if ir is not None and not errors:
        blob = ui_bin.serialize(ir)
        ui_bin_sha = sha256_bytes(blob)
    else:
        ir = None
    return {
        "markup": path,
        "rel": rel,
        "raw": raw_bytes.decode("utf-8"),
        "ir": ir,
        "errors": errors,
        "diagnostics": diags,
        "markup_sha256": sha256_bytes(raw_bytes),
        "ui_bin_sha256": ui_bin_sha,
        "blob": blob,
    }


def current_build_sha256(project: Project | str | Path) -> str | None:
    """sha256 of the sandbox simulator binary, or ``None`` when not built."""
    proj = _project(project)
    candidate = proj.root / LIVE_SIM_REL
    if candidate.is_file():
        return sha256_file(candidate)
    return None


# ---------------------------------------------------------------------------
# model traversal: widgets, coverage, static completeness audit
# ---------------------------------------------------------------------------


def _iter_nodes(model: dict[str, Any]) -> Iterable[tuple[str, dict[str, Any]]]:
    """Yield ``(screen_id, node)`` in deterministic screen/DFS order."""

    def walk(screen_id: str, node: Any) -> Iterable[tuple[str, dict[str, Any]]]:
        if not isinstance(node, dict):
            return
        yield screen_id, node
        for child in node.get("children") or []:
            yield from walk(screen_id, child)

    for screen in model.get("screens") or []:
        if not isinstance(screen, dict):
            continue
        screen_id = str(screen.get("id", ""))
        yield from walk(screen_id, screen.get("root"))


def _is_interactive(node: dict[str, Any]) -> bool:
    typ = node.get("type")
    if typ in INTERACTIVE_TAGS:
        return True
    if typ in ("label", "image"):
        for event in node.get("events") or []:
            if isinstance(event, dict) and (event.get("cmd") or event.get("event")):
                return True
    return False


def _node_events(node: dict[str, Any]) -> list[dict[str, Any]]:
    return [e for e in (node.get("events") or []) if isinstance(e, dict)]


def _rule_targets(model: dict[str, Any]) -> set[str]:
    targets: set[str] = set()
    for rule in model.get("rules") or []:
        if not isinstance(rule, dict):
            continue
        for action in rule.get("do") or rule.get("actions") or []:
            if isinstance(action, dict) and action.get("target"):
                targets.add(str(action["target"]))
    return targets


def _rule_triggers(model: dict[str, Any]) -> tuple[set[str], set[str]]:
    cmds: set[str] = set()
    events: set[str] = set()
    for rule in model.get("rules") or []:
        if not isinstance(rule, dict):
            continue
        on = rule.get("on")
        if isinstance(on, dict):
            if on.get("cmd"):
                cmds.add(str(on["cmd"]))
            if on.get("event"):
                events.add(str(on["event"]))
        elif isinstance(on, str):
            if on.startswith("cmd:"):
                cmds.add(on[4:])
            elif on.startswith("event:"):
                events.add(on[6:])
    return cmds, events


def _nav_commands(model: dict[str, Any]) -> set[str]:
    return {
        str(entry["cmd"])
        for entry in model.get("nav") or []
        if isinstance(entry, dict) and entry.get("cmd")
    }


def _scenario_defs(model: dict[str, Any]) -> list[dict[str, Any]]:
    return [s for s in (model.get("scenarios") or []) if isinstance(s, dict)]


def _step_actions(model: dict[str, Any], traces: Iterable[dict[str, Any]]) -> tuple[set[str], set[str]]:
    """Commands/events that are *produced* by scenario or trace steps."""
    cmds: set[str] = set()
    events: set[str] = set()
    steps: list[dict[str, Any]] = []
    for scenario in _scenario_defs(model):
        steps.extend(s for s in (scenario.get("steps") or []) if isinstance(s, dict))
    for trace in traces:
        if isinstance(trace, dict):
            steps.extend(s for s in (trace.get("steps") or []) if isinstance(s, dict))
    for step in steps:
        if step.get("cmd"):
            cmds.add(str(step["cmd"]))
        if step.get("event"):
            events.add(str(step["event"]))
    return cmds, events


def coverage_items(
    model: dict[str, Any],
    *,
    traces: Iterable[dict[str, Any]] = (),
) -> dict[str, Any]:
    """Static coverage of the design from its scenarios and the given traces.

    Mirrors the live console's coverage semantics: a ``cmd``/``event`` step
    exercises the command/event *and* every widget wired to it; a ``tap``/``set``
    step exercises the widget *and* the command/event wired to that widget.
    Scenario definitions count as declared coverage; a trace only covers what
    its steps actually do.  This is what lets the CLI check "every interactive
    widget, command and event is exercised or explicitly waived" without an
    in-memory session.
    """
    nodes = list(_iter_nodes(model))
    widgets: list[tuple[str, dict[str, Any]]] = [
        (screen, node) for screen, node in nodes if _is_interactive(node)
    ]
    by_id = {str(node.get("id")): node for _, node in nodes if node.get("id")}
    wired: dict[tuple[str, str], list[str]] = {}
    for _, node in nodes:
        wid = node.get("id")
        if not wid:
            continue
        for event in _node_events(node):
            if event.get("cmd"):
                wired.setdefault(("cmd", str(event["cmd"])), []).append(str(wid))
            if event.get("event"):
                wired.setdefault(("event", str(event["event"])), []).append(str(wid))

    commands = [str(c["name"]) for c in model.get("commands") or [] if isinstance(c, dict) and c.get("name")]
    events = [str(e["name"]) for e in model.get("events") or [] if isinstance(e, dict) and e.get("name")]
    scenarios = [str(s["name"]) for s in _scenario_defs(model) if s.get("name")]

    exercised: dict[str, dict[str, str]] = {
        "widgets": {}, "commands": {}, "events": {}, "scenarios": {},
    }

    def mark(bucket: str, name: str, via: str) -> None:
        exercised[bucket].setdefault(name, via)

    def mark_step(step: dict[str, Any], via: str) -> None:
        if "cmd" in step:
            name = str(step["cmd"])
            mark("commands", name, via)
            for wid in wired.get(("cmd", name), []):
                mark("widgets", wid, via)
        elif "event" in step:
            name = str(step["event"])
            mark("events", name, via)
            for wid in wired.get(("event", name), []):
                mark("widgets", wid, via)
        elif "tap" in step or "set" in step:
            key = "tap" if "tap" in step else "set"
            wid = str(step[key])
            mark("widgets", wid, via)
            node = by_id.get(wid)
            if node is not None:
                for event in _node_events(node):
                    if event.get("cmd"):
                        mark("commands", str(event["cmd"]), via)
                    if event.get("event"):
                        mark("events", str(event["event"]), via)

    for scenario in _scenario_defs(model):
        name = str(scenario.get("name", ""))
        if name:
            mark("scenarios", name, "scenario")
        for step in scenario.get("steps") or []:
            if isinstance(step, dict):
                mark_step(step, "scenario")
    for trace in traces:
        if not isinstance(trace, dict):
            continue
        for step in trace.get("steps") or []:
            if isinstance(step, dict):
                mark_step(step, "trace")

    items: list[dict[str, Any]] = []
    widget_exercised = 0
    for screen, node in widgets:
        wid = str(node.get("id", ""))
        via = exercised["widgets"].get(wid)
        if via is not None:
            widget_exercised += 1
        items.append({"kind": "widget", "id": wid, "screen": screen,
                      "exercised": via is not None, "via": via})
    for name in commands:
        via = exercised["commands"].get(name)
        items.append({"kind": "command", "id": name, "exercised": via is not None, "via": via})
    for name in events:
        via = exercised["events"].get(name)
        items.append({"kind": "event", "id": name, "exercised": via is not None, "via": via})
    for name in scenarios:
        via = exercised["scenarios"].get(name)
        items.append({"kind": "scenario", "id": name, "exercised": via is not None, "via": via})
    return {
        "interactive_widgets": len(widgets),
        "exercised": widget_exercised,
        "commands": len(commands),
        "events": len(events),
        "scenarios": len(scenarios),
        "items": items,
    }


def uncovered_items(
    model: dict[str, Any],
    *,
    traces: Iterable[dict[str, Any]] = (),
    waivers: Iterable[dict[str, Any]] = (),
) -> list[dict[str, Any]]:
    """Items neither exercised by a scenario/trace nor covered by a waiver."""
    waived = {
        (str(w.get("kind")), str(w.get("id")))
        for w in waivers
        if isinstance(w, dict)
    }
    coverage = coverage_items(model, traces=traces)
    return [
        item for item in coverage["items"]
        if not item["exercised"] and (item["kind"], item["id"]) not in waived
    ]


def _iter_rule_entries(model: dict[str, Any]) -> Iterable[tuple[str, str, dict[str, Any]]]:
    """Yield ``(kind, name, node)`` for every widget-bound cmd/event."""
    for screen, node in _iter_nodes(model):
        for event in _node_events(node):
            if event.get("cmd"):
                yield "cmd", str(event["cmd"]), node
            if event.get("event"):
                yield "event", str(event["event"]), node


def _find_key(obj: Any, key: str) -> bool:
    if isinstance(obj, dict):
        if key in obj:
            return True
        return any(_find_key(value, key) for value in obj.values())
    if isinstance(obj, list):
        return any(_find_key(value, key) for value in obj)
    return False


def audit_model(
    model: dict[str, Any],
    *,
    source: str,
    traces: Iterable[dict[str, Any]] = (),
    waivers: Iterable[dict[str, Any]] = (),
    raw_text: str = "",
) -> list[dict[str, Any]]:
    """Static completeness audit of a spec-like model (HTML spec or markup IR).

    Returns a list of issue dicts ``{severity, code, path, message, hint}``:

    * ``L020`` interactive widget with no scenario/trace coverage (error unless
      the human explicitly waived it; waived items become warnings);
    * ``L021`` subject bound to no widget and driven by no rule;
    * ``L022``/``L023`` command without a producer / consumer;
    * ``L024``/``L025`` event without a producer / consumer;
    * ``L026`` placeholder text in a visible widget;
    * ``L027`` ``rules_js`` (forbidden in the runtime-UI design).

    A producer is a widget wired to the command/event or a scenario/trace step
    that sends it.  A consumer is a rule (or, for commands, a ``<go cmd=...>``
    nav entry) that handles it.
    """
    issues: list[dict[str, Any]] = []
    traces = list(traces)
    waiver_list = [w for w in waivers if isinstance(w, dict)]
    waived = {(str(w.get("kind")), str(w.get("id"))) for w in waiver_list}
    coverage = coverage_items(model, traces=traces)
    exercised = {
        (item["kind"], item["id"]): item for item in coverage["items"] if item["exercised"]
    }

    def add(severity: str, code: str, path: str, message: str, hint: str = "") -> None:
        issue: dict[str, Any] = {"severity": severity, "code": code, "path": path, "message": message}
        if hint:
            issue["hint"] = hint
        issues.append(issue)

    nodes = list(_iter_nodes(model))

    # -- L020: every interactive widget must be exercised or explicitly waived
    for screen, node in nodes:
        if not _is_interactive(node):
            continue
        wid = str(node.get("id", ""))
        if ("widget", wid) in exercised:
            continue
        path = f"{source}#{wid}"
        if ("widget", wid) in waived:
            reason = next(
                (str(w.get("reason", "")) for w in waiver_list
                 if str(w.get("kind")) == "widget" and str(w.get("id")) == wid),
                "",
            )
            add(
                "warning", AUDIT_WIDGET_COVERAGE, path,
                f"interactive widget {wid!r} on screen {screen!r} has no scenario or trace "
                f"coverage (waived by human: {reason or 'no reason recorded'})",
                "exercise it in a scenario/trace when the waiver is no longer needed",
            )
            continue
        add(
            "error", AUDIT_WIDGET_COVERAGE, path,
            f"interactive widget {wid!r} on screen {screen!r} has no scenario or trace coverage",
            "add a scenario step (tap/set, or a cmd/event wired to this widget) or record a "
            "trace in the live console; a human may also confirm an explicit waiver in the console",
        )

    # -- L021: subjects must be bound to a widget or driven by a rule
    bound: set[str] = set()
    for _, node in nodes:
        bind = node.get("bind")
        for item in (bind if isinstance(bind, list) else [bind] if bind is not None else []):
            if isinstance(item, dict) and item.get("subject"):
                bound.add(str(item["subject"]))
    targets = _rule_targets(model)
    for subject in model.get("subjects") or []:
        if not isinstance(subject, dict) or not subject.get("name"):
            continue
        name = str(subject["name"])
        if name in bound or name in targets:
            continue
        add(
            "error", AUDIT_SUBJECT_UNBOUND, f"{source}#{name}",
            f"subject {name!r} is not bound to any widget and not driven by any rule",
            "bind it to a widget (bind=... prop=...) or drive it from a rule; otherwise remove it",
        )

    # -- L022/L023 commands: producer and consumer
    widget_cmds: set[str] = set()
    widget_events: set[str] = set()
    for _, node in nodes:
        for event in _node_events(node):
            if event.get("cmd"):
                widget_cmds.add(str(event["cmd"]))
            if event.get("event"):
                widget_events.add(str(event["event"]))
    step_cmds, step_events = _step_actions(model, traces)
    rule_cmds, rule_events = _rule_triggers(model)
    nav_cmds = _nav_commands(model)
    command_names = [str(c["name"]) for c in model.get("commands") or [] if isinstance(c, dict) and c.get("name")]
    for name in command_names:
        if name not in (widget_cmds | step_cmds):
            add(
                "error", AUDIT_COMMAND_PRODUCER, f"{source}#{name}",
                f"command {name!r} has no producer (no widget `cmd=` and no scenario/trace step sends it)",
                'wire a widget (cmd="%s") or add a scenario step; an unreachable command is dead contract' % name,
            )
        if name not in (rule_cmds | nav_cmds):
            add(
                "error", AUDIT_COMMAND_CONSUMER, f"{source}#{name}",
                f"command {name!r} has no consumer (no `<rule on=\"cmd:{name}\">` and no `<nav><go cmd=...>`)",
                "handle it in a rule or nav entry, otherwise sending it does nothing",
            )

    # -- L024/L025 events: producer and consumer
    event_names = [str(e["name"]) for e in model.get("events") or [] if isinstance(e, dict) and e.get("name")]
    for name in event_names:
        if name not in (widget_events | step_events):
            add(
                "error", AUDIT_EVENT_PRODUCER, f"{source}#{name}",
                f"event {name!r} has no producer (no widget `event=` and no scenario/trace step injects it)",
                'wire a widget (event="%s") or add a scenario step that injects it' % name,
            )
        if name not in rule_events:
            add(
                "error", AUDIT_EVENT_CONSUMER, f"{source}#{name}",
                f"event {name!r} has no consumer (no `<rule on=\"event:{name}\">`)",
                "handle it in a rule, otherwise the event changes nothing",
            )

    # -- L026 placeholder visible text
    for _, node in nodes:
        props = node.get("props") if isinstance(node.get("props"), dict) else {}
        text = props.get("text")
        if not isinstance(text, str) or not text.strip():
            continue
        match = PLACEHOLDER_RE.search(text)
        if not match:
            continue
        wid = str(node.get("id", node.get("type", "?")))
        add(
            "error", AUDIT_PLACEHOLDER, f"{source}#{wid}",
            f"visible text {text.strip()[:60]!r} contains placeholder {match.group(0)!r}",
            "replace it with the final copy (or remove the widget) before approval",
        )

    # -- L027 rules_js
    if _find_key(model, "rules_js") or (raw_text and RULES_JS_RAW_RE.search(raw_text)):
        add(
            "error", AUDIT_RULES_JS, source,
            "rules_js is forbidden: the runtime UI is declarative LVGL markup (no JS)",
            "move the logic into rules/nav/scenarios or an app/src/user_*.c hook",
        )

    return issues


def audit_errors(issues: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    return [issue for issue in issues if issue.get("severity") == "error"]


# ---------------------------------------------------------------------------
# trace collection helpers
# ---------------------------------------------------------------------------


def _safe_trace_file(project: Project, raw: Any) -> tuple[Path | None, str]:
    """Resolve a trace path inside the project; returns (path, error)."""
    if not isinstance(raw, str) or not raw.strip():
        return None, "trace.file must be a non-empty relative path"
    candidate = Path(raw)
    if candidate.is_absolute() or ".." in candidate.parts:
        return None, f"trace path must stay inside the project: {raw!r}"
    target = (project.root / candidate).resolve()
    try:
        rel = target.relative_to(project.root.resolve())
    except ValueError:
        return None, f"trace path escapes the project: {raw!r}"
    rel_str = rel.as_posix()
    if not rel_str.startswith(TRACE_DIR_REL + "/"):
        return None, f"trace must be saved under {TRACE_DIR_REL}/ (got {raw!r})"
    if target.suffix.lower() != ".json":
        return None, f"trace must be a .json file (got {raw!r})"
    return target, ""


def collect_traces(project: Project | str | Path, spec_sha256: str | None) -> list[dict[str, Any]]:
    """Read current ``design/traces/*.json`` files into coverage.

    Traces that record a different ``spec_sha256`` describe an older design and
    are ignored (they must not silently cover widgets that changed since).
    """
    proj = _project(project)
    directory = proj.root / TRACE_DIR_REL
    out: list[dict[str, Any]] = []
    if not directory.is_dir():
        return out
    for path in sorted(directory.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
            continue
        recorded = data.get("spec_sha256")
        if spec_sha256 and recorded and recorded != spec_sha256:
            continue
        out.append(data)
    return out


def receipt_waivers(project: Project | str | Path) -> list[dict[str, Any]]:
    """Waivers from the current ``design/approved/receipt.json`` (if any)."""
    proj = _project(project)
    path = proj.approved_dir / "receipt.json"
    if not path.is_file():
        return []
    try:
        receipt = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    coverage = receipt.get("coverage") if isinstance(receipt, dict) else None
    waivers = coverage.get("waivers") if isinstance(coverage, dict) else None
    return [w for w in waivers if isinstance(w, dict)] if isinstance(waivers, list) else []


# ---------------------------------------------------------------------------
# receipt serialization / structure
# ---------------------------------------------------------------------------


def serialize_receipt(receipt: dict[str, Any]) -> bytes:
    """Canonical bytes written to ``design/approved/receipt.json``."""
    return (json.dumps(receipt, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def receipt_sha256(receipt: dict[str, Any]) -> str:
    """sha256 of :func:`serialize_receipt`."""
    return sha256_bytes(serialize_receipt(receipt))


def receipt_sha256_file(path: str | Path) -> str:
    return sha256_file(Path(path))


def resolve_receipt_path(project: Project | str | Path, receipt: str | Path) -> Path:
    """Resolve ``--receipt``: absolute, project-relative, or cwd-relative."""
    proj = _project(project)
    raw = Path(str(receipt)).expanduser()
    if raw.is_absolute():
        return raw.resolve()
    candidates = [proj.root / raw, Path.cwd() / raw, proj.approved_dir / "receipt.json"]
    for candidate in candidates:
        if candidate.is_file():
            return candidate.resolve()
    return (proj.root / raw).resolve()


def _is_sha(value: Any) -> bool:
    return isinstance(value, str) and bool(SHA_RE.fullmatch(value))


def receipt_structure_problems(receipt: Any) -> list[str]:
    """Schema/shape checks usable without a project (console + CLI)."""
    problems: list[str] = []
    if not isinstance(receipt, dict):
        return ["receipt must be a JSON object"]
    if receipt.get("schema") != RECEIPT_SCHEMA:
        problems.append(f"unknown receipt schema {receipt.get('schema')!r}; expected {RECEIPT_SCHEMA!r}")
    missing = sorted(RECEIPT_REQUIRED - set(receipt))
    if missing:
        problems.append("missing receipt fields: " + ", ".join(missing))
    for key in ("spec_sha256", "ui_bin_sha256", "build_sha256"):
        if not _is_sha(receipt.get(key)):
            problems.append(f"{key} must be a lowercase sha256 hex string")
    if receipt.get("markup_version") != MARKUP_VERSION:
        problems.append(f"markup_version must be {MARKUP_VERSION} (got {receipt.get('markup_version')!r})")
    if receipt.get("lvgl_version") != LVGL_VERSION:
        problems.append(f"lvgl_version must be {LVGL_VERSION!r} (got {receipt.get('lvgl_version')!r})")
    if not isinstance(receipt.get("phrase"), str) or not receipt.get("phrase", "").strip():
        problems.append("phrase must be a non-empty string (the human's own approval words)")
    if not isinstance(receipt.get("reviewer"), str) or not receipt.get("reviewer", "").strip():
        problems.append("reviewer must be a non-empty string")
    if receipt.get("channel") != "live-console":
        problems.append("channel must be 'live-console' (agents/MCP cannot mint receipts)")
    created = _parse_iso(receipt.get("created_at"))
    if created is None:
        problems.append("created_at must be an ISO-8601 timestamp")

    screens = receipt.get("screens")
    if not isinstance(screens, list) or not screens:
        problems.append("screens must be a non-empty list of reviewed screen shots")
    else:
        seen: set[str] = set()
        for shot in screens:
            if not isinstance(shot, dict):
                problems.append("each entry in screens must be an object")
                continue
            sid = shot.get("id")
            if not isinstance(sid, str) or not SCREEN_ID_RE.fullmatch(sid):
                problems.append(f"screens[].id must be a screen id (got {sid!r})")
            elif sid in seen:
                problems.append(f"duplicate screen in receipt: {sid!r}")
            else:
                seen.add(sid)
            if shot.get("reviewed") is not True:
                problems.append(f"screen {sid!r} is not marked reviewed")
            if not _is_sha(shot.get("shot_sha256")):
                problems.append(f"screen {sid!r} shot_sha256 must be a sha256 hex string")
            if "file" in shot and not isinstance(shot.get("file"), str):
                problems.append(f"screen {sid!r} file must be a string path")

    trace = receipt.get("trace")
    if not isinstance(trace, dict):
        problems.append("trace must be an object {file, sha256}")
    else:
        if not isinstance(trace.get("file"), str) or not trace.get("file", "").strip():
            problems.append("trace.file must be a non-empty path")
        if not _is_sha(trace.get("sha256")):
            problems.append("trace.sha256 must be a sha256 hex string")

    coverage = receipt.get("coverage")
    if not isinstance(coverage, dict):
        problems.append("coverage must be an object")
    else:
        for key in COVERAGE_INT_FIELDS:
            value = coverage.get(key)
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                problems.append(f"coverage.{key} must be a non-negative integer (got {value!r})")
        waivers = coverage.get("waivers", [])
        if not isinstance(waivers, list):
            problems.append("coverage.waivers must be a list")

    session = receipt.get("session")
    if not isinstance(session, dict):
        problems.append("session must be an object {id, nonce, started_at, approved_at}")
    else:
        if not isinstance(session.get("id"), str) or not session.get("id", "").strip():
            problems.append("session.id must be a non-empty string")
        if not isinstance(session.get("nonce"), str) or not NONCE_RE.fullmatch(session.get("nonce", "")):
            problems.append("session.nonce must be a lowercase hex string (16+ chars)")
        if _parse_iso(session.get("started_at")) is None:
            problems.append("session.started_at must be an ISO-8601 timestamp")
        if _parse_iso(session.get("approved_at")) is None:
            problems.append("session.approved_at must be an ISO-8601 timestamp")
    return problems


# ---------------------------------------------------------------------------
# evidence checks (shared: console backend + CLI gate)
# ---------------------------------------------------------------------------


def _load_shots_index(project: Project) -> dict[str, Any] | None:
    path = project.shots_dir / "index.json"
    if not path.is_file():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return loaded if isinstance(loaded, dict) else None


def _shots_problems(project: Project, receipt: dict[str, Any], *, strict_review: bool = True) -> list[str]:
    """Screenshots: index hashes, reviewed flags, file bytes vs the receipt."""
    problems: list[str] = []
    index = _load_shots_index(project)
    if index is None:
        return ["design/shots/index.json is missing; take screenshots in the live console"]
    for key, receipt_field in (
        ("spec_sha256", "spec_sha256"),
        ("ui_bin_sha256", "ui_bin_sha256"),
        ("build_sha256", "build_sha256"),
    ):
        recorded = index.get(key)
        if not recorded:
            problems.append(
                f"design/shots/index.json has no {key}; screenshots must be taken by the live "
                "console against the current build"
            )
        elif recorded != receipt.get(receipt_field):
            problems.append(
                f"screenshots are stale: index {key} does not match the receipt's {receipt_field} "
                "(retake the shots after the last design/build change)"
            )
    by_name: dict[str, dict[str, Any]] = {}
    by_file: dict[str, dict[str, Any]] = {}
    for entry in index.get("shots") or []:
        if not isinstance(entry, dict):
            continue
        if entry.get("name"):
            by_name[str(entry["name"])] = entry
        if entry.get("file"):
            by_file[Path(str(entry["file"])).name] = entry
    for shot in receipt.get("screens") or []:
        if not isinstance(shot, dict):
            continue
        sid = str(shot.get("id", ""))
        raw_file = shot.get("file")
        if not isinstance(raw_file, str) or not raw_file.strip():
            problems.append(f"screen {sid!r}: receipt has no shot file path")
            continue
        candidate = Path(raw_file)
        if candidate.is_absolute() or ".." in candidate.parts:
            problems.append(f"screen {sid!r}: shot path must stay inside design/shots/ (got {raw_file!r})")
            continue
        target = (project.shots_dir / candidate.name).resolve()
        if not target.is_file():
            problems.append(f"screen {sid!r}: screenshot file is missing: {raw_file}")
            continue
        digest = sha256_file(target)
        if digest != shot.get("shot_sha256"):
            problems.append(
                f"screen {sid!r}: screenshot bytes changed after approval (shot_sha256 mismatch): {raw_file}"
            )
        entry = by_file.get(candidate.name) or by_name.get(candidate.name)
        if entry is None:
            problems.append(
                f"screen {sid!r}: shot {raw_file!r} is not listed in design/shots/index.json "
                "(hand-copied screenshot?)"
            )
            continue
        if entry.get("sha256") and entry.get("sha256") != digest:
            problems.append(
                f"screen {sid!r}: design/shots/index.json hash for {raw_file!r} does not match the file"
            )
        if strict_review and not entry.get("reviewed"):
            problems.append(f"screen {sid!r}: shot {raw_file!r} is not marked reviewed in the index")
        if entry.get("sha256") and entry.get("sha256") != shot.get("shot_sha256"):
            problems.append(
                f"screen {sid!r}: receipt shot_sha256 is not the hash recorded in design/shots/index.json"
            )
    return problems


def live_shots_problems(
    project: Project | str | Path,
    *,
    spec_sha256: str,
    ui_bin_sha256: str,
    build_sha256: str | None,
    screen_ids: Iterable[str],
    require_reviewed: bool = True,
) -> list[str]:
    """Check the live shots index against the current deterministic hashes.

    Used by ``design check`` before a receipt exists: the index must belong to
    the current markup/ui.bin/build and every screen must have a reviewed shot
    whose file bytes match the index (stale or swapped shots are rejected).
    """
    proj = _project(project)
    index = _load_shots_index(proj)
    if index is None:
        return ["design/shots/index.json is missing; take screenshots in the live console (`aiui live shot`)"]
    problems: list[str] = []
    expected = {
        "spec_sha256": spec_sha256,
        "ui_bin_sha256": ui_bin_sha256,
        "build_sha256": build_sha256,
    }
    for key, want in expected.items():
        got = index.get(key)
        if want is None:
            problems.append(
                "the simulator build is missing (.aiui/live/build/aiui_live_sim); run `aiui live` with the real sim"
            )
            break
        if not got:
            problems.append(f"design/shots/index.json has no {key}; retake the screenshots in the live console")
        elif got != want:
            problems.append(
                f"reference shots are stale: index {key} does not match the current build "
                "(retake the screenshots after the last design/build change)"
            )
    by_screen: dict[str, dict[str, Any]] = {}
    for entry in index.get("shots") or []:
        if isinstance(entry, dict) and entry.get("screen"):
            by_screen[str(entry["screen"])] = entry
    for sid in screen_ids:
        entry = by_screen.get(str(sid))
        if entry is None:
            problems.append(f"screen {sid!r} has no screenshot in design/shots/index.json")
            continue
        if require_reviewed and not entry.get("reviewed"):
            problems.append(f"screen {sid!r} shot {entry.get('file', '?')!r} is not marked reviewed")
            continue
        path = proj.shots_dir / str(entry.get("file", ""))
        if not path.is_file():
            problems.append(f"screen {sid!r} screenshot file is missing: {entry.get('file', '?')}")
            continue
        if entry.get("sha256") and sha256_file(path) != entry.get("sha256"):
            problems.append(f"screen {sid!r} screenshot bytes do not match design/shots/index.json")
    return problems


def _read_trace(project: Project, receipt: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    """Read + hash-check the receipt's trace file. Returns (trace_data, problems)."""
    problems: list[str] = []
    trace = receipt.get("trace")
    if not isinstance(trace, dict):
        return None, ["receipt.trace is missing"]
    target, error = _safe_trace_file(project, trace.get("file"))
    if target is None:
        return None, [error]
    if not target.is_file():
        return None, [f"trace file is missing: {trace.get('file')}"]
    digest = sha256_file(target)
    if digest != trace.get("sha256"):
        problems.append(
            f"trace hash does not match receipt.trace.sha256: {trace.get('file')} changed after approval"
        )
        return None, problems
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        problems.append(f"trace is not valid JSON: {exc}")
        return None, problems
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        problems.append("trace must be an object with a steps[] list")
        return None, problems
    if data.get("schema") not in (None, TRACE_SCHEMA):
        problems.append(f"unknown trace schema {data.get('schema')!r}")
    return data, problems


def _trace_ref_problems(model: dict[str, Any], trace: dict[str, Any]) -> list[str]:
    """Reject traces that reference names which do not exist in the design."""
    problems: list[str] = []
    nodes = list(_iter_nodes(model))
    widget_ids = {str(n.get("id")) for _, n in nodes if n.get("id")}
    commands = {str(c["name"]) for c in model.get("commands") or [] if isinstance(c, dict) and c.get("name")}
    events = {str(e["name"]) for e in model.get("events") or [] if isinstance(e, dict) and e.get("name")}
    subjects = {str(s["name"]) for s in model.get("subjects") or [] if isinstance(s, dict) and s.get("name")}
    screens = {str(s.get("id")) for s in model.get("screens") or [] if isinstance(s, dict)}
    for i, step in enumerate(trace.get("steps") or []):
        if not isinstance(step, dict):
            problems.append(f"trace step #{i} is not an object")
            continue
        if "cmd" in step and str(step["cmd"]) not in commands:
            problems.append(f"trace step #{i} sends unknown command {step['cmd']!r} (stale trace?)")
        if "event" in step and str(step["event"]) not in events:
            problems.append(f"trace step #{i} injects unknown event {step['event']!r} (stale trace?)")
        if "tap" in step and str(step["tap"]) not in widget_ids:
            problems.append(f"trace step #{i} taps unknown widget {step['tap']!r} (stale trace?)")
        if "set" in step and str(step["set"]) not in widget_ids:
            problems.append(f"trace step #{i} sets unknown widget {step['set']!r} (stale trace?)")
        if "state" in step and str(step["state"]) not in subjects:
            problems.append(f"trace step #{i} sets unknown subject {step['state']!r} (stale trace?)")
        if "screen" in step and str(step["screen"]) not in screens:
            problems.append(f"trace step #{i} switches to unknown screen {step['screen']!r} (stale trace?)")
    return problems


def evidence_file_problems(project: Project | str | Path, receipt: dict[str, Any]) -> list[str]:
    """Evidence-file checks usable by the console backend (no build hashing).

    Verifies the screenshots and trace *files* referenced by the receipt match
    their recorded hashes and the current index.  The deterministic
    markup/ui.bin/build cross-checks are CLI-gate work (:func:`gate_problems`).
    """
    proj = _project(project)
    problems = _shots_problems(proj, receipt)
    _data, trace_problems = _read_trace(proj, receipt)
    problems.extend(trace_problems)
    return problems


# ---------------------------------------------------------------------------
# approval ledger (nonce single-use / replay detection)
# ---------------------------------------------------------------------------


def ledger_path(project: Project | str | Path) -> Path:
    proj = _project(project)
    return proj.root / LEDGER_REL


def load_ledger(project: Project | str | Path) -> dict[str, Any] | None:
    path = ledger_path(project)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "receipts": [], "corrupt": True}
    if not isinstance(data, dict):
        return {"version": 1, "receipts": [], "corrupt": True}
    entries = data.get("receipts")
    if not isinstance(entries, list):
        data["receipts"] = []
    data.setdefault("version", 1)
    return data


def _ledger_entries(project: Project | str | Path) -> list[dict[str, Any]]:
    ledger = load_ledger(project)
    if not ledger:
        return []
    return [entry for entry in ledger.get("receipts") or [] if isinstance(entry, dict)]


def _ledger_problems(
    project: Project,
    receipt: dict[str, Any],
    receipt_sha: str | None,
    *,
    mode: str,
) -> list[dict[str, Any]]:
    """Replay/reuse checks against ``.aiui/receipt_ledger.json``.

    * ``approve``: the nonce must never have been used before (one receipt per
      session; a receipt is single-use);
    * ``check``: a nonce already bound to a *different* receipt is a replay;
    * ``verify``: the frozen approval must have been recorded by
      ``design approve --receipt`` (nonce + receipt hash present in the ledger).
    """
    session = receipt.get("session") if isinstance(receipt.get("session"), dict) else {}
    nonce = str(session.get("nonce") or "")
    entries = _ledger_entries(project)
    by_nonce = [e for e in entries if str(e.get("nonce") or "") == nonce]
    problems: list[dict[str, Any]] = []
    if mode == "approve":
        if by_nonce:
            problems.append({
                "code": "GATE_RECEIPT",
                "message": "this session nonce has already been used for a receipt; a receipt is single-use (reused/replayed)",
                "hint": "start a new `aiui live` session, have the human review and approve again, then pass the new receipt",
                "details": {"nonce_used": True, "session_id": session.get("id")},
            })
        return problems
    if mode == "check":
        for entry in by_nonce:
            if entry.get("receipt_sha256") != receipt_sha:
                problems.append({
                    "code": "GATE_RECEIPT",
                    "message": "session nonce was already used for a different receipt (reused/replayed receipt)",
                    "hint": "start a new `aiui live` session and have the human approve the current design",
                    "details": {"nonce_used": True, "session_id": session.get("id")},
                })
        return problems
    # mode == "verify"
    ledger = load_ledger(project)
    if ledger is None:
        return problems  # caller emits a warning; replay protection unavailable
    if not by_nonce:
        problems.append({
            "code": "GATE_RECEIPT",
            "message": "receipt nonce is not in the approval ledger: this receipt was never frozen by `design approve --receipt`",
            "hint": "run `aiui design approve --receipt design/approved/receipt.json` with a fresh console receipt",
            "details": {"nonce_in_ledger": False, "session_id": session.get("id")},
        })
    else:
        match = any(entry.get("receipt_sha256") == receipt_sha for entry in by_nonce)
        if not match:
            problems.append({
                "code": "GATE_RECEIPT",
                "message": "session nonce in the ledger belongs to a different receipt (reused/replayed receipt)",
                "hint": "start a new `aiui live` session and re-approve; never reuse an old receipt",
                "details": {"nonce_in_ledger": True, "receipt_sha256": receipt_sha},
            })
    return problems


def record_ledger(
    project: Project | str | Path,
    receipt: dict[str, Any],
    receipt_sha: str,
    *,
    approved_at: str | None = None,
) -> dict[str, Any]:
    """Append the accepted receipt to the ledger (called only by approve)."""
    proj = _project(project)
    path = ledger_path(proj)
    ledger = load_ledger(proj) or {"version": 1, "receipts": []}
    session = receipt.get("session") if isinstance(receipt.get("session"), dict) else {}
    entry = {
        "nonce": session.get("nonce"),
        "receipt_sha256": receipt_sha,
        "session_id": session.get("id"),
        "approved_at": approved_at or now_iso(),
        "markup_sha256": receipt.get("spec_sha256"),
        "ui_bin_sha256": receipt.get("ui_bin_sha256"),
        "build_sha256": receipt.get("build_sha256"),
    }
    ledger["receipts"] = [
        e for e in ledger.get("receipts") or []
        if isinstance(e, dict) and e.get("nonce") != entry["nonce"]
    ] + [entry]
    _atomic_write(path, (json.dumps(ledger, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    return entry


# ---------------------------------------------------------------------------
# CLI gate validation of a receipt
# ---------------------------------------------------------------------------


def _problem(code: str, message: str, hint: str = "", details: dict[str, Any] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {"code": code, "message": message}
    if hint:
        out["hint"] = hint
    if details:
        out["details"] = details
    return out


def _waiver_problems(model: dict[str, Any], waivers: Any) -> list[dict[str, Any]]:
    """Validate explicit human waivers; only coverage items can be waived."""
    problems: list[dict[str, Any]] = []
    if waivers is None:
        return problems
    if not isinstance(waivers, list):
        return [_problem("GATE_RECEIPT", "coverage.waivers must be a list",
                         "waivers are recorded by the human in the live console")]
    known = {
        (str(item["kind"]), str(item["id"]))
        for item in coverage_items(model)["items"]
    }
    seen: set[tuple[str, str]] = set()
    for i, waiver in enumerate(waivers):
        if not isinstance(waiver, dict):
            problems.append(_problem("GATE_RECEIPT", f"coverage.waivers[{i}] must be an object"))
            continue
        kind = str(waiver.get("kind") or "")
        ident = str(waiver.get("id") or "")
        key = (kind, ident)
        if key not in known:
            problems.append(_problem(
                "GATE_RECEIPT",
                f"coverage.waivers[{i}] refers to unknown item {kind}:{ident}",
                "waivers must name a real widget/command/event/scenario (GET /api/coverage)",
            ))
            continue
        if key in seen:
            problems.append(_problem("GATE_RECEIPT", f"duplicate coverage waiver for {kind}:{ident}"))
        seen.add(key)
        if not str(waiver.get("reason") or "").strip():
            problems.append(_problem(
                "GATE_RECEIPT", f"coverage waiver for {kind}:{ident} has no reason",
                "the human must confirm why the item is not exercised",
            ))
        by = str(waiver.get("by") or "").strip().lower()
        if not by:
            problems.append(_problem(
                "GATE_RECEIPT", f"coverage waiver for {kind}:{ident} has no `by` (who confirmed it)",
                "waivers are confirmed by the human in the console (by='human')",
            ))
        elif by in ("agent", "ai", "bot", "mcp", "assistant", "llm"):
            problems.append(_problem(
                "GATE_RECEIPT", f"coverage waiver for {kind}:{ident} was confirmed by {by!r}, not a human",
                "an agent cannot waive coverage on the user's behalf; ask the human in the console",
            ))
    return problems


def _session_problems(
    receipt: dict[str, Any],
    *,
    now: datetime | None = None,
    ttl_minutes: float | None = None,
    enforce_freshness: bool = True,
) -> list[dict[str, Any]]:
    session = receipt.get("session") if isinstance(receipt.get("session"), dict) else {}
    started = _parse_iso(session.get("started_at"))
    approved = _parse_iso(session.get("approved_at"))
    created = _parse_iso(receipt.get("created_at"))
    if started is None or approved is None or created is None:
        return []  # structure problems already report this
    current = now or datetime.now().astimezone()
    ttl = timedelta(minutes=_ttl_minutes(ttl_minutes))
    problems: list[dict[str, Any]] = []
    if approved < started:
        problems.append(_problem("GATE_RECEIPT", "session.approved_at is before session.started_at",
                                 "the receipt timestamps are inconsistent (forged?)"))
    if approved - started > ttl:
        problems.append(_problem(
            "GATE_RECEIPT",
            f"the live session ran {int((approved - started).total_seconds() // 60)} min before approval "
            f"(limit {int(ttl.total_seconds() // 60)} min); the session nonce expired",
            "start a new `aiui live` session and have the human approve within the receipt timeout",
            {"started_at": session.get("started_at"), "approved_at": session.get("approved_at"),
             "ttl_minutes": _ttl_minutes(ttl_minutes)},
        ))
    # Freshness only matters when freezing a new approval: once frozen the
    # approval is durable (replay is prevented by the ledger, not by age).
    if enforce_freshness:
        age = current - approved
        if age > ttl:
            problems.append(_problem(
                "GATE_RECEIPT",
                f"receipt is stale: approved {int(age.total_seconds() // 60)} min ago "
                f"(limit {int(ttl.total_seconds() // 60)} min); the session nonce expired",
                "run `aiui live`, have the human approve the current design, then immediately run "
                "`aiui design approve --receipt design/approved/receipt.json`",
                {"approved_at": session.get("approved_at"), "ttl_minutes": _ttl_minutes(ttl_minutes)},
            ))
        if approved - current > timedelta(seconds=FUTURE_SKEW_SECONDS):
            problems.append(_problem("GATE_RECEIPT", "session.approved_at is in the future (clock skew/forged?)"))
    if abs((created - approved).total_seconds()) > CREATED_AT_SKEW_SECONDS:
        problems.append(_problem(
            "GATE_RECEIPT", "created_at and session.approved_at disagree (forged or edited receipt)",
            "the receipt was modified after it was issued",
        ))
    return problems


def _coverage_problems(
    model: dict[str, Any],
    receipt: dict[str, Any],
    *,
    trace: dict[str, Any] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Coverage/waiver checks. Returns (problems, uncovered-items)."""
    coverage = receipt.get("coverage") if isinstance(receipt.get("coverage"), dict) else {}
    waivers = coverage.get("waivers", [])
    problems: list[dict[str, Any]] = []
    static = coverage_items(model)
    for key in COVERAGE_INT_FIELDS:
        recorded = coverage.get(key)
        expected = static[key]
        if isinstance(recorded, int) and not isinstance(recorded, bool) and recorded != expected:
            problems.append(_problem(
                "GATE_RECEIPT",
                f"receipt coverage.{key}={recorded} does not match the current design ({expected}); "
                "the receipt is stale or was edited",
                "re-run the live review and approve again",
                {"field": key, "receipt": recorded, "current": expected},
            ))
    if isinstance(coverage.get("exercised"), int) and isinstance(coverage.get("interactive_widgets"), int):
        if coverage["exercised"] > coverage["interactive_widgets"]:
            problems.append(_problem("GATE_RECEIPT", "coverage.exercised exceeds coverage.interactive_widgets"))
    problems.extend(_waiver_problems(model, waivers))
    traces = [trace] if isinstance(trace, dict) else []
    uncovered = uncovered_items(model, traces=traces, waivers=waivers if isinstance(waivers, list) else [])
    if uncovered:
        problems.append(_problem(
            "GATE_RECEIPT",
            f"coverage incomplete: {len(uncovered)} item(s) are neither exercised by a scenario/trace nor explicitly waived",
            "exercise them (scenario/run or a recorded trace) or have the human confirm an explicit waiver in the console",
            {"uncovered": uncovered},
        ))
    return problems, uncovered


def _build_problems(
    project: Project,
    receipt: dict[str, Any],
    current_build: str | None,
    *,
    mode: str,
    warnings: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Build-hash checks: the reviewed simulator binary must still be the one on disk."""
    problems: list[dict[str, Any]] = []
    recorded = receipt.get("build_sha256")
    if recorded == PENDING_BUILD_SHA256:
        return [_problem(
            "GATE_ARTIFACT_FORGED",
            "receipt carries the placeholder build hash (`build-pending`): it came from a stub "
            "session without the real simulator build",
            "run `aiui live` against the real data-driven sim, let the human review it, approve, then re-run `aiui design approve --receipt`",
        )]
    if current_build is None:
        if mode == "approve":
            problems.append(_problem(
                "GATE_ARTIFACT_FORGED",
                "build artifact " + LIVE_SIM_REL + " is missing; the reviewed build cannot be verified",
                "run `aiui live --sim real` (which builds the sandbox simulator) and have the human approve, then freeze the receipt",
                {"build_sha256": recorded},
            ))
        elif warnings is not None:
            warnings.append({
                "code": "GATE_BUILD_UNVERIFIED",
                "message": "build artifact " + LIVE_SIM_REL + " is missing; receipt/approval build hashes could not be re-verified",
                "hint": "run `aiui live --sim real` to rebuild; the approved ui.bin and markup remain hash-checked",
            })
        return problems
    if current_build != recorded:
        problems.append(_problem(
            "GATE_ARTIFACT_FORGED",
            "the built simulator (" + LIVE_SIM_REL + ") is not the build the human reviewed (build hash mismatch)",
            "rebuild/restart `aiui live`, have the human re-review and approve, then freeze the new receipt",
            {"receipt_build_sha256": recorded, "current_build_sha256": current_build},
        ))
    return problems


def gate_problems(
    project: Project | str | Path,
    receipt: Any,
    *,
    receipt_sha256: str | None = None,
    mode: str = "check",
    now: datetime | None = None,
    ttl_minutes: float | None = None,
    warnings: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Full CLI-gate validation of a receipt against the current project.

    ``mode``:

    * ``approve`` - freezing a new receipt: deterministic hashes, build binary
      required, evidence, coverage, session freshness, nonce never used;
    * ``check`` - a receipt exists on disk (console approved, not yet frozen):
      same checks, but a nonce already bound to the *same* receipt hash is fine
      (the approval is already frozen);
    * ``verify`` - an approval is already frozen: additionally the nonce must be
      in the ledger with the same receipt hash, and a missing build binary is a
      warning rather than an error.

    Returns a list of problem dicts ``{code, message, hint?, details?}`` where
    ``code`` is ``GATE_RECEIPT`` or ``GATE_ARTIFACT_FORGED``.  Warnings are
    appended to ``warnings`` when provided.
    """
    proj = _project(project)
    problems: list[dict[str, Any]] = []
    warn = warnings if warnings is not None else []

    structure = receipt_structure_problems(receipt)
    if structure:
        return [_problem(
            "GATE_RECEIPT",
            "receipt does not match the aiui.live_receipt/1 contract: " + "; ".join(structure[:4])
            + (f" (+{len(structure) - 4} more)" if len(structure) > 4 else ""),
            "the receipt must be written by the live console (`aiui live` -> human approves); never hand-edit it",
            {"problems": structure},
        )]

    compiled = compile_live(proj)
    if compiled["markup"] is None:
        return [_problem(
            "GATE_RECEIPT",
            "no design/*.ui.xml markup found; a live receipt can only be validated against the markup design",
            "live approval is markup-first: add design/app.ui.xml, run `aiui live`, have the human approve in the console",
        )]
    if compiled["errors"]:
        return [_problem(
            "GATE_RECEIPT",
            "the markup does not compile, so the receipt cannot be tied to a deterministic ui.bin/build",
            "fix the markup diagnostics and repeat the live review",
            {"diagnostics": compiled["errors"]},
        )]

    current_markup = compiled["markup_sha256"]
    deterministic_bin = compiled["ui_bin_sha256"]
    current_build = current_build_sha256(proj)

    # -- deterministic artifact chain (stale receipt vs forged artifact) ------
    if receipt.get("spec_sha256") != current_markup:
        problems.append(_problem(
            "GATE_RECEIPT",
            "receipt is stale: the markup changed after the human approved "
            "(receipt spec_sha256 does not match the current design/app.ui.xml)",
            "start a new `aiui live` session, re-review in the console and approve again",
            {"receipt_spec_sha256": receipt.get("spec_sha256"), "current_spec_sha256": current_markup},
        ))
    if receipt.get("ui_bin_sha256") == PENDING_UI_BIN_SHA256:
        problems.append(_problem(
            "GATE_ARTIFACT_FORGED",
            "receipt carries the placeholder ui.bin hash (`ui-bin-pending`): it came from a stub session without the real compiler",
            "run `aiui live` against the real data-driven sim (it compiles markup -> ui.bin), have the human approve, then freeze the receipt",
        ))
    elif receipt.get("ui_bin_sha256") != deterministic_bin:
        problems.append(_problem(
            "GATE_ARTIFACT_FORGED",
            "receipt ui_bin_sha256 is not the deterministic ui.bin compiled from the approved markup (stale or forged build)",
            "restart `aiui live` so ui.bin is rebuilt from the markup, re-review and re-approve; never edit ui.bin by hand",
            {"receipt_ui_bin_sha256": receipt.get("ui_bin_sha256"), "deterministic_ui_bin_sha256": deterministic_bin},
        ))
    problems.extend(_build_problems(proj, receipt, current_build, mode=mode, warnings=warn))

    # -- evidence: screens, shots, trace, coverage ----------------------------
    model = compiled["ir"]
    screen_ids = [str(s.get("id")) for s in model.get("screens") or [] if isinstance(s, dict)]
    receipt_screens = [s for s in receipt.get("screens") or [] if isinstance(s, dict)]
    receipt_ids = [str(s.get("id")) for s in receipt_screens]
    missing_screens = [sid for sid in screen_ids if sid not in receipt_ids]
    unknown_screens = [sid for sid in receipt_ids if sid not in screen_ids]
    if missing_screens or unknown_screens:
        problems.append(_problem(
            "GATE_RECEIPT",
            "receipt screens do not match the current design screens"
            + (f"; missing: {', '.join(missing_screens)}" if missing_screens else "")
            + (f"; unknown: {', '.join(unknown_screens)}" if unknown_screens else ""),
            "take a reviewed screenshot for every screen in the console after the last design change",
            {"missing_screens": missing_screens, "unknown_screens": unknown_screens},
        ))
    for prob in _shots_problems(proj, receipt):
        problems.append(_problem("GATE_RECEIPT", prob, "retake the screenshots in the live console and have the human approve again"))

    trace, trace_problems = _read_trace(proj, receipt)
    for prob in trace_problems:
        problems.append(_problem("GATE_RECEIPT", prob, "record a fresh trace in the console (`scenario/record`) and approve again"))
    if trace is not None:
        recorded_spec = trace.get("spec_sha256")
        if recorded_spec and recorded_spec != receipt.get("spec_sha256"):
            problems.append(_problem(
                "GATE_RECEIPT",
                "the trace was recorded against an older design (trace spec_sha256 differs from the receipt)",
                "record a fresh trace after the last design change, then have the human approve again",
                {"trace_spec_sha256": recorded_spec, "receipt_spec_sha256": receipt.get("spec_sha256")},
            ))
        for prob in _trace_ref_problems(model, trace):
            problems.append(_problem("GATE_RECEIPT", prob, "the trace looks stale: record a fresh trace in the live console"))
        session = receipt.get("session") if isinstance(receipt.get("session"), dict) else {}
        trace_session = trace.get("session")
        if isinstance(trace_session, str) and trace_session.strip() and trace_session != str(session.get("id") or ""):
            problems.append(_problem(
                "GATE_RECEIPT",
                "the trace was recorded in a different live session than the receipt (trace.session mismatch)",
                "the trace must be recorded by the same live session the human approved in; start `aiui live`, "
                "record a fresh trace and approve again",
                {"trace_session": trace_session, "receipt_session": session.get("id")},
            ))
        stopped = _parse_iso(trace.get("stopped_at"))
        started = _parse_iso(session.get("started_at"))
        approved = _parse_iso(session.get("approved_at"))
        if stopped and started and stopped < started - timedelta(seconds=5):
            problems.append(_problem(
                "GATE_RECEIPT", "the trace was recorded before the live session started (forged/replayed trace)",
                "record a fresh trace inside the live session the human approves in",
            ))
        if stopped and approved and stopped > approved + timedelta(seconds=5):
            problems.append(_problem(
                "GATE_RECEIPT", "the trace was recorded after the human approved (forged/replayed trace)",
                "record the trace before approving in the console",
            ))

    cov_problems, _uncovered = _coverage_problems(model, receipt, trace=trace)
    problems.extend(cov_problems)

    # -- session freshness + nonce replay --------------------------------------
    # `verify` checks a *frozen* approval: the receipt may be old, so only the
    # session window (started_at -> approved_at) is enforced, not its age.
    problems.extend(_session_problems(receipt, now=now, ttl_minutes=ttl_minutes,
                                      enforce_freshness=(mode != "verify")))
    if receipt_sha256 is None:
        receipt_sha256 = receipt_sha256_file(proj.approved_dir / "receipt.json") if (proj.approved_dir / "receipt.json").is_file() else receipt_sha256(receipt)
    problems.extend(_ledger_problems(proj, receipt, receipt_sha256, mode=mode))
    if mode == "verify" and load_ledger(proj) is None:
        warn.append({
            "code": "GATE_LEDGER_MISSING",
            "message": "approval ledger .aiui/receipt_ledger.json is missing; receipt replay protection could not be verified",
            "hint": "keep .aiui/receipt_ledger.json with the project; re-approve with `aiui design approve --receipt` to recreate it",
        })
    return problems


def _raise_for_problems(problems: list[dict[str, Any]], *, context: str = "receipt") -> None:
    """Raise a single actionable AIUIError from gate problems."""
    errors = [p for p in problems if p.get("code") in ("GATE_RECEIPT", "GATE_ARTIFACT_FORGED")]
    if not errors:
        return
    # Root-cause first: gate_problems orders stale/evidence problems before
    # artifact mismatches, so the first error carries the clearest code.
    primary = errors[0]
    code = primary["code"]
    message = primary["message"]
    if len(errors) > 1:
        message += f" (+{len(errors) - 1} more problem(s))"
    raise AIUIError(
        code,
        message,
        primary.get("hint", ""),
        exit_code=1,
        details={"context": context, "problems": errors},
    )


# ---------------------------------------------------------------------------
# receipt inspection (design check) + backend adapter
# ---------------------------------------------------------------------------


def inspect_receipt(
    project: Project | str | Path,
    *,
    mode: str = "check",
    now: datetime | None = None,
    ttl_minutes: float | None = None,
) -> dict[str, Any]:
    """Summarise ``design/approved/receipt.json`` for ``design check``."""
    proj = _project(project)
    path = proj.approved_dir / "receipt.json"
    result: dict[str, Any] = {
        "present": False,
        "valid": False,
        "path": RECEIPT_REL,
        "sha256": None,
        "problems": [],
        "warnings": [],
        "uncovered": [],
        "receipt": None,
    }
    if not path.is_file():
        result["problems"] = [_problem(
            "GATE_RECEIPT",
            "no live receipt yet: design/approved/receipt.json is missing",
            "run `aiui live`, have the human review every screen, run/record a trace and approve in the console",
        )]
        return result
    raw = path.read_bytes()
    digest = sha256_bytes(raw)
    result["present"] = True
    result["sha256"] = digest
    try:
        receipt = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        result["problems"] = [_problem("GATE_RECEIPT", f"receipt is not valid JSON: {exc}",
                                       "let the live console write the receipt; never hand-edit it")]
        return result
    result["receipt"] = receipt
    problems = gate_problems(proj, receipt, receipt_sha256=digest, mode=mode, now=now,
                             ttl_minutes=ttl_minutes, warnings=result["warnings"])
    result["problems"] = problems
    result["valid"] = not problems
    if isinstance(receipt, dict):
        coverage = receipt.get("coverage") if isinstance(receipt.get("coverage"), dict) else {}
        waivers = coverage.get("waivers")
        compiled = compile_live(proj)
        if compiled["ir"] is not None and not compiled["errors"]:
            trace_data, trace_problems = _read_trace(proj, receipt)
            trace = trace_data if not trace_problems else None
            result["uncovered"] = uncovered_items(
                compiled["ir"],
                traces=[trace] if isinstance(trace, dict) else [],
                waivers=waivers if isinstance(waivers, list) else [],
            )
    return result


class ReceiptBackend:
    """Adapter matching the live console's ``ReceiptBackend`` protocol.

    ``validate(receipt) -> list[str]`` and ``write(project, receipt) ->
    (relative_path, sha256)``.  When a project is bound, ``validate`` also
    checks the screenshot/trace evidence files so the console refuses to write
    a receipt whose evidence already vanished; deterministic build hashing and
    the coverage/session/ledger policy are applied by the CLI gate when the
    receipt is frozen via ``design approve --receipt``.
    """

    REQUIRED = set(RECEIPT_REQUIRED)

    def __init__(self, project: str | Path | None = None) -> None:
        self.project = Path(project).expanduser().resolve() if project is not None else None

    def validate(self, receipt: dict[str, Any]) -> list[str]:
        problems = receipt_structure_problems(receipt)
        if problems or self.project is None or not self.project.exists():
            return problems
        proj = Project.at(self.project)
        return evidence_file_problems(proj, receipt)

    def write(self, project: Project | str | Path, receipt: dict[str, Any]) -> tuple[str, str]:
        proj = _project(project)
        target = proj.approved_dir / "receipt.json"
        payload = serialize_receipt(receipt)
        _atomic_write(target, payload)
        return RECEIPT_REL, sha256_bytes(payload)


# ---------------------------------------------------------------------------
# atomic write helper
# ---------------------------------------------------------------------------


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o644)
        except OSError:
            pass
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


# ---------------------------------------------------------------------------
# approval.json verification (live + legacy)
# ---------------------------------------------------------------------------


def load_approval(project: Project | str | Path) -> dict[str, Any] | None:
    proj = _project(project)
    path = proj.approval_path
    if not path.is_file():
        return None
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AIUIError(
            "GATE_CORRUPT",
            f"approval.json is not valid JSON: {exc}",
            "re-run `aiui design approve --receipt design/approved/receipt.json` with a fresh console receipt",
            exit_code=1,
        ) from None
    if not isinstance(loaded, dict):
        raise AIUIError("GATE_CORRUPT", "approval.json must be a JSON object", "re-approve", exit_code=1)
    return loaded


def approval_mode(project: Project | str | Path, approval: dict[str, Any] | None) -> str:
    """``live`` or ``legacy`` for an approval / project."""
    if isinstance(approval, dict):
        if approval.get("mode") in ("live", "legacy"):
            return str(approval["mode"])
        if any(k in approval for k in ("receipt_sha256", "markup_sha256", "ui_bin_sha256", "build_sha256", "receipt")):
            return "live"
    return "live" if is_live_mode(project) else "legacy"


def _deterministic_html_sha256(project: Project) -> str | None:
    """Re-build the legacy prototype HTML in memory and return its sha256."""
    try:
        from . import proto as proto_mod  # lazy: proto imports receipt for the gate

        result = proto_mod.build(project, check_only=True)
        return result.get("html_sha256")
    except AIUIError:
        return None


def _verify_legacy_approval(project: Project, approval: dict[str, Any]) -> dict[str, Any]:
    """Old HTML approval rules + deterministic-build and shots-index checks."""
    from . import workflow as wfmod

    def fail(code: str, message: str, hint: str, details: dict[str, Any] | None = None) -> None:
        raise AIUIError(code, message, hint, exit_code=1, details=details or {})

    if not project.approved_spec_path.is_file() or not project.approved_html_path.is_file():
        fail(
            "GATE_APPROVED",
            "approved prototype files are missing",
            "re-run `aiui design approve` (or migrate to `aiui live` + `--receipt`)",
        )
    approved_spec = read_json(project.approved_spec_path, what="approved spec")
    if sha256_value(approved_spec) != approval.get("spec_sha256"):
        fail("GATE_CORRUPT", "approved spec does not match approval.json", "re-approve the design")
    approved_html_sha = sha256_file(project.approved_html_path)
    if approved_html_sha != approval.get("html_sha256"):
        fail("GATE_CORRUPT", "approved HTML hash does not match approval.json", "re-approve the design")

    # Deterministic build(spec): prototype.html is a build artifact, never a
    # hand-written page.  Rebuild in memory and compare working + approved HTML.
    deterministic = _deterministic_html_sha256(project)
    if deterministic is None:
        fail(
            "GATE_ARTIFACT_FORGED",
            "cannot deterministically rebuild prototype.html from the working spec",
            "fix the spec validation errors, run `aiui design build`, then re-approve",
        )
    if not project.html_path.is_file():
        fail("GATE_ARTIFACT_FORGED", "design/prototype.html is missing",
             "run `aiui design build` (never hand-write the prototype HTML)")
    if sha256_file(project.html_path) != deterministic:
        fail(
            "GATE_ARTIFACT_FORGED",
            "design/prototype.html is not the deterministic build of the spec (hand-written or stale)",
            "run `aiui design build`; never hand-edit prototype.html",
            {"current_html_sha256": sha256_file(project.html_path), "deterministic_html_sha256": deterministic},
        )
    if approved_html_sha != deterministic:
        fail(
            "GATE_ARTIFACT_FORGED",
            "approved HTML is not the deterministic build of the approved spec (forged)",
            "rebuild with `aiui design build`, then re-approve with a live console receipt",
            {"approved_html_sha256": approved_html_sha, "deterministic_html_sha256": deterministic},
        )
    if approval.get("html_sha256") != deterministic:
        fail("GATE_ARTIFACT_FORGED", "approval.html_sha256 is not the deterministic build of the spec",
             "re-approve the design", {"approval_html_sha256": approval.get("html_sha256"),
                                       "deterministic_html_sha256": deterministic})

    embedded = None
    try:
        from . import proto as proto_mod

        embedded = proto_mod.load_approved_html_spec(project)
    except AIUIError as exc:
        fail(exc.code, exc.message, exc.hint)
    if sha256_value(embedded) != approval.get("spec_sha256"):
        fail(
            "GATE_CORRUPT",
            "the spec embedded in the approved HTML is not the approved spec",
            "re-approve the design",
        )
    if project.spec_path.is_file() and sha256_value(project.load_spec()) != approval.get("spec_sha256"):
        fail(
            "GATE_STALE",
            "the working spec changed after approval",
            "re-render, ask the user again, then `aiui design approve --receipt` before generating",
        )

    # Shots: the index must belong to the same spec AND the same deterministic
    # HTML build; each shot is frozen in approval.shots.
    index_path = project.shots_dir / "index.json"
    if not index_path.is_file():
        fail("GATE_SHOTS", "shots index is missing", "run `aiui design shot --all`, then re-approve")
    try:
        index = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail("GATE_SHOTS", f"shots index is not valid JSON: {exc}", "run `aiui design shot --all`")
    if not isinstance(index, dict):
        fail("GATE_SHOTS", "shots index must be a JSON object", "run `aiui design shot --all`")
    if index.get("spec_sha256") != approval.get("spec_sha256"):
        fail(
            "GATE_SHOTS",
            "reference shots are stale: design/shots/index.json was rendered from an older spec",
            "run `aiui design shot --all`, have the human review the new shots, then re-approve",
            {"index_spec_sha256": index.get("spec_sha256"), "approval_spec_sha256": approval.get("spec_sha256")},
        )
    if index.get("html_sha256") != deterministic:
        fail(
            "GATE_SHOTS",
            "reference shots are stale: design/shots/index.json was rendered from a different HTML build",
            "run `aiui design shot --all` after `aiui design build`, then re-approve",
            {"index_html_sha256": index.get("html_sha256"), "deterministic_html_sha256": deterministic},
        )
    shots = [s for s in index.get("shots") or [] if isinstance(s, dict)]
    index_names = {str(s.get("name")) for s in shots}
    approved_shots = approval.get("shots") if isinstance(approval.get("shots"), dict) else {}
    if set(approved_shots) != index_names:
        fail(
            "GATE_SHOTS",
            "the shots changed after approval (index and approval.shots disagree)",
            "re-approve with a fresh console receipt; never reuse an old approval",
            {"index": sorted(index_names), "approval": sorted(approved_shots)},
        )
    for shot in shots:
        name = str(shot.get("name"))
        path = project.shots_dir / str(shot.get("file", ""))
        if not path.is_file():
            fail("GATE_SHOTS", f"approved shot is missing: {path}", "re-run `aiui design shot --all` and re-approve")
        digest = sha256_file(path)
        if shot.get("sha256") and shot.get("sha256") != digest:
            fail("GATE_SHOTS", f"shot {name!r} does not match its index hash", "re-run `aiui design shot --all`")
        if approved_shots.get(name) != digest:
            fail("GATE_SHOTS", f"shot {name!r} changed after approval", "re-approve the design")
    return {
        "mode": "legacy",
        "approval": approval,
        "hashes": {
            "spec_sha256": approval.get("spec_sha256"),
            "html_sha256": deterministic,
        },
        "warnings": [legacy_warning()],
    }


def _verify_live_approval(project: Project, approval: dict[str, Any]) -> dict[str, Any]:
    """Verify a frozen live approval: receipt, deterministic build, frozen files."""

    if approval.get("mode") != "live":
        raise AIUIError(
            "GATE_RECEIPT",
            "approval.json has no live receipt fields (receipt_sha256/markup_sha256/ui_bin_sha256/build_sha256) "
            "but the project has a live markup design",
            "old HTML approvals do not cover design/*.ui.xml; run `aiui live`, have the human approve, then "
            "`aiui design approve --receipt design/approved/receipt.json`",
            exit_code=1,
        )
    compiled = compile_live(project)
    if compiled["markup"] is None:
        raise AIUIError(
            "GATE_RECEIPT",
            "approval is live-mode but no design/*.ui.xml exists",
            "restore the markup (or re-approve the live design); a receipt is bound to the markup bytes",
            exit_code=1,
        )

    receipt_path = project.approved_dir / "receipt.json"
    if not receipt_path.is_file():
        raise AIUIError(
            "GATE_RECEIPT",
            "design/approved/receipt.json is missing",
            "run `aiui live`, have the human approve in the console, then `aiui design approve --receipt`",
            exit_code=1,
        )
    raw = receipt_path.read_bytes()
    receipt_sha = sha256_bytes(raw)
    if approval.get("receipt_sha256") != receipt_sha:
        raise AIUIError(
            "GATE_RECEIPT",
            "design/approved/receipt.json changed after the approval was frozen (receipt_sha256 mismatch)",
            "a new console approval overwrote the receipt, or the receipt was edited; re-run "
            "`aiui design approve --receipt design/approved/receipt.json` with a fresh human approval",
            exit_code=1,
            details={"approval_receipt_sha256": approval.get("receipt_sha256"), "current_receipt_sha256": receipt_sha},
        )
    try:
        receipt = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AIUIError(
            "GATE_RECEIPT",
            f"design/approved/receipt.json is not valid JSON: {exc}",
            "let the live console write the receipt; never hand-edit it",
            exit_code=1,
        ) from None

    # Working design changed after approval? (stale approval, not a forged one)
    approval_markup = approval.get("markup_sha256")
    if approval_markup and approval_markup != compiled["markup_sha256"]:
        raise AIUIError(
            "GATE_STALE",
            "the working markup changed after approval",
            "re-run `aiui live`, have the human re-review and approve in the console, then "
            "`aiui design approve --receipt design/approved/receipt.json`",
            exit_code=1,
            details={"approval_markup_sha256": approval_markup, "current_markup_sha256": compiled["markup_sha256"]},
        )
    if isinstance(receipt, dict) and approval_markup and receipt.get("spec_sha256") != approval_markup:
        raise AIUIError(
            "GATE_RECEIPT",
            "approval.markup_sha256 does not match the receipt's spec_sha256",
            "approval.json and receipt.json disagree; re-approve with the current console receipt",
            exit_code=1,
            details={"approval_markup_sha256": approval_markup, "receipt_spec_sha256": receipt.get("spec_sha256")},
        )

    warnings: list[dict[str, Any]] = []
    problems = gate_problems(project, receipt, receipt_sha256=receipt_sha, mode="verify", warnings=warnings)
    _raise_for_problems(problems, context="approval")

    # approval fields must agree with the receipt (and the deterministic chain)
    field_map = (
        ("markup_sha256", "spec_sha256"),
        ("ui_bin_sha256", "ui_bin_sha256"),
        ("build_sha256", "build_sha256"),
    )
    mismatched = [
        {"approval_field": field, "approval": approval.get(field), "receipt_field": receipt_field,
         "receipt": receipt.get(receipt_field)}
        for field, receipt_field in field_map
        if approval.get(field) != receipt.get(receipt_field)
    ]
    if approval.get("spec_sha256") not in (None, receipt.get("spec_sha256")):
        mismatched.append({"approval_field": "spec_sha256", "approval": approval.get("spec_sha256"),
                           "receipt_field": "spec_sha256", "receipt": receipt.get("spec_sha256")})
    if mismatched:
        raise AIUIError(
            "GATE_RECEIPT",
            "approval.json hashes do not match the frozen receipt: " + ", ".join(m["approval_field"] for m in mismatched),
            "approval.json was edited or belongs to another receipt; re-run `aiui design approve --receipt` "
            "with a fresh console receipt",
            exit_code=1,
            details={"mismatched": mismatched},
        )
    approval_coverage = approval.get("coverage") if isinstance(approval.get("coverage"), dict) else {}
    receipt_coverage = receipt.get("coverage") if isinstance(receipt.get("coverage"), dict) else {}
    for key in COVERAGE_INT_FIELDS:
        if approval_coverage.get(key) != receipt_coverage.get(key):
            raise AIUIError(
                "GATE_RECEIPT",
                f"approval.coverage.{key} does not match the frozen receipt",
                "approval.json was edited; re-approve with the console receipt",
                exit_code=1,
            )

    # Frozen artifacts: approved markup + approved ui.bin must be exactly what
    # the receipt covers / what the deterministic compiler produces.
    approved_markup = project.approved_dir / "app.ui.xml"
    approved_bin = project.approved_dir / "ui.bin"
    if not approved_markup.is_file():
        raise AIUIError(
            "GATE_ARTIFACT_FORGED",
            "design/approved/app.ui.xml is missing; the frozen markup cannot be verified",
            "re-approve: `aiui design approve --receipt design/approved/receipt.json` with a fresh console receipt",
            exit_code=1,
        )
    if sha256_file(approved_markup) != receipt.get("spec_sha256"):
        raise AIUIError(
            "GATE_ARTIFACT_FORGED",
            "design/approved/app.ui.xml is not the markup the receipt covers (forged frozen artifact)",
            "re-approve from a fresh `aiui live` receipt; never edit design/approved/* by hand",
            exit_code=1,
            details={"approved_markup_sha256": sha256_file(approved_markup),
                     "receipt_spec_sha256": receipt.get("spec_sha256")},
        )
    if not approved_bin.is_file():
        raise AIUIError(
            "GATE_ARTIFACT_FORGED",
            "design/approved/ui.bin is missing; the frozen binary cannot be verified",
            "re-approve: `aiui design approve --receipt design/approved/receipt.json` with a fresh console receipt",
            exit_code=1,
        )
    approved_bin_sha = sha256_file(approved_bin)
    if approved_bin_sha != receipt.get("ui_bin_sha256") or approved_bin_sha != compiled["ui_bin_sha256"]:
        raise AIUIError(
            "GATE_ARTIFACT_FORGED",
            "design/approved/ui.bin is not the deterministic build of the approved markup (forged artifact)",
            "re-approve from a fresh `aiui live` receipt; never edit ui.bin or design/approved/* by hand",
            exit_code=1,
            details={"approved_ui_bin_sha256": approved_bin_sha,
                     "deterministic_ui_bin_sha256": compiled["ui_bin_sha256"],
                     "receipt_ui_bin_sha256": receipt.get("ui_bin_sha256")},
        )

    return {
        "mode": "live",
        "approval": approval,
        "receipt": receipt,
        "receipt_sha256": receipt_sha,
        "hashes": {
            "markup_sha256": compiled["markup_sha256"],
            "ui_bin_sha256": compiled["ui_bin_sha256"],
            "build_sha256": receipt.get("build_sha256"),
        },
        "warnings": warnings,
    }


def verify_approval(
    project: Project | str | Path,
    approval: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Verify ``design/approved/approval.json`` (and its receipt/frozen artifacts).

    Returns ``{mode, approval, hashes, warnings, ...}``; raises ``AIUIError``
    with ``GATE_APPROVED`` / ``GATE_STALE`` / ``GATE_RECEIPT`` /
    ``GATE_ARTIFACT_FORGED`` / ``GATE_SHOTS`` / ``GATE_CORRUPT``.
    """
    proj = _project(project)
    if approval is None:
        approval = load_approval(proj)
    if approval is None:
        raise AIUIError(
            "GATE_APPROVED",
            "prototype has not been approved",
            "run `aiui live`, have the human approve in the console, then "
            "`aiui design approve --receipt design/approved/receipt.json`",
            exit_code=1,
        )
    if approval_mode(proj, approval) == "live":
        return _verify_live_approval(proj, approval)
    return _verify_legacy_approval(proj, approval)


# ---------------------------------------------------------------------------
# live extraction helpers (used by extract/gen when markup is the design truth)
# ---------------------------------------------------------------------------


def build_live_contract(design: dict[str, Any], hashes: dict[str, str], lock: dict[str, Any] | None = None) -> dict[str, Any]:
    """Deterministic contract projection for a live/markup approval."""
    from . import CONTRACT_VERSION
    from . import ids as idlock

    meta = design.get("meta") or {}
    screens = design.get("screens") or []
    contract: dict[str, Any] = {
        "version": CONTRACT_VERSION,
        "meta": {
            "name": meta.get("name", "project"),
            "display": meta.get("display"),
            "lvgl": meta.get("lvgl_target", LVGL_VERSION),
            "source": "approved-live-receipt",
            "spec_sha256": hashes.get("markup_sha256"),
            "ui_bin_sha256": hashes.get("ui_bin_sha256"),
            "build_sha256": hashes.get("build_sha256"),
        },
        "screen_count": len(screens),
        "screens": [screen.get("id") for screen in screens if isinstance(screen, dict)],
        "subjects": design.get("subjects") or [],
        "commands": design.get("commands") or [],
        "events": design.get("events") or [],
    }
    if lock is not None:
        idlock.decorate_contract(contract, design, lock)
    return contract
