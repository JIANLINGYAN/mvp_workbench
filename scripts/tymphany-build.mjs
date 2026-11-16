/**
 * Tymphany PA example builder: reference spec -> MCP step files.
 *
 * The reference (docs/_tymphany_lcd_source_trimmed.html) is data-driven: its
 * pages are a registry of items/titles/hints. The probes (_ref_spec.js,
 * _ref_nav.js, _ref_back.js) dump that data, and this script turns it into
 * EEZ pages + widgets + the IR architecture (fields, commands, edges, menus).
 *
 * Layout constants come from the reference CSS:
 *   status bar  (0,0,160,16)      - drawn by the view hook (shared HUD)
 *   navbar      y=20 h=14         - nav_super left 8, nav_sub right
 *   list        (4,34,150,90)     - rows 22 px, label x=10, value right
 *   hint strip  y=128 h=12        - the device hint line under the LCD
 * The LCD itself stays 160x128; the display is 160x140 so the hint line has a
 * home (the SDL window has no device chrome of its own).
 */
import * as fs from "fs";
import * as path from "path";

const ROOT = process.cwd();
const NAME = "TymphanyPA";
const OUT = path.join(ROOT, "projects", NAME, "mcp-steps");
const PROJECT = path.join(ROOT, "projects", NAME, `${NAME}.eez-project`);

const spec = JSON.parse(fs.readFileSync(path.join(ROOT, "projects/TymphanyPA/mcp-steps/ref/spec.json"), "utf8"));
const nav = JSON.parse(fs.readFileSync(path.join(ROOT, "projects/TymphanyPA/mcp-steps/ref/nav.json"), "utf8"));
const back = JSON.parse(fs.readFileSync(path.join(ROOT, "projects/TymphanyPA/mcp-steps/ref/back.json"), "utf8"));

const DISPLAY_W = 160;
const DISPLAY_H = 140;      // 128 LCD + 12 hint strip
const SCREEN_H = 128;

const CO = {
    bg: "#202830",
    fg: "#ffffff",
    dim: "#d5d5d5",
    focus: "#ADD1EC",
    disabled: "#585858",
    hint: "#9aa6b6",
    strip: "#16191f"
};

const FONT_ROW = "MONTSERRAT_14";
const FONT_NAV = "MONTSERRAT_12";
const FONT_BIG = "MONTSERRAT_16";
const FONT_HINT = "MONTSERRAT_8";

const isPopup = (id) => id.startsWith("popup");
const screens = spec.filter((p) => !isPopup(p.id));
const POPUPS = spec.filter((p) => isPopup(p.id));

// Command ids must be C-safe.
// add_mvp_command upper-cases the id, so the menu row command and the edge
// must use that same spelling or the edge lookup fails.
const cmdFor = (target) =>
    "GO_" + String(target).replace(/[^A-Za-z0-9]/g, "_").toUpperCase();

function label(page, id, x, y, w, h, text, styles) {
    return {
        tool: "create_widget",
        args: Object.assign(
            {
                path: PROJECT,
                page,
                type: "label",
                id,
                x,
                y,
                w,
                h,
                text,
                styles: Object.assign(
                    { text_font: FONT_ROW, text_color: CO.fg, text_align: "LEFT", pad_all: 0 },
                    styles || {}
                )
            },
            {}
        )
    };
}

function rowWidgets(page, items) {
    const steps = [];
    // Focus frame first so the rows are painted on top of its border.
    if (items.length) {
        steps.push({
            tool: "create_widget",
            args: {
                path: PROJECT,
                page,
                type: "obj",
                id: "frame",
                x: 6,
                y: 36,
                w: 146,
                h: 22,
                styles: {
                    bg_opa: 0,
                    border_width: 2,
                    border_color: CO.focus,
                    radius: 0,
                    pad_all: 0,
                    border_side: "FULL"
                }
            }
        });
    }
    items.forEach((item, i) => {
        const y = 39 + i * 22;
        const disabled = item.disabled;
        steps.push(
            label(page, `r${i}_l`, 10, y, 100, 16, item.left, {
                text_color: disabled ? CO.disabled : CO.fg
            })
        );
        steps.push(
            label(page, `r${i}_v`, 110, y, 40, 16, item.symbol ? "" : item.right, {
                text_align: "RIGHT",
                text_color: disabled ? CO.disabled : CO.fg,
                text_font: item.symbol ? FONT_ROW : FONT_ROW
            })
        );
    });
    return steps;
}

