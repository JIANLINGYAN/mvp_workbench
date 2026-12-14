"""The workflow state machine stored in ``.aiui/workflow.json``.

The state is the agent's handrail: it says which stage the project is in, which
gates are open, and what to do next.  Both the CLI and the MCP server read and
write this file; neither keeps its own copy of the stage in memory.

Stages (in order):

    intake -> grill -> prototype -> review -> live -> approved -> extracted
           -> generated -> verified -> accepted -> ported

``review`` is where a human looks at the rendered prototype.  ``live`` is the
live-first review stage (``design/*.ui.xml`` + ``aiui live``): the human
approves in the console, which writes a receipt under ``design/approved/``.
The transition to ``approved`` is only made by ``aiui design approve
--receipt <file>``; ``--confirmation`` alone is not sufficient.  Legacy HTML
projects transition through ``review`` and keep their old hash checks, with an
explicit ``GATE_LEGACY`` warning.
"""

from __future__ import annotations

import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from .jsonio import read_json, write_json
from .paths import Project

STAGES = [
    "intake",
    "grill",
    "prototype",
    "review",
    "live",
    "approved",
    "extracted",
    "generated",
    "verified",
    "accepted",
    "ported",
]

DEFAULT_GATES = {
    "brief": False,
    "spec_valid": False,
    "shots": False,
    "scenarios": False,
    "user_approved": False,
    "live": False,
    "receipt": False,
    "audit": False,
    "generated": False,
    "verified": False,
    "accepted": False,
}


def now_iso() -> str:
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


def _defaults() -> dict[str, Any]:
    return {
        "version": 1,
        "stage": "intake",
        "updated_at": now_iso(),
        "hashes": {
            "spec": None,
            "html": None,
            "approved_spec": None,
            "approved_html": None,
            "markup": None,
            "ui_bin": None,
            "build": None,
            "approved_markup": None,
            "approved_ui_bin": None,
            "approved_receipt": None,
            "contract": None,
            "ir": None,
        },
        "gates": dict(DEFAULT_GATES),
        "open_questions": {"blocking": 0, "unanswered": 0, "assumed": 0},
        "approval": None,
        "next_actions": [],
    }


def load(project: Project) -> dict[str, Any]:
    if not project.workflow_path.is_file():
        return _defaults()
    data = read_json(project.workflow_path, what="workflow state")
    if not isinstance(data, dict):
        return _defaults()
    base = _defaults()
    base.update(data)
    # Merge nested defaults so older files keep working.
    for key in ("hashes", "gates", "open_questions"):
        merged = dict(_defaults()[key])
        merged.update(data.get(key) or {})
        base[key] = merged
    return base


def next_actions(data: dict[str, Any]) -> list[str]:
    """What the agent should do next, derived only from the stored state.

    The approval step is live-first for both design paths: the agent starts
    ``aiui live``, the *human* approves in the console, and only then does the
    agent run ``aiui design approve --receipt design/approved/receipt.json``.
    Agents never run ``design approve --confirmation ...`` on the user's behalf.
    """
    stage = data.get("stage", "intake")
    gates = data.get("gates", {})
    live = bool(gates.get("live")) or stage == "live"
    actions: list[str] = []
    if stage == "intake":
        actions.append("aiui design ingest <inputs...>   # inventory images/HTML/IDE exports/notes")
        actions.append("aiui design build                 # create the first prototype")
    elif stage == "grill":
        actions.append("resolve blocking open_questions with the user (skill: aiui-grill)")
        actions.append("write design/brief.md and set open_questions[].status = answered")
        actions.append("aiui design build")
    if not gates.get("spec_valid"):
        actions.append("aiui design check                 # fix validation errors before rendering")
    if gates.get("audit") is False and stage not in ("intake", "grill"):
        actions.append("aiui lint                         # fix static completeness errors (coverage/unbound/placeholder/rules_js)")
    if stage in ("prototype", "review", "live") and not gates.get("user_approved"):
        if live:
            if gates.get("receipt"):
                actions.append("aiui design approve --receipt design/approved/receipt.json   # freeze the human receipt written by the console")
            else:
                actions.append("aiui live --project .             # start the live console and review the real UI")
                actions.append("human: review every screen, run/record a trace (design/traces/), then approve in the console with your own words")
                actions.append("aiui design approve --receipt design/approved/receipt.json   # freeze the console receipt (never fabricate it)")
        else:
            if not gates.get("shots"):
                actions.append("aiui design shot --all            # render the reference screenshots")
            actions.append("aiui live --project .             # live-first: start the console and review on the real device")
            actions.append("human: approve in the console with your own words; agents must never approve for the user")
            actions.append("aiui design approve --receipt design/approved/receipt.json   # freeze the human receipt (--confirmation alone is no longer sufficient)")
    if stage == "approved":
        if live:
            actions.append("aiui gen --check                  # confirm the approved ui.bin/contract projections")
            actions.append("aiui gen                          # package the approved ui.bin + contract (firmware C codegen pending)")
            actions.append("aiui lint                         # receipt/projection/audit hygiene")
        else:
            actions.append("aiui gen                          # project the approved prototype (contract/IR/panel/scenarios)")
    if stage == "extracted":
        if live:
            actions.append("aiui gen --check                  # confirm the approved ui.bin/contract projections")
            actions.append("firmware codegen pending: live UI-BIN + contract projections are packaged; C codegen from markup is not in this milestone")
            actions.append("aiui lint                         # receipt/projection/audit hygiene")
        else:
            actions.append("aiui gen --check                  # confirm projections match the approval")
            actions.append("aiui lint                         # generated-file and architecture hygiene")
            actions.append("aiui gen                          # write the C project")
    if stage in ("generated", "verified", "accepted"):
        if live:
            actions.append("firmware codegen pending: live UI-BIN/contract are packaged; device C codegen from markup is not in this milestone")
        elif not gates.get("verified"):
            actions.append("aiui build && aiui test && aiui verify")
        elif not gates.get("accepted"):
            actions.append("aiui acceptance package           # build the human review app + report")
            actions.append("run acceptance/<project>/run.sh and record Accept/Reject")
        else:
            actions.append("aiui port                         # device integration checklist")
    if data.get("open_questions", {}).get("blocking", 0):
        actions.insert(0, f"BLOCKING: {data['open_questions']['blocking']} unanswered open question(s)")
    return actions


