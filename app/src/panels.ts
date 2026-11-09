import {
  api, coerceProp, currentScreen, currentWidget, markDirty, newField,
  newIOSpec, state,
} from "./api";
import { openProject, saveAndGenerate, importProject } from "./actions";
import { action, esc, log, setStatus } from "./ui";
import { drawScreen, hitTest } from "./render";
import type { IR } from "./types";

const NUMERIC = new Set(["x", "y", "w", "h", "radius", "opacity", "value", "min", "max"]);

function options(values: string[], current: string): string {
  return values.map((v) =>
    `<option value="${esc(v)}" ${v === current ? "selected" : ""}>${esc(v)}</option>`).join("");
}

function needIR(host: HTMLElement): boolean {
  if (state.ir && state.active) return true;
  host.innerHTML = `<div class="empty">请先在「项目」页打开或导入一个工程。</div>`;
  return false;
}

function screenIds(): string[] {
  return state.ir?.screens.map((s) => s.id) ?? [];
}

function commandIds(): string[] {
  return state.ir?.commands.map((c) => c.id) ?? [];
}

// ---------------------------------------------------------------- projects --
export function renderProjects(host: HTMLElement): void {
  const cards = state.projects.map((p) => {
    if (p.error || p.legacy_only) {
      return `<div class="card"><div class="card-title">旧式工程</div>
        <div class="hint">${esc((p.legacy_only ?? []).join(", ") || p.name)}</div>
        <div class="hint">${esc(p.hint ?? "使用上方导入框创建自有工程（project.json）")}</div></div>`;
    }
    return `<div class="card ${state.active === p.name ? "active" : ""}">
      <div class="card-title">${esc(p.name)}${state.active === p.name ? '<span class="badge">ACTIVE</span>' : ""}</div>
      <div class="kv">
        <span>来源</span><b>${esc(p.tool)}</b>
        <span>LVGL</span><b>${esc(p.lvgl_version || "-")} / ${esc(p.color_depth)}bit</b>
        <span>显示</span><b>${esc(p.display)}</b>
        <span>屏幕</span><b>${p.screens}</b>
        <span>控件</span><b>${p.widgets}</b>
        <span>事件流</span><b>${p.flows}</b>
        <span>信号字段</span><b>${p.fields}</b>
        <span>微调</span><b>${p.overrides}</b>
      </div>
      <div class="row">
        <button class="primary" data-open="${esc(p.name)}">打开</button>
        <button data-generate="${esc(p.name)}">仅生成</button>
        <span class="hint">${p.generated ? "骨架已生成" : "尚未生成"}</span>
      </div>
    </div>`;
  }).join("");

  host.innerHTML = `
    <h2>项目</h2>
    <p class="lead">转化层产出中立 IR；<code>projects/&lt;name&gt;/project.json</code> 是唯一真源。导入永远创建新项目，不回写设计器。</p>
    <div class="import-bar">
      <input id="imp-src" placeholder="AIDOGUI 导出目录，例如 engine/ui_import/WATCH">
      <input id="imp-name" placeholder="新项目名，例如 WatchV2">
      <button class="primary" id="imp-go">导入并生成</button>
    </div>
    <div class="card-grid">${cards || '<p class="hint">暂无自有工程</p>'}</div>`;

  host.querySelectorAll<HTMLButtonElement>("[data-open]").forEach((b) => {
    b.onclick = () => void openProject(b.dataset.open as string);
  });
  host.querySelectorAll<HTMLButtonElement>("[data-generate]").forEach((b) => {
    b.onclick = () => void action("generate " + b.dataset.generate, () =>
      api.generate(b.dataset.generate as string));
  });
  const go = host.querySelector<HTMLButtonElement>("#imp-go");
  if (go) {
    go.onclick = () => {
      const source = host.querySelector<HTMLInputElement>("#imp-src")?.value.trim() ?? "";
      const name = host.querySelector<HTMLInputElement>("#imp-name")?.value.trim() ?? "";
      if (!source || !name) { setStatus("请填写导出目录和新项目名", "err"); return; }
      void importProject(source, name);
    };
  }
}