function navWidgets(page, title) {
    const sup = title && title.super ? title.super : "";
    const sub = title && title.sub ? title.sub : "";
    return [
        label(page, "n_sup", 8, 20, 80, 14, sup, { text_font: FONT_NAV }),
        label(page, "n_sub", 74, 20, 78, 14, sub, {
            text_font: FONT_NAV,
            text_align: "RIGHT"
        })
    ];
}

function hintWidget(page, hint) {
    return {
        tool: "create_widget",
        args: {
            path: PROJECT,
            page,
            type: "label",
            id: "hint",
            x: 0,
            y: 128,
            w: 160,
            h: 12,
            text: hint || "",
            styles: {
                text_font: FONT_HINT,
                text_color: CO.hint,
                text_align: "CENTER",
                pad_all: 0,
                bg_color: CO.strip,
                bg_opa: 255
            }
        }
    };
}

function arcPage(page, cfg) {
    contentHeightGuard();
    const steps = [];
    steps.push(
        label(page, "ch_name", 8, 22, 144, 20, cfg.name, {
            text_font: FONT_BIG,
            text_align: "CENTER"
        })
    );
    steps.push({
        tool: "create_widget",
        args: {
            path: PROJECT,
            page,
            type: "arc",
            id: "arc_vol",
            x: 39,
            y: 45,
            w: 81,
            h: 87,
            styles: { arc_width: 6, arc_color: "#2b3a4a", bg_color: CO.bg, pad_all: 0 }
        }
    });
    steps.push(
        label(page, "vol_label", 49, 71, 59, 17, cfg.value, {
            text_font: FONT_BIG,
            text_align: "CENTER"
        })
    );
    return steps;
}

function contentHeightGuard() {
    // keeps the LCD and the hint strip from drifting apart if a page grows
    if (SCREEN_H + 12 !== DISPLAY_H) {
        throw new Error("display height must be " + (SCREEN_H + 12));
    }
}

function pageWidgets(p) {
    const steps = [];
    contentHeightGuard();
    if (p.id === "startup") {
        steps.push(...arcPage(p.id, { name: "Tymphany PA", value: "0 dB" }));
    } else if (p.id === "channelVolume") {
        steps.push(...arcPage(p.id, { name: "Channel 1", value: "0 dB" }));
    } else if (p.id === "lock") {
        steps.push(
            label(p.id, "lock_hint", 3, 40, 154, 60, "To unlock, press 1st and 3rd knobs for 3 seconds.", {
                text_font: FONT_BIG,
                text_align: "CENTER"
            })
        );
    } else if (p.id === "soundcheck") {
        steps.push(
            label(p.id, "sc_title", 8, 20, 144, 16, "SOUNDCHECK Channel 1", { text_font: FONT_NAV }),
            label(p.id, "sc_db", 10, 48, 140, 28, "-18 dB", {
                text_font: FONT_BIG,
                text_align: "CENTER"
            }),
            label(p.id, "sc_sub", 8, 84, 144, 32, "Channel 1   G:0dB", {
                text_font: FONT_NAV,
                text_align: "CENTER"
            })
        );
    } else if (p.id === "soundcheckSum") {
        steps.push(
            label(p.id, "sc_title", 8, 20, 144, 16, "CH1 Summary", { text_font: FONT_NAV })
        );
        ["Gain 0 dB", "DSP level 0 dB", "Phantom power OFF"].forEach((t, i) => {
            steps.push(label(p.id, `sum${i}`, 10, 36 + i * 22, 140, 22, t, { text_font: FONT_ROW }));
        });
    } else if (p.id === "knobSnake") {
        steps.push(
            label(p.id, "snake", 0, 40, 160, 24, "SNAKE", {
                text_font: FONT_BIG,
                text_align: "CENTER"
            }),
            label(p.id, "snake_hud", 0, 100, 160, 14, "SNAKE 0   BEST 0", {
                text_font: FONT_NAV,
                text_align: "CENTER"
            })
        );
    }
    if (p.items.length) {
        steps.push(...rowWidgets(p.id, p.items));
    }
    steps.push(...navWidgets(p.id, p.title));
    steps.push(hintWidget(p.id, p.hint));
    return steps;
}

