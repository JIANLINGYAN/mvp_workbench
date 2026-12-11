#!/usr/bin/env node
/*
 * Minimal MCP server (stdio JSON-RPC 2.0) for the middleware workbench.
 *
 * It exposes only what survived the EEZ removal and is genuinely useful for an
 * agent: render frames, compare pixels, render an HTML reference, list shots.
 * No design-file knowledge, no project-specific tools.
 *
 *   {"mcpServers":{"aiui":{"command":"node","args":["<root>/mcp/server.js"]}}}
 *
 * Env:
 *   AIUI_PYTHON   python executable (default: python3, then python)
 *   AIUI_ROOT     workbench root (default: parent of this file)
 */
'use strict';

const { spawn } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');
const readline = require('node:readline');

const ROOT = process.env.AIUI_ROOT || path.resolve(__dirname, '..', '..');
const PYTHON = process.env.AIUI_PYTHON || (process.platform === 'win32' ? 'python' : 'python3');
const PROTOCOL = '2024-11-05';

function run(cmd, args, opts = {}) {
  return new Promise((resolve) => {
    const child = spawn(cmd, args, {
      cwd: opts.cwd || ROOT,
      env: { ...process.env, PYTHONPATH: ROOT },
      windowsHide: true,
    });
    let out = '';
    let err = '';
    child.stdout.on('data', (d) => { out += d.toString(); });
    child.stderr.on('data', (d) => { err += d.toString(); });
    child.on('error', (e) => resolve({ code: -1, out, err: err + e.message }));
    child.on('close', (code) => resolve({ code, out, err }));
  });
}

function parseJson(text) {
  const s = text.trim();
  if (!s) return null;
  try { return JSON.parse(s); } catch { return null; }
}

const TOOLS = [
  {
    name: 'render_frames',
    description:
      'Run the KnobDash example demo and write its 6 PNG frames (160x120, ' +
      'LVGL software snapshot) to a directory. Use this before comparing.',
    inputSchema: {
      type: 'object',
      properties: {
        example: { type: 'string', description: 'example dir name under examples/ (default KnobDash)' },
        out: { type: 'string', description: 'output dir (default examples/<example>/build/shots)' },
      },
    },
  },
  {
    name: 'compare_images',
    description:
      'Pixel-compare two PNGs. Returns pass, changed_pixels, diff_ratio, ' +
      'mean_abs_diff, regions and a hint such as "content shifted (+2,-1) px".',
    inputSchema: {
      type: 'object',
      properties: {
        reference: { type: 'string' },
        current: { type: 'string' },
        out: { type: 'string', description: 'write the full JSON report here' },
        preview: { type: 'string', description: 'write a reference|current|diff sheet here' },
        threshold: { type: 'number', description: 'per-channel delta still counted as same (default 16)' },
        max_ratio: { type: 'number', description: 'allowed changed-pixel ratio (default 0.005)' },
      },
      required: ['reference', 'current'],
    },
  },
  {
    name: 'render_html',
    description:
      'Render an HTML prototype to a pixel-exact PNG with headless Edge/Chrome ' +
      'at the given viewport (device scale 1). Use it to make a reference image.',
    inputSchema: {
      type: 'object',
      properties: {
        html: { type: 'string' },
        out: { type: 'string' },
        width: { type: 'integer' },
        height: { type: 'integer' },
        query: { type: 'string', description: "e.g. 'page=main&focus=1'" },
      },
      required: ['html', 'out', 'width', 'height'],
    },
  },
  {
    name: 'list_frames',
    description: 'List PNG frames in a directory with size and modification time.',
    inputSchema: {
      type: 'object',
      properties: { dir: { type: 'string' } },
      required: ['dir'],
    },
  },
  {
    name: 'vision_selftest',
    description: 'Run the standard-library vision self-test (PNG + comparator).',
    inputSchema: { type: 'object', properties: {} },
  },
];

