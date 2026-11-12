#!/usr/bin/env node
/**
 * Emits the MCP step list that builds the 160x120 "knob dashboard" design.
 *
 * Geometry is derived from the reference HTML (160x120 screen:
 * 11 px status bar + 97 px main + 12 px hint bar) so the design file stays
 * readable and every number has one home.
 */
import fs from 'node:fs';
import path from 'node:path';

const ROOT = path.resolve(process.argv[1], '..', '..');
const PROJECT = path.join(ROOT, 'projects', 'KnobDash', 'KnobDash.eez-project');

const C = {
  screen: '#05080c',
  bar: '#0a0f16',
  barLine: '#161d27',
  dim: '#7d8b9c',
  dimmer: '#4a5868',
  hint: '#465465',
  track: '#17202b',
  tick: '#2b3745',
  tickMajor: '#46586c',
  white: '#ffffff',
  cyan: '#00d4ff',
  unit: '#5a6a7e',
  tile: '#080c12',
  tileLine: '#1a222d',
  value: '#e6edf5',
  label: '#8a97a8',
};

const steps = [];
const widget = (page, type, id, x, y, w, h, extra = {}) => {
  steps.push({
    tool: 'create_widget',
    args: { path: PROJECT, page, type, id, x, y, w, h, ...extra },
  });
};

/* ---------- project + pages ---------- */
steps.push({
  tool: 'create_project',
  args: {
    path: PROJECT,
    width: 160,
    height: 120,
    page: 'RIDE',
    bg_color: C.screen,
    description: '160x120 knob-only vehicle cluster (replica of the reference HTML demo)',
  },
});
steps.push({ tool: 'create_page', args: { path: PROJECT, name: 'TRIP', bg_color: C.screen } });
steps.push({ tool: 'create_page', args: { path: PROJECT, name: 'SETTINGS', bg_color: C.screen } });

/* ---------- chrome shared by every page ---------- */
const chrome = (page, hint) => {
  widget(page, 'obj', `${page.toLowerCase()}_sb`, 0, 0, 160, 11, {
    styles: { bg_color: C.bar, border_width: 1, border_side: 'BOTTOM', border_color: C.barLine, radius: 0, pad_all: 0 },
  });
  widget(page, 'obj', `${page.toLowerCase()}_hb`, 0, 108, 160, 12, {
    styles: { bg_color: C.bar, border_width: 1, border_side: 'TOP', border_color: C.barLine, radius: 0, pad_all: 0 },
  });
  widget(page, 'label', `${page.toLowerCase()}_time`, 5, 0, 44, 11, {
    text: '08:42',
    styles: { text_font: 'MONTSERRAT_8', text_color: C.dim },
  });
  widget(page, 'label', `${page.toLowerCase()}_temp`, 56, 0, 48, 11, {
    text: '18 °C',
    styles: { text_font: 'MONTSERRAT_8', text_color: C.dimmer, text_align: 'CENTER' },
  });
  widget(page, 'label', `${page.toLowerCase()}_fuel`, 96, 0, 60, 11, {
    text: 'FUEL 78%',
    styles: { text_font: 'MONTSERRAT_8', text_color: C.dim, text_align: 'RIGHT' },
  });
  widget(page, 'label', `${page.toLowerCase()}_hint`, 0, 108, 160, 12, {
    text: hint,
    styles: { text_font: 'MONTSERRAT_8', text_color: C.hint, text_align: 'CENTER' },
  });
};

/* ---------- RIDE ---------- */
chrome('RIDE', 'ROTATE: PAGE   ENTER: SETTINGS');

// gauge ring: 76 px diameter -> same 38 px radius as the reference SVG
widget('RIDE', 'arc', 'arc_gauge', 14, 21, 76, 76, {
  styles: { arc_width: 5, arc_color: C.track, bg_opa: 'LV_OPA_TRANSP', border_width: 0, pad_all: 0 },
});

// 11 ticks on the 240 deg sweep (150..390), 24 deg apart, r = 43
for (let i = 0; i <= 10; i++) {
  const major = i % 2 === 0;
  const deg = 150 + i * 24;
  const rad = (deg * Math.PI) / 180;
  const x = Math.round(52 + Math.cos(rad) * 43 - 0.5);
  const y = Math.round(59 + Math.sin(rad) * 43 - 3);
  widget('RIDE', 'obj', `tick${i}`, x, y, 1, 6, {
    styles: {
      bg_color: major ? C.tickMajor : C.tick,
      radius: 0,
      border_width: 0,
      pad_all: 0,
      transform_angle: (deg - 90) * 10,
    },
  });
}