def save(project: Project, data: dict[str, Any]) -> dict[str, Any]:
    project.aiui_dir.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = now_iso()
    data["next_actions"] = next_actions(data)
    write_json(project.workflow_path, data)
    return data


def archive_approval(project: Project) -> Path | None:
    """Move the current approval aside so it cannot be mistaken for active."""
    if not project.approval_path.is_file():
        return None
    history = project.aiui_dir / "history"
    history.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = history / f"approval-{stamp}.json"
    shutil.move(str(project.approval_path), str(dest))
    return dest


def _has_markup(project: Project) -> bool:
    design = project.design_dir
    if not design.is_dir():
        return False
    return (design / "app.ui.xml").is_file() or bool(sorted(design.glob("*.ui.xml")))


def invalidate(project: Project, data: dict[str, Any], reason: str) -> dict[str, Any]:
    """The design changed: cancel approval and step back to review/live."""
    archived = archive_approval(project)
    # Also archive the frozen artifacts so nobody mistakes them for current.
    live = _has_markup(project)
    frozen = (
        ("app.ui.xml", "ui.bin", "receipt.json") if live
        else ("prototype.html", "prototype.spec.json")
    )
    if any((project.approved_dir / name).is_file() for name in frozen):
        history = project.aiui_dir / "history"
        history.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = history / f"approved-{stamp}"
        dest.mkdir(exist_ok=True)
        for name in frozen:
            src = project.approved_dir / name
            if src.is_file():
                shutil.move(str(src), str(dest / name))
    data["stage"] = "live" if live else ("review" if project.shots_dir.exists() else "prototype")
    data["approval"] = None
    data["gates"]["user_approved"] = False
    data["gates"]["receipt"] = False
    data["gates"]["generated"] = False
    data["gates"]["verified"] = False
    data["gates"]["accepted"] = False
    data["hashes"]["approved_spec"] = None
    data["hashes"]["approved_html"] = None
    data["hashes"]["approved_markup"] = None
    data["hashes"]["approved_ui_bin"] = None
    data["hashes"]["approved_receipt"] = None
    data["hashes"]["contract"] = None
    data["hashes"]["ir"] = None
    data["hashes"]["ui_bin"] = None
    data["last_invalidation"] = {"reason": reason, "at": now_iso()}
    if archived:
        data["last_invalidation"]["archived_approval"] = project.rel(archived)
    return save(project, data)


def record_question_counts(data: dict[str, Any], spec: dict[str, Any]) -> None:
    questions = spec.get("open_questions") or []
    blocking = 0
    unanswered = 0
    assumed = 0
    for q in questions:
        if not isinstance(q, dict):
            continue
        status = q.get("status", "open")
        severity = q.get("severity", "normal")
        if status in ("open", "assumed"):
            unanswered += 1
        if status == "assumed":
            assumed += 1
        if severity == "blocking" and status != "answered":
            blocking += 1
    data["open_questions"] = {
        "blocking": blocking,
        "unanswered": unanswered,
        "assumed": assumed,
    }
