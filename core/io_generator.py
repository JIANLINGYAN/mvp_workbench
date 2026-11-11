"""IO contract code generation -- contract-preserving bridge.

The IO table / KV store / widget binding API is consumed by ``engine/host``
and by the legacy workbench. It has 12 exported functions and a strict
"6 files live or die together" rule. To keep the v1 rewrite regression-safe,
generation of exactly those files is delegated to the proven implementation
in ``scripts/gen_mvp.py``; everything else is rendered from ``core/templates``.

This is the ONLY dependency from the new kernel back to the legacy script.
It is isolated here so it can be replaced by native templates later without
touching the generator or the IR.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.ir.model import IRProject
from core.layout import relpath

ROOT = Path(__file__).resolve().parents[1]
LEGACY = ROOT / "scripts" / "gen_mvp.py"
IO_FILES = ("app_io_table.c", "app_io_table.h", "io_view.c",
            "io_view.h", "io_store.c", "io_store.h")
IO_GEN_BEGIN = "/* IO_GEN_BEGIN - generated from project.json. Do not edit inside. */"
IO_GEN_END = "/* IO_GEN_END */"


@dataclass
class IOResult:
    written: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _legacy_module():
    if not LEGACY.is_file():
        raise FileNotFoundError(f"legacy IO generator missing: {LEGACY}")
    name = "_wb_legacy_gen_mvp"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, LEGACY)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    with contextlib.redirect_stdout(io.StringIO()):
        spec.loader.exec_module(mod)
    return mod


def _io_ident(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]", "", str(s or ""))


def _legacy_scan(ir: IRProject, mod) -> Any:
    """Rebuild the legacy scan view from IR (no source-tree parsing here)."""
    widget_info: dict[str, dict[str, dict]] = {}
    for s in ir.screens:
        bucket: dict[str, dict] = {}
        for w in s.widgets:
            info: dict[str, Any] = {"cls": w.type, "parent": w.parent}
            for k in ("text", "w", "h", "align", "x", "y"):
                if k in w.props:
                    info[k] = w.props[k]
            if "radius" in w.props:
                info["round"] = True
            bucket[w.id] = info
        widget_info[s.id] = bucket

    return mod.ProjectScan(
        name=ir.project,
        screens=ir.screen_ids,
        bootstrap=ir.bootstrap,
        buttons={s.id: [w.id for w in s.widgets if w.id.startswith("btn_")]
                 for s in ir.screens},
        widgets={s.id: [w.id for w in s.widgets if w.id != "root"] for s in ir.screens},
        widget_info=widget_info,
        edges=[mod.Edge(f.from_screen, f.on, f.to, f.policy, f.widget,
                        _io_ident(f.param_key).lower(), f.param_val)
               for f in ir.flows],
        binds=[mod.Bind(b.screen, b.widget, b.command) for b in ir.bindings],
        cmds=ir.command_ids,
    )


def _remove_io(mvp: Path, res: IOResult) -> None:
    """Remove the IO files from the layer directories and the legacy flat one."""
    for name in IO_FILES:
        layer = relpath(name).rsplit("/", 1)[0]
        for candidate in (mvp / layer / name, mvp / name):
            if candidate.is_file():
                candidate.unlink()
                rel = candidate.relative_to(mvp).as_posix()
                if rel not in res.removed:
                    res.removed.append(rel)


def _write_user_header(path: Path, fields: list[dict], res: IOResult) -> None:
    """Keep the file present (app_model.h uses __has_include) but manage only
    the IO_GEN block; hand-written fields outside the block survive.

    ``path`` is model/app_model_user.h. A project generated before the layer
    split still has mvp/app_model_user.h; seed from it so fields the user
    added outside the managed block are not lost when it moves.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.is_file():
        legacy = path.parent.parent / path.name
        if legacy.is_file():
            path.write_text(legacy.read_text(encoding="utf-8", errors="replace"),
                            encoding="utf-8")
    block = "\n".join(fields)
    text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    if IO_GEN_BEGIN in text and IO_GEN_END in text:
        head, rest = text.split(IO_GEN_BEGIN, 1)
        _, tail = rest.split(IO_GEN_END, 1)
        text = head + IO_GEN_BEGIN + "\n" + block + "\n" + IO_GEN_END + tail
    elif text.strip():
        # Legacy file with hand-written fields only: append a managed block.
        text = (text.rstrip() + "\n" + IO_GEN_BEGIN + "\n" + block + "\n"
                + IO_GEN_END + "\n")
    else:
        text = IO_GEN_BEGIN + "\n" + block + "\n" + IO_GEN_END + "\n"
    path.write_text(text, encoding="utf-8")
    # Always record it: the stale-file sweep deletes managed C that this run
    # did not produce, and this file is rewritten in place on every generate.
    if relpath(path.name) not in res.written:
        res.written.append(relpath(path.name))


