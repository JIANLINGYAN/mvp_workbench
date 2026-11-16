const fs = require("fs");
const path = require("path");

function makeEl() {
  const el = {
    style: {}, dataset: {}, classList: { add(){}, remove(){}, toggle(){}, contains(){return false;} },
    children: [], innerHTML: "", textContent: "",
    appendChild(c){ return c; }, removeChild(){}, remove(){}, insertBefore(c){ return c; },
    setAttribute(){}, getAttribute(){ return null; }, removeAttribute(){},
    addEventListener(){}, removeEventListener(){}, focus(){}, blur(){},
    getBoundingClientRect(){ return { left:0, top:0, width:160, height:128 }; },
    querySelector(){ return makeEl(); }, querySelectorAll(){ return []; },
    getContext(){ return { clearRect(){}, fillRect(){}, beginPath(){}, moveTo(){}, lineTo(){}, stroke(){}, arc(){}, fill(){}, }; },
    offsetWidth: 160, offsetHeight: 128, clientWidth: 160, clientHeight: 128,
    value: "", checked: false, disabled: false
  };
  return el;
}

const doc = {
  getElementById(){ return makeEl(); },
  querySelector(){ return makeEl(); },
  querySelectorAll(){ return []; },
  createElement(){ return makeEl(); },
  createElementNS(){ return makeEl(); },
  addEventListener(){}, body: makeEl(), documentElement: makeEl(),
  head: makeEl(), cookie: ""
};
global.document = doc;
global.window = global;
global.navigator = { userAgent: "node" };
global.requestAnimationFrame = (fn) => 0;
global.cancelAnimationFrame = () => {};
global.setInterval = () => 0;
global.clearInterval = () => {};
global.setTimeout = (fn) => 0;
global.clearTimeout = () => {};
global.performance = { now: () => 0 };
global.addEventListener = () => {};
global.matchMedia = () => ({ matches:false, addEventListener(){} });
global.localStorage = { getItem(){ return null; }, setItem(){}, removeItem(){} };

const code = fs.readFileSync(path.join(process.cwd(), "_ref_app.js"), "utf8");
// expose internals
const wrapped = code + "\n;module.exports={PAGES,PAGE_LIST,UI,S,defaultState};";
const mod = { exports: {} };
try {
  new Function("module", "exports", "require", wrapped)(mod, mod.exports, require);
} catch (e) {
  console.error("LOAD ERROR:", e.message);
  process.exit(2);
}
const { PAGES, PAGE_LIST, S } = mod.exports;
const ids = Object.keys(PAGES);
console.log("PAGES:", ids.length, " PAGE_LIST:", PAGE_LIST.length);
console.log("---- registration order ----");
PAGE_LIST.forEach((p, i) => {
  const t = p.title || {};
  console.log(`${String(i+1).padStart(3)}  ${p.id.padEnd(24)} ${typeof t === "string" ? t : (t.super || "") + " / " + (t.sub || "")}`);
});
const hidden = ids.filter(id => !PAGE_LIST.some(p => p.id === id));
console.log("hidden from index:", hidden.join(", ") || "(none)");
fs.writeFileSync("_ref_pages.json", JSON.stringify({
  order: PAGE_LIST.map(p => p.id),
  all: ids,
  hidden
}, null, 2));
