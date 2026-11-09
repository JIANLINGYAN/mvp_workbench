import { api, markClean, state } from "./api";
import { action } from "./ui";

export async function refreshProjects(): Promise<void> {
  const result = await action("list projects", () => api.list());
  if (!result) return;
  state.projects = result.projects;
  state.active = result.active;
  document.dispatchEvent(new CustomEvent("workbench:projects"));
}

export async function openProject(name: string): Promise<void> {
  const ir = await action(`open ${name}`, () => api.ir(name));
  if (!ir) return;
  state.ir = ir;
  state.active = name;
  state.screenId = (ir.screens.find((s) => s.bootstrap) ?? ir.screens[0])?.id ?? "";
  state.selectedWidget = null;
  markClean();
  document.dispatchEvent(new CustomEvent("workbench:project"));
}

export async function saveAndGenerate(): Promise<void> {
  if (!state.ir || !state.active) return;
  const result = await action("save IR + generate C", () =>
    api.saveIr(state.active as string, state.ir as NonNullable<typeof state.ir>));
  if (!result) return;
  markClean();
  await refreshProjects();
  document.dispatchEvent(new CustomEvent("workbench:project"));
}

export async function importProject(source: string, name: string): Promise<void> {
  const result = await action(`import ${name}`, () => api.importProject(source, name));
  if (!result) return;
  await refreshProjects();
  await openProject(name);
}
