"""Project the approved prototype into machine-readable artifacts.

The approved HTML embeds the spec, so extraction is lossless and does not read
the working copy.  Everything written here is a deterministic projection:

    contract/contract.json       message truth (subjects/commands/events)
    ui/ui.ir.json                layout/style/binding truth for the generator
    panel/panel.json             control surface for the PC IO panel
    app/presenter.plan.json      rules + navigation for the presenter seed
    tests/scenarios/gen/*.jsonl  scenarios recorded/declared in the prototype
    reference/*.png              exact renders of the approved prototype

Hand edits to these files are detected by ``aiui gen --check`` and ``aiui lint``.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from typing import Any

from . import CONTRACT_VERSION, IR_VERSION
from . import ids as idlock
from .errors import AIUIError
from .hashing import sha256_file, sha256_value
from .jsonio import read_json, write_json, write_text
from .paths import Project
from .proto import load_approved_html_spec, load_shots_index
from .spec import validate
from . import workflow as wfmod
from . import receipt as receipt_mod


# ------------------------------------------------------------------ builders
def build_contract(spec: dict[str, Any], approval: dict[str, Any], lock: dict[str, Any] | None = None) -> dict[str, Any]:
    meta = spec.get("meta") or {}
    screens = spec.get("screens") or []
    contract = {
        "version": CONTRACT_VERSION,
        "meta": {
            "name": meta.get("name", "project"),
            "display": meta.get("display"),
            "lvgl": meta.get("lvgl_target", "9.5.0"),
            "source": "approved-prototype",
            "spec_sha256": approval.get("spec_sha256"),
        },
        "screen_count": len(screens),
        "screens": [screen.get("id") for screen in screens],
        "subjects": spec.get("subjects") or [],
        "commands": spec.get("commands") or [],
        "events": spec.get("events") or [],
    }
    if lock is not None:
        idlock.decorate_contract(contract, spec, lock)
    return contract


def build_ir(spec: dict[str, Any], approval: dict[str, Any]) -> dict[str, Any]:
    meta = spec.get("meta") or {}
    return {
        "ir_version": IR_VERSION,
        "name": meta.get("name", "project"),
        "display": meta.get("display"),
        "theme": spec.get("theme"),
        "assets": spec.get("assets") or [],
        "screens": spec.get("screens") or [],
        "nav": spec.get("nav") or [],
        "source": {
            "kind": "approved-prototype",
            "proto_version": spec.get("proto_version"),
            "spec_sha256": approval.get("spec_sha256"),
            "html_sha256": approval.get("html_sha256"),
        },
    }


def _human_label(value: str) -> str:
    text = re.sub(r"[_-]+", " ", str(value or "")).strip()
    text = text.replace("−", "-").replace("→", "->").replace("—", "-")
    return text[:1].upper() + text[1:] if text else str(value or "")


def _bind_value(node: dict[str, Any], prop: str) -> dict[str, Any] | None:
    bind = node.get("bind")
    if isinstance(bind, dict):
        return bind if bind.get("prop") == prop else None
    for item in bind or []:
        if isinstance(item, dict) and item.get("prop") == prop:
            return item
    return None


def _event_for(node: dict[str, Any], on: str) -> str | None:
    for event in node.get("events") or []:
        if isinstance(event, dict) and event.get("on") == on:
            return event.get("event")
    return None


def build_panel(spec: dict[str, Any], shots: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    meta = spec.get("meta") or {}
    screens = spec.get("screens") or []
    subjects = {s.get("name"): s for s in (spec.get("subjects") or [])}
    commands = {c.get("name"): c for c in (spec.get("commands") or [])}
    events = {e.get("name"): e for e in (spec.get("events") or [])}
    overrides = ((spec.get("panel") or {}).get("controls") or {})
    hide = set((spec.get("panel") or {}).get("hide") or [])
    group_overrides = ((spec.get("panel") or {}).get("groups") or [])
    groups: dict[str, dict[str, Any]] = {
        "screens": {"id": "screens", "label": "Screens", "order": 0},
        "actions": {"id": "actions", "label": "Actions", "order": 10},
        "controls": {"id": "controls", "label": "Controls", "order": 20},
        "simulate": {"id": "simulate", "label": "Simulate", "order": 90},
    }
    for group in group_overrides:
        if isinstance(group, dict) and group.get("id"):
            groups[group["id"]] = {
                "id": group["id"],
                "label": group.get("label", _human_label(group["id"])),
                "order": int(group.get("order", 50)),
            }

    controls: list[dict[str, Any]] = []
    widgets: list[dict[str, Any]] = []
    bound_commands: set[str] = set()
    bound_events: set[str] = set()
    represented_subjects: set[str] = set()
    order_by_screen: dict[str, int] = {}

    def add_control(screen_id: str, control: dict[str, Any], node: dict[str, Any] | None = None) -> None:
        cid = control.get("id") or f"{screen_id}.{control.get('widget') or control.get('command') or control.get('event') or control.get('subject')}"
        control["id"] = cid
        if cid in hide or (node and node.get("id") in hide):
            return
        control.setdefault("screen", screen_id)
        control.setdefault("group", "actions" if control.get("kind") == "command" else "controls")
        control.setdefault("order", order_by_screen.get(screen_id, 0) + 1)
        order_by_screen[screen_id] = int(control["order"])
        control.setdefault("primary", False)
        control.setdefault("danger", False)
        override = overrides.get(cid) or (overrides.get(node.get("id")) if node else None) or {}
        control.update(override)
        controls.append(control)

    for screen_index, screen in enumerate(screens):
        screen_id = screen.get("id")
        root = screen.get("root")
        if not isinstance(root, dict):
            continue
        order_by_screen[screen_id] = 0
        stack = [root]
        while stack:
            node = stack.pop()
            if not isinstance(node, dict):
                continue
            node_id = node.get("id")
            typ = node.get("type")
            if node_id:
                widgets.append(
                    {
                        "id": node_id,
                        "screen": screen_id,
                        "type": typ,
                        "bind": node.get("bind"),
                        "events": node.get("events") or [],
                        "layout": node.get("layout"),
                    }
                )
            events_here = node.get("events") or []
            for event in events_here:
                if not isinstance(event, dict):
                    continue
                cmd = event.get("cmd")
                ev = event.get("event")
                if cmd and cmd in commands:
                    bound_commands.add(cmd)
                    label = (node.get("props") or {}).get("text") or _human_label(node_id or cmd)
                    add_control(
                        screen_id,
                        {
                            "id": f"{screen_id}.{node_id}.{cmd}",
                            "kind": "command",
                            "command": cmd,
                            "label": label,
                            "widget": node_id,
                            "hint": f"{label} -> {cmd}",
                        },
                        node,
                    )
                if ev and ev in events:
                    bound_events.add(ev)
                    # Widget-bound events are already exercised by the widget
                    # itself; expose them only if the design marks them primary.
                    if events[ev].get("exposed"):
                        add_control(
                            screen_id,
                            {
                                "id": f"{screen_id}.{node_id}.{ev}",
                                "kind": "event",
                                "event": ev,
                                "control": "number" if events[ev].get("arg") == "int" else "button",
                                "label": _human_label(ev),
                                "widget": node_id,
                                "group": "simulate",
                            },
                            node,
                        )
            # A bound subject becomes a panel control, not a raw list entry.
            if typ in ("slider", "arc", "bar"):
                bind = _bind_value(node, "value")
                if bind and bind.get("subject") in subjects:
                    subj = subjects[bind["subject"]]
                    represented_subjects.add(bind["subject"])
                    add_control(
                        screen_id,
                        {
                            "id": f"{screen_id}.{node_id}",
                            "kind": "subject",
                            "subject": bind["subject"],
                            "control": "slider",
                            "label": _human_label(bind["subject"]),
                            "widget": node_id,
                            "min": (node.get("props") or {}).get("min", subj.get("min", 0)),
                            "max": (node.get("props") or {}).get("max", subj.get("max", 100)),
                            "unit": subj.get("unit", ""),
                            "init": subj.get("init"),
                            "hint": f"{_human_label(bind['subject'])} {subj.get('min', '')}..{subj.get('max', '')}",
                        },
                        node,
                    )
            elif typ in ("switch", "checkbox"):
                bind = _bind_value(node, "checked")
                if bind and bind.get("subject") in subjects:
                    represented_subjects.add(bind["subject"])
                    subj = subjects[bind["subject"]]
                    add_control(
                        screen_id,
                        {
                            "id": f"{screen_id}.{node_id}",
                            "kind": "subject",
                            "subject": bind["subject"],
                            "control": "switch",
                            "label": _human_label(bind["subject"]),
                            "init": subj.get("init"),
                            "widget": node_id,
                        },
                        node,
                    )
            elif typ in ("dropdown", "roller"):
                bind = _bind_value(node, "selected")
                if bind and bind.get("subject") in subjects:
                    represented_subjects.add(bind["subject"])
                    subj = subjects[bind["subject"]]
                    add_control(
                        screen_id,
                        {
                            "id": f"{screen_id}.{node_id}",
                            "kind": "subject",
                            "subject": bind["subject"],
                            "control": "select",
                            "label": _human_label(bind["subject"]),
                            "widget": node_id,
                            "values": subj.get("values") or [],
                        },
                        node,
                    )
            for child in reversed(node.get("children") or []):
                if isinstance(child, dict):
                    stack.append(child)

    # Commands/events not tied to a widget still need an acceptance entry.
    for name, command in commands.items():
        if command.get("exposed") is False or name in bound_commands:
            continue
        add_control("global", {"id": f"global.cmd.{name}", "kind": "command", "command": name,
                               "label": _human_label(name), "hint": f"send {name}", "group": "actions"})
    for name, event in events.items():
        if event.get("exposed") is False or name in bound_events:
            continue
        add_control("global", {"id": f"global.evt.{name}", "kind": "event", "event": name,
                               "control": "number" if event.get("arg") == "int" else "button",
                               "label": _human_label(name), "hint": f"inject {name}", "group": "simulate"})
    for name, subject in subjects.items():
        if subject.get("exposed") is False or name in represented_subjects:
            continue
        if subject.get("type") == "bool":
            control = "switch"
        elif subject.get("values"):
            control = "select"
        elif subject.get("type") == "int":
            control = "slider"
        else:
            control = "text"
        add_control("global", {"id": f"global.subj.{name}", "kind": "subject", "subject": name,
                               "control": control, "label": _human_label(name), "group": "simulate",
                               "min": subject.get("min", 0), "max": subject.get("max", 100),
                               "unit": subject.get("unit", ""), "values": subject.get("values") or []})

    # Screens are a first-class group.
    for screen in screens:
        add_control("global", {"id": f"screen.{screen.get('id')}", "kind": "screen",
                               "screen": screen.get("id"), "label": screen.get("title") or _human_label(screen.get("id")),
                               "group": "screens", "order": screen.get("index", 0)})

    controls.sort(key=lambda c: (
        str(c.get("group") or ""),
        int(c.get("order") or 0),
        c.get("screen") or "",
        c.get("id") or "",
    ))

    # Human acceptance checklist derived from scenarios, using the same labels
    # as the generated panel.
    widget_labels = {c.get("widget"): c.get("label") for c in controls if c.get("widget") and c.get("label")}
    command_labels = {c.get("command"): c.get("label") for c in controls if c.get("command") and c.get("label")}
    event_labels = {c.get("event"): c.get("label") for c in controls if c.get("event") and c.get("label")}
    subject_labels = {c.get("subject"): c.get("label") for c in controls if c.get("subject") and c.get("label")}
    subject_units = {s.get("name"): s.get("unit", "") for s in (spec.get("subjects") or [])}
    checklist: list[dict[str, Any]] = []
    for scenario in spec.get("scenarios") or []:
        name = scenario.get("name") or "scenario"
        for step in scenario.get("steps") or []:
            if not isinstance(step, dict):
                continue
            text = None
            control = None
            if "tap" in step:
                label = widget_labels.get(step["tap"], _human_label(step["tap"]))
                text = f"点击 “{label}”"
                control = step["tap"]
            elif "set" in step:
                label = widget_labels.get(step["set"], _human_label(step["set"]))
                text = f"把 “{label}” 设为 {step.get('value')}"
                control = step["set"]
            elif "cmd" in step:
                label = command_labels.get(step["cmd"], _human_label(step["cmd"]))
                text = f"触发 “{label}”" + (f"（参数 {step.get('arg')}）" if step.get("arg") is not None else "")
                control = step["cmd"]
            elif "event" in step:
                label = event_labels.get(step["event"], _human_label(step["event"]))
                text = f"注入 “{label}”" + (f"（参数 {step.get('arg')}）" if step.get("arg") is not None else "")
                control = step["event"]
            expect = step.get("expect") or {}
            expected = ""
            if expect:
                bits = []
                if "subject" in expect:
                    subj = expect["subject"]
                    bits.append(f"{subject_labels.get(subj, _human_label(subj))} = {expect.get('value')}{subject_units.get(subj, '')}")
                if "screen" in expect:
                    bits.append(f"屏幕 = {expect['screen']}")
                if "widget" in expect:
                    wid = expect["widget"]
                    bits.append(f"{widget_labels.get(wid, _human_label(wid))} = {expect.get('text', expect.get('value'))}")
                expected = "；".join(bits)
            if text:
                row = {"scenario": name, "step": text, "expect": expected, "control": control}
                if not any(x["step"] == text and x["expect"] == expected for x in checklist):
                    checklist.append(row)
            elif expected and checklist:
                prev = checklist[-1]
                prev["expect"] = (prev["expect"] + "；" if prev["expect"] else "") + expected

    shot_list = shots or []
    return {
        "version": 2,
        "project": meta.get("name", "project"),
        "display": meta.get("display"),
        "input": meta.get("input", "touch"),
        "touch": meta.get("touch"),
        "language": meta.get("language", "en"),
        "screens": [
            {"id": screen.get("id"), "index": index, "title": screen.get("title", "")}
            for index, screen in enumerate(screens)
        ],
        "groups": sorted(groups.values(), key=lambda g: int(g.get("order", 50))),
        "controls": controls,
        "checklist": checklist,
        "subjects": [
            {
                "name": subject.get("name"),
                "type": subject.get("type"),
                "init": subject.get("init"),
                "min": subject.get("min"),
                "max": subject.get("max"),
                "values": subject.get("values"),
                "unit": subject.get("unit"),
                "exposed": subject.get("exposed", True),
            }
            for subject in (spec.get("subjects") or [])
        ],
        "commands": spec.get("commands") or [],
        "events": spec.get("events") or [],
        "widgets": widgets,
        "shots": [
            {
                "name": shot.get("name"),
                "screen": shot.get("screen"),
                "file": f"reference/{shot.get('file')}",
            }
            for shot in shot_list
        ],
    }



def scenario_steps(scenario: dict[str, Any]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for step in scenario.get("steps") or []:
        if not isinstance(step, dict):
            continue
        if "cmd" in step:
            row: dict[str, Any] = {"dir": "cmd", "cmd": step["cmd"]}
            if step.get("arg") is not None:
                row["arg"] = step["arg"]
            out.append(row)
        elif "event" in step:
            row = {"dir": "event", "event": step["event"]}
            if step.get("arg") is not None:
                row["arg"] = step["arg"]
            out.append(row)
        elif "tap" in step:
            out.append({"dir": "tap", "widget": step["tap"]})
        elif "set" in step:
            out.append({"dir": "set", "widget": step["set"], "v": step.get("value", 0)})
        elif "expect" in step:
            expect = step["expect"] or {}
            if "subject" in expect:
                out.append({"dir": "expect_state", "subj": expect["subject"], "v": expect.get("value")})
            if "screen" in expect:
                out.append({"dir": "expect_screen", "screen": expect["screen"]})
            if "widget" in expect:
                if "text" in expect:
                    out.append({"dir": "expect_widget", "widget": expect["widget"], "text": expect["text"]})
                if "value" in expect:
                    out.append({"dir": "expect_widget", "widget": expect["widget"], "v": expect["value"]})
    return out


def build_presenter_plan(spec: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": 1,
        "screens": [screen.get("id") for screen in (spec.get("screens") or [])],
        "rules": spec.get("rules") or [],
        "nav": spec.get("nav") or [],
        "note": "seed for app/src/presenter.c; generated engine lands with the C codegen milestone",
    }


# -------------------------------------------------------------------- extract
def _load_approval(project: Project) -> dict[str, Any]:
    if not project.approval_path.is_file():
        raise AIUIError(
            "GATE_APPROVED",
            "prototype has not been approved",
            "run `aiui live`, have the human approve in the console, then run "
            "`aiui design approve --receipt design/approved/receipt.json`",
            exit_code=1,
        )
    return read_json(project.approval_path, what="approval")


def _verify_approval(project: Project, approval: dict[str, Any]) -> dict[str, Any]:
    """Verify the frozen approval (receipt + deterministic build) via receipt.py."""
    return receipt_mod.verify_approval(project, approval)


def reference_shots(project: Project, approval: dict[str, Any]) -> list[dict[str, Any]]:
    index = load_shots_index(project)
    if not index:
        raise AIUIError("GATE_SHOTS", "shots index is missing", "run `aiui design shot` and re-approve", exit_code=1)
    out: list[dict[str, Any]] = []
    for shot in index.get("shots") or []:
        name = shot.get("name")
        expected = (approval.get("shots") or {}).get(name)
        src = project.shots_dir / shot.get("file", "")
        if not src.is_file():
            raise AIUIError("GATE_SHOTS", f"approved shot is missing: {src}", "re-approve", exit_code=1)
        if expected and expected != sha256_file(src):
            raise AIUIError("GATE_SHOTS", f"shot {name!r} changed after approval", "re-approve", exit_code=1)
        out.append(
            {
                "name": name,
                "screen": shot.get("screen"),
                "set": shot.get("set") or {},
                "file": shot.get("file"),
                "source": src,
                "sha256": sha256_file(src),
            }
        )
    return out


# ------------------------------------------------------------ live (markup)
def _live_manifest_files(project: Project) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for path in (project.contract_path, project.ir_path, project.root / "ui" / "ui.bin"):
        if path.is_file():
            entries.append({"path": project.rel(path), "sha256": sha256_file(path), "category": "generated"})
    return entries


def _live_model_and_hashes(project: Project) -> tuple[dict[str, Any], dict[str, str], dict[str, Any]]:
    """Verify the live approval and compile the deterministic design model."""
    info = receipt_mod.verify_approval(project)
    compiled = receipt_mod.compile_live(project)
    if compiled["errors"] or compiled["ir"] is None:
        raise AIUIError(
            "GATE_RECEIPT",
            "the markup does not compile; cannot project the approved live design",
            "fix the diagnostics and repeat the live review",
            exit_code=1,
            details={"diagnostics": compiled["errors"]},
        )
    return compiled["ir"], info["hashes"], info


def _extract_live(project: Project) -> dict[str, Any]:
    """Package the approved live design: contract from IR + IR + deterministic ui.bin.

    Live extraction never requires ``design/approved/prototype.html`` or the
    legacy HTML spec: the design truth is ``design/app.ui.xml`` + the receipt.
    Firmware C codegen from markup is a later milestone; this projection is the
    deterministic hand-off (contract / IR / ui.bin).
    """
    model, hashes, info = _live_model_and_hashes(project)
    compiled = receipt_mod.compile_live(project)
    traces = receipt_mod.collect_traces(project, compiled["markup_sha256"])
    waivers = receipt_mod.receipt_waivers(project)
    audit = receipt_mod.audit_model(
        model, source=compiled["rel"], traces=traces, waivers=waivers,
        raw_text=compiled["raw"],
    )
    audit_errors = receipt_mod.audit_errors(audit)
    if audit_errors:
        raise AIUIError(
            "GATE_AUDIT",
            f"static completeness audit failed: {len(audit_errors)} error(s)",
            "; ".join(issue["message"] for issue in audit_errors[:3]),
            exit_code=1,
            details={"issues": audit},
        )
    lock = idlock.assign(project, model)
    contract = receipt_mod.build_live_contract(model, hashes, lock)
    write_json(project.contract_path, contract)
    write_json(project.ir_path, model)
    ui_bin_path = project.root / "ui" / "ui.bin"
    receipt_mod._atomic_write(ui_bin_path, compiled["blob"] or b"")

    data = wfmod.load(project)
    data["hashes"]["contract"] = sha256_value(contract)
    data["hashes"]["ir"] = sha256_value(model)
    data["hashes"]["ui_bin"] = compiled["ui_bin_sha256"]
    wfmod.save(project, data)
    return {
        "ok": True,
        "mode": "live",
        "contract": str(project.contract_path),
        "contract_sha256": data["hashes"]["contract"],
        "ir": str(project.ir_path),
        "ir_sha256": data["hashes"]["ir"],
        "ui_bin": str(ui_bin_path),
        "ui_bin_sha256": compiled["ui_bin_sha256"],
        "spec_sha256": compiled["markup_sha256"],
        "scenarios": len(model.get("scenarios") or []),
        "references": 0,
        "warnings": info["warnings"],
        "next": "firmware codegen pending",
    }


def live_generate(project: Project, *, check: bool = False, force: bool = False, plan: bool = False) -> dict[str, Any]:
    """Live-mode ``aiui gen``: verify the receipt, package ui.bin + contract.

    This is deliberately minimal: the hard gate is receipt + deterministic
    build; firmware C codegen from markup is not part of this milestone, so the
    command returns ``next: firmware codegen pending`` after packaging the
    approved ``ui.bin``, IR and contract.
    """
    expected = expected_hashes(project)
    actual = projection_hashes(project)
    missing = [key for key, value in actual.items() if value is None]
    stale = [key for key, value in actual.items() if value is not None and value != expected.get(key)]
    up_to_date = not missing and not stale and not force
    data = wfmod.load(project)
    warnings: list[dict[str, Any]] = []

    def manifest() -> list[dict[str, Any]]:
        files = _live_manifest_files(project)
        write_json(
            project.aiui_dir / "manifest.json",
            {
                "version": 1,
                "component": "0.3.0",
                "generator": "live-ui-bin",
                "spec_sha256": data["hashes"].get("markup"),
                "files": files,
                "limitations": [
                    "live mode: approved ui.bin + contract/IR are packaged; firmware C codegen from markup is pending",
                ],
            },
        )
        return files

    if check:
        return {
            "ok": up_to_date,
            "up_to_date": up_to_date,
            "mode": "live",
            "missing": missing,
            "stale": stale,
            "expected": expected,
            "actual": actual,
            "stage": data["stage"],
            "warnings": warnings,
            "next_actions": [] if up_to_date else ["run `aiui gen` to package the approved ui.bin + contract"],
        }
    if plan:
        changes = []
        for key in sorted(set(expected) | set(actual)):
            if actual.get(key) is None:
                action = "add"
            elif expected.get(key) == actual.get(key):
                action = "unchanged"
            else:
                action = "changed"
            changes.append({"key": key, "action": action, "expected": expected.get(key), "actual": actual.get(key)})
        return {
            "ok": True,
            "plan": True,
            "mode": "live",
            "conflicts": [],
            "added": [c["key"] for c in changes if c["action"] == "add"],
            "changed": [c["key"] for c in changes if c["action"] == "changed"],
            "unchanged": [c["key"] for c in changes if c["action"] == "unchanged"],
            "changes": changes,
            "stage": data["stage"],
            "next": "firmware codegen pending",
            "next_actions": data["next_actions"],
        }

    if up_to_date:
        files = manifest()
        data["hashes"]["contract"] = expected["contract"]
        data["hashes"]["ir"] = expected["ir"]
        data["hashes"]["ui_bin"] = expected["ui_bin"]
        if data["stage"] == "approved":
            data["stage"] = "extracted"
        wfmod.save(project, data)
        return {
            "ok": True,
            "up_to_date": True,
            "mode": "live",
            "stage": data["stage"],
            "warnings": warnings,
            "next": "firmware codegen pending",
            "next_actions": data["next_actions"],
            "summary": [
                f"contract {project.rel(project.contract_path)}",
                "IR       ui/ui.ir.json",
                "ui.bin   ui/ui.bin",
                f"files    {len(files)}",
                "next     firmware codegen pending (live UI-BIN path)",
            ],
        }

    report = _extract_live(project)
    files = manifest()
    data = wfmod.load(project)
    if data["stage"] in ("approved", "extracted"):
        data["stage"] = "extracted"
    data["gates"]["generated"] = False
    data["hashes"]["contract"] = expected["contract"]
    data["hashes"]["ir"] = expected["ir"]
    data["hashes"]["ui_bin"] = expected["ui_bin"]
    wfmod.save(project, data)
    return {
        "ok": True,
        "up_to_date": False,
        "mode": "live",
        "stage": data["stage"],
        "contract": report["contract"],
        "ir": report["ir"],
        "ui_bin": report["ui_bin"],
        "ui_bin_sha256": report["ui_bin_sha256"],
        "files": len(files),
        "warnings": warnings,
        "next": "firmware codegen pending",
        "next_actions": data["next_actions"],
        "limitations": [
            "live mode: approved ui.bin + contract/IR are packaged; firmware C codegen from markup is pending",
        ],
        "summary": [
            f"contract   {project.rel(project.contract_path)}",
            "IR         ui/ui.ir.json",
            "ui.bin     ui/ui.bin  (the deterministic build of design/app.ui.xml)",
            f"manifest   .aiui/manifest.json ({len(files)} file(s))",
            "next       firmware codegen pending (live UI-BIN path)",
        ],
    }


def extract(project: Project) -> dict[str, Any]:
    if receipt_mod.is_live_mode(project):
        return _extract_live(project)
    approval = _load_approval(project)
    info = _verify_approval(project, approval)
    warnings = info.get("warnings") or []
    spec = load_approved_html_spec(project)
    issues = validate(spec, project)
    if issues.has_errors():
        raise AIUIError(
            "E_APPROVED_INVALID",
            "approved prototype does not validate with the current component",
            issues.errors[0].message,
            exit_code=1,
            details={"issues": issues.as_list()},
        )
    traces = receipt_mod.collect_traces(project, approval.get("spec_sha256"))
    waivers = receipt_mod.receipt_waivers(project)
    audit = receipt_mod.audit_model(
        spec, source=project.rel(project.spec_path), traces=traces, waivers=waivers,
        raw_text=project.spec_path.read_text(encoding="utf-8") if project.spec_path.is_file() else "",
    )
    audit_errors = receipt_mod.audit_errors(audit)
    if audit_errors:
        raise AIUIError(
            "GATE_AUDIT",
            f"static completeness audit failed: {len(audit_errors)} error(s)",
            "; ".join(issue["message"] for issue in audit_errors[:3]),
            exit_code=1,
            details={"issues": audit},
        )

    shots = reference_shots(project, approval)
    lock = idlock.assign(project, spec)
    contract = build_contract(spec, approval, lock)
    ir = build_ir(spec, approval)
    panel = build_panel(spec, shots)
    presenter_plan = build_presenter_plan(spec)

    write_json(project.contract_path, contract)
    write_json(project.ir_path, ir)
    write_json(project.root / "panel" / "panel.json", panel)
    write_json(project.root / "app" / "presenter.plan.json", presenter_plan)

    scenario_dir = project.root / "tests" / "scenarios" / "gen"
    if scenario_dir.exists():
        for old in scenario_dir.glob("*.jsonl"):
            old.unlink()
    scenario_dir.mkdir(parents=True, exist_ok=True)
    scenario_files: list[str] = []
    for scenario in spec.get("scenarios") or []:
        name = scenario.get("name") or "scenario"
        lines = [json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in scenario_steps(scenario)]
        path = scenario_dir / f"{name}.jsonl"
        write_text(path, "\n".join(lines) + ("\n" if lines else ""))
        scenario_files.append(project.rel(path))

    reference_dir = project.root / "reference"
    if reference_dir.exists():
        for old in reference_dir.glob("*.png"):
            old.unlink()
    reference_dir.mkdir(parents=True, exist_ok=True)
    reference_index: list[dict[str, Any]] = []
    for shot in shots:
        dest = reference_dir / shot["file"]
        shutil.copy2(shot["source"], dest)
        reference_index.append(
            {
                "name": shot["name"],
                "screen": shot["screen"],
                "set": shot["set"],
                "file": dest.name,
                "sha256": shot["sha256"],
            }
        )
    write_json(
        reference_dir / "index.json",
        {
            "spec_sha256": approval.get("spec_sha256"),
            "html_sha256": approval.get("html_sha256"),
            "shots": reference_index,
        },
    )

    data = wfmod.load(project)
    data["hashes"]["contract"] = sha256_value(contract)
    data["hashes"]["ir"] = sha256_value(ir)
    wfmod.save(project, data)

    return {
        "ok": True,
        "mode": "legacy",
        "contract": str(project.contract_path),
        "contract_sha256": data["hashes"]["contract"],
        "ir": str(project.ir_path),
        "ir_sha256": data["hashes"]["ir"],
        "panel": str(project.root / "panel" / "panel.json"),
        "presenter_plan": str(project.root / "app" / "presenter.plan.json"),
        "scenarios": len(scenario_files),
        "scenario_files": scenario_files,
        "references": len(reference_index),
        "spec_sha256": approval.get("spec_sha256"),
        "warnings": warnings,
    }


def projection_hashes(project: Project) -> dict[str, str | None]:
    """Hashes of the existing projection files (None when missing)."""
    if receipt_mod.is_live_mode(project):
        def hash_json(path: Path) -> str | None:
            if not path.is_file():
                return None
            try:
                return sha256_value(read_json(path))
            except AIUIError:
                return None

        ui_bin_path = project.root / "ui" / "ui.bin"
        return {
            "contract": hash_json(project.contract_path),
            "ir": hash_json(project.ir_path),
            "ui_bin": sha256_file(ui_bin_path) if ui_bin_path.is_file() else None,
        }

    def hash_file(path: Path) -> str | None:
        if not path.is_file():
            return None
        try:
            return sha256_value(read_json(path))
        except AIUIError:
            return None

    return {
        "contract": hash_file(project.contract_path),
        "ir": hash_file(project.ir_path),
        "panel": hash_file(project.root / "panel" / "panel.json"),
        "presenter": hash_file(project.root / "app" / "presenter.plan.json"),
    }


def expected_hashes(project: Project) -> dict[str, str]:
    """Hashes the projections should have, without writing anything."""
    if receipt_mod.is_live_mode(project):
        model, hashes, _info = _live_model_and_hashes(project)
        lock = idlock.assign(project, model, write=False)
        contract = receipt_mod.build_live_contract(model, hashes, lock)
        return {
            "contract": sha256_value(contract),
            "ir": sha256_value(model),
            "ui_bin": hashes["ui_bin_sha256"],
        }
    approval = _load_approval(project)
    _verify_approval(project, approval)
    spec = load_approved_html_spec(project)
    shots = reference_shots(project, approval)
    lock = idlock.assign(project, spec, write=False)
    return {
        "contract": sha256_value(build_contract(spec, approval, lock)),
        "ir": sha256_value(build_ir(spec, approval)),
        "panel": sha256_value(build_panel(spec, shots)),
        "presenter": sha256_value(build_presenter_plan(spec)),
    }
