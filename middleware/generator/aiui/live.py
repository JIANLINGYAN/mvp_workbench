"""AIUI live sandbox: markup -> IR -> ui.bin -> real SDL/LVGL simulator.

This is the data-driven backend behind ``aiui live`` (LIVE-API v1).  Unlike the
generated-C simulator (``ui_screens.c`` compiled from the approved prototype),
the live sandbox keeps the *UI* as data:

    design/*.ui.xml --A--> canonical IR --B--> ui.bin
                                                 |
                         contract_gen.c + app_model/presenter.c + ui_data.c
                                                 v
                                    real SDL/LVGL sim (data-driven)
                                                 |
                                    RELOAD pipe command (hot swap)

Layout (everything under ``<project>/.aiui/live/``, never touching the official
projections)::

    .aiui/live/design/app.ui.xml      copy of the source markup
    .aiui/live/ui.ir.json             canonical IR (debug)
    .aiui/live/ui.bin                 what the C loader consumes
    .aiui/live/contract/...           contract.json + contract_gen.{h,c}
    .aiui/live/app/...                generated app_model + presenter (M side)
    .aiui/live/sim/...                sandbox sim_app sources + CMakeLists
    .aiui/live/build/aiui_live_sim    the simulator binary
    .aiui/live/frame.png              last SNAP

Hot reload strategy: an attribute-only markup edit only changes ``ui.bin``; the
running process is told ``RELOAD`` and swaps the db in place (C's
``aiui_ui_reload`` + destroy/recreate the view, subjects and current screen
preserved).  If the edit changes something compiled into C (contract/schema,
rules/nav, theme font table), the sandbox sources are regenerated, the sim is
rebuilt and restarted with the subject/screen state replayed.

Public entry points for the other workstreams (no CLI/devpanel imports here):

  * :class:`LiveRunner`   -- start/status/reload/send/shot + reload metrics
  * :func:`start`         -- ``start(project, **kw) -> LiveRunner``
  * :func:`make_transport`/:func:`transport_factory`/:func:`hash_provider`
    -- adapters for E's ``LiveSession`` injectable transport/hash hooks.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from . import CONTRACT_VERSION
from . import codegen as codegen_mod
from . import ui_bin, ui_markup
from .errors import AIUIError
from .extract import build_contract
from .paths import COMPONENT_ROOT, Project

#: Where the sandbox lives, relative to the project root.
LIVE_DIRNAME = Path(".aiui") / "live"
#: Reload target from the acceptance criteria (desktop).
RELOAD_BUDGET_MS = 100
#: The pipeline has to be told where the portable toolchain/LVGL live.
SIM_TARGET = "aiui_live_sim"

_ENABLED_MAINTAINERS = ("schema", "contract")


# --------------------------------------------------------------------- utils
def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fp:
        for chunk in iter(lambda: fp.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _canonical(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def _write_text(path: Path, text: str) -> None:
    _atomic_write(path, text.encode("utf-8"))


def _read_text(path: Path) -> str:
    return Path(path).read_text(encoding="utf-8")


def _rel(project: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(project.resolve()).as_posix()
    except ValueError:
        return str(path)


def png_size(data: bytes) -> tuple[int, int]:
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        return (0, 0)
    return (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big"))


# ------------------------------------------------------------ project/markup
def project_root(project: str | Path) -> Path:
    root = Path(project).expanduser().resolve()
    if not root.is_dir():
        raise AIUIError("LIVE_PROJECT", f"project directory does not exist: {root}",
                        "pass --project <dir>")
    return root


def resolve_markup(project: str | Path, markup_path: str | Path | None = None) -> Path:
    """Find the markup file: explicit path, ``design/app.ui.xml``, then any
    ``design/*.ui.xml`` (sorted), then ``app.ui.xml`` at the project root."""
    root = project_root(project)
    if markup_path:
        path = Path(markup_path).expanduser()
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            raise AIUIError("LIVE_COMPILE", f"markup not found: {path}",
                            "pass --markup <design/app.ui.xml>")
        return path.resolve()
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
    if not candidates:
        raise AIUIError(
            "LIVE_COMPILE",
            f"no *.ui.xml markup under {root}",
            "create design/app.ui.xml (or pass --markup <file>)",
        )
    return candidates[0].resolve()


def sandbox_dir(project: str | Path, sandbox: str | Path | None = None) -> Path:
    root = project_root(project)
    if sandbox:
        return Path(sandbox).expanduser().resolve()
    return (root / LIVE_DIRNAME).resolve()


# --------------------------------------------------------------- artifacts
@dataclass
class BuildArtifacts:
    project: Path
    markup: Path
    sandbox: Path
    ir: dict[str, Any]
    blob: bytes
    contract: dict[str, Any]
    screens: list[str]
    titles: dict[str, Any]
    diagnostics: list[Any] = field(default_factory=list)
    warnings: list[Any] = field(default_factory=list)
    ui_bin_sha256: str = ""
    contract_digest: str = ""
    sources_digest: str = ""
    sources_changed: bool = False
    generated: dict[str, str] = field(default_factory=dict)

    @property
    def ui_bin_path(self) -> Path:
        return self.sandbox / "ui.bin"

    @property
    def ir_path(self) -> Path:
        return self.sandbox / "ui.ir.json"

    @property
    def sim_dir(self) -> Path:
        return self.sandbox / "sim"

    @property
    def build_dir(self) -> Path:
        return self.sandbox / "build"

    @property
    def sim_path(self) -> Path:
        return self.build_dir / SIM_TARGET

    @property
    def markup_copy(self) -> Path:
        return self.sandbox / "design" / self.markup.name

    def summary(self) -> dict[str, Any]:
        return {
            "markup": self.markup.name,
            "sandbox": str(self.sandbox),
            "screens": list(self.screens),
            "ui_bin_bytes": len(self.blob),
            "ui_bin_sha256": self.ui_bin_sha256,
            "contract_sha256": self.contract_digest,
            "sources_sha256": self.sources_digest,
            "warnings": [w.as_dict() if hasattr(w, "as_dict") else dict(w) for w in self.warnings],
        }


# ------------------------------------------------------- contract/digests
_SCHEMA_KEYS = {
    "subjects": ("name", "type", "init", "min", "max", "storage", "max_len", "unit"),
    "commands": ("name", "arg"),
    "events": ("name", "arg"),
}


def _contract_from_ir(ir: dict[str, Any], spec_sha256: str) -> dict[str, Any]:
    """Extract the runtime schema from A's IR and assign stable ids.

    ``gen_contract.py`` needs ids; the IR is already canonically ordered, so
    ids are assigned in IR order (deterministic for a given markup file).
    """
    contract = build_contract(ir, {"spec_sha256": spec_sha256})
    contract["version"] = CONTRACT_VERSION
    contract["screen_count"] = len(ir.get("screens") or [])
    contract["screens"] = [str(s.get("id", "")) for s in (ir.get("screens") or [])]
    for bucket in ("subjects", "commands", "events"):
        for i, item in enumerate(contract.get(bucket) or []):
            item["id"] = i
    return contract


def contract_digest(contract: dict[str, Any]) -> str:
    """Hash every field that changes the compiled ``aiui_schema``."""
    payload: dict[str, Any] = {"screen_count": contract.get("screen_count", 0)}
    for bucket, keys in _SCHEMA_KEYS.items():
        payload[bucket] = [
            {k: item.get(k) for k in keys if k in item}
            for item in contract.get(bucket) or []
        ]
    return sha256_bytes(_canonical(payload).encode("utf-8"))


def _sources_fingerprint(ir: dict[str, Any], contract: dict[str, Any]) -> str:
    """Everything compiled into the sandbox C besides the UI data itself.

    Changing this (rules, nav, schema, theme fonts, display size) requires a C
    rebuild; editing widget properties/styles/theme colors only needs a new
    ``ui.bin``.
    """
    meta = ir.get("meta") or {}
    screens = [str(s.get("id", "")) for s in (ir.get("screens") or [])]
    payload = {
        "contract": _canonical(contract.get("subjects") or [])
        + _canonical(contract.get("commands") or [])
        + _canonical(contract.get("events") or []),
        "screen_count": contract.get("screen_count", 0),
        "screens": screens,
        "rules": ir.get("rules") or [],
        "nav": ir.get("nav") or [],
        "theme_fonts": (ir.get("theme") or {}).get("fonts") or {},
        "display": meta.get("display"),
        "name": meta.get("name"),
    }
    return sha256_bytes(_canonical(payload).encode("utf-8"))


# --------------------------------------------------------- code generation
def _pick_cmd(commands: list[dict[str, Any]], patterns: tuple[str, ...]) -> str | None:
    for cmd in commands:
        name = str(cmd.get("name", "")).upper()
        if any(p in name for p in patterns):
            return str(cmd["name"])
    return None


_ENABLED_BUILTIN_SIZES = (14, 28)


def _nearest_enabled_font(size: int) -> int:
    return min(_ENABLED_BUILTIN_SIZES, key=lambda s: abs(s - size))


def _render_live_meta(ir: dict[str, Any]) -> str:
    meta = ir.get("meta") or {}
    display = meta.get("display") or {}
    width = int(display.get("width", 240) or 240)
    height = int(display.get("height", 240) or 240)
    title = str(meta.get("name") or "aiui-live")
    commands = list(ir.get("commands") or [])
    up = _pick_cmd(commands, ("UP", "INC", "NEXT", "PLUS"))
    down = _pick_cmd(commands, ("DOWN", "DEC", "PREV", "MINUS"))
    push = _pick_cmd(commands, ("PUSH", "OK", "CONFIRM", "ENTER", "SELECT"))
    back = _pick_cmd(commands, ("BACK", "HOME", "CLOSE", "CANCEL"))

    def lit(name: str | None) -> str:
        return codegen_mod.cstr(name) if name else "NULL"

    return "\n".join([
        "/* @generated by aiui live - do not edit */",
        "#ifndef AIUI_LIVE_META_H",
        "#define AIUI_LIVE_META_H",
        f"#define AIUI_LIVE_TITLE {codegen_mod.cstr(title)}",
        f"#define AIUI_LIVE_WIDTH {width}",
        f"#define AIUI_LIVE_HEIGHT {height}",
        f"#define AIUI_LIVE_CMD_UP {lit(up)}",
        f"#define AIUI_LIVE_CMD_DOWN {lit(down)}",
        f"#define AIUI_LIVE_CMD_PUSH {lit(push)}",
        f"#define AIUI_LIVE_CMD_BACK {lit(back)}",
        "",
        "#endif /* AIUI_LIVE_META_H */",
        "",
    ])


