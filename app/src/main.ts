import "./styles.css";
import { api, state } from "./api";
import type { TabId } from "./api";
import { action, log, setStatus } from "./ui";
import { openProject, refreshProjects, saveAndGenerate } from "./actions";
import {
  renderEditor, renderFlow, renderIO, renderPreview, renderProjects,
  renderSim, renderTest,
} from "./panels";

const TABS: { id: TabId; label: string; n: string }[] = [
  { id: "projects", label: "项目", n: "01" },
  { id: "editor", label: "UI 微调", n: "02" },
  { id: "flow", label: "事件流", n: "03" },
  { id: "preview", label: "页面预览", n: "04" },
  { id: "sim", label: "仿真 / 导出", n: "05" },
  { id: "io", label: "IO 契约", n: "06" },
  { id: "test", label: "校验 / 测试", n: "07" },
];

function shell(): void {
  const app = document.getElementById("app");
  if (!app) throw new Error("#app missing");
  app.innerHTML = `
    <header class="topbar">
      <div class="brand">AIDOGUI MVP<small>Architecture-first LVGL workbench</small></div>
      <select id="project-picker" class="project-pill" title="当前工程"></select>
      <span class="dirty-dot" id="dirty" title="未保存的 IR 修改"></span>
      <button id="btn-save">保存并生成</button>
      <button id="btn-check">架构检查</button>
      <button id="btn-export">导出组件包</button>
      <span class="spacer"></span>
      <span class="hint" id="kernel-info">kernel: ...</span>
    </header>
    <div class="main">
      <nav class="sidebar" id="tabs"></nav>
      <div class="workspace">
        <div class="content" id="content"></div>
        <div class="logpane"><header>内核日志 / Kernel output</header><pre id="log"></pre></div>
      </div>
    </div>
    <footer class="statusbar">
      <span id="status-text" data-kind="info">ready</span>
      <span class="spacer"></span>
      <span>IR v1 · 严格单向依赖 · 生成 C 零额外依赖 · PC SDL 已验证</span>
    </footer>`;
}

function renderTabs(): void {
  const el = document.getElementById("tabs");
  if (!el) return;
  el.innerHTML = TABS.map((t) =>
    `<button class="tab ${t.id === state.tab ? "active" : ""}" data-tab="${t.id}">${t.label}<span class="n">${t.n}</span></button>`,
  ).join("") + `<div class="arch-note">Source → Adapter → IR → Templates → C<br><br>Model / Presenter 纯 C<br>nav / view / port 才依赖 LVGL</div>`;
  el.querySelectorAll<HTMLButtonElement>("[data-tab]").forEach((b) => {
    b.onclick = () => {
      state.tab = b.dataset.tab as TabId;
      renderTabs();
      renderTab();
    };
  });
}

function updateChrome(): void {
  const picker = document.getElementById("project-picker") as HTMLSelectElement | null;
  if (picker) {
    const owned = state.projects.filter((p) => !p.legacy_only && !p.error);
    picker.innerHTML = `<option value="">(未选择工程)</option>` + owned.map((p) =>
      `<option value="${p.name}" ${p.name === state.active ? "selected" : ""}>${p.name}</option>`).join("");
    picker.onchange = () => { if (picker.value) void openProject(picker.value); };
  }
  const dot = document.getElementById("dirty");
  if (dot) dot.classList.toggle("on", state.dirty);
  const save = document.getElementById("btn-save") as HTMLButtonElement | null;
  if (save) save.disabled = !state.dirty || !state.active;
  for (const id of ["btn-check", "btn-export"]) {
    const b = document.getElementById(id) as HTMLButtonElement | null;
    if (b) b.disabled = !state.active;
  }
}

function renderTab(): void {
  const host = document.getElementById("content");
  if (!host) return;
  switch (state.tab) {
    case "projects": renderProjects(host); break;
    case "editor": renderEditor(host); break;
    case "flow": renderFlow(host); break;
    case "preview": renderPreview(host); break;
    case "sim": renderSim(host); break;
    case "io": renderIO(host); break;
    case "test": renderTest(host); break;
  }
}

function wireTopbar(): void {
  const save = document.getElementById("btn-save");
  if (save) save.onclick = () => void saveAndGenerate();
  const check = document.getElementById("btn-check");
  if (check) check.onclick = () => void (async () => {
    if (!state.active) return;
    await action("architecture check", () => api.check(state.active as string));
  })();
  const exp = document.getElementById("btn-export");
  if (exp) exp.onclick = () => void (async () => {
    if (!state.active) return;
    await action("export bundle", () => api.exportBundle(state.active as string));
  })();
}

async function boot(): Promise<void> {
  shell();
  renderTabs();
  updateChrome();
  wireTopbar();

  document.addEventListener("workbench:dirty", updateChrome);
  document.addEventListener("workbench:projects", () => { updateChrome(); renderTab(); });
  document.addEventListener("workbench:project", () => { updateChrome(); renderTab(); });

  try {
    const info = await api.info();
    const el = document.getElementById("kernel-info");
    if (el) el.textContent = `${info.root} · ${info.python}`;
  } catch (err) {
    log("workspace_info", String(err));
  }

  setStatus("loading kernel ...", "info");
  await refreshProjects();
  const registry = await action("widget registry", () => api.registry());
  state.registry = registry;
  const activeOwned = state.projects.find((p) => p.name === state.active && !p.legacy_only);
  if (activeOwned) await openProject(activeOwned.name);
  renderTab();
  setStatus("ready", "ok");
}

void boot();
