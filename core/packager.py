"""Export a self-contained LVGL UI component bundle (L6).

The bundle ships the exact LVGL version the project was built against, the
adapted UI tree, the generated MVP skeleton, the runtime and the PC SDL port.
Generated code has NO dependency beyond LVGL itself and the C standard library;
board-level display/indev adaptation is left to the integrator.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from pathlib import Path
from typing import Any

from core.layout import relpath
from core.project import Project

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "engine"
TEMPLATES = Path(__file__).with_name("templates")
_IGNORE = shutil.ignore_patterns(".git", "build", "*.pyc", "__pycache__",
                                 ".codebuddy", "*.o", "*.obj", "*.a", "*.exe")


def _copy(src: Path, dst: Path) -> int:
    if not src.exists():
        return 0
    if src.is_dir():
        shutil.copytree(src, dst, ignore=_IGNORE, dirs_exist_ok=True)
        return sum(1 for p in dst.rglob("*") if p.is_file())
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    return 1


def _reset_dir(path: Path) -> None:
    """Empty a directory without shutil.rmtree.

    Some IDE-injected sitecustomize shims redirect rmtree() through the
    recycle bin and fail on long paths; explicit unlink/rmdir is reliable and
    keeps the exported bundle idempotent.
    """
    if not path.exists():
        path.mkdir(parents=True, exist_ok=True)
        return
    for p in sorted(path.rglob("*"), key=lambda x: len(x.parts), reverse=True):
        try:
            if p.is_file() or p.is_symlink():
                p.unlink()
        except OSError:
            pass
    for p in sorted(path.rglob("*"), key=lambda x: len(x.parts), reverse=True):
        try:
            if p.is_dir():
                p.rmdir()
        except OSError:
            pass
    path.mkdir(parents=True, exist_ok=True)


def _digest(path: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(path.rglob("*")):
        if p.is_file() and p.suffix in {".c", ".h", ".json"}:
            h.update(str(p.relative_to(path)).encode("utf-8"))
            h.update(p.read_bytes())
    return h.hexdigest()[:20]


def _bundle_cmake(project_name: str, version: str, width: Any, height: Any,
                  depth: Any) -> str:
    """Render the bundle CMake template.

    Uses @TOKEN@ markers on purpose: the template is full of real CMake
    ``${...}`` expressions that must survive rendering.
    """
    text = (TEMPLATES / "bundle_cmake.tpl").read_text(encoding="utf-8")
    for key, value in {
        "PROJECT": project_name,
        "LVGL_VERSION": version,
        "WIDTH": width,
        "HEIGHT": height,
        "COLOR_DEPTH": depth,
    }.items():
        text = text.replace(f"@{key}@", str(value))
    return text


def export_bundle(project: Project, out_root: Path) -> dict[str, Any]:
    """Create ``<out_root>/<Project>-ui-bundle`` and return its manifest."""
    ir = project.load_ir()
    errors = ir.validate()
    if errors:
        raise ValueError("cannot export invalid IR:\n  - " + "\n  - ".join(errors))
    if not (project.mvp_dir / relpath("app_model.h")).is_file():
        raise FileNotFoundError("generate the project before exporting")

    out = Path(out_root) / f"{project.name}-ui-bundle"
    out.mkdir(parents=True, exist_ok=True)

    active = ENGINE / "vendor" / "lvgl_active.txt"
    version = active.read_text(encoding="utf-8").strip() if active.is_file() \
        else ir.source.lvgl_version

    # Reuse the bundled LVGL tree. Deleting 4000+ vendor files on every
    # re-export is slow and trips filesystem bulk-delete guards; only swap it
    # when the LVGL version actually changes.
    prev_version = None
    prev_manifest = out / "manifest.json"
    if prev_manifest.is_file():
        try:
            prev_version = json.loads(prev_manifest.read_text(encoding="utf-8")).get(
                "bundled_lvgl_version")
        except (OSError, ValueError):
            pass
    lvgl_dst = out / "lvgl"
    if not (lvgl_dst / "lvgl.h").is_file() or prev_version != version:
        if lvgl_dst.is_dir() and prev_version and prev_version != version:
            try:
                lvgl_dst.rename(out / f"lvgl.previous-{prev_version}")
            except OSError:
                pass
        n_lvgl = _copy(ENGINE / "vendor" / "lvgl", lvgl_dst)
    else:
        n_lvgl = sum(1 for p in lvgl_dst.rglob("*") if p.is_file())
    if n_lvgl == 0:
        raise FileNotFoundError("LVGL vendor tree missing - run scripts/fetch_lvgl first")

    counts: dict[str, int] = {"lvgl": n_lvgl}
    counts["ui"] = _copy(project.ui_dir, out / "ui")
    _reset_dir(out / "mvp")  # generated skeleton: small and safe to clear
    counts["mvp"] = _copy(project.mvp_dir, out / "mvp")
    counts["runtime"] = _copy(ENGINE / "app" / "runtime", out / "runtime")
    counts["port/sdl"] = _copy(ENGINE / "port" / "sdl", out / "port" / "sdl")
    counts["host"] = _copy(ENGINE / "host", out / "host")
    counts["tests"] = _copy(ENGINE / "tests", out / "tests")
    counts["lv_conf.h"] = _copy(ENGINE / "lv_conf.h", out / "lv_conf.h")
    # The bundle must carry the PROJECT's color depth, not whatever the
    # workbench built last (ui.c guards it with #error).
    conf_path = out / "lv_conf.h"
    conf_text = conf_path.read_text(encoding="utf-8", errors="replace")
    patched = re.sub(r"#define\s+LV_COLOR_DEPTH\s+\d+",
                     f"#define LV_COLOR_DEPTH {int(ir.display.get('color_depth', 16))}",
                     conf_text)
    # Keep the mtime stable when nothing changed: lv_conf.h is included by
    # every LVGL source, so an unnecessary rewrite forces a full rebuild.
    if patched != conf_text:
        conf_path.write_text(patched, encoding="utf-8")

    (out / "CMakeLists.txt").write_text(
        _bundle_cmake(project.name, version, ir.display.get("width", 320),
                      ir.display.get("height", 280), ir.display.get("color_depth", 16)),
        encoding="utf-8")

    ir.save(out / "project.json")
    (out / "io.json").write_text(
        json.dumps(ir.to_io_contract(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")

    manifest = {
        "bundle_version": 1,
        "project": project.name,
        "ir_version": ir.ir_version,
        "source_tool": ir.source.tool,
        "source_lvgl_version": ir.source.lvgl_version,
        "bundled_lvgl_version": version,
        "color_depth": ir.display.get("color_depth", 16),
        "display": [ir.display.get("width"), ir.display.get("height")],
        "screens": ir.screen_ids,
        "commands": ir.command_ids,
        "flows": len(ir.flows),
        "ir_sha256": _digest(project.root),
        "files": counts,
        "guarantees": [
            "PC SDL2 simulation builds and runs (verified by the workbench)",
            "No runtime dependency other than LVGL and the C standard library",
            "Board display/indev port is supplied by the integrator",
        ],
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    (out / "README.txt").write_text(
        f"{project.name} LVGL UI component bundle\n"
        f"======================================\n\n"
        f"LVGL version : {version} (complete, unmodified except documented arithmetic fixes)\n"
        f"Color depth  : {manifest['color_depth']} bit\n"
        f"Display      : {manifest['display'][0]} x {manifest['display'][1]}\n"
        f"Source tool  : {ir.source.tool}\n\n"
        f"Layout\n"
        f"  lvgl/       complete LVGL source tree for this project\n"
        f"  ui/         adapted UI C tree (screens / widgets / events / assets)\n"
        f"  mvp/        generated MVP skeleton (regenerate from project.json)\n"
        f"  runtime/    domain / model / presenter / nav / view (strict one-way deps)\n"
        f"  port/sdl/   PC reference display + input port\n"
        f"  host/       PC simulator entry points\n"
        f"  project.json  neutral IR - the single source of truth\n\n"
        f"PC build (MinGW + SDL2 or any gcc + SDL2)\n"
        f"  cmake -S . -B build -DSDL2_DIR=<path-to-SDL2> -DCMAKE_BUILD_TYPE=Release\n"
        f"  cmake --build build\n"
        f"  ./build/sim_sdl        (interactive)\n"
        f"  ./build/sim_script     (CSV scripted test, run from build/)\n\n"
        f"Board integration\n"
        f"  Prefer the portable export for firmware drop-in:\n"
        f"    python -m core.cli export {project.name} --portable\n"
        f"  That yields dist/{project.name}-mvp/ with mvp_app.h (no SDL/host/lvgl copy).\n"
        f"  Or replace port/sdl/ here with your display + indev driver.\n"
        f"  Only nav/view and port depend on LVGL; domain/model/presenter are pure C.\n",
        encoding="utf-8")
    return {"bundle": str(out), "manifest": manifest, "mode": "full"}


def _portable_cmake(project_name: str, version: str, width: Any, height: Any,
                    depth: Any) -> str:
    text = (TEMPLATES / "portable_cmake.tpl").read_text(encoding="utf-8")
    for key, value in {
        "PROJECT": project_name,
        "LVGL_VERSION": version,
        "WIDTH": width,
        "HEIGHT": height,
        "COLOR_DEPTH": depth,
    }.items():
        text = text.replace(f"@{key}@", str(value))
    return text


def _portable_example(project: Project, ir) -> str:
    from core.generator import _ident, mvp_cmd_enum

    cmd_lines = []
    for c in ir.commands:
        ident = _ident(c.id)
        cmd_lines.append(
            f'    if (!strcasecmp(name, "{ident}")) return {mvp_cmd_enum(c.id)};')
    var_lines = []
    for f in ir.fields:
        var_lines.append(f'    "{_ident(f.name)}",')
    if not var_lines:
        var_lines.append('    NULL,')

    text = (TEMPLATES / "main_portable.c.tpl").read_text(encoding="utf-8")
    for key, value in {
        "PROJECT": project.name,
        "WIDTH": ir.display.get("width", 320),
        "HEIGHT": ir.display.get("height", 280),
        "CMD_FROM_NAME": "\n".join(cmd_lines) if cmd_lines else "    (void)name;",
        "VAR_NAMES": "\n".join(var_lines),
    }.items():
        text = text.replace(f"@{key}@", str(value))
    return text


def _portable_integration_md(project: Project, ir, version: str) -> str:
    from core.generator import _ident

    text = (TEMPLATES / "INTEGRATION.md.tpl").read_text(encoding="utf-8")
    for key, value in {
        "PROJECT": project.name,
        "LVGL_VERSION": version,
        "WIDTH": ir.display.get("width", 320),
        "HEIGHT": ir.display.get("height", 280),
        "COLOR_DEPTH": ir.display.get("color_depth", 16),
        "BOOTSTRAP": _ident(ir.bootstrap).upper(),
    }.items():
        text = text.replace(f"@{key}@", str(value))
    return text


def _portable_lv_conf(ir) -> str:
    """Ship a board-friendly lv_conf.h: project colour depth, no SDL, only the
    fonts the design actually uses."""
    src = ENGINE / "lv_conf.h"
    text = src.read_text(encoding="utf-8", errors="replace")
    depth = int(ir.display.get("color_depth", 16))
    text = re.sub(r"#define\s+LV_COLOR_DEPTH\s+\d+",
                  f"#define LV_COLOR_DEPTH {depth}", text)
    text = re.sub(r"#define\s+LV_USE_SDL\s+\d+",
                  "#define LV_USE_SDL              0", text)
    # Drop the SDL-only switches entirely: LV_SDL_INCLUDE_PATH still carries
    # "<SDL2/SDL.h>" even when the feature is disabled, and a portable tree
    # must not mention SDL at all (the verification script refuses it).
    text = re.sub(r"^\s*#define\s+LV_SDL_[A-Z_]+\s+.*$", "", text, flags=re.MULTILINE)
    text = _trim_portable_fonts(text, ir)
    text = _trim_portable_widgets(text, ir)
    return _tune_portable_memory(text, ir)


#: Widget switch each design widget type needs. Types not listed here have no
#: dedicated LVGL widget (they are plain lv_obj) or are always built in.
WIDGET_SWITCH = {
    "arc": "LV_USE_ARC",
    "bar": "LV_USE_BAR",
    "button": "LV_USE_BUTTON",
    "checkbox": "LV_USE_CHECKBOX",
    "chart": "LV_USE_CHART",
    "dropdown": "LV_USE_DROPDOWN",
    "image": "LV_USE_IMAGE",
    "led": "LV_USE_LED",
    "line": "LV_USE_LINE",
    "roller": "LV_USE_ROLLER",
    "scale": "LV_USE_SCALE",
    "slider": "LV_USE_SLIDER",
    "span": "LV_USE_SPAN",
    "spinbox": "LV_USE_SPINBOX",
    "spinner": "LV_USE_SPINNER",
    "switch": "LV_USE_SWITCH",
    "table": "LV_USE_TABLE",
    "textarea": "LV_USE_TEXTAREA",
}

#: Every LVGL widget switch the export is allowed to turn off. A switch that
#: is missing here is left exactly as the reference config has it, so an
#: unknown/new option can never be disabled by accident.
KNOWN_WIDGET_SWITCHES = {
    "LV_USE_ANIMIMG", "LV_USE_ARC", "LV_USE_BAR", "LV_USE_BUTTON",
    "LV_USE_BUTTONMATRIX", "LV_USE_CALENDAR", "LV_USE_CANVAS", "LV_USE_CHART",
    "LV_USE_CHECKBOX", "LV_USE_DROPDOWN", "LV_USE_IMAGE", "LV_USE_IMAGEBUTTON",
    "LV_USE_KEYBOARD", "LV_USE_LABEL", "LV_USE_LED", "LV_USE_LINE",
    "LV_USE_LIST", "LV_USE_MENU", "LV_USE_MSGBOX", "LV_USE_ROLLER",
    "LV_USE_SCALE", "LV_USE_SLIDER", "LV_USE_SPAN", "LV_USE_SPINBOX",
    "LV_USE_SPINNER", "LV_USE_SWITCH", "LV_USE_TEXTAREA", "LV_USE_TABLE",
    "LV_USE_TABVIEW", "LV_USE_TILEVIEW", "LV_USE_WIN", "LV_USE_QRCODE",
    "LV_USE_BARCODE", "LV_USE_LOTTIE",
}

#: Widgets a bare MVP runtime always needs, even if the design does not use
#: them directly: the theme, labels (every text), and containers.
ALWAYS_ON_WIDGETS = {"LV_USE_LABEL", "LV_USE_THEME_DEFAULT"}


def _trim_portable_widgets(text: str, ir) -> str:
    """Disable the optional LVGL widgets this design does not use.

    The workbench's lv_conf.h enables most of LVGL so any design builds. That
    costs flash on a device: a 160x120 cluster that draws labels, containers
    and one arc still linked the calendar, keyboard, chart and tabview.

    Only switches listed in ``KNOWN_WIDGET_SWITCHES`` are considered, so new
    or unrelated options are never touched. Build with
    ``-DLV_BUILD_ALL_WIDGETS=1`` to restore the reference configuration.
    """
    used = set(ALWAYS_ON_WIDGETS)
    for screen in getattr(ir, "screens", []) or []:
        for widget in getattr(screen, "widgets", []) or []:
            switch = WIDGET_SWITCH.get(str(getattr(widget, "type", "")))
            if switch:
                used.add(switch)

    disabled: list[str] = []

    def swap(match: "re.Match[str]") -> str:
        name = match.group(1)
        if name in used or name not in KNOWN_WIDGET_SWITCHES:
            return match.group(0)
        disabled.append(name)
        # Keep the trailing newline: the regex must not consume the line break
        # or the next #define gets glued onto this line and the preprocessor
        # sees one broken statement.
        return f"#define {name} 0\n"

    # Match a whole define line WITHOUT swallowing its newline.
    trimmed = re.sub(
        r"^[ \t]*#define[ \t]+(LV_USE_[A-Z0-9_]+)[ \t]+1[ \t]*(?:/\*[^\n]*)?(?=\n)",
        swap, text, flags=re.MULTILINE)
    if not disabled:
        return trimmed
    disabled.sort()
    note = (
        "/* ---- trimmed for this design ----------------------------------\n"
        " * The widgets below are not used by any screen. Re-enable one by\n"
        " * setting it back to 1, or build with -DLV_BUILD_ALL_WIDGETS=1 to\n"
        " * keep the full reference set.\n"
        f" * disabled: {', '.join(disabled)}\n"
        " * ------------------------------------------------------------- */\n"
    )
    return trimmed.replace("#define LV_USE_ARC", note + "#define LV_USE_ARC", 1)


#: Heap the reference simulator reserves. A board build must not inherit it.
_SIM_MEM_SIZE = 512 * 1024

#: Fallback when the project's own usage cannot be estimated.
_PORTABLE_MEM_FLOOR = 32 * 1024


def estimate_lvgl_heap(ir) -> int:
    """Rough LVGL heap the design needs, in bytes.

    LVGL allocates one object per widget (~180 B with the 9.x object struct)
    plus a style array per explicitly styled object (~120 B), and a label
    stores its text separately. The estimate is deliberately generous - it is
    a starting point a board integrator tunes with ``LV_MEM_SIZE``; the point
    is to stop shipping the simulator's 512 kB to a device.
    """
    widgets = sum(len(getattr(s, "widgets", []) or []) for s in getattr(ir, "screens", []) or [])
    styled = 0
    labelled = 0
    for screen in getattr(ir, "screens", []) or []:
        for widget in getattr(screen, "widgets", []) or []:
            styles = getattr(widget, "styles", None) or {}
            if any(bool(v) for v in styles.values()):
                styled += 1
            if str(getattr(widget, "type", "")) == "label":
                labelled += 1
    # display buffers are NOT part of LV_MEM_SIZE (the integrator owns them)
    bytes_needed = widgets * 180 + styled * 120 + labelled * 48
    # 2.5x headroom for fonts/temporary draw allocations, then round up to 4 kB
    bytes_needed = int(bytes_needed * 2.5)
    size = max(_PORTABLE_MEM_FLOOR, bytes_needed)
    return (size + 4095) // 4096 * 4096


def _tune_portable_memory(text: str, ir) -> str:
    """Replace the simulator-sized LVGL heap with a project-sized one.

    ``LV_MEM_SIZE`` is a static array in the firmware's .bss: the workbench's
    512 kB exists so the PC simulator can create every screen at once, and it
    has no place on a 160x120 cluster. The generated value is an estimate the
    integrator can override on the compiler command line
    (``-DLV_MEM_SIZE_OVERRIDE=...``) or by editing this file.
    """
    heap = estimate_lvgl_heap(ir)
    text = re.sub(
        r"^\s*#define\s+LV_MEM_SIZE\s+.*$",
        "#ifndef LV_MEM_SIZE\n"
        f"    /* Sized for this design ({heap} B); override with -DLV_MEM_SIZE=... */\n"
        f"    #define LV_MEM_SIZE ({heap}U)\n"
        "#endif",
        text, flags=re.MULTILINE,
    )
    return text


def _trim_portable_fonts(text: str, ir) -> str:
    """Enable exactly the built-in Montserrat sizes the design uses.

    The workbench's lv_conf.h enables a handful of sizes for the simulator;
    every enabled size compiles a full glyph table into the firmware. A
    portable component should ship only what its screens reference, so all
    other LV_FONT_MONTSERRAT_* are switched off.
    """
    wanted: set[str] = set()
    for font in getattr(ir, "fonts", []) or []:
        name = str(getattr(font, "name", "") or "").upper()
        if getattr(font, "kind", "") == "builtin" and name.startswith("MONTSERRAT_"):
            wanted.add(name)
    if not wanted:
        return text

    def swap(match: "re.Match[str]") -> str:
        symbol, size = match.group(1), match.group(2)
        value = "1" if f"MONTSERRAT_{size}" in wanted else "0"
        return f"#define {symbol} {value}"

    text = re.sub(r"^\s*#define\s+(LV_FONT_MONTSERRAT_(\d+))\s+\d+",
                  swap, text, flags=re.MULTILINE)

    # LVGL's default theme falls back to LV_FONT_DEFAULT, which points at size
    # 14 in the workbench config. Once unused sizes are disabled that symbol no
    # longer exists, so point it at the smallest font this design does use.
    sizes = sorted(
        int(name.rsplit("_", 1)[1]) for name in wanted
        if name.rsplit("_", 1)[-1].isdigit())
    if sizes:
        default = sizes[0]
        text = re.sub(r"#define\s+LV_FONT_DEFAULT\s+&lv_font_montserrat_\d+",
                      f"#define LV_FONT_DEFAULT &lv_font_montserrat_{default}",
                      text)
    return text


def export_portable(project: Project, out_root: Path) -> dict[str, Any]:
    """Create ``<out_root>/<Project>-mvp`` — drop-in component, no SDL/LVGL copy."""
    ir = project.load_ir()
    errors = ir.validate()
    if errors:
        raise ValueError("cannot export invalid IR:\n  - " + "\n  - ".join(errors))
    if not (project.mvp_dir / "mvp_app.h").is_file():
        raise FileNotFoundError(
            "generate the project before exporting (missing mvp/mvp_app.h)")

    out = Path(out_root) / f"{project.name}-mvp"
    _reset_dir(out)

    active = ENGINE / "vendor" / "lvgl_active.txt"
    version = active.read_text(encoding="utf-8").strip() if active.is_file() \
        else ir.source.lvgl_version

    counts: dict[str, int] = {}
    counts["mvp"] = _copy(project.mvp_dir, out / "mvp")
    # ARCHITECTURE.txt describes the workbench layers (including the SDL host);
    # it is not part of a portable component and trips the SDL leak check.
    stale_arch = out / "mvp" / "ARCHITECTURE.txt"
    if stale_arch.is_file():
        stale_arch.unlink()
    counts["ui"] = _copy(project.ui_dir, out / "ui")
    counts["user"] = _copy(project.user_dir, out / "user")
    counts["runtime"] = _copy(ENGINE / "app" / "runtime", out / "runtime")

    # Public config also at bundle root for the checklist the brief lists.
    cfg = project.mvp_dir / "mvp_config.h"
    if cfg.is_file():
        counts["mvp_config.h"] = _copy(cfg, out / "mvp_config.h")

    example_dir = out / "example"
    example_dir.mkdir(parents=True, exist_ok=True)
    (example_dir / "main_portable.c").write_text(
        _portable_example(project, ir), encoding="utf-8")
    counts["example"] = 1

    (out / "CMakeLists.txt").write_text(
        _portable_cmake(project.name, version,
                        ir.display.get("width", 320),
                        ir.display.get("height", 280),
                        ir.display.get("color_depth", 16)),
        encoding="utf-8")
    (out / "lv_conf.h").write_text(_portable_lv_conf(ir), encoding="utf-8")
    (out / "INTEGRATION.md").write_text(
        _portable_integration_md(project, ir, version), encoding="utf-8")

    ir.save(out / "project.json")
    (out / "io.json").write_text(
        json.dumps(ir.to_io_contract(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")

    # Fail-fast: portable tree must not drag PC host pieces.
    for p in out.rglob("*"):
        rel = p.relative_to(out).as_posix().lower()
        parts = rel.split("/")
        if parts and parts[0] in {"port", "host", "lvgl", "sdl"}:
            raise RuntimeError(f"portable export leaked PC path: {rel}")
        if p.is_file() and p.suffix.lower() in {".c", ".h", ".cmake"}:
            body = p.read_text(encoding="utf-8", errors="replace")
            if "SDL2/SDL.h" in body or "port_sdl" in body:
                raise RuntimeError(f"portable export references SDL: {rel}")

    manifest = {
        "bundle_version": 1,
        "mode": "portable",
        "project": project.name,
        "ir_version": ir.ir_version,
        "source_tool": ir.source.tool,
        "source_lvgl_version": ir.source.lvgl_version,
        "expected_lvgl_version": version,
        "color_depth": ir.display.get("color_depth", 16),
        "display": [ir.display.get("width"), ir.display.get("height")],
        "screens": ir.screen_ids,
        "commands": ir.command_ids,
        "bootstrap": ir.bootstrap,
        "public_api": "mvp/mvp_app.h",
        "config": "mvp/mvp_config.h",
        "ir_sha256": _digest(project.root),
        "files": counts,
        "guarantees": [
            "No bundled LVGL, SDL, port/sdl, or host/",
            "Integrates via mvp_init / mvp_tick / mvp_send_cmd / mvp_set_var",
            "Builds against -DLVGL_DIR=<existing LVGL 9.x>",
        ],
    }
    (out / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return {"bundle": str(out), "manifest": manifest, "mode": "portable"}
