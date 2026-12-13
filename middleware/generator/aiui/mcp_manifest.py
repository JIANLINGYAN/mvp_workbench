"""MCP tool definitions for the design/codegen workflow.

The server (P1) is a thin stdio JSON-RPC wrapper that runs these commands.  The
manifest is generated here so tool schemas and CLI flags cannot drift apart.
"""

from __future__ import annotations

COMMON_PROJECT = {
    "type": "object",
    "properties": {"project": {"type": "string", "description": "project root (default: .)"}},
    "required": ["project"],
}


def _tool(name: str, description: str, schema: dict, command: str) -> dict:
    return {"name": name, "description": description, "inputSchema": schema, "command": command}


def manifest() -> dict:
    return {
        "version": 1,
        "server": "aiui",
        "tools": [
            _tool(
                "aiui_import_lvgl_c",
                "Scan IDE-generated LVGL C into a spec draft (source-level).",
                {
                    "type": "object",
                    "properties": {
                        "project": {"type": "string"},
                        "src": {"type": "string"},
                        "apply": {"type": "boolean", "default": False},
                    },
                    "required": ["project", "src"],
                },
                "import lvgl-c --project {project} --src {src} --json",
            ),
            _tool(
                "aiui_import_ref",
                "Ingest images/HTML as design references and evidence.",
                {
                    "type": "object",
                    "properties": {
                        "project": {"type": "string"},
                        "inputs": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["project", "inputs"],
                },
                "import ref --project {project} --json {inputs}",
            ),
            _tool(
                "aiui_import_figma",
                "Fetch a Figma file and produce a spec draft (requires FIGMA_TOKEN).",
                {
                    "type": "object",
                    "properties": {
                        "project": {"type": "string"},
                        "file_key": {"type": "string"},
                    },
                    "required": ["project", "file_key"],
                },
                "import figma --project {project} --file-key {file_key} --json",
            ),
            _tool(
                "aiui_status",
                "Workflow stage, gates, blocking questions and next actions.",
                COMMON_PROJECT,
                "status --json",
            ),
            _tool(
                "aiui_doctor",
                "Check the browser/toolchain and project health.",
                COMMON_PROJECT,
                "doctor --json",
            ),
            _tool(
                "aiui_design_ingest",
                "Inventory images/HTML/LVGL C/notes into design/evidence.json.",
                {
                    "type": "object",
                    "properties": {
                        "project": {"type": "string"},
                        "inputs": {"type": "array", "items": {"type": "string"}},
                    },
                    "required": ["project", "inputs"],
                },
                "design ingest --project {project} --json {inputs}",
            ),
            _tool(
                "aiui_design_build",
                "Validate the prototype spec and build the self-contained prototype.html.",
                COMMON_PROJECT,
                "design build --project {project} --json",
            ),
            _tool(
                "aiui_design_shot",
                "Render exact-size reference screenshots (requires a headless browser).",
                COMMON_PROJECT,
                "design shot --project {project} --json",
            ),
            _tool(
                "aiui_design_preview",
                "Render one screen/state to .aiui/preview.png and return its path.",
                {
                    "type": "object",
                    "properties": {
                        "project": {"type": "string"},
                        "screen": {"type": "string"},
                        "set": {"type": "object"},
                    },
                    "required": ["project", "screen"],
                },
                "design preview --project {project} --screen {screen} --json",
            ),
            _tool(
                "aiui_design_check",
                "Recompute design gates; with render=true also renders shots and runs scenarios.",
                {
                    "type": "object",
                    "properties": {
                        "project": {"type": "string"},
                        "render": {"type": "boolean", "default": False},
                    },
                    "required": ["project"],
                },
                "design check --project {project} --json {render_flag}",
            ),
            _tool(
                "aiui_design_approve",
                "Freeze the prototype. Requires the user's explicit approval words; never call on their behalf.",
                {
                    "type": "object",
                    "properties": {
                        "project": {"type": "string"},
                        "by": {"type": "string"},
                        "confirmation": {"type": "string", "description": "verbatim user approval words"},
                        "user_confirmed": {"type": "boolean"},
                    },
                    "required": ["project", "by", "confirmation", "user_confirmed"],
                },
                "design approve --project {project} --by {by} --confirmation {confirmation} --json",
            ),
            _tool(
                "aiui_design_reopen",
                "Invalidate approval after a design change.",
                {
                    "type": "object",
                    "properties": {"project": {"type": "string"}, "reason": {"type": "string"}},
                    "required": ["project"],
                },
                "design reopen --project {project} --reason {reason} --json",
            ),
            _tool(
                "aiui_gen",
                "Project the approved prototype into contract/IR/panel/scenarios and contract_gen C.",
                {
                    "type": "object",
                    "properties": {
                        "project": {"type": "string"},
                        "check": {"type": "boolean", "default": False},
                    },
                    "required": ["project"],
                },
                "gen --project {project} --json {check_flag}",
            ),
            _tool(
                "aiui_lint",
                "Generated-file drift and architecture layering checks.",
                COMMON_PROJECT,
                "lint --project {project} --json",
            ),
            _tool(
                "aiui_gen_plan",
                "Show the incremental generation plan without writing files.",
                COMMON_PROJECT,
                "gen --project {project} --plan --json",
            ),
            _tool(
                "aiui_acceptance_package",
                "Build the native human review app + human report (requires verify green).",
                COMMON_PROJECT,
                "acceptance package --project {project} --json",
            ),
            _tool(
                "aiui_acceptance_status",
                "Read the human Accept/Reject decision from the acceptance package.",
                COMMON_PROJECT,
                "acceptance status --project {project} --json",
            ),
            _tool(
                "aiui_build",
                "Compile the generated simulator and tests (LVGL 9.5 + SDL2).",
                COMMON_PROJECT,
                "build --project {project} --json",
            ),
            _tool(
                "aiui_test",
                "Run the generated contract/UI/scenario C tests.",
                COMMON_PROJECT,
                "test --project {project} --json",
            ),
            _tool(
                "aiui_verify",
                "Build + test + pixel heatmap + structure F1 + perf/leak gates.",
                {
                    "type": "object",
                    "properties": {
                        "project": {"type": "string"},
                        "strict": {"type": "boolean", "default": False},
                    },
                    "required": ["project"],
                },
                "verify --project {project} --json",
            ),
            _tool(
                "aiui_perf",
                "Read heap counters and frame timing from the simulator.",
                COMMON_PROJECT,
                "perf --project {project} --json",
            ),
            _tool(
                "aiui_size",
                "Host section sizes of the generated simulator.",
                COMMON_PROJECT,
                "size --project {project} --json",
            ),
        ],
    }
