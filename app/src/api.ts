import { invoke } from "@tauri-apps/api/core";
import type {
  CommandResult, Field, GenerateResult, IR, IOSpec, ProjectSummary,
  SimResult, WidgetRegistry,
} from "./types";

interface Envelope<T> {
  ok: boolean;
  data?: T;
  errors?: string[];
}

/** Every interaction with the Python kernel goes through this one function. */
export async function kernel<T>(args: string[], stdin?: string): Promise<T> {
  const raw = await invoke<string>("kernel", { args, stdin: stdin ?? null });
  let env: Envelope<T>;
  try {
    env = JSON.parse(raw) as Envelope<T>;
  } catch {
    throw new Error(`kernel returned invalid JSON:\n${raw.slice(0, 800)}`);
  }
  if (!env.ok) {
    throw new Error((env.errors ?? ["unknown kernel error"]).join("\n"));
  }
  return env.data as T;
}

export interface ImportResult {
  project: ProjectSummary;
  generate: GenerateResult;
}

export interface ExportResult {
  bundle: string;
  manifest: Record<string, unknown>;
}

export interface ValidateResult {
  valid: boolean;
  errors: string[];
}

export const api = {
  list: () => kernel<{ projects: ProjectSummary[]; active: string | null }>(["list"]),
  inspect: (name: string) => kernel<ProjectSummary>(["inspect", name]),
  ir: (name: string) => kernel<IR>(["ir", name]),
  saveIr: (name: string, ir: IR, regenerate = true) =>
    kernel<{ saved: string; generate?: GenerateResult }>(
      ["save-ir", name, "--stdin", ...(regenerate ? ["--generate"] : [])],
      JSON.stringify(ir),
    ),
  generate: (name: string) => kernel<GenerateResult>(["generate", name]),
  validate: (name: string) => kernel<ValidateResult>(["validate", name]),
  check: (name: string) => kernel<ValidateResult>(["check", name]),
  build: (name: string) => kernel<CommandResult>(["build", name]),
  sim: (name: string, mode: "sdl" | "script") =>
    kernel<SimResult>(["sim", name, "--mode", mode]),
  exportBundle: (name: string) => kernel<ExportResult>(["export", name]),
  importProject: (source: string, name: string) =>
    kernel<ImportResult>(["import", source, "--name", name]),
  registry: () => kernel<WidgetRegistry>(["widget-registry"]),
  schema: () => kernel<unknown>(["schema"]),
  info: () => invoke<{ root: string; python: string }>("workspace_info"),
};

export interface AppState {
  projects: ProjectSummary[];
  active: string | null;
  ir: IR | null;
  registry: WidgetRegistry | null;
  tab: TabId;
  screenId: string;
  selectedWidget: string | null;
  dirty: boolean;
}

export type TabId = "projects" | "editor" | "flow" | "preview" | "sim" | "io" | "test";

export const state: AppState = {
  projects: [],
  active: null,
  ir: null,
  registry: null,
  tab: "projects",
  screenId: "",
  selectedWidget: null,
  dirty: false,
};

export function currentScreen(): IR["screens"][number] | null {
  if (!state.ir) return null;
  return state.ir.screens.find((s) => s.id === state.screenId) ?? state.ir.screens[0] ?? null;
}

export function currentWidget(): IR["screens"][number]["widgets"][number] | null {
  const screen = currentScreen();
  if (!screen || !state.selectedWidget) return null;
  return screen.widgets.find((w) => w.id === state.selectedWidget) ?? null;
}

export function markDirty(): void {
  state.dirty = true;
  document.dispatchEvent(new CustomEvent("workbench:dirty"));
}

export function markClean(): void {
  state.dirty = false;
  document.dispatchEvent(new CustomEvent("workbench:dirty"));
}

export function cloneIR(): IR {
  if (!state.ir) throw new Error("no project loaded");
  return JSON.parse(JSON.stringify(state.ir)) as IR;
}

export function coerceProp(raw: string, previous: unknown): string | number | boolean | null {
  if (previous === null) return raw;
  if (typeof previous === "boolean") return raw === "true" || raw === "1";
  if (typeof previous === "number") {
    const n = Number(raw);
    return Number.isFinite(n) ? n : previous as number;
  }
  return raw;
}

export function newField(): Field {
  return { name: "field_" + Math.random().toString(36).slice(2, 7), ctype: "float", init: 0, keyed: false };
}

export function newIOSpec(kind: "input" | "output"): IOSpec {
  return {
    id: (kind === "input" ? "in_" : "out_") + Math.random().toString(36).slice(2, 7),
    kind: kind === "input" ? "button" : "value",
    label: "",
    bind: {},
  };
}
