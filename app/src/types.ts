export type PropValue = string | number | boolean | null;
export type Props = Record<string, PropValue>;

export interface Widget {
  id: string;
  type: string;
  parent: string;
  label: string;
  props: Props;
  source_props: Props;
  editable: boolean;
}

export interface Screen {
  id: string;
  title: string;
  bootstrap: boolean;
  widgets: Widget[];
}

export interface Command {
  id: string;
  label: string;
  origin: string;
}

export interface Binding {
  screen: string;
  widget: string;
  command: string;
  event: string;
}

export interface Flow {
  from: string;
  on: string;
  to: string;
  policy: "DEL" | "HIDE";
  param: string | null;
  widget: string;
  origin: string;
}

export interface Field {
  name: string;
  ctype: "float" | "int" | "bool" | "string";
  init: PropValue;
  keyed: boolean;
}

export interface IOSpec {
  id: string;
  kind: string;
  label: string;
  bind: Record<string, unknown>;
}

export interface Display {
  width: number;
  height: number;
  color_depth: number;
}

export interface IR {
  ir_version: number;
  project: string;
  source: {
    tool: string;
    path: string;
    imported_at: string;
    lvgl_version: string;
    color_depth: number;
    checksum: string;
  };
  display: Display;
  screens: Screen[];
  commands: Command[];
  bindings: Binding[];
  flows: Flow[];
  fields: Field[];
  inputs: IOSpec[];
  outputs: IOSpec[];
  layout: Record<string, [number, number]>;
  notes: string;
}

export interface ProjectSummary {
  name: string;
  root: string;
  tool: string;
  lvgl_version: string;
  color_depth: number;
  display: string;
  screens: number;
  widgets: number;
  commands: number;
  flows: number;
  fields: number;
  overrides: number;
  generated: boolean;
  legacy_only?: string[];
  hint?: string;
  error?: string;
}

export interface WidgetTypeInfo {
  label: string;
  creates: string | null;
  command_capable: boolean;
  props: string[];
}

export interface WidgetRegistry {
  registry_version: number;
  reference: string;
  types: Record<string, WidgetTypeInfo>;
  class_aliases: Record<string, string>;
}

export interface GenerateResult {
  written: string[];
  kept: string[];
  removed: string[];
}

export interface CommandResult {
  returncode: number;
  stdout_tail: string;
  stderr_tail: string;
}

export interface SimResult extends Partial<CommandResult> {
  started?: boolean;
  pid?: number;
  mode?: string;
}
