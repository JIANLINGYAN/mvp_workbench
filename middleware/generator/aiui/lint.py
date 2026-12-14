"""Architecture, approval and generated-artifact hygiene checks.

This is the mechanical version of the rules in middleware/docs/WORKFLOW.md and
LIVE-API.md §4:

* the approved design is intact and matches its approval: for live projects
  that means the receipt, the deterministic ``ui.bin`` and the frozen
  ``design/approved/{app.ui.xml, ui.bin, receipt.json}``; for legacy HTML
  projects the old spec/HTML hashes plus the deterministic ``prototype.html``
  build (and an explicit ``GATE_LEGACY`` warning telling the user to migrate);
* contract/IR/panel/scenarios (or, live, contract/IR/ui.bin) are the
  deterministic projections of the approved design;
* the C layer never includes LVGL from the model side, and the view never
  publishes state;
* every file in `.aiui/manifest.json` still has the hash the generator wrote;
* the static completeness audit (L020..L027): coverage, unbound subjects,
  producer/consumer for commands/events, placeholder text, forbidden
  ``rules_js``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .errors import AIUIError, IssueList
from .extract import expected_hashes, projection_hashes
from .hashing import sha256_file, sha256_value
from .jsonio import read_json
from .paths import Project
from . import receipt as receipt_mod

#: lint warning code for a legacy HTML approval (GATE_LEGACY).
LEGACY_WARNING_CODE = "L009"


def _scan_forbidden(project: Project, root: Path, needle: str, code: str, issues: IssueList) -> None:
    if not root.is_dir():
        return
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in (".c", ".h"):
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if needle in text:
            issues.error(
                code,
                project.rel(path),
                f"forbidden reference to {needle!r}",
                "model code must not include LVGL; view code must not publish state",
            )


def _add_audit(issues: IssueList, audit_issues: list[dict[str, Any]]) -> None:
    for issue in audit_issues:
        severity = issue.get("severity", "error")
        if severity == "warning":
            issues.warning(issue.get("code", "L020"), issue.get("path", "design"), issue.get("message", ""), issue.get("hint", ""))
        else:
            issues.error(issue.get("code", "L020"), issue.get("path", "design"), issue.get("message", ""), issue.get("hint", ""))


def _check_manifest(project: Project, issues: IssueList) -> None:
    manifest_path = project.aiui_dir / "manifest.json"
    if not manifest_path.is_file():
        return
    try:
        manifest = read_json(manifest_path, what="manifest")
    except AIUIError:
        manifest = {}
    for entry in manifest.get("files") or []:
        path = project.root / entry.get("path", "")
        if not path.is_file():
            issues.error("L004", entry.get("path", "?"), "generated file is missing", "run `aiui gen`")
        elif entry.get("sha256") and sha256_file(path) != entry["sha256"]:
            issues.error(
                "L005",
                entry.get("path", "?"),
                "generated file was modified by hand",
                "revert it; change the design (markup/spec) and regenerate instead",
            )


def _compare_projections(project: Project, issues: IssueList, *, live: bool) -> None:
    try:
        expected = expected_hashes(project)
    except AIUIError as exc:
        issues.error(exc.code, "design/approved", exc.message, exc.hint)
        return
    actual = projection_hashes(project)
    for key, value in expected.items():
        if actual.get(key) is None:
            issues.error("L001", f"{key}", f"missing projection {key}", "run `aiui gen`")
        elif actual[key] != value:
            issues.error(
                "L002", f"{key}", f"projection {key} differs from the approved design",
                "run `aiui gen` (never hand-edit projections)",
            )
    if live:
        return
    header = project.root / "contract" / "gen" / "aiui" / "contract_gen.h"
    if not header.is_file():
        issues.error("L003", project.rel(header), "contract_gen.h is missing", "run `aiui gen`")
    else:
        text = header.read_text(encoding="utf-8", errors="replace")
        for needle in ("AIUI_SUBJ_SCREEN", "AIUI_SCREEN_COUNT"):
            if needle not in text:
                issues.error("L003", project.rel(header), f"contract_gen.h lacks {needle}", "regenerate the contract")


def _run_live(project: Project, issues: IssueList) -> None:
    info: dict[str, Any] | None = None
    try:
        info = receipt_mod.verify_approval(project)
    except AIUIError as exc:
        issues.error(exc.code, "design/approved", exc.message, exc.hint)

    compiled = receipt_mod.compile_live(project)
    for diag in compiled["errors"]:
        loc = str(diag.get("file") or compiled["rel"] or "design")
        if diag.get("line"):
            loc += f":{diag['line']}"
        issues.error(str(diag.get("code") or "UI000"), loc, str(diag.get("message") or ""), str(diag.get("hint") or ""))

    if info is not None and not compiled["errors"]:
        _compare_projections(project, issues, live=True)

    _check_manifest(project, issues)
    _scan_forbidden(project, project.root / "app", "lvgl.h", "L006", issues)
    _scan_forbidden(project, project.root / "ui", "aiui_pub_", "L007", issues)

    if compiled["ir"] is not None and not compiled["errors"]:
        traces = receipt_mod.collect_traces(project, compiled["markup_sha256"])
        waivers = receipt_mod.receipt_waivers(project)
        audit = receipt_mod.audit_model(
            compiled["ir"], source=compiled["rel"], traces=traces, waivers=waivers,
            raw_text=compiled["raw"],
        )
        _add_audit(issues, audit)

    if info is not None:
        for warning in info.get("warnings") or []:
            issues.warning(
                str(warning.get("code") or "GATE_WARNING"),
                "design/approved",
                str(warning.get("message") or ""),
                str(warning.get("hint") or ""),
            )


def _run_legacy(project: Project, issues: IssueList) -> None:
    approval = None
    try:
        approval = receipt_mod.load_approval(project)
    except AIUIError as exc:
        issues.error(exc.code, "design/approved", exc.message, exc.hint)
    legacy_mode = approval is not None and receipt_mod.approval_mode(project, approval) == "legacy"
    if legacy_mode:
        warning = receipt_mod.legacy_warning()
        issues.warning(
            LEGACY_WARNING_CODE, "design/approved",
            f"{receipt_mod.LEGACY_CODE}: {warning['message']}", warning["hint"],
        )

    info: dict[str, Any] | None = None
    try:
        info = receipt_mod.verify_approval(project, approval)
    except AIUIError as exc:
        issues.error(exc.code, "design/approved", exc.message, exc.hint)

    # Deterministic build(spec): hand-written/stale prototype.html is rejected.
    spec = None
    spec_hash = None
    html_hash = None
    deterministic_html = None
    if project.spec_path.is_file():
        try:
            spec = project.load_spec()
            spec_hash = sha256_value(spec)
        except AIUIError as exc:
            issues.error(exc.code, project.rel(project.spec_path), exc.message, exc.hint)
    if project.html_path.is_file():
        html_hash = sha256_file(project.html_path)
    if spec is not None and not issues.has_errors():
        try:
            from . import proto as proto_mod

            deterministic_html = proto_mod.build(project, check_only=True).get("html_sha256")
        except AIUIError as exc:
            issues.error(exc.code, "design/prototype.html", exc.message, exc.hint)
    if deterministic_html:
        if html_hash is None:
            issues.error(
                "L010", "design/prototype.html",
                "prototype.html is missing; the deterministic build of the spec has not been written",
                "run `aiui design build`",
            )
        elif html_hash != deterministic_html:
            issues.error(
                "L010", "design/prototype.html",
                "prototype.html is not the deterministic build of the spec (hand-written or stale)",
                "run `aiui design build`; never hand-edit prototype.html",
            )
        if project.approved_html_path.is_file() and sha256_file(project.approved_html_path) != deterministic_html:
            issues.error(
                "L011", project.rel(project.approved_html_path),
                "approved HTML is not the deterministic build of the approved spec (forged)",
                "rebuild with `aiui design build` and re-approve from a console receipt",
            )

    # Shots index must belong to the same spec AND HTML build.
    index_path = project.shots_dir / "index.json"
    if index_path.is_file() and spec_hash is not None:
        try:
            index = json.loads(index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            index = {}
        if isinstance(index, dict):
            if index.get("spec_sha256") != spec_hash:
                issues.error(
                    "L012", "design/shots/index.json",
                    "reference shots are stale: index spec hash does not match the current spec",
                    "run `aiui design shot --all`",
                )
            if html_hash is not None and index.get("html_sha256") != html_hash:
                issues.error(
                    "L012", "design/shots/index.json",
                    "reference shots are stale: index html_sha256 does not match the current prototype.html",
                    "run `aiui design shot --all` after `aiui design build`",
                )
            for shot in index.get("shots") or []:
                if not isinstance(shot, dict):
                    continue
                path = project.shots_dir / str(shot.get("file", ""))
                if not path.is_file():
                    issues.error("L012", f"design/shots/{shot.get('file', '?')}", "shot file is missing", "run `aiui design shot --all`")
                elif shot.get("sha256") and sha256_file(path) != shot["sha256"]:
                    issues.error("L012", f"design/shots/{shot.get('file', '?')}", "shot bytes do not match the index", "run `aiui design shot --all`")

    if info is not None and approval is not None:
        # Existing approved-HTML consistency check (kept as L008).
        if project.approved_html_path.is_file() and sha256_file(project.approved_html_path) != approval.get("html_sha256"):
            issues.error("L008", project.rel(project.approved_html_path), "approved HTML hash mismatch", "re-approve")

    if info is not None:
        _compare_projections(project, issues, live=False)

    _check_manifest(project, issues)
    _scan_forbidden(project, project.root / "app", "lvgl.h", "L006", issues)
    _scan_forbidden(project, project.root / "ui", "aiui_pub_", "L007", issues)

    if spec is not None:
        traces = receipt_mod.collect_traces(project, spec_hash)
        waivers = receipt_mod.receipt_waivers(project)
        audit = receipt_mod.audit_model(
            spec, source=project.rel(project.spec_path), traces=traces, waivers=waivers,
            raw_text=project.spec_path.read_text(encoding="utf-8") if project.spec_path.is_file() else "",
        )
        _add_audit(issues, audit)


def run(project: Project) -> dict[str, Any]:
    issues = IssueList()
    live = receipt_mod.is_live_mode(project)
    if live:
        _run_live(project, issues)
    else:
        _run_legacy(project, issues)
    return {
        "ok": not issues.has_errors(),
        "mode": "live" if live else "legacy",
        "errors": len(issues.errors),
        "warnings": len(issues.warnings),
        "issues": issues.as_list(),
        "stage": read_stage(project),
    }


def read_stage(project: Project) -> str:
    path = project.workflow_path
    if not path.is_file():
        return "unknown"
    try:
        return str(read_json(path, what="workflow").get("stage", "unknown"))
    except AIUIError:
        return "unknown"
