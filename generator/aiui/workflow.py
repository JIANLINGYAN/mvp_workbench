"""The workflow state machine stored in ``.aiui/workflow.json``.

The state is the agent's handrail: it says which stage the project is in, which
gates are open, and what to do next.  Both the CLI and the MCP server read and
write this file; neither keeps its own copy of the stage in memory.

Stages (in order):

    intake -> grill -> prototype -> review -> approved -> extracted -> generated
           -> verified -> accepted -> ported

``review`` is where a human looks at the rendered prototype.  The transition to
``approved`` is only made by ``aiui design approve`` and records the user's own
confirmation text plus the hashes of the approved spec and HTML.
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
    """What the agent should do next, derived only from the stored state."""
    stage = data.get("stage", "intake")
    gates = data.get("gates", {})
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
    if not gates.get("shots"):
        actions.append("aiui design shot --all            # render the reference screenshots")
    if stage in ("prototype", "review") and gates.get("shots") and gates.get("spec_valid"):
        actions.append("show design/shots/*.png to the user and ask for explicit approval")
        actions.append(
            "aiui design approve --by <you> --confirmation \"<user's own words>\""
        )
    if stage == "approved":
        actions.append("aiui gen                          # project the approved prototype (contract/IR/panel/scenarios)")
    if stage == "extracted":
        actions.append("aiui gen --check                  # confirm projections match the approval")
        actions.append("aiui lint                         # generated-file and architecture hygiene")
        actions.append("aiui gen                          # write the C project")
    if stage in ("generated", "verified", "accepted"):
        if not gates.get("verified"):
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


def invalidate(project: Project, data: dict[str, Any], reason: str) -> dict[str, Any]:
    """The design changed: cancel approval and step back to review."""
    archived = archive_approval(project)
    # Also archive the frozen artifacts so nobody mistakes them for current.
    if project.approved_html_path.is_file() or project.approved_spec_path.is_file():
        history = project.aiui_dir / "history"
        history.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        dest = history / f"approved-{stamp}"
        dest.mkdir(exist_ok=True)
        for name in ("prototype.html", "prototype.spec.json"):
            src = project.approved_dir / name
            if src.is_file():
                shutil.move(str(src), str(dest / name))
    data["stage"] = "review" if project.shots_dir.exists() else "prototype"
    data["approval"] = None
    data["gates"]["user_approved"] = False
    data["gates"]["generated"] = False
    data["gates"]["verified"] = False
    data["gates"]["accepted"] = False
    data["hashes"]["approved_spec"] = None
    data["hashes"]["approved_html"] = None
    data["hashes"]["contract"] = None
    data["hashes"]["ir"] = None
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