// ------------------------------------------------------------------ editor --
export function renderEditor(host: HTMLElement): void {
  if (!needIR(host)) return;
  const ir = state.ir as IR;
  host.innerHTML = `
    <h2>UI 微调编辑器</h2>
    <p class="lead">改动写入 IR 的 <code>props</code>；生成器 diff <code>source_props</code> 产出 <code>ui_overrides.c</code>，原始导出树保持只读。</p>
    <div class="editor-layout">
      <aside class="screen-list">
        ${ir.screens.map((s) => `<button class="screen-item ${s.id === state.screenId ? "active" : ""}" data-screen="${esc(s.id)}">${esc(s.title || s.id)}${s.bootstrap ? " *" : ""}</button>`).join("")}
      </aside>
      <div class="canvas-wrap">
        <div class="toolbar">
          <select id="ed-screen">${options(screenIds(), state.screenId)}</select>
          <span class="hint">${ir.display.width} x ${ir.display.height} · ${ir.display.color_depth}bit</span>
          <span style="flex:1"></span>
          <button class="primary" id="ed-save">保存并生成</button>
        </div>
        <canvas id="ed-canvas"></canvas>
        <div class="hint">点击选中控件，拖拽调整位置；右上角黄点表示该控件缺少导入几何、当前为估算布局。</div>
      </div>
      <aside class="props" id="ed-props"></aside>
    </div>`;

  const canvas = host.querySelector<HTMLCanvasElement>("#ed-canvas") as HTMLCanvasElement;
  const propsHost = host.querySelector<HTMLElement>("#ed-props") as HTMLElement;
  const select = host.querySelector<HTMLSelectElement>("#ed-screen") as HTMLSelectElement;

  function paint(): void {
    const s = currentScreen();
    if (s) drawScreen(canvas, s, ir.display, { selected: state.selectedWidget, showGrid: true });
  }

  function renderProps(): void {
    const w = currentWidget();
    if (!w) { propsHost.innerHTML = `<h3>属性</h3><p class="hint">在画布上点选一个控件。</p>`; return; }
    const allowed = state.registry?.types[w.type]?.props ?? ["x", "y", "w", "h", "text"];
    const keys = Array.from(new Set([...allowed, ...Object.keys(w.props)]));
    const changed = Object.keys(w.props).filter((k) => w.props[k] !== w.source_props[k]);
    propsHost.innerHTML = `<h3>${esc(w.id)}</h3>
      <div class="type">类型 ${esc(w.type)} · 父级 ${esc(w.parent)}</div>
      ${keys.map((k) => `<label>${esc(k)}
        <input data-prop="${esc(k)}" value="${esc(w.props[k] ?? "")}"></label>`).join("")}
      <div class="row"><button id="prop-reset">重置为导入值</button></div>
      <div class="diff">${changed.length ? "已微调: " + esc(changed.join(", ")) : "与导入值一致"}</div>`;
    propsHost.querySelectorAll<HTMLInputElement>("[data-prop]").forEach((inp) => {
      inp.onchange = () => {
        const k = inp.dataset.prop as string;
        const previous = w.props[k] ?? (NUMERIC.has(k) ? 0 : "");
        w.props[k] = coerceProp(inp.value, previous);
        markDirty();
        paint();
        renderProps();
      };
    });
    const reset = propsHost.querySelector<HTMLButtonElement>("#prop-reset");
    if (reset) reset.onclick = () => {
      w.props = { ...w.source_props };
      markDirty(); paint(); renderProps();
    };
  }

  function refresh(): void { paint(); renderProps(); }

  select.onchange = () => {
    state.screenId = select.value;
    state.selectedWidget = null;
    host.querySelectorAll<HTMLElement>("[data-screen]").forEach((b) =>
      b.classList.toggle("active", b.dataset.screen === state.screenId));
    refresh();
  };
  host.querySelectorAll<HTMLButtonElement>("[data-screen]").forEach((b) => {
    b.onclick = () => {
      state.screenId = b.dataset.screen as string;
      select.value = state.screenId;
      state.selectedWidget = null;
      host.querySelectorAll<HTMLElement>("[data-screen]").forEach((x) =>
        x.classList.toggle("active", x === b));
      refresh();
    };
  });
  const save = host.querySelector<HTMLButtonElement>("#ed-save");
  if (save) save.onclick = () => void saveAndGenerate();

  let drag: { id: string; sx: number; sy: number; ox: number; oy: number } | null = null;
  canvas.addEventListener("pointerdown", (ev) => {
    const s = currentScreen();
    if (!s) return;
    const w = hitTest(canvas, s, ir.display, ev);
    if (!w) { state.selectedWidget = null; refresh(); return; }
    state.selectedWidget = w.id;
    drag = {
      id: w.id, sx: ev.clientX, sy: ev.clientY,
      ox: Number(w.props.x ?? 0), oy: Number(w.props.y ?? 0),
    };
    canvas.setPointerCapture(ev.pointerId);
    refresh();
  });
  canvas.addEventListener("pointermove", (ev) => {
    if (!drag) return;
    const s = currentScreen();
    if (!s) return;
    const rect = canvas.getBoundingClientRect();
    const dx = ((ev.clientX - drag.sx) / rect.width) * ir.display.width;
    const dy = ((ev.clientY - drag.sy) / rect.height) * ir.display.height;
    const w = s.widgets.find((x) => x.id === drag?.id);
    if (!w) return;
    w.props.x = Math.round(drag.ox + dx);
    w.props.y = Math.round(drag.oy + dy);
    markDirty();
    paint();
  });
  const endDrag = (ev: PointerEvent): void => {
    if (!drag) return;
    drag = null;
    try { canvas.releasePointerCapture(ev.pointerId); } catch { /* already released */ }
    renderProps();
  };
  canvas.addEventListener("pointerup", endDrag);
  canvas.addEventListener("pointercancel", endDrag);
  refresh();
}

