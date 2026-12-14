"""Generate the approved prototype's projections and the contract C header.

This milestone covers the deterministic part of generation: contract/IR/panel/
scenarios/reference images and ``contract/gen/contract_gen.{h,c}``.  The C
screen + simulator + test generator is the next milestone; it needs a host C
toolchain (gcc/clang + CMake + SDL2) to be verified, which this environment does
not provide.  The command is still gated by the user's approval hash, so nobody
can accidentally generate from an unapproved design.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .errors import AIUIError
from .codegen import Codegen
from .extract import expected_hashes, extract, projection_hashes
from .hashing import sha256_file, sha256_value
from .jsonio import read_json, write_json, write_text
from .paths import COMPONENT_ROOT, Project
from .proto import load_approved_html_spec
from . import workflow as wfmod
from . import receipt as receipt_mod


def _contract_gen_dir(project: Project) -> Path:
    # Keep the generated header under aiui/ so `#include "aiui/contract_gen.h"`
    # works with the include root contract/gen, matching the SDK convention.
    return project.root / "contract" / "gen" / "aiui"


def _run_contract_gen(project: Project) -> dict[str, Any]:
    generator = COMPONENT_ROOT / "middleware" / "generator" / "gen_contract.py"
    if not generator.is_file():
        raise AIUIError(
            "E_COMPONENT",
            f"contract generator not found: {generator}",
            "the component install is incomplete",
        )
    out_dir = _contract_gen_dir(project)
    out_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [sys.executable, str(generator), str(project.contract_path), str(out_dir)],
        capture_output=True,
        text=True,
        cwd=str(project.root),
    )
    if proc.returncode != 0:
        raise AIUIError(
            "E_CONTRACT_GEN",
            "contract generator failed",
            (proc.stderr or proc.stdout).strip()[-500:],
            exit_code=1,
        )
    files = {}
    for name in ("contract_gen.h", "contract_gen.c"):
        path = out_dir / name
        if not path.is_file():
            raise AIUIError("E_CONTRACT_GEN", f"contract generator did not write {name}", "")
        files[project.rel(path)] = sha256_file(path)
    return {"dir": project.rel(out_dir), "files": files, "log": proc.stdout.strip()}


def _manifest_files(project: Project) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []

    def add(path: Path, category: str) -> None:
        if path.is_file():
            entries.append(
                {
                    "path": project.rel(path),
                    "sha256": sha256_file(path),
                    "category": category,
                }
            )

    for path in (
        project.aiui_dir / "ids.json",
        project.contract_path,
        project.ir_path,
        project.root / "panel" / "panel.json",
        project.root / "app" / "presenter.plan.json",
    ):
        add(path, "generated")
    for path in sorted((project.root / "tests" / "scenarios" / "gen").glob("*.jsonl")):
        add(path, "generated")
    for path in sorted((project.root / "reference").glob("*")):
        if path.is_file():
            add(path, "generated")
    for path in sorted(_contract_gen_dir(project).glob("*")):
        add(path, "generated")
    for pattern, category in (
        ("ui/src/aiui_font_*.c", "generated"),
        ("ui/src/ui_*.c", "generated"),
        ("ui/src/screens/*.c", "generated"),
        ("ui/src/review_panel_gen.c", "generated"),
        ("ui/include/ui_*.h", "generated"),
        ("app/include/app_model.h", "generated"),
        ("app/src/app_model.c", "generated"),
        ("app/include/app.h", "seed"),
        ("app/src/presenter.c", "seed"),
        ("budget.json", "seed"),
        ("sim/**/*", "generated"),
        ("tests/**/*", "generated"),
    ):
        for path in sorted(project.root.glob(pattern)):
            if path.is_file():
                add(path, category)
    return entries


def _generator_fingerprint() -> str:
    h = hashlib.sha256()
    for rel in ("middleware/generator/aiui/codegen.py", "middleware/generator/aiui/fontconv.py", "middleware/generator/aiui/gen.py"):
        path = COMPONENT_ROOT / rel
        if path.is_file():
            h.update(path.read_bytes())
    return h.hexdigest()


def _manifest_generator(project: Project) -> str | None:
    path = project.aiui_dir / "manifest.json"
    if not path.is_file():
        return None
    try:
        data = read_json(path, what="manifest")
    except AIUIError:
        return None
    return data.get("generator")


def _sha_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _sha_file(path: Path) -> str | None:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def _manifest_map(project: Project) -> dict[str, dict[str, Any]]:
    path = project.aiui_dir / "manifest.json"
    if not path.is_file():
        return {}
    try:
        data = read_json(path, what="manifest")
    except AIUIError:
        return {}
    return {entry["path"]: entry for entry in data.get("files") or [] if entry.get("path")}


def _user_owned(project: Project) -> set[str]:
    path = project.aiui_dir / "user-owned.json"
    if not path.is_file():
        return set()
    try:
        data = read_json(path, what="user-owned list")
        return set(data.get("files") or [])
    except AIUIError:
        return set()


def _generated_clean(project: Project) -> bool:
    for rel, entry in _manifest_map(project).items():
        if entry.get("category") != "generated":
            continue
        codegen_path = (
            rel.startswith("ui/src/") or rel.startswith("ui/include/") or rel.startswith("sim/")
            or rel.startswith("tests/") or rel in ("app/include/app_model.h", "app/src/app_model.c")
        )
        if not codegen_path:
            continue
        path = project.root / rel
        if path.is_file() and _sha_file(path) != entry.get("sha256"):
            return False
    return True


def _generate_all(project: Project) -> dict[str, Any]:
    report = extract(project)
    contract_gen = _run_contract_gen(project)
    spec = load_approved_html_spec(project)
    ir = read_json(project.ir_path, what="IR")
    contract = read_json(project.contract_path, what="contract")
    codegen = Codegen(project, spec, ir, contract).generate()
    budget = {
        "pixel": {"max_ratio": 0.04, "max_mean": 8.0},
        "structure": {"f1_min": 0.95, "pos_tol": 2},
        "perf": {"heap_used_max": 1048576},
    }
    return {"report": report, "contract_gen": contract_gen, "codegen": codegen, "budget": budget}


def _semantic(project: Project, old_ir: dict[str, Any] | None, new_ir: dict[str, Any] | None,
              old_contract: dict[str, Any] | None, new_contract: dict[str, Any] | None,
              old_panel: dict[str, Any] | None, new_panel: dict[str, Any] | None) -> dict[str, Any]:
    def names(data: Any, key: str) -> set[str]:
        if not isinstance(data, dict):
            return set()
        return {x.get("name") for x in data.get(key) or [] if isinstance(x, dict) and x.get("name")}

    def screens(data: Any) -> set[str]:
        if not isinstance(data, dict):
            return set()
        return {x.get("id") for x in data.get("screens") or [] if isinstance(x, dict) and x.get("id")}

    def controls(data: Any) -> set[str]:
        if not isinstance(data, dict):
            return set()
        return {x.get("id") for x in data.get("controls") or [] if isinstance(x, dict) and x.get("id")}

    return {
        "screens_added": sorted(screens(new_ir) - screens(old_ir)),
        "screens_removed": sorted(screens(old_ir) - screens(new_ir)),
        "subjects_added": sorted(names(new_contract, "subjects") - names(old_contract, "subjects")),
        "subjects_removed": sorted(names(old_contract, "subjects") - names(new_contract, "subjects")),
        "commands_added": sorted(names(new_contract, "commands") - names(old_contract, "commands")),
        "commands_removed": sorted(names(old_contract, "commands") - names(new_contract, "commands")),
        "events_added": sorted(names(new_contract, "events") - names(old_contract, "events")),
        "events_removed": sorted(names(old_contract, "events") - names(new_contract, "events")),
        "panel_controls_added": sorted(controls(new_panel) - controls(old_panel)),
        "panel_controls_removed": sorted(controls(old_panel) - controls(new_panel)),
    }


def _write_atomic(path: Path, text: str) -> None:
    write_text(path, text)


def _apply_codegen(
    project: Project,
    codegen: Any,
    *,
    force: bool,
    adopt: list[str],
    new_mode: bool,
    plan: bool = False,
    baseline: dict[str, dict[str, Any]] | None = None,
    user_owned: set[str] | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    root = root or project.root
    baseline = baseline if baseline is not None else _manifest_map(project)
    user_owned = set(user_owned or _user_owned(project))
    user_owned.update(adopt)
    added: list[str] = []
    changed: list[str] = []
    unchanged: list[str] = []
    conflicts: list[dict[str, str]] = []
    seed_changed: list[str] = []
    created_new: list[str] = []

    for rel, text in codegen.files.items():
        if rel in user_owned:
            continue
        target = root / rel
        new_hash = _sha_text(text)
        if not target.is_file():
            added.append(rel)
            if not plan:
                _write_atomic(target, text)
            continue
        try:
            old = target.read_text(encoding="utf-8")
        except OSError:
            old = ""
        if old == text:
            unchanged.append(rel)
            continue
        old_hash = _sha_file(target)
        baseline_hash = (baseline.get(rel) or {}).get("sha256")
        conflict = bool(baseline_hash and old_hash != baseline_hash)
        if conflict and not force:
            if adopt and rel in adopt:
                user_owned.add(rel)
                continue
            if new_mode:
                _write_atomic(root / (rel + ".new"), text)
                created_new.append(rel + ".new")
            conflicts.append({"path": rel, "reason": "generated file was modified", "hint": "use --force, --adopt, or --new"})
            continue
        changed.append(rel)
        if not plan:
            _write_atomic(target, text)

    for rel, text in codegen.seeds.items():
        target = root / rel
        if not target.is_file():
            if not plan:
                _write_atomic(target, text)
            added.append(rel)
        elif target.read_text(encoding="utf-8") != text:
            seed_changed.append(rel)

    # Remove files that were generated last time and are no longer produced.
    for rel, entry in baseline.items():
        if entry.get("category") != "generated" or rel in codegen.files or rel in codegen.seeds:
            continue
        codegen_path = (
            rel.startswith("ui/src/") or rel.startswith("ui/include/") or rel.startswith("sim/")
            or (rel.startswith("tests/") and not rel.startswith("tests/scenarios/"))
            or rel in ("app/include/app_model.h", "app/src/app_model.c")
        )
        if not codegen_path:
            continue
        if rel in user_owned:
            continue
        target = root / rel
        if not target.is_file():
            continue
        old_hash = _sha_file(target)
        if old_hash != entry.get("sha256"):
            conflicts.append({"path": rel, "reason": "removed generated file was modified", "hint": "delete it manually or adopt it"})
            continue
        if not plan:
            target.unlink()
        changed.append(rel)

    if not plan:
        if adopt:
            write_json(project.aiui_dir / "user-owned.json", {"version": 1, "files": sorted(user_owned)})
    return {
        "added": sorted(added),
        "changed": sorted(set(changed)),
        "unchanged": len(unchanged),
        "conflicts": conflicts,
        "seed_changed": sorted(seed_changed),
        "new_files": sorted(created_new),
    }


def _plan(project: Project, *, force: bool, adopt: list[str], new_mode: bool) -> dict[str, Any]:
    baseline = _manifest_map(project)
    user = _user_owned(project)
    with tempfile.TemporaryDirectory(prefix="aiui-plan-") as tmp:
        dst = Path(tmp) / "project"
        shutil.copytree(
            project.root,
            dst,
            ignore=shutil.ignore_patterns("build", "acceptance", "tools", "__pycache__", "reports", "panel"),
        )
        temp_project = Project.at(dst)
        generated = _generate_all(temp_project)
        codegen = generated["codegen"]
        result = _apply_codegen(
            project,
            codegen,
            force=force,
            adopt=adopt,
            new_mode=new_mode,
            plan=True,
            baseline=baseline,
            user_owned=user,
            root=project.root,
        )
        # Plan compares against the real project, not the temp copy.
        added, changed, unchanged, conflicts = [], [], 0, list(result["conflicts"])
        for rel, text in codegen.files.items():
            if rel in user:
                continue
            target = project.root / rel
            if not target.is_file():
                added.append(rel)
            elif target.read_text(encoding="utf-8") != text:
                changed.append(rel)
            else:
                unchanged += 1
        result.update({"added": sorted(added), "changed": sorted(changed), "unchanged": unchanged, "conflicts": conflicts})
        result["semantic"] = _semantic(
            project,
            read_json(project.ir_path, what="IR") if project.ir_path.is_file() else None,
            read_json(temp_project.ir_path, what="IR") if temp_project.ir_path.is_file() else None,
            read_json(project.contract_path, what="contract") if project.contract_path.is_file() else None,
            read_json(temp_project.contract_path, what="contract") if temp_project.contract_path.is_file() else None,
            read_json(project.root / "panel" / "panel.json", what="panel") if (project.root / "panel" / "panel.json").is_file() else None,
            read_json(temp_project.root / "panel" / "panel.json", what="panel") if (temp_project.root / "panel" / "panel.json").is_file() else None,
        )
        return result


def generate(project: Project, *, check: bool = False, force: bool = False, plan: bool = False,
             adopt: list[str] | None = None, new_mode: bool = False) -> dict[str, Any]:
    # Live mode (design/*.ui.xml + receipt): the legacy HTML/codegen pipeline
    # does not apply; package the approved ui.bin + contract/IR instead.  This
    # branch is intentionally minimal and clearly marked (firmware C codegen
    # pending); the legacy path below is untouched.
    if receipt_mod.is_live_mode(project):
        from .extract import live_generate

        return live_generate(project, check=check, force=force, plan=plan)

    legacy_warnings: list[dict[str, Any]] = []
    try:
        legacy_warnings = list(receipt_mod.verify_approval(project).get("warnings") or [])
    except AIUIError:
        pass
    expected = expected_hashes(project)
    actual = projection_hashes(project)
    missing = [key for key, value in actual.items() if value is None]
    stale = [key for key, value in actual.items() if value is not None and value != expected.get(key)]
    header = _contract_gen_dir(project) / "contract_gen.h"
    up_to_date = (
        not missing and not stale and header.is_file() and not force
        and _generated_clean(project)
        and _manifest_generator(project) == _generator_fingerprint()
    )

    if check:
        return {
            "ok": up_to_date,
            "up_to_date": up_to_date,
            "missing": missing,
            "stale": stale,
            "expected": expected,
            "actual": actual,
            "stage": wfmod.load(project)["stage"],
            "warnings": legacy_warnings,
            "legacy_warnings": legacy_warnings,
            "next_actions": [] if up_to_date else ["run `aiui gen` to regenerate the projections"],
        }

    if plan:
        result = _plan(project, force=force, adopt=adopt or [], new_mode=new_mode)
        result.update({"ok": not result["conflicts"], "plan": True, "stage": wfmod.load(project)["stage"]})
        return result

    if up_to_date and not force:
        data = wfmod.load(project)
        files = _manifest_files(project)
        write_json(project.aiui_dir / "manifest.json", {
            "version": 1, "component": "0.3.0", "generator": _generator_fingerprint(),
            "files": files,
        })
        data["hashes"]["contract"] = expected["contract"]
        data["hashes"]["ir"] = expected["ir"]
        has_code = (project.root / "sim" / "sim_app.c").is_file()
        if data["stage"] in ("approved", "extracted") and not has_code:
            data["stage"] = "extracted"
        elif data["stage"] in ("approved", "extracted") and has_code:
            data["stage"] = "generated"
        wfmod.save(project, data)
        return {
            "ok": True,
            "up_to_date": True,
            "stage": data["stage"],
            "summary": [
                f"contract {project.rel(project.contract_path)}",
                f"IR       {project.rel(project.ir_path)}",
                f"panel    panel/panel.json",
                f"files    {len(files)}",
            ],
            "warnings": legacy_warnings,
            "legacy_warnings": legacy_warnings,
            "next_actions": data["next_actions"],
        }

    adopt = adopt or []
    old_ir = read_json(project.ir_path, what="IR") if project.ir_path.is_file() else None
    old_contract = read_json(project.contract_path, what="contract") if project.contract_path.is_file() else None
    old_panel = read_json(project.root / "panel" / "panel.json", what="panel") if (project.root / "panel" / "panel.json").is_file() else None

    generated = _generate_all(project)
    report = generated["report"]
    contract_gen = generated["contract_gen"]
    codegen = generated["codegen"]
    apply = _apply_codegen(project, codegen, force=force, adopt=adopt, new_mode=new_mode)
    if apply["conflicts"] and not new_mode:
        raise AIUIError(
            "E_GENERATED_MODIFIED",
            f"{len(apply['conflicts'])} generated file(s) were modified locally",
            "review the conflicts, then use --force, --adopt, or --new",
            exit_code=1,
            details=apply,
        )

    budget = project.root / "budget.json"
    if not budget.is_file():
        write_json(budget, generated["budget"])

    files = _manifest_files(project)
    write_json(
        project.aiui_dir / "manifest.json",
        {
            "version": 1,
            "component": "0.3.0",
            "generator": _generator_fingerprint(),
            "spec_sha256": report["spec_sha256"],
            "files": files,
            "limitations": [
                "generated C targets LVGL 9.5.0",
                "font conversion runs only when lv_font_conv is available",
            ],
        },
    )
    write_json(project.aiui_dir / "generated" / "state.json", {"version": 1, "files": files})
    data = wfmod.load(project)
    data["stage"] = "generated"
    data["gates"]["generated"] = True
    data["gates"]["verified"] = False
    data["gates"]["accepted"] = False
    data["hashes"]["contract"] = expected["contract"]
    data["hashes"]["ir"] = expected["ir"]
    wfmod.save(project, data)
    semantic = _semantic(project, old_ir, read_json(project.ir_path, what="IR"),
                         old_contract, read_json(project.contract_path, what="contract"),
                         old_panel, read_json(project.root / "panel" / "panel.json", what="panel"))
    return {
        "ok": True,
        "up_to_date": False,
        "stage": data["stage"],
        "contract": report["contract"],
        "ir": report["ir"],
        "contract_gen": contract_gen["dir"],
        "files": len(files),
        "warnings": codegen.warnings,
        "legacy_warnings": legacy_warnings,
        "update": apply,
        "semantic": semantic,
        "summary": [
            f"contract   {project.rel(project.contract_path)}",
            f"IR         {project.rel(project.ir_path)}",
            f"panel      panel/panel.json",
            f"scenarios  {report['scenarios']} file(s)",
            f"references {report['references']} image(s)",
            f"contract C {contract_gen['dir']}/contract_gen.{{h,c}}",
            f"manifest   .aiui/manifest.json ({len(files)} file(s))",
            f"update     +{len(apply['added'])} ~{len(apply['changed'])} ={apply['unchanged']}",
        ],
        "limitations": [],
        "next_actions": data["next_actions"],
    }
