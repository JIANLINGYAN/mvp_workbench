"""MCP tool definitions for the design/codegen workflow.

The server (P1) is a thin stdio JSON-RPC wrapper that runs these commands.  The
manifest is generated here so tool schemas and CLI flags cannot drift apart.

Live tools (``aiui_live_*``) proxy to the running ``aiui live`` HTTP console
(``middleware/docs/LIVE-API.md`` §5); the MCP server never owns a session and is
never allowed to approve.  ``aiui_design_request_approval`` only returns the
console URL where a human types their approval words; this manifest deliberately
has no approve tool (see §6 of the contract).
"""

from __future__ import annotations

COMMON_PROJECT = {
    "type": "object",
    "properties": {"project": {"type": "string", "description": "project root (default: .)"}},
    "required": ["project"],
}

LIVE_URL_PROP = {
    "type": "string",
    "description": "live console URL (default: $AIUI_LIVE_URL or http://127.0.0.1:8787)",
}

COMMON_LIVE = {
    "type": "object",
    "properties": {"url": LIVE_URL_PROP},
}


def _tool(name: str, description: str, schema: dict, command: str | None = None) -> dict:
    tool = {"name": name, "description": description, "inputSchema": schema}
    if command is not None:
        # ``command`` is how the stdio server runs the CLI; live tools use it too,
        # except request_approval which is served directly (returns the URL only).
        tool["command"] = command
    return tool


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
                "aiui_design_request_approval",
                "Return the live console URL where the HUMAN must approve. This tool never "
                "approves and writes no state: start `aiui live`, ask the user to review and "
                "type their approval words in the console, then continue with `aiui gen`. "
                "Never run `aiui design approve` on the user's behalf.",
                COMMON_LIVE,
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
                "aiui_live_status",
                "Status of the running live session: hashes, reload and sim info.",
                COMMON_LIVE,
                "live status --url {url} --json",
            ),
            _tool(
                "aiui_live_send",
                "Send cmd/event/tap/set/state/screen to the live device and return the new state.",
                {
                    "type": "object",
                    "properties": {
                        "kind": {
                            "type": "string",
                            "enum": ["cmd", "event", "tap", "set", "state", "screen"],
                            "default": "cmd",
                        },
                        "name": {"type": "string", "description": "command/event/widget/subject/screen name"},
                        "value": {"description": "scalar value (default 0)"},
                        "url": LIVE_URL_PROP,
                    },
                    "required": ["kind", "name"],
                },
                "live send --url {url} --kind {kind} --name {name} --value {value} --json",
            ),
            _tool(
                "aiui_live_shot",
                "Save a real frame under design/shots and return file/sha256/dimensions.",
                {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "shot name, e.g. home_idle"},
                        "screen": {"type": "string"},
                        "set": {"type": "object", "description": "debug subject overrides"},
                        "url": LIVE_URL_PROP,
                    },
                    "required": ["name"],
                },
                "live shot --url {url} --name {name} {shot_args} --json",
            ),
            _tool(
                "aiui_live_scenario",
                "Run a named scenario, run inline steps, or record the human's live interactions.",
                {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "scenario name to run"},
                        "steps": {"type": "array", "items": {"type": "object"}},
                        "record": {"type": "string", "enum": ["start", "stop"],
                                   "description": "record human interactions instead of running"},
                        "save": {"type": "string", "description": "trace path for record stop"},
                        "url": LIVE_URL_PROP,
                    },
                },
                "live scenario --url {url} {scenario_args} --json",
            ),
            _tool(
                "aiui_live_inspect",
                "Hit-test a control at (x, y); returns node/id/type/rect/props/style/source.",
                {
                    "type": "object",
                    "properties": {
                        "x": {"type": "integer"},
                        "y": {"type": "integer"},
                        "url": LIVE_URL_PROP,
                    },
                    "required": ["x", "y"],
                },
                "live inspect --url {url} --x {x} --y {y} --json",
            ),
            _tool(
                "aiui_live_apply",
                "Apply structured markup edit ops atomically; returns spec hash + reload info.",
                {
                    "type": "object",
                    "properties": {
                        "ops": {"type": "array", "items": {"type": "object"},
                                "description": "set-attr/remove-attr/set-style/add-node/..."},
                        "url": LIVE_URL_PROP,
                    },
                    "required": ["ops"],
                },
                "live apply --url {url} --ops {json:ops} --json",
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