// -------------------------------------------------------------------- flow --
export function renderFlow(host: HTMLElement): void {
  if (!needIR(host)) return;
  const ir = state.ir as IR;
  const rows = ir.flows.map((f, i) => `<tr>
    <td><select data-i="${i}" data-f="from">${options(screenIds(), f.from)}</select></td>
    <td><select data-i="${i}" data-f="on">${options(commandIds(), f.on)}</select></td>
    <td><select data-i="${i}" data-f="to">${options(screenIds(), f.to)}</select></td>
    <td><select data-i="${i}" data-f="policy">${options(["DEL", "HIDE"], f.policy)}</select></td>
    <td><input data-i="${i}" data-f="param" value="${esc(f.param ?? "")}" placeholder="key=value"></td>
    <td><input data-i="${i}" data-f="widget" value="${esc(f.widget)}" placeholder="控件"></td>
    <td><button class="danger" data-del="${i}">删除</button></td>
  </tr>`).join("");
  host.innerHTML = `
    <h2>事件流 / 页面流</h2>
    <p class="lead">command -> model hook -> navigator -> view refresh。策略 DEL 销毁来源页，HIDE 保留底层页。</p>
    <div class="box"><table>
      <thead><tr><th>来源屏</th><th>命令</th><th>目标屏</th><th>卸载策略</th><th>导航参数</th><th>来源控件</th><th></th></tr></thead>
      <tbody>${rows || '<tr><td colspan="7" class="hint">暂无事件流</td></tr>'}</tbody>
    </table></div>
    <div class="row">
      <button id="flow-add">添加事件流</button>
      <button class="primary" id="flow-save">保存并生成</button>
      <span class="hint">${ir.flows.length} 条边 · ${ir.commands.length} 个命令</span>
    </div>`;

  host.onchange = (ev) => {
    const t = ev.target as HTMLInputElement | HTMLSelectElement;
    const i = t.dataset.i, f = t.dataset.f;
    if (i === undefined || !f) return;
    const flow = ir.flows[Number(i)];
    if (!flow) return;
    (flow as unknown as Record<string, unknown>)[f] = t.value || null;
    markDirty();
  };
  host.querySelectorAll<HTMLButtonElement>("[data-del]").forEach((b) => {
    b.onclick = () => { ir.flows.splice(Number(b.dataset.del), 1); markDirty(); renderFlow(host); };
  });
  const add = host.querySelector<HTMLButtonElement>("#flow-add");
  if (add) add.onclick = () => {
    ir.flows.push({
      from: screenIds()[0] ?? "", on: commandIds()[0] ?? "",
      to: screenIds()[0] ?? "", policy: "DEL", param: null,
      widget: "", origin: "user",
    });
    markDirty();
    renderFlow(host);
  };
  const save = host.querySelector<HTMLButtonElement>("#flow-save");
  if (save) save.onclick = () => void saveAndGenerate();
}

// ----------------------------------------------------------------- preview --
export function renderPreview(host: HTMLElement): void {
  if (!needIR(host)) return;
  const ir = state.ir as IR;
  host.innerHTML = `
    <h2>页面预览</h2>
    <p class="lead">由 IR 驱动的线框预览；导出后可用 PC SDL 仿真查看真实 LVGL 渲染。</p>
    <div class="box">
      <div class="row" style="margin-bottom:12px">
        <select id="pv-screen" style="max-width:240px">${options(screenIds(), state.screenId)}</select>
        <label style="margin:0;display:flex;gap:6px;align-items:center"><input id="pv-grid" type="checkbox" checked style="width:auto">网格</label>
        <span class="hint">${ir.display.width} x ${ir.display.height}</span>
      </div>
      <canvas id="pv-canvas"></canvas>
    </div>`;
  const canvas = host.querySelector<HTMLCanvasElement>("#pv-canvas") as HTMLCanvasElement;
  const sel = host.querySelector<HTMLSelectElement>("#pv-screen") as HTMLSelectElement;
  const grid = host.querySelector<HTMLInputElement>("#pv-grid") as HTMLInputElement;
  const paint = (): void => {
    const s = ir.screens.find((x) => x.id === sel.value) ?? ir.screens[0];
    if (s) drawScreen(canvas, s, ir.display, { showGrid: grid.checked });
  };
  sel.onchange = paint;
  grid.onchange = paint;
  paint();
}

