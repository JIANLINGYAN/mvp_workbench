"""Generate the approved prototype's projections and the contract C header.

This milestone covers the deterministic part of generation: contract/IR/panel/
scenarios/reference images and ``contract/gen/contract_gen.{h,c}``.  The C
screen + simulator + test generator is the next milestone; it needs a host C
toolchain (gcc/clang + CMake + SDL2) to be verified, which this environment does
not provide.  The command is still gated by the user's approval hash, so nobody
can accidentally generate from an unapproved design.
"""

from __future__ import annotations

import subprocess
import sys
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


def _contract_gen_dir(project: Project) -> Path:
    # Keep the generated header under aiui/ so `#include "aiui/contract_gen.h"`
    # works with the include root contract/gen, matching the SDK convention.
    return project.root / "contract" / "gen" / "aiui"


def _run_contract_gen(project: Project) -> dict[str, Any]:
    generator = COMPONENT_ROOT / "middleware" / "tools" / "gen_contract.py"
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


def generate(project: Project, *, check: bool = False, force: bool = False) -> dict[str, Any]:
    expected = expected_hashes(project)
    actual = projection_hashes(project)
    missing = [key for key, value in actual.items() if value is None]
    stale = [key for key, value in actual.items() if value is not None and value != expected.get(key)]
    header = _contract_gen_dir(project) / "contract_gen.h"
    up_to_date = not missing and not stale and header.is_file() and not force

    if check:
        return {
            "ok": up_to_date,
            "up_to_date": up_to_date,
            "missing": missing,
            "stale": stale,
            "expected": expected,
            "actual": actual,
            "stage": wfmod.load(project)["stage"],
            "next_actions": [] if up_to_date else ["run `aiui gen` to regenerate the projections"],
        }

    if up_to_date and not force:
        data = wfmod.load(project)
        files = _manifest_files(project)
        write_json(project.aiui_dir / "manifest.json", {"version": 1, "files": files})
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
            "next_actions": data["next_actions"],
        }

    report = extract(project)
    contract_gen = _run_contract_gen(project)

    spec = load_approved_html_spec(project)
    ir = read_json(project.ir_path, what="IR")
    contract = read_json(project.contract_path, what="contract")
    codegen = Codegen(project, spec, ir, contract).generate()
    for rel, text in codegen.files.items():
        write_text(project.root / rel, text)
    for rel, text in codegen.seeds.items():
        target = project.root / rel
        if not target.exists():
            write_text(target, text)

    budget = project.root / "budget.json"
    if not budget.is_file():
        write_json(
            budget,
            {
                "pixel": {"max_ratio": 0.04, "max_mean": 8.0},
                "structure": {"f1_min": 0.95, "pos_tol": 2},
                "perf": {"heap_used_max": 1048576},
            },
        )

    files = _manifest_files(project)
    write_json(
        project.aiui_dir / "manifest.json",
        {
            "version": 1,
            "component": "0.3.0",
            "spec_sha256": report["spec_sha256"],
            "files": files,
            "limitations": [
                "generated C targets LVGL 9.5.0",
                "font conversion runs only when lv_font_conv is available",
            ],
        },
    )
    data = wfmod.load(project)
    data["stage"] = "generated"
    data["gates"]["generated"] = True
    data["gates"]["verified"] = False
    data["hashes"]["contract"] = expected["contract"]
    data["hashes"]["ir"] = expected["ir"]
    wfmod.save(project, data)
    return {
        "ok": True,
        "up_to_date": False,
        "stage": data["stage"],
        "contract": report["contract"],
        "ir": report["ir"],
        "contract_gen": contract_gen["dir"],
        "files": len(files),
        "warnings": codegen.warnings,
        "summary": [
            f"contract   {project.rel(project.contract_path)}",
            f"IR         {project.rel(project.ir_path)}",
            f"panel      panel/panel.json",
            f"scenarios  {report['scenarios']} file(s)",
            f"references {report['references']} image(s)",
            f"contract C {contract_gen['dir']}/contract_gen.{{h,c}}",
            f"manifest   .aiui/manifest.json ({len(files)} file(s))",
        ],
        "limitations": [],
        "next_actions": data["next_actions"],
    }
