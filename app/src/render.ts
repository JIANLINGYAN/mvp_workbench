import type { Display, Screen, Widget } from "./types";

export interface LayoutBox {
  widget: Widget;
  x: number;
  y: number;
  w: number;
  h: number;
  estimated: boolean;
}

const num = (v: unknown): number | null =>
  typeof v === "number" && Number.isFinite(v) ? v : null;

/** IR-driven wireframe layout: use real geometry when the export supplied it,
 *  otherwise fall back to a deterministic grid so previews are still useful. */
export function computeLayout(screen: Screen, display: Display): LayoutBox[] {
  const boxes: LayoutBox[] = [];
  const cols = Math.max(2, Math.min(5, Math.floor(display.width / 90)));
  const cellW = Math.max(48, display.width / cols - 12);
  const cellH = Math.max(26, Math.min(54, display.height / 9));
  let auto = 0;
  for (const w of screen.widgets) {
    if (w.id === "root") {
      boxes.push({ widget: w, x: 0, y: 0, w: display.width, h: display.height, estimated: false });
      continue;
    }
    const x = num(w.props.x), y = num(w.props.y);
    const ww = num(w.props.w), hh = num(w.props.h);
    if (x !== null && y !== null && ww !== null && hh !== null && ww > 0 && hh > 0) {
      boxes.push({ widget: w, x, y, w: ww, h: hh, estimated: false });
    } else {
      const c = auto % cols, r = Math.floor(auto / cols);
      boxes.push({
        widget: w,
        x: 8 + c * (cellW + 8),
        y: 8 + r * (cellH + 8),
        w: cellW,
        h: cellH,
        estimated: true,
      });
      auto++;
    }
  }
  return boxes;
}

const COLOR_BY_TYPE: Record<string, string> = {
  root: "#131a24",
  label: "#2d5b7a",
  button: "#2f7d63",
  image: "#6a4f8c",
  slider: "#8a6a2f",
  arc: "#8a5a2f",
  bar: "#8a6a2f",
  switch: "#3f6f8f",
  checkbox: "#3f6f8f",
  chart: "#7a3f5f",
  obj: "#3a4a5c",
  unknown: "#46505e",
};

export interface DrawOptions {
  selected?: string | null;
  showGrid?: boolean;
  onSelect?: (id: string) => void;
  readonly?: boolean;
}

export function drawScreen(
  canvas: HTMLCanvasElement,
  screen: Screen,
  display: Display,
  opts: DrawOptions = {},
): void {
  const dpr = Math.min(2, window.devicePixelRatio || 1);
  canvas.width = display.width * dpr;
  canvas.height = display.height * dpr;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, display.width, display.height);

  ctx.fillStyle = "#101720";
  ctx.fillRect(0, 0, display.width, display.height);
  if (opts.showGrid) {
    ctx.strokeStyle = "rgba(255,255,255,0.06)";
    ctx.lineWidth = 1;
    for (let x = 0; x <= display.width; x += 20) {
      ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, display.height); ctx.stroke();
    }
    for (let y = 0; y <= display.height; y += 20) {
      ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(display.width, y); ctx.stroke();
    }
  }

  const boxes = computeLayout(screen, display).filter((b) => b.widget.id !== "root");
  for (const b of boxes) {
    const color = COLOR_BY_TYPE[b.widget.type] ?? COLOR_BY_TYPE.unknown;
    ctx.fillStyle = color;
    ctx.strokeStyle = b.widget.id === opts.selected ? "#ffd166" : "rgba(255,255,255,0.16)";
    ctx.lineWidth = b.widget.id === opts.selected ? 2 : 1;
    roundRect(ctx, b.x, b.y, b.w, b.h, Math.min(6, b.h / 4));
    ctx.fill();
    ctx.stroke();

    const text = String(b.widget.props.text ?? b.widget.id);
    ctx.fillStyle = "rgba(255,255,255,0.92)";
    ctx.font = `${Math.max(8, Math.min(12, b.h / 3))}px system-ui, sans-serif`;
    ctx.textBaseline = "middle";
    ctx.save();
    roundRect(ctx, b.x, b.y, b.w, b.h, 4);
    ctx.clip();
    ctx.fillText(text, b.x + 6, b.y + b.h / 2, b.w - 12);
    ctx.restore();
    if (b.estimated) {
      ctx.fillStyle = "rgba(255,209,102,0.6)";
      ctx.fillRect(b.x + b.w - 4, b.y + 2, 2, 2);
    }
  }
  ctx.strokeStyle = "rgba(125,211,252,0.35)";
  ctx.lineWidth = 2;
  ctx.strokeRect(1, 1, display.width - 2, display.height - 2);
}

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number): void {
  const radius = Math.max(0, Math.min(r, w / 2, h / 2));
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.arcTo(x + w, y, x + w, y + h, radius);
  ctx.arcTo(x + w, y + h, x, y + h, radius);
  ctx.arcTo(x, y + h, x, y, radius);
  ctx.arcTo(x, y, x + w, y, radius);
  ctx.closePath();
}

export function hitTest(
  canvas: HTMLCanvasElement,
  screen: Screen,
  display: Display,
  ev: MouseEvent,
): Widget | null {
  const rect = canvas.getBoundingClientRect();
  const x = ((ev.clientX - rect.left) / rect.width) * display.width;
  const y = ((ev.clientY - rect.top) / rect.height) * display.height;
  const boxes = computeLayout(screen, display).filter((b) => b.widget.id !== "root");
  for (let i = boxes.length - 1; i >= 0; i--) {
    const b = boxes[i];
    if (x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h) return b.widget;
  }
  return null;
}
