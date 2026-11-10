"""Architecture map of the generated C project.

The generator used to drop ~20 flat files into ``mvp/``, produced by two
different renderers, with no indication of which layer a file belongs to or
whether it is safe to edit. This module is the single, machine-readable
description of that layout. It powers:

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
        "L1",
        "DOMAIN",
        "Pure C enums and value types. No LVGL, no model state, no UI.",
        ["app_cmd.h", "app_cmd.c"],
        False,
    ),
    (
        "L2",
        "MODEL",
        "State container + IO table. Pure C, no widgets, no navigation.",
        [
            "app_model.h",
            "app_model.c",
            "app_model_user.h",
            "app_io_table.h",
            "app_io_table.c",
            "io_store.h",
            "io_store.c",
        ],
        False,
    ),
    (
        "L3",
        "PRESENTER",
        "Command -> model hook -> navigator -> view refresh. Pure C (headless testable).",
        ["app_edges.c"],
        False,
    ),
    (
        "L4",
        "NAV / VIEW",
        "The only generated files allowed to touch lvgl.h / ui.h and widget objects.",
        [
            "app_nav_table.c",
            "view_bind.c",
            "view_apply.c",
            "ui_overrides.h",
            "ui_overrides.c",
            "io_view.h",
            "io_view.c",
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
            "engine/app/runtime/mvp_domain.c",
            "engine/app/runtime/mvp_presenter.c",
            "engine/app/runtime/mvp_nav.c",
            "engine/app/runtime/mvp_view.c",
            "engine/app/runtime/mvp_bridge.c",
            "engine/port/sdl/port_sdl.c",
            "engine/host/main_sdl.c",
        ],
        False,
    ),
    (
        "USER",
        "HANDWRITTEN",
        "Never overwritten: MVP_USER_BEGIN/END blocks and custom/custom.c.",
        ["app_model.c (USER block)", "view_apply.c (USER block)", "../ui/custom/custom.c"],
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
        "app_cmd.*",
        "app_model.h",
        "app_nav_table.c",
        "app_edges.c",
        "view_bind.c",
        "view_apply.c",
        "ui_overrides.*",
        "transitions.csv",
        "mvp_meta.json",
    ],
    "core.io_generator -> scripts/gen_mvp.py (legacy IO table)": [
        "app_io_table.*",
        "io_store.*",
        "io_view.*",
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
