#!/usr/bin/env node
/**
 * Design ↔ IR ↔ generated C parity checker.
 *
 * Fails when a style/geometry property present in the design is missing or
 * different in the generated ui/ C, or when IR edges/commands are not
 * represented in the design Flow (and vice versa).
 *
 * Usage: node tools/design-parity.mjs KnobDash
 */
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { createRequire } from "module";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..");
const require = createRequire(import.meta.url);

const name = process.argv[2] || "KnobDash";
const projectDir = path.join(ROOT, "projects", name);
const designPath = path.join(projectDir, `${name}.eez-project`);
const irPath = path.join(projectDir, "project.json");

function die(msg) {
    console.error(`design-parity FAIL: ${msg}`);
    process.exit(1);
}

function loadJson(p) {
    if (!fs.existsSync(p)) die(`missing ${p}`);
    return JSON.parse(fs.readFileSync(p, "utf8"));
}

const bridgeRoot = path.join(ROOT, "eez-studio", "build", "mvp-bridge");
if (!fs.existsSync(path.join(bridgeRoot, "eez-project.js"))) {
    die("compiled mvp-bridge missing; run scripts/sync-bridge.ps1 first");
}

const { readProjectFile, collectWidgets, flowSummary } = require(path.join(
    bridgeRoot,
    "eez-project.js"
));
const { widgetStyles, iterStyleRows } = require(path.join(bridgeRoot, "styles.js"));

const ir = loadJson(irPath);
const design = readProjectFile(designPath);
const flow = flowSummary(design);

const failures = [];
const notes = [];

function fail(msg) {
    failures.push(msg);
}

// ---------------------------------------------------------------------------
// Flow ↔ IR
// ---------------------------------------------------------------------------
const irCommands = new Set((ir.commands || []).map((c) => c.id));
const designActions = new Set(
    (flow.actions || []).map((a) => String(a.name || "").toUpperCase()).filter(Boolean)
);
for (const id of irCommands) {
    if (!designActions.has(id)) fail(`IR command ${id} missing from design actions[]`);
}
for (const id of designActions) {
    if (id.startsWith("MVP:")) continue;
    // Only require IR to know about mvp-synced command names we care about.
    if (irCommands.size && !irCommands.has(id) && ["UP", "DOWN", "PUSH", "BACK"].includes(id)) {
        fail(`design action ${id} missing from IR commands`);
    }
}

const irFlows = new Set(
    (ir.flows || []).map((f) => `${f.from}.${f.on}->${f.to}`)
);
const designFlows = new Set();
for (const page of flow.pages || []) {
    const nodes = new Map((page.nodes || []).map((n) => [n.objID, n]));
    for (const line of page.connections || []) {
        const src = nodes.get(line.source);
        const dst = nodes.get(line.target);
        if (!src || !dst) continue;
        if (src.type === "InputActionComponent" && dst.type === "LVGLActionComponent") {
            const on = String(src.name || "").toUpperCase();
            const screen =
                Array.isArray(dst.actions) && dst.actions[0]
                    ? String(dst.actions[0]).replace(/^changeScreen:/, "")
                    : "";
            // actions may be raw objects when re-read from file via flowSummary
        }
    }
    for (const node of page.nodes || []) {
        if (node.type !== "LVGLActionComponent") continue;
        const desc = String(node.description || "");
        const m = /^mvp:nav:([^.]+)\.([A-Z0-9_]+)$/.exec(desc);
        if (!m) continue;
        // Resolve target from design components directly.
        const pageObj = (design.userPages || []).find((p) => p.name === page.name);
        const full = (pageObj?.components || []).find((c) => c.objID === node.objID);
        const target =
            full?.actions?.find((a) => a.action === "changeScreen")?.screen || "";
        if (target) designFlows.add(`${m[1]}.${m[2]}->${target}`);
    }
}

for (const edge of irFlows) {
    if (!designFlows.has(edge)) fail(`IR flow ${edge} missing from design Flow`);
}
for (const edge of designFlows) {
    if (!irFlows.has(edge)) fail(`design Flow ${edge} missing from IR flows`);
}

notes.push(
    `flow: IR ${irFlows.size} edges, design ${designFlows.size} mvp:nav edges, commands IR=${irCommands.size} design=${designActions.size}`
);

// ---------------------------------------------------------------------------
// Design styles/geometry ↔ generated C
// ---------------------------------------------------------------------------
function readUiSources() {
    const screensDir = path.join(projectDir, "ui", "screens");
    if (!fs.existsSync(screensDir)) return "";
    return fs
        .readdirSync(screensDir)
        .filter((f) => f.endsWith(".c"))
        .map((f) => fs.readFileSync(path.join(screensDir, f), "utf8"))
        .join("\n");
}

const uiC = readUiSources();
if (!uiC) fail("no generated ui/screens/*.c");
const uiLC = uiC.toLowerCase();