// ---------------------------------------------------------------- architecture
const ADJUST_TEXT = /^(ON|OFF|ON\/OFF)$/i;

function menuSpec(p) {
    const rows = (nav[p.id] || []).filter((r) => r.i < p.items.length);
    const items = p.items.map((item, i) => {
        const t = rows.find((r) => r.i === i) || {};
        if (t.page) {
            return {
                label: `r${i}_l`,
                value: `r${i}_v`,
                kind: "nav",
                command: cmdFor(t.page),
                __target: t.page
            };
        }
        if (t.popup) {
            // Overlays are opened by the model hook; the menu row itself stays
            // plain so the engine does not try to navigate to a screen.
            return { label: `r${i}_l`, value: `r${i}_v`, kind: "plain", __popup: t.popup };
        }
        if (t.editing || ADJUST_TEXT.test(item.right)) {
            const field = `adj_${p.id}_${i}`;
            if (ADJUST_TEXT.test(item.right)) {
                // ON/OFF rows flip immediately (no adjust session), matching
                // the reference; the menu engine handles that without an
                // adjust field.
                return { label: `r${i}_l`, value: `r${i}_v`, kind: "toggle", field };
            }
            return {
                label: `r${i}_l`,
                value: `r${i}_v`,
                kind: "value",
                field,
                min: 0,
                max: 40,
                step: 1
            };
        }
        return { label: `r${i}_l`, value: `r${i}_v`, kind: "plain" };
    });
    // adjust_field must exist as a Model field: a screen made only of nav rows
    // has nothing to adjust, so the field is not created and must not be named
    // here (the savers reject a menu that references an unknown field).
    const needsAdjust = items.some((it) => it.kind === "toggle" || it.kind === "value");
    return {
        focus_field: `focus_${p.id}`,
        scroll_field: `scroll_${p.id}`,
        ...(needsAdjust ? { adjust_field: `adjust_${p.id}` } : {}),
        frame_widget: "frame",
        row_height: 22,
        visible_rows: 4,
        up_command: "UP",
        down_command: "DOWN",
        push_command: "PUSH",
        // no back_command: the runtime menu consumes it unconditionally and the
        // device's BACK has to stay available for "go back" (the project hook
        // forwards it to NAV_BACK below).
        items
    };
}