// --------------------------------------------------------------------- sim --
export function renderSim(host: HTMLElement): void {
  if (!needIR(host)) return;
  const name = state.active as string;
  host.innerHTML = `
    <h2>PC 仿真与导出</h2>
    <div class="warnbox">Run Sim 是可交互窗口（可点击）；Run Script 是无人值守 CSV 测试窗口，按设计不响应鼠标点击。</div>
    <div class="row" style="margin-bottom:14px">
      <button class="primary" id="sim-build">Build</button>
      <button id="sim-run">Run Sim (可交互)</button>
      <button id="sim-script">Run Script (自动测试)</button>
      <button id="sim-export">导出组件包</button>
      <button id="sim-validate">校验 IR</button>
    </div>
    <div class="grid-2">
      <div class="box"><h3>执行结果</h3><pre class="output" id="sim-out">等待操作...</pre></div>
      <div class="box"><h3>分层</h3>
        <p class="hint">L0 源 → L1 转化层 → L2 IR → L3 架构层 → L4 运行层 → L6 导出包<br><br>
        domain / model / presenter 为纯 C，可在 PC 无 LVGL 编译单测；只有 nav / view / port 依赖 LVGL。</p>
        <p class="hint">导出包内含工程对应的原始 LVGL 版本、UI C 树、MVP 骨架、runtime 与 SDL port，生成代码无额外依赖。</p>
      </div>
    </div>`;
  const out = host.querySelector<HTMLElement>("#sim-out") as HTMLElement;
  const show = (v: unknown): void => { out.textContent = JSON.stringify(v, null, 2); };
  const bind = (id: string, fn: () => Promise<unknown>): void => {
    const b = host.querySelector<HTMLButtonElement>(id);
    if (b) b.onclick = async () => {
      out.textContent = "执行中 ...";
      const r = await action(id.replace("#", ""), fn);
      show(r ?? { error: "see kernel log" });
    };
  };
  bind("#sim-build", () => api.build(name));
  bind("#sim-run", () => api.sim(name, "sdl"));
  bind("#sim-script", () => api.sim(name, "script"));
  bind("#sim-export", () => api.exportBundle(name));
  bind("#sim-validate", () => api.validate(name));
}

