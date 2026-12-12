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
import shutil
from pathlib import Path
from typing import Any

from . import CONTRACT_VERSION, IR_VERSION
from .errors import AIUIError
from .hashing import sha256_file, sha256_value
from .jsonio import read_json, write_json, write_text
from .paths import Project
from .proto import load_approved_html_spec, load_shots_index
from .spec import validate
from . import workflow as wfmod


# ------------------------------------------------------------------ builders
def build_contract(spec: dict[str, Any], approval: dict[str, Any]) -> dict[str, Any]:
    meta = spec.get("meta") or {}
    screens = spec.get("screens") or []
    return {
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


def build_panel(spec: dict[str, Any], shots: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    meta = spec.get("meta") or {}
    screens = spec.get("screens") or []
    widgets: list[dict[str, Any]] = []
    for index, screen in enumerate(screens):
        root = screen.get("root")
        if not isinstance(root, dict):
            continue
        stack = [root]
        while stack:
            node = stack.pop()
            if not isinstance(node, dict):
                continue
            widgets.append(
                {
                    "id": node.get("id"),
                    "screen": screen.get("id"),
                    "type": node.get("type"),
                    "bind": node.get("bind"),
                    "events": node.get("events") or [],
                    "layout": node.get("layout"),
                }
            )
            for child in reversed(node.get("children") or []):
                if isinstance(child, dict):
                    stack.append(child)
    shot_list = shots or []
    return {
        "version": 1,
        "project": meta.get("name", "project"),
        "display": meta.get("display"),
        "input": meta.get("input", "touch"),
        "language": meta.get("language", "en"),
        "screens": [
            {"id": screen.get("id"), "index": index, "title": screen.get("title", "")}
            for index, screen in enumerate(screens)
        ],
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
            "show the shots to the user, then run `aiui design approve --by <you> --confirmation \"<user words>\"`",
            exit_code=1,
        )
    return read_json(project.approval_path, what="approval")


def _verify_approval(project: Project, approval: dict[str, Any]) -> None:
    if not project.approved_spec_path.is_file() or not project.approved_html_path.is_file():
        raise AIUIError(
            "GATE_APPROVED",
            "approved prototype files are missing",
            "re-run `aiui design approve`",
            exit_code=1,
        )
    # The approval hash is the canonical JSON hash of the spec (pretty-printing
    # does not change it); the HTML hash is a file hash.
    approved_spec = read_json(project.approved_spec_path, what="approved spec")
    if sha256_value(approved_spec) != approval.get("spec_sha256"):
        raise AIUIError("GATE_CORRUPT", "approved spec does not match approval.json", "re-approve the design", exit_code=1)
    if sha256_file(project.approved_html_path) != approval.get("html_sha256"):
        raise AIUIError("GATE_CORRUPT", "approved HTML hash does not match approval.json", "re-approve the design", exit_code=1)
    embedded = load_approved_html_spec(project)
    if sha256_value(embedded) != approval.get("spec_sha256"):
        raise AIUIError(
            "GATE_CORRUPT",
            "the spec embedded in the approved HTML is not the approved spec",
            "re-approve the design",
            exit_code=1,
        )
    if project.spec_path.is_file() and sha256_value(project.load_spec()) != approval.get("spec_sha256"):
        raise AIUIError(
            "GATE_STALE",
            "the working spec changed after approval",
            "re-render, ask the user again, then `aiui design approve` before generating",
            exit_code=1,
        )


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


def extract(project: Project) -> dict[str, Any]:
    approval = _load_approval(project)
    _verify_approval(project, approval)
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

    shots = reference_shots(project, approval)
    contract = build_contract(spec, approval)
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
    }


def projection_hashes(project: Project) -> dict[str, str | None]:
    """Hashes of the existing projection files (None when missing)."""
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
    approval = _load_approval(project)
    _verify_approval(project, approval)
    spec = load_approved_html_spec(project)
    shots = reference_shots(project, approval)
    return {
        "contract": sha256_value(build_contract(spec, approval)),
        "ir": sha256_value(build_ir(spec, approval)),
        "panel": sha256_value(build_panel(spec, shots)),
        "presenter": sha256_value(build_presenter_plan(spec)),
    }
