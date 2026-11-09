const ESC_MAP: Record<string, string> = {
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
};

export function esc(v: unknown): string {
  return String(v ?? "").replace(/[&<>"']/g, (c) => ESC_MAP[c]);
}

export function setStatus(msg: string, kind: "info" | "ok" | "err" = "info"): void {
  const el = document.querySelector<HTMLElement>("#status-text");
  if (el) {
    el.textContent = msg;
    el.dataset.kind = kind;
  }
}

export function log(title: string, text = ""): void {
  const box = document.querySelector<HTMLPreElement>("#log");
  const body = text.length > 6000 ? text.slice(0, 6000) + "\n... (truncated)" : text;
  if (box) {
    box.textContent += `\n=== ${title} ===\n${body || "(no output)"}\n`;
    box.scrollTop = box.scrollHeight;
  }
}

export async function action<T>(label: string, fn: () => Promise<T>): Promise<T | null> {
  setStatus(label + " ...", "info");
  try {
    const result = await fn();
    setStatus(label + " - OK", "ok");
    log(label + " - OK", typeof result === "string" ? result : JSON.stringify(result, null, 2));
    return result;
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    setStatus(`${label} - FAILED: ${msg.split("\n")[0]}`, "err");
    log(label + " - FAILED", msg);
    return null;
  }
}

export function pretty(v: unknown): string {
  return JSON.stringify(v, null, 2) ?? "";
}
