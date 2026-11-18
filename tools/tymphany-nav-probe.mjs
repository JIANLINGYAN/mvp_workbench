#!/usr/bin/env node
/**
 * Extract every page's *resolved* nav title from the reference prototype.
 *
 * The page records store `title` as a function on several pages (the channel
 * name depends on the selected channel), so the earlier source-scraping probe
 * recorded an empty title for them and those pages lost their nav bar. This
 * runs the prototype's own script against a DOM stub and calls title()/items()
 * in page scope, then writes mcp-steps/ref/nav-titles.json.
 *
 *   node tools/tymphany-nav-probe.mjs
 */
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";

const ROOT = path.resolve(process.argv[1], "..", "..");
const SRC = path.join(ROOT, "projects/TymphanyPA/shots/reference-src/ref-original.html");
const OUT = path.join(ROOT, "projects/TymphanyPA/mcp-steps/ref/nav-titles.json");

const html = fs.readFileSync(SRC, "utf8");
const m = html.match(/<script>([\s\S]*?)<\/script>/);
if (!m) throw new Error("no inline script in the reference");
const code = m[1];

function fakeNode() {
    const node = {
        style: {},
        classList: { add() {}, remove() {}, toggle() {}, contains: () => false },
        dataset: {},
        children: [],
        innerHTML: "",
        textContent: "",
        value: "",
        width: 160,
        height: 128,
        getContext: () => ({
            measureText: (t) => ({ width: String(t).length * 6.2 }),
            font: "",
            fillRect() {}, clearRect() {}, beginPath() {}, arc() {}, fill() {}, stroke() {}, moveTo() {}, lineTo() {}
        }),
        appendChild(child) { node.children.push(child); return child; },
        removeChild() {},
        remove() {},
        setAttribute() {},
        getAttribute: () => null,
        addEventListener() {},
        removeEventListener() {},
        closest: () => null,
        querySelector: () => fakeNode(),
        querySelectorAll: () => [],
        focus() {},
        getBoundingClientRect: () => ({ left: 0, top: 0, width: 160, height: 128 }),
        getRootNode: () => node
    };
    return node;
}

const nodes = new Map();
const document = {
    getElementById: (id) => {
        if (!nodes.has(id)) nodes.set(id, fakeNode());
        return nodes.get(id);
    },
    createElement: () => fakeNode(),
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener() {},
    documentElement: fakeNode(),
    body: fakeNode()
};

const sandbox = {
    document,
    window: { addEventListener() {}, devicePixelRatio: 1, matchMedia: () => ({ matches: false }) },
    location: { search: "", hash: "", href: "file:///ref.html" },
    navigator: { userAgent: "node" },
    localStorage: { getItem: () => null, setItem() {} },
    console,
    setTimeout: (fn) => 0,
    clearTimeout() {},
    setInterval: () => 0,
    clearInterval() {},
    requestAnimationFrame: () => 0,
    cancelAnimationFrame() {},
    URLSearchParams
};
sandbox.globalThis = sandbox;

const probe = `
;globalThis.__PAGES__ = (function () {
    const out = [];
    for (const rec of PAGE_LIST) {
        let title = rec.title;
        try { if (typeof title === "function") title = title.call(rec); } catch (e) { title = null; }
        out.push({
            id: rec.id,
            label: rec.label || rec.id,
            type: rec.type,
            super: (title && title.super) || "",
            sub: (title && title.sub) || "",
            dir: (title && title.dir) || null,
            hints: (function () { try { return rec.hint ? rec.hint() : ""; } catch (e) { return ""; } })(),
            backPage: rec.backPage || ""
        });
    }
    return out;
})();
`;

const context = vm.createContext(sandbox);
try {
    vm.runInContext(code + probe, context, { filename: "ref-original.js", timeout: 20000 });
} catch (error) {
    console.error("probe failed:", error.stack || error.message);
    process.exit(1);
}

const pages = sandbox.__PAGES__;
fs.mkdirSync(path.dirname(OUT), { recursive: true });
fs.writeFileSync(OUT, JSON.stringify(pages, null, 2), "utf8");
const missing = pages.filter((p) => !p.super && !p.sub).map((p) => p.id);
console.log(JSON.stringify({
    pages: pages.length,
    withNav: pages.filter((p) => p.super || p.sub).length,
    navless: missing,
    sample: pages.filter((p) => p.sub).slice(0, 6)
}, null, 2));