async function callTool(name, args) {
  if (name === 'render_frames') {
    const example = args.example || 'KnobDash';
    const dir = path.resolve(ROOT, 'examples', example);
    const bin = path.join(dir, 'build', 'knobdash_sim');
    if (!fs.existsSync(bin)) {
      return { isError: true, text: `simulator not built: ${bin}\nrun: make -C examples/${example} all` };
    }
    const r = await run(bin, ['demo'], { cwd: dir });
    if (r.code !== 0) return { isError: true, text: `demo failed (${r.code})\n${r.err || r.out}` };
    const shots = args.out || path.join(dir, 'build', 'shots');
    const files = fs.existsSync(shots)
      ? fs.readdirSync(shots).filter((f) => f.endsWith('.png')).sort()
      : [];
    return { text: JSON.stringify({ ok: true, dir: shots, frames: files, log: r.out.trim() }, null, 2) };
  }

  if (name === 'compare_images') {
    const a = [ '-m', 'tools.vision.cli', 'compare', args.reference, args.current ];
    if (args.out) a.push('--out', args.out);
    if (args.preview) a.push('--preview', args.preview);
    if (args.threshold != null) a.push('--threshold', String(args.threshold));
    if (args.max_ratio != null) a.push('--max-ratio', String(args.max_ratio));
    const r = await run(PYTHON, a);
    const data = parseJson(r.out);
    if (!data) return { isError: true, text: `compare failed (${r.code})\n${r.err || r.out}` };
    return { isError: !data.pass, text: JSON.stringify(data, null, 2) };
  }

  if (name === 'render_html') {
    const a = [ '-m', 'tools.vision.cli', 'render', '--html', args.html, '--out', args.out,
                '--width', String(args.width), '--height', String(args.height) ];
    if (args.query) a.push('--query', args.query);
    const r = await run(PYTHON, a);
    const data = parseJson(r.out);
    if (!data) return { isError: true, text: `render failed (${r.code})\n${r.err || r.out}` };
    return { isError: !data.ok, text: JSON.stringify(data, null, 2) };
  }

  if (name === 'list_frames') {
    const dir = path.resolve(ROOT, args.dir);
    if (!fs.existsSync(dir)) return { isError: true, text: `no such dir: ${dir}` };
    const frames = fs.readdirSync(dir)
      .filter((f) => f.toLowerCase().endsWith('.png'))
      .sort()
      .map((f) => {
        const st = fs.statSync(path.join(dir, f));
        return { name: f, bytes: st.size, mtime: st.mtime.toISOString() };
      });
    return { text: JSON.stringify({ ok: true, dir, frames }, null, 2) };
  }

  if (name === 'vision_selftest') {
    const r = await run(PYTHON, [ '-m', 'tools.vision.cli', 'selftest' ]);
    return { isError: r.code !== 0, text: (r.out + r.err).trim() };
  }

  return { isError: true, text: `unknown tool: ${name}` };
}

function send(msg) {
  process.stdout.write(JSON.stringify(msg) + '\n');
}

async function handle(req) {
  const { id, method, params } = req;
  const isNotification = id === undefined || id === null;

  if (method === 'initialize') {
    send({
      jsonrpc: '2.0', id,
      result: {
        protocolVersion: params?.protocolVersion || PROTOCOL,
        capabilities: { tools: {} },
        serverInfo: { name: 'aiui-workbench', version: '0.2.0' },
      },
    });
    return;
  }
  if (method === 'notifications/initialized' || method === 'initialized') return;
  if (method === 'ping') { if (!isNotification) send({ jsonrpc: '2.0', id, result: {} }); return; }
  if (method === 'shutdown') { if (!isNotification) send({ jsonrpc: '2.0', id, result: null }); return; }

  if (method === 'tools/list') {
    send({ jsonrpc: '2.0', id, result: { tools: TOOLS } });
    return;
  }

  if (method === 'tools/call') {
    const name = params?.name;
    const args = params?.arguments || {};
    try {
      const r = await callTool(name, args);
      send({
        jsonrpc: '2.0', id,
        result: { content: [{ type: 'text', text: r.text }], isError: !!r.isError },
      });
    } catch (e) {
      send({
        jsonrpc: '2.0', id,
        result: { content: [{ type: 'text', text: `tool crashed: ${e.message}` }], isError: true },
      });
    }
    return;
  }

  if (!isNotification) {
    send({ jsonrpc: '2.0', id, error: { code: -32601, message: `method not found: ${method}` } });
  }
}

const rl = readline.createInterface({ input: process.stdin });
rl.on('line', (line) => {
  const s = line.trim();
  if (!s) return;
  let msg;
  try { msg = JSON.parse(s); } catch { return; }
  if (Array.isArray(msg)) msg.forEach(handle);
  else handle(msg);
});
