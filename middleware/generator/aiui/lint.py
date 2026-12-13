"""Architecture and generated-artifact hygiene checks.

This is the mechanical version of the rules in middleware/docs/WORKFLOW.md:

* the approved prototype is intact and matches its approval;
* contract/IR/panel/scenarios are the deterministic projections of it;
* the C layer never includes LVGL from the model side, and the view never
  publishes state;
* every file in `.aiui/manifest.json` still has the hash the generator wrote.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .errors import AIUIError, IssueList
from .extract import expected_hashes, projection_hashes
from .hashing import sha256_file
from .jsonio import read_json
from .paths import Project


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


def run(project: Project) -> dict[str, Any]:
    issues = IssueList()

    # 1. approval + projections
    try:
        expected = expected_hashes(project)
    except AIUIError as exc:
        issues.error(exc.code, "design/approved", exc.message, exc.hint)
        expected = {}
    if expected:
        actual = projection_hashes(project)
        for key, value in expected.items():
            if actual.get(key) is None:
                issues.error("L001", f"{key}", f"missing projection {key}", "run `aiui gen`")
            elif actual[key] != value:
                issues.error("L002", f"{key}", f"projection {key} differs from the approved design", "run `aiui gen` (never hand-edit projections)")
        header = project.root / "contract" / "gen" / "aiui" / "contract_gen.h"
        if not header.is_file():
            issues.error("L003", project.rel(header), "contract_gen.h is missing", "run `aiui gen`")
        else:
            text = header.read_text(encoding="utf-8", errors="replace")
            for needle in ("AIUI_SUBJ_SCREEN", "AIUI_SCREEN_COUNT"):
                if needle not in text:
                    issues.error("L003", project.rel(header), f"contract_gen.h lacks {needle}", "regenerate the contract")

    # 2. manifest drift
    manifest_path = project.aiui_dir / "manifest.json"
    if manifest_path.is_file():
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
                    "revert it; change the design (spec) and regenerate instead",
                )

    # 3. layering
    _scan_forbidden(project, project.root / "app", "lvgl.h", "L006", issues)
    _scan_forbidden(project, project.root / "ui", "aiui_pub_", "L007", issues)

    # 4. approval file consistency
    if project.approval_path.is_file():
        approval = read_json(project.approval_path, what="approval")
        if project.approved_html_path.is_file() and sha256_file(project.approved_html_path) != approval.get("html_sha256"):
            issues.error("L008", project.rel(project.approved_html_path), "approved HTML hash mismatch", "re-approve")

    return {
        "ok": not issues.has_errors(),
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