widget('RIDE', 'label', 'lbl_speed', 14, 42, 76, 24, {
  text: '0',
  styles: { text_font: 'MONTSERRAT_26', text_color: C.white, text_align: 'CENTER' },
});
widget('RIDE', 'label', 'lbl_unit', 14, 66, 76, 10, {
  text: 'km/h',
  styles: { text_font: 'MONTSERRAT_8', text_color: C.unit, text_align: 'CENTER' },
});
widget('RIDE', 'label', 'lbl_gear', 106, 20, 48, 22, {
  text: 'N',
  styles: { text_font: 'MONTSERRAT_20', text_color: C.cyan, text_align: 'CENTER' },
});
widget('RIDE', 'label', 'lbl_gear_cap', 106, 42, 48, 10, {
  text: 'GEAR',
  styles: { text_font: 'MONTSERRAT_8', text_color: C.dimmer, text_align: 'CENTER' },
});
// 5 rpm bars, drawn bottom-up like the reference markup
for (let i = 0; i < 5; i++) {
  widget('RIDE', 'obj', `rpm${i}`, 118, 87 - i * 6, 26, 4, {
    styles: { bg_color: C.track, radius: 1, border_width: 0, pad_all: 0 },
  });
}
widget('RIDE', 'label', 'lbl_rpm_cap', 106, 93, 48, 10, {
  text: 'RPM',
  styles: { text_font: 'MONTSERRAT_8', text_color: C.dimmer, text_align: 'CENTER' },
});

/* ---------- TRIP ---------- */
chrome('TRIP', 'ROTATE: PAGE   ENTER: SETTINGS');
const tiles = [
  ['dist', 'DIST', '124.6', 6, 17],
  ['time', 'TIME', '1:42', 81, 17],
  ['avg', 'AVG', '48', 6, 61],
  ['fuel', 'FUEL', '5.2', 81, 61],
];
for (const [id, cap, val, x, y] of tiles) {
  widget('TRIP', 'obj', `tile_${id}`, x, y, 72, 41, {
    styles: { bg_color: C.tile, border_width: 1, border_color: C.tileLine, radius: 2, pad_all: 0 },
  });
  widget('TRIP', 'label', `lbl_${id}_cap`, x + 4, y + 4, 62, 10, {
    text: cap,
    styles: { text_font: 'MONTSERRAT_8', text_color: C.unit },
  });
  widget('TRIP', 'label', `lbl_${id}_val`, x + 4, y + 18, 64, 16, {
    text: val,
    styles: { text_font: 'MONTSERRAT_12', text_color: C.value },
  });
}

/* ---------- SETTINGS ---------- */
chrome('SETTINGS', 'ROTATE: SELECT   ENTER: EDIT   ESC: BACK');
const rows = [
  ['backlight', 'Backlight', '80%', 19],
  ['units', 'Units', 'km/h', 46],
  ['clock', 'Clock', '24h', 73],
];
for (const [id, cap, val, y] of rows) {
  widget('SETTINGS', 'obj', `row_${id}`, 6, y, 148, 27, {
    styles: { bg_color: C.tile, border_width: 1, border_color: C.tileLine, radius: 2, pad_all: 0 },
  });
  widget('SETTINGS', 'label', `lbl_${id}`, 15, y + 7, 90, 14, {
    text: cap,
    styles: { text_font: 'MONTSERRAT_10', text_color: C.label },
  });
  widget('SETTINGS', 'label', `lbl_${id}_v`, 100, y + 7, 46, 14, {
    text: val,
    styles: { text_font: 'MONTSERRAT_10', text_color: C.value, text_align: 'RIGHT' },
  });
}
// focus frame: the runtime slides this border onto the focused row
widget('SETTINGS', 'obj', 'frame', 6, 19, 148, 27, {
  styles: {
    bg_opa: 'LV_OPA_TRANSP',
    border_width: 1,
    border_color: C.cyan,
    radius: 2,
    pad_all: 0,
  },
});

const out = path.join(ROOT, 'projects', 'KnobDash', 'mcp-steps', 'steps-design.json');
fs.writeFileSync(out, JSON.stringify(steps, null, 2));
console.log(`wrote ${out} (${steps.length} steps)`);