def _render_font_resolver(ir: dict[str, Any]) -> tuple[str, str]:
    fonts = ((ir.get("theme") or {}).get("fonts") or {})
    lines = []
    for name, desc in fonts.items():
        size = int((desc or {}).get("size", 16))
        lines.append((str(name), _nearest_enabled_font(size)))
    header = "\n".join([
        "/* @generated by aiui live - do not edit */",
        "#ifndef AIUI_LIVE_FONTS_LIVE_H",
        "#define AIUI_LIVE_FONTS_LIVE_H",
        "",
        "/* Install the builtin-font resolver before aiui_ui_create(). */",
        "void aiui_live_install_resolvers(void);",
        "",
        "#endif /* AIUI_LIVE_FONTS_LIVE_H */",
        "",
    ])
    cases = "\n".join(
        f'    if (strcmp(name, {codegen_mod.cstr(name)}) == 0) return &lv_font_montserrat_{size};'
        for name, size in lines
    ) or '    (void)name;'
    source = "\n".join([
        "/* @generated by aiui live - do not edit */",
        '#include "ui_fonts_live.h"',
        "",
        '#include "aiui/ui_data.h"',
        '#include "lvgl.h"',
        "",
        "#include <string.h>",
        "",
        "static const lv_font_t *live_font_resolver(void *ctx, const char *name)",
        "{",
        "    (void)ctx;",
        "    if (!name) return &lv_font_montserrat_14;",
        cases,
        "    return &lv_font_montserrat_14;",
        "}",
        "",
        "void aiui_live_install_resolvers(void)",
        "{",
        "    aiui_ui_set_resolvers(NULL, NULL, live_font_resolver, NULL);",
        "}",
        "",
    ])
    return header, source