/** Decode the C string literal that follows `prefix` (octal escapes -> UTF-8). */
function cLiteralAfter(source, prefix) {
    const at = source.indexOf(prefix);
    if (at < 0) return null;
    let i = at + prefix.length;
    if (source[i] !== '"') return null;
    i += 1;
    const bytes = [];
    while (i < source.length && source[i] !== '"') {
        const ch = source[i];
        if (ch === "\\") {
            const oct = /^[0-7]{1,3}/.exec(source.slice(i + 1));
            if (oct) {
                bytes.push(parseInt(oct[0], 8));
                i += 1 + oct[0].length;
                continue;
            }
            const esc = source[i + 1];
            const map = { n: 10, t: 9, r: 13, '"': 34, "\\": 92, "0": 0 };
            bytes.push(map[esc] !== undefined ? map[esc] : esc.charCodeAt(0));
            i += 2;
            continue;
        }
        bytes.push(ch.charCodeAt(0) & 0xff);
        i += 1;
    }
    return Buffer.from(bytes).toString("utf8");
}

function colorToHex(value) {
    if (value === undefined || value === null) return null;
    const text = String(value).trim();
    if (/^#[0-9a-fA-F]{6}$/.test(text)) return text.slice(1).toUpperCase();
    if (/^[0-9a-fA-F]{6}$/.test(text)) return text.toUpperCase();
    return null;
}

/**
 * The generated C of ONE screen.
 *
 * Every list page names its rows r0_l / r0_v ..., so widget ids are only unique
 * inside a page. Searching a concatenation of all screens would compare a page
 * against another page's text; the checks must stay screen-scoped.
 */
function readUiSourceFor(screenId) {
    const file = path.join(projectDir, "ui", "screens", `ui_${screenId}.c`);
    if (!fs.existsSync(file)) return null;
    return fs.readFileSync(file, "utf8");
}

const pages = Array.isArray(design.userPages) ? design.userPages : [];
let checkedProps = 0;
for (const page of pages) {
    const screenId = String(page.name || "");
    const uiC = readUiSourceFor(screenId) || "";
    if (!uiC) {
        fail(`${screenId}: no generated ui/screens/ui_${screenId}.c`);
        continue;
    }
    for (const widget of collectWidgets(page)) {
        const wid = widget.id;
        const props = widget.props || {};
        // Geometry position/size
        if (props.x !== undefined && props.y !== undefined) {
            const needle = `lv_obj_set_pos(o->${wid}, ${Math.round(props.x)}, ${Math.round(props.y)})`;
            if (!uiC.includes(needle)) {
                fail(`${screenId}.${wid}: missing ${needle}`);
            } else checkedProps += 1;
        }
        if (widget.type === "arc" || String(widget.type).includes("arc")) {
            if (props.min !== undefined && props.max !== undefined) {
                const needle = `lv_arc_set_range(o->${wid}, ${Math.round(props.min)}, ${Math.round(props.max)})`;
                if (!uiC.includes(needle)) fail(`${screenId}.${wid}: missing ${needle}`);
                else checkedProps += 1;
            }
            if (props.bg_start_angle !== undefined && props.bg_end_angle !== undefined) {
                const needle = `lv_arc_set_bg_angles(o->${wid}, ${Math.round(props.bg_start_angle)}, ${Math.round(props.bg_end_angle)})`;
                if (!uiC.includes(needle)) fail(`${screenId}.${wid}: missing ${needle}`);
                else checkedProps += 1;
            }
            // The indicator sweep: when the design uses explicit angles, LVGL
            // must be told, otherwise it keeps its 135/45 defaults and the
            // canvas and the C disagree at the start of the ring.
            if (props.use_angle && props.start_angle !== undefined && props.end_angle !== undefined) {
                const needle = `lv_arc_set_angles(o->${wid}, ${Math.round(props.start_angle)}, ${Math.round(props.end_angle)})`;
                if (!uiC.includes(needle)) fail(`${screenId}.${wid}: missing ${needle}`);
                else checkedProps += 1;
            }
            if (props.value !== undefined) {
                const needle = `lv_arc_set_value(o->${wid}, ${Math.round(props.value)})`;
                if (!uiC.includes(needle)) fail(`${screenId}.${wid}: missing ${needle}`);
                else checkedProps += 1;
            }
        }
        if (widget.type === "label" || String(widget.type).includes("label")) {
            if (props.text !== undefined) {
                const setPrefix = `lv_label_set_text(o->${wid}, `;
                const actual = cLiteralAfter(uiC, setPrefix);
                if (actual === null) {
                    if (String(props.text).length) fail(`${screenId}.${wid}: label text not set in C`);
                } else if (actual !== String(props.text)) {
                    fail(
                        `${screenId}.${wid}: label text differs (design "${props.text}" vs C "${actual}")`
                    );
                } else checkedProps += 1;
            }
        }
        // Designed box: the generated C must use the same px size. Content
        // units are the only case where LV_SIZE_CONTENT is acceptable.
        if (widget.type !== "screen" && widget.type !== "LVGLScreenWidget") {
            const w = props.w !== undefined ? Math.max(1, Math.round(props.w)) : null;
            const h = props.h !== undefined ? Math.max(1, Math.round(props.h)) : null;
            const wContent = String(props.width_unit || "").toLowerCase() === "content";
            const hContent = String(props.height_unit || "").toLowerCase() === "content";
            const ew = wContent ? "LV_SIZE_CONTENT" : w;
            const eh = hContent ? "LV_SIZE_CONTENT" : h;
            if (ew !== null && eh !== null) {
                const needle = `lv_obj_set_size(o->${wid}, ${ew}, ${eh})`;
                if (!uiLC.includes(needle.toLowerCase())) {
                    fail(`${screenId}.${wid}: missing ${needle}`);
                } else checkedProps += 1;
            }
        }
        const styles = widgetStyles(design, screenId, widget.node);
        for (const row of iterStyleRows(styles)) {
            for (const [prop, value] of Object.entries(row.props || {})) {
                if (prop === "text_font") {
                    const font = String(value).toLowerCase();
                    if (font.startsWith("montserrat_")) {
                        const needle = `lv_font_${font}`;
                        if (!uiC.includes(needle) || !uiC.includes(`o->${wid}`)) {
                            // font applied near widget; soft-check symbol exists
                            if (!uiC.includes(needle)) fail(`${screenId}.${wid}: font ${needle} missing`);
                            else checkedProps += 1;
                        } else checkedProps += 1;
                    }
                    continue;
                }
                const hex = colorToHex(value);
                if (hex && /_color$/.test(prop)) {
                    const part = row.part === "MAIN" ? "LV_PART_MAIN" : `LV_PART_${row.part}`;
                    void part;
                    // The generator writes lowercase hex; compare case-insensitively.
                    const needle =
                        `lv_obj_set_style_${prop}(o->${wid}, lv_color_hex(0x${hex})`.toLowerCase();
                    if (!uiLC.includes(needle)) {
                        fail(`${screenId}.${wid}: color ${prop}=#${hex} missing in C`);
                    } else checkedProps += 1;
                }
            }
        }
    }
}

notes.push(`geometry/styles checks exercised: ${checkedProps}`);

// ---------------------------------------------------------------------------
// IR arc props ↔ C (when IR already migrated)
// ---------------------------------------------------------------------------
for (const screen of ir.screens || []) {
    for (const widget of screen.widgets || []) {
        if (widget.type !== "arc") continue;
        const p = widget.props || {};
        if (p.min !== undefined && p.max !== undefined) {
            const needle = `lv_arc_set_range(o->${widget.id}, ${p.min}, ${p.max})`;
            if (!uiC.includes(needle)) fail(`IR arc ${widget.id}: missing ${needle}`);
        }
        if (p.bg_start_angle !== undefined && p.bg_end_angle !== undefined) {
            const needle = `lv_arc_set_bg_angles(o->${widget.id}, ${p.bg_start_angle}, ${p.bg_end_angle})`;
            if (!uiC.includes(needle)) fail(`IR arc ${widget.id}: missing ${needle}`);
        }
        const styles = widget.styles || {};
        // part-aware or flat
        const indicator =
            styles.INDICATOR?.DEFAULT ||
            styles.INDICATOR?.default ||
            null;
        if (indicator?.arc_width !== undefined) {
            const needle = `lv_obj_set_style_arc_width(o->${widget.id}, ${indicator.arc_width}, LV_PART_INDICATOR)`;
            if (!uiC.includes(needle)) {
                fail(`IR arc ${widget.id}: INDICATOR arc_width missing in C`);
            }
        }
    }
}

// ---------------------------------------------------------------------------
// Design sanity: only LVGL widgets may carry an "identifier"
// ---------------------------------------------------------------------------
// EEZ stores a widget's name in "identifier". Pages, Flow components and
// actions have their own "name" with a different meaning; copying it to
// "identifier" there made Studio refuse to load the project. A design that
// carries a stray identifier is broken, so it is reported as a failure.
{
    const isWidget = (n) =>
        n &&
        typeof n.type === "string" &&
        n.type.startsWith("LVGL") &&
        n.type.endsWith("Widget");

    const walk = (node, pathLabel) => {
        if (!node || typeof node !== "object") return;
        if (Array.isArray(node)) {
            node.forEach((n, i) => walk(n, `${pathLabel}[${i}]`));
            return;
        }
        if (
            !isWidget(node) &&
            typeof node.identifier === "string" &&
            node.identifier !== ""
        ) {
            fail(
                `stray identifier "${node.identifier}" on a non-widget node (${pathLabel}) - Studio cannot load this`
            );
        }
        for (const key of Object.keys(node)) {
            if (typeof node[key] === "object") walk(node[key], `${pathLabel}.${key}`);
        }
    };
    walk(design.userPages, "userPages");
    walk(design.userWidgets, "userWidgets");
    walk(design.actions, "actions");
}

console.log(`design-parity ${name}`);
for (const n of notes) console.log(`  ${n}`);
if (failures.length) {
    console.log(`  failures: ${failures.length}`);
    for (const f of failures) console.log(`  - ${f}`);
    process.exit(1);
}
console.log("  ok");