function writeBatches() {
    fs.mkdirSync(OUT, { recursive: true });

    // ---- 10: project + IO contract
    const enc = (id, label, x, y) => ({
        id,
        kind: "encoder",
        label,
        events: [
            { id: "cw", command: "UP" },
            { id: "ccw", command: "DOWN" },
            { id: "press", command: "PUSH" }
        ],
        panel: { x, y, w: 46, h: 34 }
    });
    const contract = {
        version: 1,
        id: NAME,
        description: "Tymphany PA / mixer LCD 160x128 - replica of the reference HTML demo",
        panel: { width: 160, height: 140, theme: "dark" },
        inputs: [
            {
                id: "back",
                label: "BACK",
                kind: "key",
                mapsTo: { kind: "cmd", name: "BACK" },
                panel: { x: 6, y: 96, w: 60, h: 26 }
            }
        ],
        outputs: [
            {
                id: "focus",
                label: "FOCUS",
                valueType: "int",
                mapsTo: { kind: "var", name: "focus" },
                panel: { x: 6, y: 6, w: 46, h: 22 }
            },
            {
                id: "popup",
                label: "POPUP",
                valueType: "int",
                mapsTo: { kind: "var", name: "popup" },
                panel: { x: 58, y: 6, w: 46, h: 22 }
            },
            {
                id: "master_db",
                label: "MASTER dB",
                valueType: "int",
                mapsTo: { kind: "var", name: "master_db" },
                panel: { x: 110, y: 6, w: 44, h: 22 }
            }
        ],
        devices: [
            enc("ch1", "CH 1", 6, 36),
            enc("ch2", "CH 2", 58, 36),
            enc("ch3", "CH 3", 110, 36),
            enc("master", "MASTER", 6, 72),
            {
                id: "backbtn",
                kind: "button",
                label: "BACK",
                events: [{ id: "press", command: "BACK" }],
                panel: { x: 58, y: 72, w: 46, h: 34 }
            }
        ],
        demo: { simulation: false }
    };

    fs.writeFileSync(
        path.join(OUT, "steps-10-project.json"),
        JSON.stringify(
            [
                {
                    tool: "create_project",
                    args: {
                        path: PROJECT,
                        width: DISPLAY_W,
                        height: DISPLAY_H,
                        color_depth: 32,
                        page: "startup"
                    }
                },
                {
                    tool: "set_io_contract",
                    args: { path: PROJECT, contract }
                }
            ],
            null,
            1
        )
    );

    // ---- 20..: pages + widgets, batched
    const BATCH = 10;
    const batches = [];
    for (let i = 0; i < screens.length; i += BATCH) {
        batches.push(screens.slice(i, i + BATCH));
    }
    batches.forEach((group, bi) => {
        const steps = [];
        for (const p of group) {
            if (p.id !== "startup") {
                steps.push({
                    tool: "create_page",
                    args: { path: PROJECT, name: p.id, bg_color: CO.bg }
                });
            }
            steps.push(...pageWidgets(p));
        }
        const file = `steps-2${String(bi).padStart(1, "0")}-pages.json`;
        fs.writeFileSync(path.join(OUT, file), JSON.stringify(steps, null, 1));
    });

    // ---- 90: architecture (fields, commands, edges, menus)
    const arch = [];
    const commands = new Set(["UP", "DOWN", "PUSH", "BACK"]);
    const edges = [];
    const fields = [];

    for (const p of screens) {
        const m = menuSpec(p);
        if (p.items.length) {
            fields.push(["focus_" + p.id, "int", 0]);
            fields.push(["scroll_" + p.id, "int", 0]);
            const needsAdjust = m.items.some((it) => it.kind === "toggle" || it.kind === "value");
            if (needsAdjust) {
                fields.push(["adjust_" + p.id, "int", 0]);
                for (const it of m.items) {
                    if (it.kind === "toggle") fields.push([it.field, "bool", 0]);
                    if (it.kind === "value") fields.push([it.field, "int", it.min]);
                }
            }
        }
        for (const it of m.items) {
            if (it.kind === "nav" && it.__target) {
                commands.add(it.command);
                edges.push({ from: p.id, on: it.command, to: it.__target });
            }
        }
        const b = back[p.id];
        if (b && b.startsWith("popup:")) {
            // closed by the model hook; no edge
        } else if (b) {
            // BACK is a device key, not a navigation trigger: the project hook
            // turns it into NAV_BACK once the popup / adjust state allows it.
            commands.add("NAV_BACK");
            edges.push({ from: p.id, on: "NAV_BACK", to: b });
        }
    }
    // arc pages: startup rotates the master volume, ENTER opens the menu
    fields.push(["master_vol", "int", 32]);
    fields.push(["master_db", "int", 0]);
    fields.push(["popup", "int", 0]);
    fields.push(["popup_yes", "int", 1]);
    fields.push(["ch_vol", "int", 32]);
    edges.push({ from: "startup", on: "PUSH", to: "mainMenu" });
    edges.push({ from: "channelVolume", on: "PUSH", to: "startup" });

    for (const [f, ctype, init] of fields) {
        arch.push({ tool: "expose_model_field", args: { path: PROJECT, field: f, ctype, init } });
    }
    for (const c of commands) {
        arch.push({ tool: "add_mvp_command", args: { path: PROJECT, id: c, label: c } });
    }
    const seen = new Set();
    for (const e of edges) {
        const k = `${e.from}.${e.on}`;
        if (seen.has(k)) continue;
        seen.add(k);
        arch.push({
            tool: "add_navigation",
            args: { path: PROJECT, from: e.from, on: e.on, to: e.to }
        });
    }
    for (const p of screens) {
        if (!p.items.length) continue;
        const m = menuSpec(p);
        const clean = Object.assign({}, m, {
            items: m.items.map((it) => {
                const o = Object.assign({}, it);
                delete o.__target;
                delete o.__popup;
                return o;
            })
        });
        arch.push({
            tool: "set_screen_menu",
            args: { path: PROJECT, screen: p.id, menu: clean }
        });
    }
    const wire = [];
    for (const e of edges) {
        const k = `${e.from}.${e.on}`;
        if (!seen.has(k)) continue;
        wire.push({
            tool: "add_navigation",
            args: { path: PROJECT, from: e.from, on: e.on, to: e.to }
        });
    }
    for (const p of screens) {
        if (!p.items.length) continue;
        const m = menuSpec(p);
        const clean = Object.assign({}, m, {
            items: m.items.map((it) => {
                const o = Object.assign({}, it);
                delete o.__target;
                delete o.__popup;
                return o;
            })
        });
        wire.push({
            tool: "set_screen_menu",
            args: { path: PROJECT, screen: p.id, menu: clean }
        });
    }
    fs.writeFileSync(path.join(OUT, "steps-91-wire.json"), JSON.stringify(wire, null, 1));
    const menuOnly = wire.filter((w) => w.tool === "set_screen_menu");
    fs.writeFileSync(path.join(OUT, "steps-92-menus.json"), JSON.stringify(menuOnly, null, 1));
    const backEdges = wire.filter(
        (w) => w.tool === "add_navigation" && w.args.on === "NAV_BACK"
    );
    backEdges.push({
        tool: "add_navigation",
        args: { path: PROJECT, from: "startup", on: "PUSH", to: "mainMenu" }
    });
    backEdges.push({
        tool: "add_navigation",
        args: { path: PROJECT, from: "channelVolume", on: "PUSH", to: "startup" }
    });
    fs.writeFileSync(path.join(OUT, "steps-93-back.json"), JSON.stringify(backEdges, null, 1));





    fs.writeFileSync(path.join(OUT, "steps-90-arch.json"), JSON.stringify(arch, null, 1));

    // ---- report
    const summary = {
        screens: screens.length,
        popups: POPUPS.length,
        pages: spec.length,
        widgetsApprox: screens.reduce((n, p) => n + 2 + 1 + p.items.length * 2 + (p.items.length ? 1 : 0), 0),
        fields: fields.length,
        commands: commands.size,
        edges: Array.from(seen).length,
        menus: screens.filter((p) => p.items.length).length,
        rows: screens.reduce((n, p) => n + p.items.length, 0),
        batches: batches.length
    };
    fs.writeFileSync(path.join(OUT, "_summary.json"), JSON.stringify(summary, null, 1));
    console.log(JSON.stringify(summary, null, 1));
    // popup data for the view hook
    fs.writeFileSync(path.join(OUT, "_popups.json"), JSON.stringify(
        POPUPS.map((p) => ({ id: p.id, title: p.hint || "" })), null, 1));
}

writeBatches();