def _cmake_lists(artifacts: BuildArtifacts) -> str:
    root = COMPONENT_ROOT
    lvgl = _lvgl_dir(artifacts.project)
    conf = root / "middleware" / "tooling" / "engine"
    sysroot = root / "tools" / "sysroot"
    sdl_line = f'set(AIUI_SDL2_DIR "{sysroot.as_posix()}" CACHE PATH "")' if sysroot.is_dir() else ""
    return f"""cmake_minimum_required(VERSION 3.16)
project(aiui_live_sandbox C)
set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_BUILD_TYPE RelWithDebInfo CACHE STRING "")
set(AIUI_ROOT "{root.as_posix()}" CACHE PATH "")
set(AIUI_LVGL_DIR "{lvgl.as_posix()}" CACHE PATH "")
set(AIUI_LVGL_CONF_DIR "{conf.as_posix()}" CACHE PATH "")
{sdl_line}
include("${{AIUI_ROOT}}/middleware/tooling/engine/aiui_sim.cmake")
aiui_require_core()

set(SANDBOX "${{CMAKE_CURRENT_SOURCE_DIR}}/..")
add_executable({SIM_TARGET}
  "${{AIUI_ROOT}}/middleware/tooling/engine/host/sim_main.c"
  "${{AIUI_ROOT}}/middleware/tooling/engine/host/png_write.c"
  "${{AIUI_ROOT}}/middleware/tooling/engine/port/sdl/port_sdl.c"
  "${{AIUI_ROOT}}/middleware/tooling/engine/live/sim_app_data.c"
  "${{AIUI_ROOT}}/middleware/tooling/engine/live/ui_data_runtime.c"
  "${{AIUI_ROOT}}/middleware/src/ui_data.c"
  "${{SANDBOX}}/sim/ui_fonts_live.c"
  "${{SANDBOX}}/app/src/app_model.c"
  "${{SANDBOX}}/app/src/presenter.c"
  "${{SANDBOX}}/contract/gen/aiui/contract_gen.c")
target_include_directories({SIM_TARGET} PRIVATE
  "${{AIUI_ROOT}}/middleware/include"
  "${{AIUI_ROOT}}/middleware/tooling/engine/host"
  "${{AIUI_ROOT}}/middleware/tooling/engine/port/sdl"
  "${{AIUI_ROOT}}/middleware/tooling/engine/live"
  "${{SANDBOX}}/app/include"
  "${{SANDBOX}}/sim"
  "${{SANDBOX}}/contract/gen"
  "${{AIUI_LVGL_DIR}}"
  "${{AIUI_LVGL_CONF_DIR}}")
target_link_libraries({SIM_TARGET} PRIVATE aiui_lvgl_view aiui_core aiui_lvgl aiui_sdl2)
if(NOT WIN32)
  target_link_libraries({SIM_TARGET} PRIVATE m pthread dl)
endif()
target_compile_options({SIM_TARGET} PRIVATE -Wall -Wextra)
"""


def _lvgl_dir(project: Path) -> Path:
    env = os.environ.get("AIUI_LVGL_DIR")
    candidates = [
        Path(env).expanduser() if env else None,
        COMPONENT_ROOT / "tools" / "opt" / "lvgl-9.5.0",
        project / ".aiui" / "vendor" / "lvgl" / "9.5.0",
        COMPONENT_ROOT / "middleware" / "tooling" / "engine" / "vendor" / "lvgl",
    ]
    for candidate in candidates:
        if candidate and (candidate / "lvgl.h").is_file():
            return candidate.resolve()
    raise AIUIError(
        "LIVE_TOOLCHAIN",
        "LVGL 9.5.0 source not found",
        "run middleware/tooling/scripts/bootstrap.sh or set AIUI_LVGL_DIR",
        exit_code=3,
    )


def _generate_sources(artifacts: BuildArtifacts, contract: dict[str, Any]) -> dict[str, str]:
    """Regenerate the sandbox C project (contract + app model/presenter + sim glue)."""
    sandbox = artifacts.sandbox
    project = Project(artifacts.project)
    gen = codegen_mod.Codegen(project, spec=artifacts.ir, ir=artifacts.ir, contract=contract)
    gen.gen_app_model()
    gen.gen_presenter()
    files: dict[str, str] = {}
    files.update(gen.files)
    files.update(gen.seeds)
    files["app/src/presenter.c"] = _augment_presenter(files["app/src/presenter.c"], contract)
    font_header, font_source = _render_font_resolver(artifacts.ir)
    files["sim/ui_fonts_live.h"] = font_header
    files["sim/ui_fonts_live.c"] = font_source
    files["sim/live_meta.h"] = _render_live_meta(artifacts.ir)
    files["sim/CMakeLists.txt"] = _cmake_lists(artifacts)
    for rel, text in files.items():
        _write_text(sandbox / rel, text)
    _run_contract_gen(project, contract, sandbox)
    for rel in ("contract/gen/aiui/contract_gen.h", "contract/gen/aiui/contract_gen.c"):
        files[rel] = _read_text(sandbox / rel)
    artifacts.generated = files
    return files


def _augment_presenter(source: str, contract: dict[str, Any]) -> str:
    """Append the live-session subject replay hook to the generated presenter.

    A ``ui.bin`` hot reload keeps the bus/subject state, but a schema/presenter
    rebuild restarts the sim; the captured state is replayed through ``STATE``
    and has to land in the generated model as well, or the next rule would
    compute from the schema defaults.
    """
    subjects = list(contract.get("subjects") or [])
    if not subjects:
        return source
    lines = [
        "",
        "/* ---- aiui live: subject replay (generated by middleware/generator/aiui/live.py) ---- */",
        "#include <stdio.h>",
        "#include <stdlib.h>",
        "#include <string.h>",
        "",
        "int aiui_live_restore_subject(const char *name, const char *value)",
        "{",
        '    if (!name) return -1;',
    ]
    for subj in subjects:
        name = str(subj.get("name", ""))
        if not name:
            continue
        typ = str(subj.get("type", "int"))
        enum = codegen_mod.enum_subject(name)
        if typ == "int":
            lines += [
                f'    if (strcmp(name, {codegen_mod.cstr(name)}) == 0) {{',
                '        g_model.' + name + ' = (int32_t)strtol(value ? value : "0", NULL, 10);',
                f"        aiui_pub_i({enum}, g_model.{name});",
                "        return 0;",
                "    }",
            ]
        elif typ == "bool":
            lines += [
                f'    if (strcmp(name, {codegen_mod.cstr(name)}) == 0) {{',
                "        g_model." + name + " = (value && (value[0] == '1' || value[0] == 't' || value[0] == 'T'));",
                f"        aiui_pub_b({enum}, g_model.{name});",
                "        return 0;",
                "    }",
            ]
        else:
            if str(subj.get("storage", "flash")) == "ram":
                assign = f"snprintf(g_model.{name}, sizeof(g_model.{name}), \"%s\", value ? value : \"\");"
                pointer = f"g_model.{name}"
            else:
                bufname = "live_str_" + codegen_mod.cname(name)
                assign = f'snprintf({bufname}, sizeof({bufname}), "%s", value ? value : "");'
                pointer = bufname
                lines.append(f"    static char {bufname}[AIUI_STR_LEN];")
            lines += [
                f'    if (strcmp(name, {codegen_mod.cstr(name)}) == 0) {{',
                "        " + assign,
                f"        g_model.{name} = {pointer};" if str(subj.get("storage", "flash")) != "ram" else "        (void)0;",
                f"        aiui_pub_s({enum}, g_model.{name});",
                "        return 0;",
                "    }",
            ]
    lines += ["    return -1;", "}", ""]
    return source.rstrip("\n") + "\n" + "\n".join(lines)


