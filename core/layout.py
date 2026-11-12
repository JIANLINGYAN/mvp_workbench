"""Architecture map of the generated C project.

This module is the single, machine-readable description of the generated C
layout. A file's layer directory IS its architecture: the generator and the IO
generator write through this map, and the architecture guard reads it. It powers:

  * ``mvp/ARCHITECTURE.txt`` — written on every ``core.cli generate``
  * ``core.cli layout <project>`` — JSON for tools / MCP / the workbench

Dependency rule (strict, one-way)::

    port -> view -> nav -> presenter -> model -> domain
                   (only view/nav may include lvgl.h / ui.h)
"""

from __future__ import annotations

from typing import Any

from core.ir.model import IRProject

DEPENDENCY_GRAPH = "port -> view -> nav -> presenter -> model -> domain"

#: Generated file -> layer directory inside ``projects/<name>/mvp/``.
#:
#: The physical layout IS the architecture: a file's directory says which
#: layer it belongs to, so the dependency rule can be checked by walking
#: directories instead of matching file names. ``core.generator`` and
#: ``core.io_generator`` write through this map, ``core.arch_check`` reads it.
LAYER_OF: dict[str, str] = {
    # L1 domain: pure types
    "app_cmd.h": "domain",
    "app_cmd.c": "domain",
    # L2 model: state + generated menu behaviour + IO table
    "app_model.h": "model",
    "app_model.c": "model",
    "app_model_hooks.h": "model",
    "menu_behaviour.c": "model",
    "app_model_fields.h": "model",
    "app_io_table.h": "model",
    "app_io_table.c": "model",
    "io_store.h": "model",
    "io_store.c": "model",
    # L3 presenter: pure decision logic
    "app_edges.c": "presenter",
    # L4 view: the only generated files that may touch LVGL
    "app_view_hooks.h": "view",
    "app_nav_table.c": "view",
    "view_bind.c": "view",
    "view_apply.c": "view",
    "view_display.h": "view",
    "view_display.c": "view",
    "view_overrides.h": "view",
    "view_overrides.c": "view",
    "assets.h": "view",
    "io_view.h": "view",
    "io_view.c": "view",
}

#: Directories under ``mvp/`` that hold generated C, in dependency order.
LAYER_DIRS = ("domain", "model", "presenter", "view")

#: Files that stay next to the layer directories (data / public facade).
ROOT_FILES = (
    "ARCHITECTURE.txt",
    "mvp_meta.json",
    "transitions.csv",
    "mvp_app.h",
    "mvp_app.c",
    "mvp_config.h",
)

def layer_of(filename: str) -> str:
    """Layer directory of a generated file ("" when it is not generated)."""
    return LAYER_OF.get(filename, "")


def relpath(filename: str) -> str:
    """Where a generated file lives, relative to ``mvp/`` (forward slashes)."""
    layer = LAYER_OF.get(filename, "")
    return f"{layer}/{filename}" if layer else filename


def managed_files() -> set[str]:
    """Every file name the generator owns (used to drop stale files)."""
    return set(LAYER_OF) | set(ROOT_FILES)

# layer id -> (label, responsibility, generated file names, editable?)
LAYERS: list[tuple[str, str, str, list[str], bool]] = [
    (
        "L0",
        "SOURCE / IR",
        "project.json is the only source of truth; every C file below is regenerated from it",
        ["../project.json", "../io.json", "../ui/project tree"],
        False,
    ),
    (
        "API",
        "PUBLIC FACADE",
        "Board integration surface: mvp_app.h (no lvgl.h) + mvp_config.h checklist. mvp_app.c wraps runtime.",
        ["mvp_app.h", "mvp_app.c", "mvp_config.h"],
        False,
    ),
    (
        "L1",
        "DOMAIN",
        "Pure C enums and value types. No LVGL, no model state, no UI.",
        ["domain/app_cmd.h", "domain/app_cmd.c"],
        False,
    ),
    (
        "L2",
        "MODEL",
        "State container, generic menu behaviour + IO table. Pure C, no widgets, no navigation.",
        [
            "model/app_model.h",
            "model/app_model.c",
            "model/app_model_hooks.h",
            "model/menu_behaviour.c",
            "model/app_model_fields.h",
            "model/app_io_table.h",
            "model/app_io_table.c",
            "model/io_store.h",
            "model/io_store.c",
        ],
        False,
    ),
    (
        "L3",
        "PRESENTER",
        "Command -> model hook -> navigator -> view refresh. Pure C (headless testable).",
        ["presenter/app_edges.c"],
        False,
    ),
    (
        "L4",
        "NAV / VIEW",
        "The only generated files allowed to touch lvgl.h / ui.h and widget objects.",
        [
            "view/app_view_hooks.h",
            "view/app_nav_table.c",
            "view/view_bind.c",
            "view/view_apply.c",
            "view/view_display.h",
            "view/view_display.c",
            "view/view_overrides.h",
            "view/view_overrides.c",
            "view/assets.h",
            "view/io_view.h",
            "view/io_view.c",
        ],
        False,
    ),
    (
        "L5",
        "UI TREE (View)",
        "LVGL page/widget C tree. Generated from IR when no imported tree exists.",
        [
            "../ui/ui.c",
            "../ui/ui.h",
            "../ui/aidogui_objects.h",
            "../ui/screens/ui_*.c",
            "../ui/custom/custom.c",
        ],
        False,
    ),
    (
        "L6",
        "RUNTIME / PORT",
        "Project-agnostic engine: presenter/nav/view/bridge + SDL host.",
        [
            "engine/app/runtime/app_types.c",
            "engine/app/runtime/app_presenter.c",
            "engine/app/runtime/app_nav.c",
            "engine/app/runtime/app_view.c",
            "engine/app/runtime/app_bridge.c",
            "engine/port/sdl/port_sdl.c",
            "engine/host/main_sdl.c",
        ],
        False,
    ),
    (
        "USER",
        "HANDWRITTEN",
        "Never overwritten: the project's own hooks in projects/<name>/user/ and custom/custom.c.",
        ["../user/app_model_hooks.c", "../user/app_view_hooks.c",
         "../ui/custom/custom.c"],
        True,
    ),
    (
        "DATA",
        "CONTRACT / TEST",
        "IR projections consumed by tooling and the scripted simulator.",
        ["transitions.csv", "mvp_meta.json", "../io.json"],
        False,
    ),
]

