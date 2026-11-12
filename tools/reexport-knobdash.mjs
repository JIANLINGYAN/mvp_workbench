#!/usr/bin/env node
/**
 * Re-export KnobDash IR from the design file (eezToIr + preserveArchitecture),
 * then generate via the Python kernel.
 *
 * Mirrors eez-studio/packages/mvp-bridge/studio-export.ts without Electron.
 *
 * Usage: node tools/reexport-knobdash.mjs
 * Requires: compiled eez-studio/build/mvp-bridge (run scripts/sync-bridge.ps1 first).
 */
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { createRequire } from "module";
import { spawnSync } from "child_process";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..");
const require = createRequire(import.meta.url);
const bridge = path.join(ROOT, "eez-studio", "build", "mvp-bridge");

function die(msg) {
    console.error(`reexport-knobdash FAIL: ${msg}`);
    process.exit(1);
}

if (!fs.existsSync(path.join(bridge, "ir.js"))) {
    die(`compiled mvp-bridge missing at ${bridge}; run scripts/sync-bridge.ps1 first`);
}

const { readProjectFile } = require(path.join(bridge, "eez-project.js"));
const { normalizeDesignProject } = require(path.join(bridge, "eez-defaults.js"));
const { loadIoContract } = require(path.join(bridge, "io-contract.js"));
const { eezToIr, projectName } = require(path.join(bridge, "ir.js"));
const { workbenchRoot, writeIrProject } = require(path.join(bridge, "kernel.js"));

/**
 * Architecture edits live in the IR and are dual-written into EEZ Flow.
 * Re-exporting from EEZ must not wipe MCP/panel-authored IR that is not
 * (yet) derivable from the design file.
 * Copied from studio-export.ts preserveArchitecture.
 */
function preserveArchitecture(ir) {
    const file = path.join(workbenchRoot(), "projects", ir.project, "project.json");
    if (!fs.existsSync(file)) return;
    try {
        const previous = JSON.parse(fs.readFileSync(file, "utf8"));
        const bindingKeys = new Set(
            (ir.bindings || []).map(
                (b) => `${b.screen}.${b.widget}.${b.event || "CLICKED"}`
            )
        );
        ir.bindings = ir.bindings || [];
        for (const binding of previous.bindings || []) {
            const key = `${binding.screen}.${binding.widget}.${binding.event || "CLICKED"}`;
            if (!bindingKeys.has(key)) {
                ir.bindings.push(binding);
                bindingKeys.add(key);
            }
        }
        ir.flows = ir.flows || [];
        const flowKeys = new Set(
            (ir.flows || []).map((f) => `${f.from}.${f.on}`)
        );
        for (const flow of previous.flows || []) {
            const key = `${flow.from}.${flow.on}`;
            if (!flowKeys.has(key)) {
                ir.flows.push(flow);
                flowKeys.add(key);
            }
        }
        const commandIds = new Set((ir.commands || []).map((c) => c.id));
        for (const command of previous.commands || []) {
            if (!commandIds.has(command.id)) ir.commands.push(command);
        }
        const fieldNames = new Set((ir.fields || []).map((f) => f.name));
        for (const field of previous.fields || []) {
            if (!fieldNames.has(field.name)) ir.fields.push(field);
        }
        ir.displayBinds = ir.displayBinds || [];
        const displayKeys = new Set(
            (ir.displayBinds || []).map((d) => `${d.screen}.${d.widget}.${d.prop}`)
        );
        for (const display of previous.displayBinds || []) {
            const key = `${display.screen}.${display.widget}.${display.prop}`;
            if (!displayKeys.has(key)) {
                ir.displayBinds.push(display);
                displayKeys.add(key);
            }
        }
        for (const screen of ir.screens || []) {
            const old = (previous.screens || []).find((s) => s.id === screen.id);
            if (old && old.menu && !screen.menu) screen.menu = old.menu;
        }
        const inputIds = new Set((ir.inputs || []).map((i) => i.id));
        ir.inputs = ir.inputs || [];
        for (const input of previous.inputs || []) {
            if (!inputIds.has(input.id)) {
                ir.inputs.push(input);
                inputIds.add(input.id);
            }
        }
        const outputIds = new Set((ir.outputs || []).map((o) => o.id));
        ir.outputs = ir.outputs || [];
        for (const output of previous.outputs || []) {
            if (!outputIds.has(output.id)) {
                ir.outputs.push(output);
                outputIds.add(output.id);
            }
        }
        const root = workbenchRoot();
        if (
            typeof ir.source?.path === "string" &&
            ir.source.path.startsWith(root)
        ) {
            ir.source.path = path
                .relative(root, ir.source.path)
                .split(path.sep)
                .join("/");
        }
    } catch {}
}

const designPath = path.join(ROOT, "projects", "KnobDash", "KnobDash.eez-project");
if (!fs.existsSync(designPath)) die(`missing design: ${designPath}`);

const data = normalizeDesignProject(readProjectFile(designPath));
const contract = loadIoContract(designPath);
const name = projectName(designPath, "KnobDash");
const ir = eezToIr(
    designPath,
    data,
    contract?.contract || null,
    name,
    []
);
preserveArchitecture(ir);
const irFile = writeIrProject(ir.project, ir);
console.log(
    JSON.stringify(
        {
            ir: irFile,
            project: ir.project,
            screens: (ir.screens || []).length,
            widgets: (ir.screens || []).reduce(
                (n, s) => n + ((s.widgets && s.widgets.length) || 0),
                0
            ),
            commands: (ir.commands || []).length,
            flows: (ir.flows || []).length,
            flowPolicies: (ir.flows || []).map((f) => ({
                from: f.from,
                on: f.on,
                to: f.to,
                policy: f.policy
            }))
        },
        null,
        2
    )
);

const gen = spawnSync(
    process.env.MVP_PYTHON || "python",
    ["-X", "utf8", "-m", "core.cli", "generate", "KnobDash"],
    { cwd: ROOT, encoding: "utf8", env: { ...process.env, PYTHONIOENCODING: "utf-8", PYTHONUTF8: "1" } }
);
if (gen.stdout) process.stdout.write(gen.stdout);
if (gen.stderr) process.stderr.write(gen.stderr);
if (gen.status !== 0) {
    die(`python -m core.cli generate KnobDash exited ${gen.status}`);
}
console.log("reexport-knobdash ok");