// ---------------------------------------------------------------------- io --
export function renderIO(host: HTMLElement): void {
  if (!needIR(host)) return;
  const ir = state.ir as IR;
  const fieldRows = ir.fields.map((f, i) => `<tr>
    <td><input data-fi="${i}" data-fk="name" value="${esc(f.name)}"></td>
    <td><select data-fi="${i}" data-fk="ctype">${options(["float", "int", "bool", "string"], f.ctype)}</select></td>
    <td><input data-fi="${i}" data-fk="init" value="${esc(f.init ?? "")}"></td>
    <td><input type="checkbox" data-fi="${i}" data-fk="keyed" ${f.keyed ? "checked" : ""} style="width:auto"></td>
    <td><button class="danger" data-fdel="${i}">删除</button></td>
  </tr>`).join("");
  host.innerHTML = `
    <h2>IO 契约 / 信号模拟</h2>
    <p class="lead">fields 注入 model 结构体，inputs/outputs 驱动 PC 仿真侧的 IO 面板；由 IR 单向投影为 io.json。</p>
    <div class="box"><h3>信号字段 (fields)</h3>
      <table><thead><tr><th>名称</th><th>类型</th><th>初值</th><th>keyed</th><th></th></tr></thead>
      <tbody>${fieldRows || '<tr><td colspan="5" class="hint">无字段</td></tr>'}</tbody></table>
      <div class="row" style="margin-top:10px"><button id="io-add-field">添加字段</button></div>
    </div>
    <div class="grid-2">
      <div class="box"><h3>输入 (inputs) · JSON</h3>
        <textarea id="io-inputs" rows="9">${esc(JSON.stringify(ir.inputs, null, 2))}</textarea>
        <div class="row" style="margin-top:8px"><button id="io-add-input">添加输入</button></div></div>
      <div class="box"><h3>输出 (outputs) · JSON</h3>
        <textarea id="io-outputs" rows="9">${esc(JSON.stringify(ir.outputs, null, 2))}</textarea>
        <div class="row" style="margin-top:8px"><button id="io-add-output">添加输出</button></div></div>
    </div>
    <div class="row" style="margin-top:14px"><button class="primary" id="io-save">保存并生成</button>
      <button id="io-reload">放弃修改</button></div>`;

  host.onchange = (ev) => {
    const t = ev.target as HTMLInputElement | HTMLSelectElement;
    const i = t.dataset.fi, k = t.dataset.fk;
    if (i === undefined || !k) return;
    const f = ir.fields[Number(i)];
    if (!f) return;
    if (k === "keyed") f.keyed = (t as HTMLInputElement).checked;
    else if (k === "init") f.init = coerceProp(t.value, f.init);
    else (f as unknown as Record<string, unknown>)[k] = t.value;
    markDirty();
  };
  host.querySelectorAll<HTMLButtonElement>("[data-fdel]").forEach((b) => {
    b.onclick = () => { ir.fields.splice(Number(b.dataset.fdel), 1); markDirty(); renderIO(host); };
  });
  const addField = host.querySelector<HTMLButtonElement>("#io-add-field");
  if (addField) addField.onclick = () => { ir.fields.push(newField()); markDirty(); renderIO(host); };
  const addInput = host.querySelector<HTMLButtonElement>("#io-add-input");
  if (addInput) addInput.onclick = () => {
    ir.inputs.push(newIOSpec("input")); markDirty(); renderIO(host);
  };
  const addOutput = host.querySelector<HTMLButtonElement>("#io-add-output");
  if (addOutput) addOutput.onclick = () => {
    ir.outputs.push(newIOSpec("output")); markDirty(); renderIO(host);
  };
  const reload = host.querySelector<HTMLButtonElement>("#io-reload");
  if (reload) reload.onclick = () => void openProject(state.active as string);
  const save = host.querySelector<HTMLButtonElement>("#io-save");
  if (save) save.onclick = () => {
    try {
      const inputs = host.querySelector<HTMLTextAreaElement>("#io-inputs")?.value ?? "[]";
      const outputs = host.querySelector<HTMLTextAreaElement>("#io-outputs")?.value ?? "[]";
      ir.inputs = JSON.parse(inputs);
      ir.outputs = JSON.parse(outputs);
      markDirty();
      void saveAndGenerate();
    } catch (err) {
      setStatus("inputs/outputs JSON 无效: " + String(err), "err");
      log("IO JSON parse failed", String(err));
    }
  };
}

// -------------------------------------------------------------------- test --
export function renderTest(host: HTMLElement): void {
  if (!needIR(host)) return;
  const ir = state.ir as IR;
  host.innerHTML = `
    <h2>校验与测试</h2>
    <p class="lead">Schema + 引用完整性校验、依赖方向静态检查、生成的迁移表（transitions.csv）。</p>
    <div class="row" style="margin-bottom:14px">
      <button class="primary" id="t-validate">校验 IR</button>
      <button id="t-check">架构检查（严格单向）</button>
      <button id="t-generate">重新生成</button>
      <button id="t-build">Build</button>
      <button id="t-script">Run Script</button>
    </div>
    <div class="box"><h3>迁移表 (from, cmd, to, policy)</h3>
      <table><thead><tr><th>来源</th><th>命令</th><th>目标</th><th>策略</th><th>参数</th></tr></thead>
      <tbody>${ir.flows.map((f) => `<tr><td>${esc(f.from)}</td><td>${esc(f.on)}</td><td>${esc(f.to)}</td><td>${esc(f.policy)}</td><td>${esc(f.param ?? "")}</td></tr>`).join("") || '<tr><td colspan="5" class="hint">无事件流</td></tr>'}</tbody></table>
    </div>
    <div class="box"><h3>检查结果</h3><pre class="output" id="t-out">等待操作...</pre></div>`;
  const out = host.querySelector<HTMLElement>("#t-out") as HTMLElement;
  const name = state.active as string;
  const bind = (id: string, fn: () => Promise<unknown>): void => {
    const b = host.querySelector<HTMLButtonElement>(id);
    if (b) b.onclick = async () => {
      out.textContent = "执行中 ...";
      const r = await action(id.replace("#", ""), fn);
      out.textContent = JSON.stringify(r ?? { error: "see kernel log" }, null, 2);
    };
  };
  bind("#t-validate", () => api.validate(name));
  bind("#t-check", () => api.check(name));
  bind("#t-generate", () => api.generate(name));
  bind("#t-build", () => api.build(name));
  bind("#t-script", () => api.sim(name, "script"));
}