RENDERERS = {
    "core.generator + core/templates/*.tpl": [
        "domain/app_cmd.*",
        "model/app_model.h",
        "model/menu_behaviour.c",
        "presenter/app_edges.c",
        "view/app_nav_table.c",
        "view/view_bind.c",
        "view/view_apply.c",
        "view/view_display.*",
        "view/view_overrides.*",
        "view/assets.h",
        "mvp_app.h",
        "mvp_app.c",
        "mvp_config.h",
        "transitions.csv",
        "mvp_meta.json",
    ],
    "core.io_generator -> scripts/gen_mvp.py (legacy IO table)": [
        "model/app_io_table.*",
        "model/io_store.*",
        "view/io_view.*",
    ],
    "core.ui_tree_generator (IR -> LVGL C tree)": [
        "../ui/ui.c",
        "../ui/ui.h",
        "../ui/aidogui_objects.h",
        "../ui/screens/*",
        "../ui/CMakeLists.txt",
    ],
}


def describe(ir: IRProject) -> dict[str, Any]:
    """Structured architecture description for tools."""
    return {
        "project": ir.project,
        "dependency_graph": DEPENDENCY_GRAPH,
        "rule": "domain/model/presenter are pure C; only nav/view/port may include lvgl.h or ui.h",
        "screens": ir.screen_ids,
        "bootstrap": ir.bootstrap,
        "commands": ir.command_ids,
        "flows": len(ir.flows),
        "layers": [
            {
                "id": layer_id,
                "name": name,
                "responsibility": responsibility,
                "files": files,
                "editable": editable,
            }
            for layer_id, name, responsibility, files, editable in LAYERS
        ],
        "renderers": RENDERERS,
    }


def render_text(ir: IRProject) -> str:
    """Write a plain-text architecture map next to the generated C files."""
    lines = [
        "/* GENERATED by core.layout from project.json - do not edit */",
        f"MVP C PROJECT: {ir.project}",
        "",
        f"Strict one-way dependency: {DEPENDENCY_GRAPH}",
        "Hard rule: domain / model / presenter are pure C (zero LVGL).",
        "           Only nav / view / port may include lvgl.h or ui.h.",
        "           core.cli check <project> enforces this statically.",
        "",
        f"Screens ({len(ir.screens)}): " + ", ".join(ir.screen_ids),
        f"Bootstrap: {ir.bootstrap}",
        f"Commands ({len(ir.commands)}): " + ", ".join(ir.command_ids),
        f"Navigation flows: {len(ir.flows)}",
        "",
        "LAYOUT",
        "------",
    ]
    for layer_id, name, responsibility, files, editable in LAYERS:
        lines.append(f"  [{layer_id}] {name}" + ("  (USER CODE, never overwritten)" if editable else ""))
        lines.append(f"      {responsibility}")
        lines.append("      files: " + ", ".join(files))
        lines.append("")
    lines += ["RENDERERS", "---------"]
    for renderer, files in RENDERERS.items():
        lines.append(f"  {renderer}")
        lines.append("      " + ", ".join(files))
    lines += [
        "",
        "REGENERATION",
        "------------",
        "  python -m core.cli generate <project>   # IR -> C (all layers above)",
        "  python -m core.cli check <project>      # dependency-direction check",
        "  python -m core.cli build <project>      # CMake + SDL2 simulators",
        "  python -m core.cli layout <project>     # this map as JSON",
        "",
    ]
    return "\n".join(lines)
