#!/usr/bin/env node
/**
 * One-shot KnobDash migration: arc geometry/styles into the design, Flow sync,
 * hint-bar geometry, display-bind preview values.
 */
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";
import { createRequire } from "module";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, "..");
const require = createRequire(import.meta.url);
const bridge = path.join(ROOT, "eez-studio", "build", "mvp-bridge");

const {
    readProjectFile,
    writeProjectFile,
    collectWidgets,
    applyWidgetPropBag
} = require(path.join(bridge, "eez-project.js"));
const { expandPadAll } = require(path.join(bridge, "styles.js"));
const { syncArchitectureToDesign } = require(path.join(bridge, "flow-sync.js"));
const { guid } = require(path.join(bridge, "eez-defaults.js"));

const designPath = path.join(ROOT, "projects", "KnobDash", "KnobDash.eez-project");
const irPath = path.join(ROOT, "projects", "KnobDash", "project.json");
const ir = JSON.parse(fs.readFileSync(irPath, "utf8"));
const data = readProjectFile(designPath);

function findWidget(pageName, id) {
    const page = (data.userPages || []).find((p) => p.name === pageName);
    if (!page) throw new Error(`page ${pageName}`);
    const w = collectWidgets(page).find((x) => x.id === id || x.node?.name === id);
    if (!w) throw new Error(`widget ${pageName}.${id}`);
    return w.node;
}

function setPartStyle(node, part, state, props) {
    if (!node.localStyles || typeof node.localStyles !== "object") {
        node.localStyles = { objID: guid(), definition: {} };
    }
    if (!node.localStyles.definition) node.localStyles.definition = {};
    const def = node.localStyles.definition;
    if (!def[part]) def[part] = {};
    if (!def[part][state]) def[part][state] = {};
    Object.assign(def[part][state], expandPadAll(props));
}

function expandAllPads(node) {
    const def = node?.localStyles?.definition;
    if (!def) return;
    for (const part of Object.keys(def)) {
        for (const state of Object.keys(def[part] || {})) {
            def[part][state] = expandPadAll(def[part][state] || {});
        }
    }
}

// Arc gauge: static geometry that used to live only in app_view_hooks.c
const arc = findWidget("RIDE", "arc_gauge");
applyWidgetPropBag(arc, {
    min: 0,
    max: 140,
    value: 58,
    bg_angles: [150, 30],
    // The indicator must start where the track starts (150 deg). LVGL keeps
    // its own start/end angles for the indicator (default 135/45), and EEZ
    // only applies them when useAngle is on - so turn it on and make both
    // pairs identical. Canvas and C then draw the same 240 deg sweep.
    start_angle: 150,
    end_angle: 30,
    use_angle: true,
    rotation: 0,
    knob: false
});
// applyWidgetPropBag maps design -> IR; the designer's own flag must be set
// directly so the canvas uses the explicit start/end angles too.
arc.useAngle = true;
arc.startAngle = 150;
arc.endAngle = 30;
setPartStyle(arc, "MAIN", "DEFAULT", {
    arc_width: 5,
    arc_color: "#17202b",
    arc_rounded: true,
    bg_opa: "LV_OPA_TRANSP",
    border_width: 0,
    pad_top: 0,
    pad_bottom: 0,
    pad_left: 0,
    pad_right: 0
});
setPartStyle(arc, "INDICATOR", "DEFAULT", {
    arc_width: 5,
    arc_rounded: true,
    arc_color: "#00d4ff"
});
setPartStyle(arc, "KNOB", "DEFAULT", {
    opa: 0,
    bg_opa: "LV_OPA_TRANSP",
    pad_top: 0,
    pad_bottom: 0,
    pad_left: 0,
    pad_right: 0
});

// Hint bars: bake the 14px height that runtime used to patch.
for (const [page, bar, hint] of [
    ["RIDE", "ride_hb", "ride_hint"],
    ["TRIP", "trip_hb", "trip_hint"],
    ["SETTINGS", "settings_hb", "settings_hint"]
]) {
    const hb = findWidget(page, bar);
    applyWidgetPropBag(hb, { y: 106, h: 14 });
    const ht = findWidget(page, hint);
    applyWidgetPropBag(ht, { y: 107, h: 12 });
}

// Expand pad_all everywhere so canvas matches.
for (const page of data.userPages || []) {
    for (const w of collectWidgets(page)) expandAllPads(w.node);
    const screen = (page.components || []).find(
        (c) => c && (c.type === "LVGLScreenWidget" || c.type === "LVGLScreen")
    );
    if (screen) expandAllPads(screen);
}

// (No forced preview frame: the canvas shows the true idle state - 0 km/h, N -
// and the SDL simulator starts from the same state before the animation runs.)

// Every KnobDash widget was placed with an explicit size, so it is a px box.
// The class defaults mark labels/images as "content" - that would make the
// canvas size them to their text and the generated C emit LV_SIZE_CONTENT,
// losing the designed alignment (text_align needs a fixed box).
for (const page of data.userPages || []) {
    for (const w of collectWidgets(page)) {
        const node = w.node;
        if (node.width !== undefined) node.widthUnit = "px";
        if (node.height !== undefined) node.heightUnit = "px";
    }
    const screen = (page.components || []).find(
        (c) => c && (c.type === "LVGLScreenWidget" || c.type === "LVGLScreen")
    );
    if (screen) {
        screen.widthUnit = "px";
        screen.heightUnit = "px";
    }
}

writeProjectFile(designPath, data);

// Dual-write Flow from IR commands/edges + preview texts from field.init
const sync = syncArchitectureToDesign(ir, designPath);
console.log("migrated KnobDash design:", JSON.stringify(sync, null, 2));
