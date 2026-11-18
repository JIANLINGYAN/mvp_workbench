#!/usr/bin/env node
/**
 * Build a 160x128 "flat" harness out of the Tymphany reference HTML so the
 * project's own pages can be pixel-compared against the web prototype.
 *
 * The prototype draws the LCD at 3x inside a phone/desk mockup. This harness
 * pins the logical screen to the viewport at 1x and lets a query string pick
 * the page/state:
 *
 *   ref-flat.html?page=mainMenu
 *   ref-flat.html?page=startup&focus=0
 *   ref-flat.html?base=inputCH12&popup=popupLock&yes=1
 *
 * Generated file lives next to this script (shots/reference-src).
 */
import fs from "node:fs";
import path from "node:path";

const ROOT = path.resolve(process.argv[1], "..", "..");
const SRC_DIR = path.join(ROOT, "projects/TymphanyPA/shots/reference-src");
const SRC = path.join(SRC_DIR, "ref-original.html");
const OUT = path.join(SRC_DIR, "ref-flat.html");

// --emit <dir> [<spec.json>]  write one self-contained HTML per page state
const argv = process.argv.slice(2);
const emitIdx = argv.indexOf("--emit");
const EMIT = emitIdx >= 0 ? path.resolve(ROOT, argv[emitIdx + 1]) : null;
const SPEC = argv[emitIdx + 2] ? path.resolve(ROOT, argv[emitIdx + 2]) : null;

const html = fs.readFileSync(SRC, "utf8");

const style = `
<style id="flat-harness">
html, body { margin:0 !important; padding:0 !important; background:#202830 !important;
  display:block !important; overflow:hidden !important; width:160px; height:128px; }
.stage { display:block !important; padding:0 !important; gap:0 !important;
  transform:none !important; width:160px !important; height:128px !important; }
.toolbar, .controls, .legend, .page-index { display:none !important; }
.device { display:block !important; padding:0 !important; margin:0 !important;
  background:transparent !important; box-shadow:none !important; border-radius:0 !important; }
.screen-frame { width:160px !important; height:128px !important; border-radius:0 !important; }
.screen { transform:none !important; position:absolute !important; left:0 !important;
  top:0 !important; width:160px !important; height:128px !important; border-radius:0 !important; }
.lcd { background:#202830 !important; }
/* The prototype animates the CSS filter (0.2 s); a screenshot taken during
 * that transition is 20% brighter than the settled LCD and poisons the diff. */
.screen { transition: none !important; }
</style>
`;

const boot = `
<script id="flat-boot">
(function () {
  var baked = window.__FLAT_STATE__ || null;
  var q = baked ? new URLSearchParams(baked.search || "") : new URLSearchParams(location.search);
  var page = q.get("page");
  if (!page) return;
  try {
    if (q.get("focus") != null) UI.focus = Number(q.get("focus")) || 0;
    if (q.get("edit") === "1") UI.editing = true;
    if (q.get("scroll") != null) UI.listScroll = Number(q.get("scroll")) || 0;
    if (q.get("yes") != null) UI.yes = q.get("yes") !== "0";
    var base = q.get("base");
    if (base) enterPage(base);
    enterPage(page);
    if (q.get("focus") != null) { UI.focus = Number(q.get("focus")) || 0; }
    if (q.get("edit") === "1") UI.editing = true;
    var popup = q.get("popup");
    if (popup) openPopup(popup, {});
    render();
    document.documentElement.setAttribute("data-flat-ready", "1");
  } catch (e) {
    document.title = "FLAT-ERROR " + e.message;
  }
})();
</script>
`;

if (!html.includes("</body>")) throw new Error("unexpected source: no </body>");
const base = html.replace("</body>", style + boot + "\n</body>");
fs.writeFileSync(OUT, base, "utf8");

if (EMIT) {
  const specSpec = SPEC || path.join(ROOT, "projects/TymphanyPA/mcp-steps/ref/spec.json");
  const spec = JSON.parse(fs.readFileSync(specSpec, "utf8"));
  fs.mkdirSync(EMIT, { recursive: true });
  const emitted = [];
  for (const page of spec) {
    const id = page.id;
    const isPopup = id.startsWith("popup");
    const search = isPopup ? "" : `page=${encodeURIComponent(id)}`;
    const marker = `<script>window.__FLAT_STATE__ = ${JSON.stringify({ search })};</script>\n<script id="flat-boot">`;
    const outPath = path.join(EMIT, `${id}.html`);
    fs.writeFileSync(outPath, base.replace('<script id="flat-boot">', marker), "utf8");
    emitted.push({ id, out: outPath, popup: isPopup });
  }
  fs.writeFileSync(path.join(EMIT, "index.json"), JSON.stringify(emitted, null, 2), "utf8");
  console.log(JSON.stringify({ emitted: emitted.length, dir: EMIT }, null, 2));
}
console.log(JSON.stringify({ out: OUT, bytes: base.length }, null, 2));