def _run_contract_gen(project: Project, contract: dict[str, Any], sandbox: Path) -> None:
    contract_path = sandbox / "contract" / "contract.json"
    _write_text(contract_path, json.dumps(contract, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    generator = COMPONENT_ROOT / "middleware" / "generator" / "gen_contract.py"
    out_dir = sandbox / "contract" / "gen" / "aiui"
    proc = subprocess.run(
        [sys.executable, str(generator), str(contract_path), str(out_dir)],
        capture_output=True, text=True, cwd=str(project.root),
    )
    if proc.returncode != 0:
        raise AIUIError("LIVE_CONTRACT", "contract generator failed",
                        (proc.stderr or proc.stdout).strip()[-500:], exit_code=1)


def _generated_digest(files: dict[str, str]) -> str:
    return sha256_bytes(_canonical({k: sha256_bytes(v.encode("utf-8")) for k, v in files.items()}).encode("utf-8"))


# ----------------------------------------------------------- compile step
def compile_to_sandbox(
    project: str | Path,
    markup_path: str | Path | None = None,
    *,
    sandbox: str | Path | None = None,
) -> BuildArtifacts:
    """Compile markup (A) -> ui.bin (B) and refresh the sandbox C sources.

    Writes only inside the sandbox.  The ``ui.bin`` is replaced atomically and
    only after a successful compile, so a caller that keeps the previous
    artifacts still has a last-good UI on disk.
    """
    root = project_root(project)
    markup = resolve_markup(root, markup_path)
    sandbox_path = sandbox_dir(root, sandbox)
    data = markup.read_bytes()
    spec_sha = sha256_bytes(data)

    ir, diagnostics = ui_markup.compile_markup(
        data.decode("utf-8"), source_name=_rel(root, markup), base_dir=markup.parent,
    )
    errors = [d for d in diagnostics if getattr(d, "severity", "") == "error"]
    warnings = [d for d in diagnostics if getattr(d, "severity", "") != "error"]
    if ir is None or errors:
        raise AIUIError(
            "LIVE_COMPILE",
            "markup does not compile",
            "fix the diagnostics below and retry",
            exit_code=1,
            details={
                "diagnostics": [d.as_dict() if hasattr(d, "as_dict") else str(d) for d in errors],
                "file": _rel(root, markup),
            },
        )

    blob = ui_bin.serialize(ir)
    contract = _contract_from_ir(ir, spec_sha)
    digest = contract_digest(contract)
    fingerprint = _sources_fingerprint(ir, contract)

    artifacts = BuildArtifacts(
        project=root,
        markup=markup,
        sandbox=sandbox_path,
        ir=ir,
        blob=blob,
        contract=contract,
        screens=[str(s.get("id", "")) for s in (ir.get("screens") or [])],
        titles=dict((ir.get("meta") or {}).get("display") or {}),
        diagnostics=list(diagnostics),
        warnings=warnings,
        ui_bin_sha256=sha256_bytes(blob),
        contract_digest=digest,
        sources_digest=fingerprint,
    )

    sandbox_path.mkdir(parents=True, exist_ok=True)
    # keep a copy of the source next to the artifacts (never mutate design/)
    markup_copy = artifacts.markup_copy
    if not markup_copy.is_file() or markup_copy.read_bytes() != data:
        _atomic_write(markup_copy, data)
    _atomic_write(artifacts.ir_path, (json.dumps(ir, ensure_ascii=False, indent=1, sort_keys=True) + "\n").encode("utf-8"))

    sources_sha_file = sandbox_path / "sources.sha256"
    cached = sources_sha_file.read_text(encoding="utf-8").strip() if sources_sha_file.is_file() else ""
    if cached == fingerprint and artifacts.sim_dir.is_dir() and (sandbox_path / "contract" / "gen" / "aiui" / "contract_gen.c").is_file():
        artifacts.sources_changed = False
        # previous ui.bin is replaced atomically (last-good until this point)
        _atomic_write(artifacts.ui_bin_path, blob)
        return artifacts

    _generate_sources(artifacts, contract)
    _atomic_write(artifacts.ui_bin_path, blob)
    _write_text(sources_sha_file, fingerprint + "\n")
    artifacts.sources_changed = True
    return artifacts


# --------------------------------------------------------------- build step
def _tool_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    tools = COMPONENT_ROOT / "tools"
    bin_dir = tools / "bin"
    if bin_dir.is_dir():
        env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    lib_dirs = [
        tools / "sysroot" / "usr" / "lib" / "x86_64-linux-gnu",
        tools / "sysroot" / "lib" / "x86_64-linux-gnu",
    ]
    libs = [str(p) for p in lib_dirs if p.is_dir()]
    if libs:
        existing = env.get("LD_LIBRARY_PATH", "")
        env["LD_LIBRARY_PATH"] = os.pathsep.join(libs + ([existing] if existing else []))
    if extra:
        env.update(extra)
    return env


def _default_lvgl_help() -> str:
    return "run middleware/tooling/scripts/bootstrap.sh (needs gcc + cmake + SDL2 + LVGL 9.5)"


def ensure_sim(artifacts: BuildArtifacts, *, force: bool = False, jobs: int | None = None) -> dict[str, Any]:
    """Configure/build the sandbox simulator if sources or the binary changed."""
    sandbox = artifacts.sandbox
    sim_path = artifacts.sim_path
    cache = artifacts.build_dir / "CMakeCache.txt"
    marker = sandbox / "sim" / ".built-sha256"
    built = marker.read_text(encoding="utf-8").strip() if marker.is_file() else ""
    if not force and sim_path.is_file() and built == artifacts.sources_digest and cache.is_file():
        return {"built": False, "ms": 0, "sim": str(sim_path)}

    cmake = shutil.which("cmake", path=_tool_env().get("PATH"))
    if not cmake:
        raise AIUIError("LIVE_TOOLCHAIN", "cmake not found", _default_lvgl_help(), exit_code=3)
    _lvgl_dir(artifacts.project)  # raises with a clear hint when LVGL is missing

    started = time.perf_counter()
    env = _tool_env()
    if not cache.is_file():
        configure = [
            cmake, "-S", str(artifacts.sim_dir), "-B", str(artifacts.build_dir),
            "-DCMAKE_BUILD_TYPE=RelWithDebInfo",
        ]
        proc = subprocess.run(configure, capture_output=True, text=True, env=env)
        if proc.returncode != 0:
            raise AIUIError("LIVE_BUILD", "cmake configure failed",
                            (proc.stderr or proc.stdout).strip()[-1200:], exit_code=1)
    n_jobs = jobs or max(2, (os.cpu_count() or 2))
    proc = subprocess.run(
        [cmake, "--build", str(artifacts.build_dir), "--target", SIM_TARGET, "-j", str(n_jobs)],
        capture_output=True, text=True, env=env,
    )
    if proc.returncode != 0 or not sim_path.is_file():
        raise AIUIError("LIVE_BUILD", "simulator build failed",
                        (proc.stderr or proc.stdout).strip()[-2000:], exit_code=1)
    _write_text(marker, artifacts.sources_digest + "\n")
    return {"built": True, "ms": int((time.perf_counter() - started) * 1000), "sim": str(sim_path)}


# -------------------------------------------------------------- sim client
def _sim_client_class() -> Any:
    try:
        from middleware.tooling.devpanel.client import SimClient  # noqa: PLC0415
    except ImportError:  # pragma: no cover - ROOT not on sys.path (installed pkg)
        root = str(COMPONENT_ROOT)
        if root not in sys.path:
            sys.path.insert(0, root)
        from middleware.tooling.devpanel.client import SimClient  # noqa: PLC0415

    return SimClient


# ---------------------------------------------------------------- runner
class LiveRunner:
    """One live session around a real data-driven SDL/LVGL sim.

    ``start()`` compiles the markup, builds the sandbox sim (incremental) and
    spawns it headless with the pipe protocol.  All subsequent operations are
    line-protocol requests; :meth:`reload` recompiles and hot-swaps the UI.
    """

    def __init__(
        self,
        project: str | Path,
        *,
        markup_path: str | Path | None = None,
        sandbox: str | Path | None = None,
        build: bool = True,
        timeout: float = 30.0,
        jobs: int | None = None,
    ) -> None:
        self.project = project_root(project)
        self.markup = resolve_markup(self.project, markup_path)
        self.sandbox = sandbox_dir(self.project, sandbox)
        self.artifacts: BuildArtifacts | None = None
        self.client: Any = None
        self.timeout = timeout
        self.jobs = jobs
        self.build = build
        self.reload_info: dict[str, Any] = {"last_ms": 0, "ok": True, "count": 0}
        self.reloads: list[dict[str, Any]] = []
        self.started_at = time.time()
        self._seq = 0
        self._lock = threading.RLock()
        self._watch_thread: threading.Thread | None = None
        self._watch_stop: threading.Event | None = None
        self._watch_interval = 0.25
        self._watch_debounce = 0.15
        self._last_markup_sig: tuple[int, int] | None = None
        self._last_error: dict[str, Any] | None = None

    # -- lifecycle -------------------------------------------------------
    def prepare(self, *, force_build: bool = False) -> BuildArtifacts:
        artifacts = compile_to_sandbox(self.project, self.markup, sandbox=self.sandbox)
        self.artifacts = artifacts
        if self.build:
            ensure_sim(artifacts, force=force_build or artifacts.sources_changed, jobs=self.jobs)
        return artifacts

    def start(self) -> "LiveRunner":
        with self._lock:
            if self.client is not None:
                return self
            self.prepare()
            self._spawn()
        return self

    def _spawn(self) -> None:
        assert self.artifacts is not None
        if not self.artifacts.sim_path.is_file():
            raise AIUIError("LIVE_SIM", f"simulator not built: {self.artifacts.sim_path}",
                            _default_lvgl_help(), exit_code=3)
        SimClient = _sim_client_class()
        env = _tool_env()
        old_ld = os.environ.get("LD_LIBRARY_PATH")
        old_sdl = os.environ.get("SDL_VIDEODRIVER")
        os.environ["LD_LIBRARY_PATH"] = env.get("LD_LIBRARY_PATH", "")
        os.environ["SDL_VIDEODRIVER"] = "dummy"
        try:
            self.client = SimClient(self.artifacts.sim_path, self.artifacts.sandbox, timeout=self.timeout)
        finally:
            if old_ld is None:
                os.environ.pop("LD_LIBRARY_PATH", None)
            else:
                os.environ["LD_LIBRARY_PATH"] = old_ld
            if old_sdl is None:
                os.environ.pop("SDL_VIDEODRIVER", None)
            else:
                os.environ["SDL_VIDEODRIVER"] = old_sdl
        self.client.tick(30)
        self._last_markup_sig = self._markup_signature()

    def close(self) -> None:
        self.stop_watch()
        with self._lock:
            client = self.client
            self.client = None
            if client is not None:
                try:
                    client.close()
                except Exception:  # noqa: BLE001
                    pass

    def __enter__(self) -> "LiveRunner":
        return self.start()

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # -- introspection ---------------------------------------------------
    def _markup_signature(self) -> tuple[int, int]:
        try:
            st = self.markup.stat()
        except OSError:
            return (0, 0)
        return (st.st_mtime_ns, st.st_size)

    def _require_client(self) -> Any:
        if self.client is None:
            raise AIUIError("LIVE_NO_SESSION", "live session is not running",
                            "call start() first", exit_code=2)
        return self.client

    def _state(self) -> dict[str, Any]:
        raw = self._require_client().state()
        screen_index = int(raw.get("SCREEN", 0) or 0)
        subjects = {k: v for k, v in raw.items() if k != "SCREEN"}
        screens = self.artifacts.screens if self.artifacts else []
        screen = screens[screen_index] if 0 <= screen_index < len(screens) else ""
        self._seq += 1
        return {"screen": screen, "screen_index": screen_index,
                "subjects": subjects, "seq": self._seq}

    def state(self) -> dict[str, Any]:
        with self._lock:
            return self._state()

    def tree(self) -> dict[str, Any]:
        with self._lock:
            raw = self._require_client().tree()
            state = self._state()
            widgets: list[dict[str, Any]] = []
            root_name = str(raw.get("name", ""))
            index = [0]

            def walk(node: dict[str, Any], parent: str) -> None:
                index[0] += 1
                name = str(node.get("name") or f"{node.get('type', 'obj')}_{index[0]}")
                widgets.append({
                    "name": name,
                    "type": str(node.get("type", "obj")),
                    "parent": parent,
                    "children": [],
                    "rect": [int(node.get(k, 0)) for k in ("x", "y", "w", "h")],
                    "node": index[0],
                })
                if node.get("text") is not None:
                    widgets[-1]["text"] = str(node.get("text"))
                if node.get("value") is not None:
                    widgets[-1]["value"] = node.get("value")
                if node.get("checked") is not None:
                    widgets[-1]["checked"] = bool(node.get("checked"))
                for child in node.get("children") or []:
                    walk(child, name)

            for child in raw.get("children") or []:
                walk(child, root_name)
            return {"ok": True, "screens": [{"id": state["screen"], "root": root_name,
                                             "widgets": widgets}]}

    def perf(self) -> dict[str, Any]:
        with self._lock:
            raw = self._require_client().perf()
            return {
                "ok": True,
                "heap_used": raw.get("heap_used", 0),
                "heap_free": raw.get("heap_free", 0),
                "heap_total": raw.get("heap_total", 0),
                "frame_p50_us": raw.get("frame_p50_us", 0),
                "frame_p95_us": raw.get("frame_p95_us", 0),
                "fps": float(raw.get("fps", 0.0)),
                "reload_count": raw.get("reload_count", 0),
                "reload_ms": raw.get("reload_ms", 0),
                "reload_ok": bool(raw.get("reload_ok", True)),
            }

    def sim_info(self) -> dict[str, Any]:
        client = self.client
        running = bool(client is not None and client.proc.poll() is None)
        pid = int(client.proc.pid) if client is not None and client.proc.pid else 0
        fps = 0.0
        try:
            fps = float(self.perf().get("fps", 0.0))
        except Exception:  # noqa: BLE001
            pass
        return {"running": running, "pid": pid, "fps": fps}

    def status(self) -> dict[str, Any]:
        with self._lock:
            artifacts = self.artifacts
            status: dict[str, Any] = {
                "ok": True,
                "session": {"id": f"live-{int(self.started_at)}", "started_at": self.started_at,
                            "pid": os.getpid()},
                "project": str(self.project),
                "stage": "live",
                "markup": _rel(self.project, self.markup),
                "sandbox": _rel(self.project, self.sandbox),
                "reload": dict(self.reload_info),
                "sim": self.sim_info() if self.client is not None else {"running": False, "pid": 0, "fps": 0.0},
            }
            if artifacts is not None:
                status.update({
                    "ui_bin_sha256": artifacts.ui_bin_sha256,
                    "contract_sha256": artifacts.contract_digest,
                    "sources_sha256": artifacts.sources_digest,
                    "ui_bin_bytes": len(artifacts.blob),
                    "screens": list(artifacts.screens),
                    "width": int(artifacts.titles.get("width", 0) or 0),
                    "height": int(artifacts.titles.get("height", 0) or 0),
                })
                if self.client is not None:
                    try:
                        state = self._state()
                        status["screen"] = state["screen"]
                        status["subjects"] = state["subjects"]
                    except Exception:  # noqa: BLE001
                        pass
            return status

    def frame_png(self) -> bytes:
        with self._lock:
            client = self._require_client()
            target = self.sandbox / "frame.png"
            try:
                client.snap(target)
            except Exception as exc:  # noqa: BLE001
                raise AIUIError("LIVE_SCREENSHOT", f"SNAP failed: {exc}",
                                "check the simulator process", exit_code=1) from None
            if not target.is_file():
                raise AIUIError("LIVE_SCREENSHOT", "simulator did not write the frame",
                                "check SNAP support", exit_code=1)
            return target.read_bytes()

    # -- input -----------------------------------------------------------
    def send(self, kind: str, name: str, value: Any = 0) -> dict[str, Any]:
        with self._lock:
            client = self._require_client()
            try:
                if kind == "cmd":
                    client.cmd(name, int(value or 0))
                elif kind == "event":
                    client.event(name, int(value or 0))
                elif kind == "tap":
                    client.tap(name)
                elif kind == "set":
                    client.set_widget(name, int(value or 0))
                elif kind == "state":
                    client.set_state(name, value)
                elif kind == "screen":
                    client.force_screen(name)
                else:
                    raise AIUIError("LIVE_BAD_REQUEST", f"unknown send kind {kind!r}",
                                    "use cmd/event/tap/set/state/screen")
                client.tick(16)
            except AIUIError:
                raise
            except Exception as exc:  # noqa: BLE001
                raise AIUIError("LIVE_SIM", f"simulator send failed: {exc}",
                                "check the simulator process", exit_code=1) from None
            return self._state()

    def shot(
        self,
        name: str,
        *,
        screen: str | None = None,
        overrides: dict[str, Any] | None = None,
        directory: str | Path | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if screen:
                self.send("screen", screen)
            for key, val in (overrides or {}).items():
                self.send("state", key, val)
            data = self.frame_png()
            out_dir = Path(directory).expanduser() if directory else (self.project / "design" / "shots")
            out_dir = out_dir.resolve()
            target = out_dir / (name if name.endswith(".png") else name + ".png")
            target.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write(target, data)
            width, height = png_size(data)
            return {
                "ok": True,
                "name": Path(name).stem,
                "file": _rel(self.project, target),
                "sha256": sha256_bytes(data),
                "width": width,
                "height": height,
                "bytes": len(data),
            }

    # -- hot reload ------------------------------------------------------
    def _replay(self, previous: dict[str, Any]) -> None:
        """Restore subject values + screen after a sim restart."""
        client = self._require_client()
        subjects = previous.get("subjects") or {}
        known = {s.get("name") for s in (self.artifacts.contract.get("subjects") or [])} if self.artifacts else set()
        for key, value in subjects.items():
            if known and key not in known:
                continue
            if isinstance(value, bool):
                text = "true" if value else "false"
            else:
                text = str(value)
            try:
                client.set_state(key, text)
            except Exception:  # noqa: BLE001
                pass
        screen = previous.get("screen") or ""
        if screen:
            try:
                client.force_screen(screen)
            except Exception:  # noqa: BLE001
                pass
        client.tick(30)

    def reload(self, reason: str = "manual") -> dict[str, Any]:
        """Recompile the markup and hot-swap the UI.  Last good UI is kept on error."""
        with self._lock:
            started = time.perf_counter()
            previous = self.artifacts
            previous_sources = previous.sources_digest if previous else ""
            compile_started = time.perf_counter()
            try:
                artifacts = compile_to_sandbox(self.project, self.markup, sandbox=self.sandbox)
            except AIUIError as exc:
                elapsed = int((time.perf_counter() - started) * 1000)
                self.reload_info = {"last_ms": elapsed, "ok": False,
                                    "count": int(self.reload_info.get("count", 0))}
                self._last_error = exc.as_dict()
                return {
                    "ok": False,
                    "code": exc.code,
                    "message": exc.message,
                    "hint": exc.hint,
                    "diagnostics": (exc.details or {}).get("diagnostics", []),
                    "reload": dict(self.reload_info),
                    "last_good": True,
                    "reason": reason,
                }
            compile_ms = int((time.perf_counter() - compile_started) * 1000)
            previous_state = self._state() if self.client is not None else {}
            self.artifacts = artifacts
            needs_rebuild = artifacts.sources_changed or self.client is None
            pay: dict[str, Any] = {}
            build_ms = 0
            try:
                if needs_rebuild:
                    build = ensure_sim(artifacts, force=artifacts.sources_changed, jobs=self.jobs)
                    build_ms = int(build.get("ms", 0))
                    previous_state = self._state() if self.client is not None else previous_state
                    self._stop_sim()
                    self._spawn()
                    self._replay(previous_state)
                    pay = {"ok": True, "restarted": True, "build_ms": build_ms}
                else:
                    client = self._require_client()
                    line = client.request("RELOAD", "OK RELOAD", timeout=max(self.timeout, 10.0))
                    body = line[len("OK RELOAD "):].strip() if line.startswith("OK RELOAD ") else "{}"
                    try:
                        pay = json.loads(body)
                    except json.JSONDecodeError:
                        pay = {"ok": True}
                    if not pay.get("ok", False):
                        raise AIUIError("LIVE_RELOAD",
                                        str(pay.get("message") or "ui.bin rejected"),
                                        "the previous UI is still loaded", exit_code=1)
            except AIUIError as exc:
                self.artifacts = previous
                self.reload_info = {"last_ms": int((time.perf_counter() - started) * 1000),
                                    "ok": False, "count": int(self.reload_info.get("count", 0))}
                self._last_error = exc.as_dict()
                if self.client is None:
                    # a failed restart leaves the session down; bring the old sim back
                    try:
                        self.prepare()
                    except AIUIError:
                        pass
                return {
                    "ok": False,
                    "code": exc.code,
                    "message": exc.message,
                    "hint": exc.hint,
                    "reload": dict(self.reload_info),
                    "last_good": self.client is not None,
                    "reason": reason,
                }
            total_ms = int((time.perf_counter() - started) * 1000)
            self.reload_info = {"last_ms": total_ms, "ok": True,
                                "count": int(self.reload_info.get("count", 0)) + 1}
            entry = {
                "ok": True,
                "reason": reason,
                "reload": dict(self.reload_info),
                "compile_ms": compile_ms,
                "sim_run_ms": int(pay.get("ms", 0) or 0),
                "build_ms": build_ms,
                "ui_bin_sha256": artifacts.ui_bin_sha256,
                "contract_sha256": artifacts.contract_digest,
                "sources_changed": bool(artifacts.sources_changed),
                "screens": list(artifacts.screens),
            }
            self.reloads.append(entry)
            return entry

    def _stop_sim(self) -> None:
        client = self.client
        self.client = None
        if client is not None:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass

    # -- watch (polling + debounce) --------------------------------------
    def start_watch(self, interval: float = 0.25, debounce: float = 0.15) -> None:
        if self._watch_thread is not None:
            return
        self._watch_interval = max(0.05, interval)
        self._watch_debounce = max(0.0, debounce)
        self._watch_stop = threading.Event()
        self._last_markup_sig = self._markup_signature()

        def loop() -> None:
            assert self._watch_stop is not None
            while not self._watch_stop.wait(self._watch_interval):
                sig = self._markup_signature()
                if sig == self._last_markup_sig:
                    continue
                if self._watch_debounce:
                    time.sleep(self._watch_debounce)
                sig = self._markup_signature()
                self._last_markup_sig = sig
                try:
                    self.reload(reason="watch")
                except Exception:  # noqa: BLE001
                    pass

        self._watch_thread = threading.Thread(target=loop, daemon=True, name="aiui-live-watch")
        self._watch_thread.start()

    def stop_watch(self) -> None:
        if self._watch_stop is not None:
            self._watch_stop.set()
        if self._watch_thread is not None:
            self._watch_thread.join(timeout=2.0)
        self._watch_thread = None
        self._watch_stop = None


def start(project: str | Path, **kwargs: Any) -> LiveRunner:
    """Start a live session (the D-side entry point: start/status/reload/send/shot)."""
    return LiveRunner(project, **kwargs).start()


# ---------------------------------------------- E (live_api) integration
def compute_hashes(project: str | Path, markup_path: str | Path | None = None) -> dict[str, str]:
    """``hash_provider`` for E's LiveSession: spec / ui.bin / build sha256."""
    root = project_root(project)
    markup = resolve_markup(root, markup_path)
    data = markup.read_bytes()
    ir, diagnostics = ui_markup.compile_markup(
        data.decode("utf-8"), source_name=_rel(root, markup), base_dir=markup.parent,
    )
    errors = [d for d in diagnostics if getattr(d, "severity", "") == "error"]
    if ir is None or errors:
        raise AIUIError("LIVE_COMPILE", "markup does not compile",
                        "fix the diagnostics below", exit_code=1,
                        details={"diagnostics": [d.as_dict() if hasattr(d, "as_dict") else str(d) for d in errors]})
    blob = ui_bin.serialize(ir)
    sim_path = sandbox_dir(root) / "build" / SIM_TARGET
    build_sha = sha256_file(sim_path) if sim_path.is_file() else sha256_bytes(b"build-pending")
    return {
        "spec_sha256": sha256_bytes(data),
        "ui_bin_sha256": sha256_bytes(blob),
        "build_sha256": build_sha,
    }


class LiveSimTransport:
    """Adapter implementing E's ``Transport`` interface over :class:`LiveRunner`.

    E's ``LiveSession`` calls ``load_model(model)`` after it rewrote the markup;
    we recompile from disk and hot-reload the real sim (old UI kept on error).
    """

    def __init__(self, project: str | Path, model: Any = None, *,
                 markup_path: str | Path | None = None,
                 runner: LiveRunner | None = None) -> None:
        self.project = project_root(project)
        self.model = model
        self.runner = runner or LiveRunner(self.project, markup_path=markup_path)
        if runner is None:
            self.runner.start()

    # -- E Transport surface --------------------------------------------
    def state(self) -> dict[str, Any]:
        return self.runner.state()

    def tree(self) -> dict[str, Any]:
        return self.runner.tree()

    def perf(self) -> dict[str, Any]:
        return self.runner.perf()

    def frame_png(self) -> bytes:
        return self.runner.frame_png()

    def send(self, kind: str, name: str, value: Any) -> dict[str, Any]:
        return self.runner.send(kind, name, value)

    def sim_info(self) -> dict[str, Any]:
        return self.runner.sim_info()

    def take_effects(self) -> list[dict[str, Any]]:
        return []

    def load_model(self, model: Any) -> None:
        self.model = model
        result = self.runner.reload(reason="live-api")
        if not result.get("ok"):
            raise RuntimeError(
                f"{result.get('code', 'LIVE_RELOAD')}: {result.get('message', 'reload failed')}"
            )

    def reload_model(self, model: Any) -> None:
        self.load_model(model)

    def close(self) -> None:
        self.runner.close()


def transport_factory(
    project: str | Path,
    *,
    markup_path: str | Path | None = None,
    sandbox: str | Path | None = None,
    jobs: int | None = None,
) -> Callable[[Any], LiveSimTransport]:
    """Return ``transport_factory`` for E's ``live_api.start(..., transport_factory=)``."""
    root = project_root(project)

    def factory(model: Any) -> LiveSimTransport:
        runner = LiveRunner(root, markup_path=markup_path, sandbox=sandbox, jobs=jobs)
        runner.start()
        return LiveSimTransport(root, model, runner=runner)

    return factory


def hash_provider(project: str | Path, markup_path: str | Path | None = None) -> Callable[[Path, Any], dict[str, str]]:
    """Return ``hash_provider(project, model)`` for E's LiveSession."""
    root = project_root(project)

    def provider(_project: Path, _model: Any) -> dict[str, str]:
        return compute_hashes(root, markup_path)

    return provider


def live_session_options(
    project: str | Path,
    *,
    markup_path: str | Path | None = None,
    sandbox: str | Path | None = None,
    jobs: int | None = None,
) -> dict[str, Any]:
    """Kwargs accepted by ``live_api.start()`` for the real data-driven sim.

    ``live_api.start`` does not forward ``hash_provider``, so :func:`start_server`
    is the preferred entry point when the real build hash matters.
    """
    return {
        "transport_factory": transport_factory(
            project, markup_path=markup_path, sandbox=sandbox, jobs=jobs
        ),
    }


def start_server(
    project: str | Path,
    *,
    markup_path: str | Path | None = None,
    sandbox: str | Path | None = None,
    jobs: int | None = None,
    host: str = "127.0.0.1",
    port: int = 0,
    allow_remote: bool = False,
    receipt_timeout: int = 30,
    trace_files: list[str | Path] | None = None,
) -> Any:
    """Start E's LIVE-API v1 console backed by the real data-driven sandbox sim.

    Drop-in replacement for ``devpanel.server.serve_live`` that also injects the
    hash provider (spec / ui.bin / sim binary sha256).  Returns E's ``LiveServer``.
    """
    from datetime import timedelta

    from . import live_api  # imported lazily: E owns this module

    if not allow_remote and host not in ("127.0.0.1", "localhost", "::1"):
        raise AIUIError("LIVE_BAD_REQUEST", f"refusing to bind non-loopback host {host!r}",
                        "pass --allow-remote explicitly if you really need LAN access")
    live_api.SESSION_TTL = timedelta(minutes=max(1, int(receipt_timeout)))
    session = live_api.LiveSession(
        project_root(project),
        markup_path=markup_path,
        transport_factory=transport_factory(project, markup_path=markup_path, sandbox=sandbox, jobs=jobs),
        hash_provider=hash_provider(project, markup_path),
        allow_remote=allow_remote,
        trace_files=list(trace_files or []),
    )
    server = live_api.LiveServer(session, host=host, port=port, allow_remote=allow_remote)
    return server.start()


def serve(
    project: str | Path,
    *,
    markup_path: str | Path | None = None,
    sandbox: str | Path | None = None,
    jobs: int | None = None,
    host: str = "127.0.0.1",
    port: int = 8787,
    allow_remote: bool = False,
    receipt_timeout: int = 30,
    trace_files: list[str | Path] | None = None,
    open_browser: bool = False,
) -> int:
    """Blocking console entry point for ``aiui live --sim real`` (G/J wiring)."""
    server = start_server(
        project, markup_path=markup_path, sandbox=sandbox, jobs=jobs, host=host, port=port,
        allow_remote=allow_remote, receipt_timeout=receipt_timeout, trace_files=trace_files,
    )
    session = server.session
    print(f"aiui live: {server.url}/", flush=True)
    print(f"project:   {session.project}")
    print(f"markup:    {session.model.rel_path}")
    print(f"sim:       {type(session.transport).__name__} (data-driven sandbox)")
    if open_browser:
        try:
            import webbrowser

            webbrowser.open(server.url + "/")
        except Exception:  # noqa: BLE001
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
    return 0