def _field_decls(fields: list[dict]) -> list[str]:
    decls = []
    for f in fields:
        if f.get("keyed"):
            continue
        name = f.get("name", "")
        ctype = f.get("ctype", "float")
        decls.append(f"char {name}[64]; /* io: {f.get('rw', 'decl')} */"
                     if ctype == "string"
                     else f"{ctype} {name}; /* io: {f.get('rw', 'decl')} */")
    return decls


def generate_io(mvp: Path, ir: IRProject, io_data: dict | None) -> IOResult:
    """Emit (or remove) the IO contract files so their C API stays consistent.

    The files are written into the layer they belong to (model/ or view/), the
    same layout ``core.generator`` uses for the rest of the skeleton.
    """
    mvp = Path(mvp)
    mvp.mkdir(parents=True, exist_ok=True)
    model = mvp / "model"
    view = mvp / "view"
    res = IOResult()

    if not io_data:
        _remove_io(mvp, res)
        _write_user_header(model / "app_model_user.h", [], res)
        return res

    try:
        mod = _legacy_module()
    except (FileNotFoundError, ImportError, SyntaxError) as exc:
        res.warnings.append(f"legacy IO generator unavailable ({exc}); IO files removed")
        _remove_io(mvp, res)
        return res

    model.mkdir(parents=True, exist_ok=True)
    view.mkdir(parents=True, exist_ok=True)
    with contextlib.redirect_stdout(io.StringIO()):
        fields = mod._io_fields(io_data)
        if not fields:
            _remove_io(mvp, res)
            _write_user_header(model / "app_model_user.h", [], res)
            return res

        scan = _legacy_scan(ir, mod)
        _write_user_header(model / "app_model_user.h", _field_decls(fields), res)
        mod.write_io_store(model, [f for f in fields if f.get("keyed")])
        mod.write_app_io_table(model, fields)
        mod.write_io_view(view, scan, fields, io_data.get("outputs", []))

    res.written.extend([relpath(name) for name in
                        ("io_store.h", "io_store.c", "app_io_table.h",
                         "app_io_table.c", "io_view.h", "io_view.c")])
    return res


def merge_io_contract(ir: IRProject, io_data: dict) -> IRProject:
    """One-time migration of an existing ``io.json`` into a freshly imported IR.

    Used by ``core.cli import`` so pre-existing signal contracts, flow
    overrides and node layouts are not lost when adopting the new project file.
    """
    from core.ir.model import Field, Flow, InputSpec, OutputSpec

    ir.fields = [Field.from_dict(f) for f in io_data.get("fields", [])]
    ir.inputs = [InputSpec.from_dict(i) for i in io_data.get("inputs", [])]
    ir.outputs = [OutputSpec.from_dict(o) for o in io_data.get("outputs", [])]
    ir.layout = {k: list(v) for k, v in io_data.get("layout", {}).items()
                 if isinstance(v, (list, tuple))}

    known = {(f.from_screen, f.on) for f in ir.flows}
    for d in io_data.get("flows", []):
        frm = str(d.get("from", "")).strip().lower()
        to = str(d.get("to", "")).strip().lower()
        on = _io_ident(d.get("on", "")).upper()
        if not (frm and to and on) or frm not in ir.screen_ids or to not in ir.screen_ids:
            continue
        flow = Flow(from_screen=frm, on=on, to=to,
                    policy=d.get("policy", "DEL"), param=d.get("param"),
                    widget=d.get("widget", ""), origin=d.get("src", "user")
                    if d.get("src") in {"aidogui", "guider", "user"} else "user")
        match = next((f for f in ir.flows
                      if (f.from_screen, f.on) == (flow.from_screen, flow.on)), None)
        if match:
            match.to = flow.to
            match.policy = flow.policy
            match.param = flow.param
            match.widget = flow.widget or match.widget
        else:
            ir.flows.append(flow)
        known.add((flow.from_screen, flow.on))

    for f in ir.flows:
        if f.on not in ir.command_ids:
            from core.ir.model import Command
            ir.commands.append(Command(id=f.on, label=f.on.replace("_", " ").title(),
                                       origin="io"))
    return ir


def io_data_from_project(ir: IRProject) -> dict:
    return json.loads(json.dumps(ir.to_io_contract()))
