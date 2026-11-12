#!/usr/bin/env node
/**
 * Minimal MCP stdio client for the eez-mvp bridge (no external deps).
 *
 *   node scripts/mcp-cli.mjs --list-tools
 *   node scripts/mcp-cli.mjs --steps steps.json --out result.json [--timeout 600000]
 *
 * steps.json = [{ "tool": "kernel_info", "args": {} }, ...]
 * A step may carry "saveImage": "<path>" to write an image content block to disk.
 *
 * The bridge speaks newline-delimited JSON-RPC over stdio, logs only to stderr.
 */
import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';

const ROOT = path.resolve(process.argv[1], '..', '..');
const SERVER = path.join(ROOT, 'EEZ-Studio-MVP', 'resources', 'app', 'build', 'mvp-bridge', 'mcp-server.js');

const argv = process.argv.slice(2);
function arg(flag, fallback) {
  const i = argv.indexOf(flag);
  return i >= 0 ? argv[i + 1] : fallback;
}
const listTools = argv.includes('--list-tools');
const stepsFile = arg('--steps');
const outFile = arg('--out');
const timeoutMs = Number(arg('--timeout', '120000'));

const child = spawn(process.execPath, [SERVER], {
  cwd: ROOT,
  stdio: ['pipe', 'pipe', 'pipe'],
  env: { ...process.env, MVP_WORKBENCH_ROOT: ROOT },
});

let stderrBuf = '';
child.stderr.on('data', (d) => {
  stderrBuf += d.toString();
  if (stderrBuf.length > 200000) stderrBuf = stderrBuf.slice(-100000);
});

let nextId = 1;
const pending = new Map();
let buf = '';

child.stdout.on('data', (chunk) => {
  buf += chunk.toString('utf8');
  let idx;
  while ((idx = buf.indexOf('\n')) >= 0) {
    const line = buf.slice(0, idx).trim();
    buf = buf.slice(idx + 1);
    if (!line) continue;
    let msg;
    try {
      msg = JSON.parse(line);
    } catch {
      continue; // ignore stray non-JSON output
    }
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject, timer } = pending.get(msg.id);
      clearTimeout(timer);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(`${msg.error.code}: ${msg.error.message}`));
      else resolve(msg.result);
    }
  }
});

function send(method, params) {
  const id = nextId++;
  const payload = { jsonrpc: '2.0', id, method, params };
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error(`timeout after ${timeoutMs}ms: ${method} ${JSON.stringify(params).slice(0, 120)}`));
    }, timeoutMs);
    pending.set(id, { resolve, reject, timer });
    child.stdin.write(JSON.stringify(payload) + '\n');
  });
}

function notify(method, params) {
  child.stdin.write(JSON.stringify({ jsonrpc: '2.0', method, params }) + '\n');
}

function textOf(result) {
  const content = result?.content ?? [];
  return content
    .filter((c) => c.type === 'text')
    .map((c) => c.text)
    .join('\n');
}

function imageOf(result) {
  return (result?.content ?? []).find((c) => c.type === 'image') ?? null;
}

function tryJson(text) {
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

async function main() {
  await send('initialize', {
    protocolVersion: '2024-11-05',
    capabilities: {},
    clientInfo: { name: 'dsh-mcp-cli', version: '1.0.0' },
  });
  notify('notifications/initialized', {});

  if (listTools) {
    const res = await send('tools/list', {});
    const tools = (res.tools ?? []).map((t) => ({
      name: t.name,
      description: (t.description ?? '').split('\n')[0],
      inputSchema: t.inputSchema,
    }));
    const json = JSON.stringify(tools, null, 2);
    if (outFile) fs.writeFileSync(outFile, json);
    console.log(`tools: ${tools.length}`);
    console.log(tools.map((t) => t.name).join(', '));
    await shutdown(0);
    return;
  }

  const steps = JSON.parse(fs.readFileSync(stepsFile, 'utf8').replace(/^\uFEFF/, ''));
  const results = [];
  for (const [i, step] of steps.entries()) {
    const started = Date.now();
    let record = { index: i, tool: step.tool, args: step.args ?? {}, ok: true };
    try {
      const res = await send('tools/call', { name: step.tool, arguments: step.args ?? {} });
      const text = textOf(res);
      record.ms = Date.now() - started;
      record.isError = Boolean(res?.isError);
      record.text = text;
      record.json = tryJson(text);
      if (step.saveAs && text) fs.writeFileSync(path.resolve(ROOT, step.saveAs), text);
      const img = imageOf(res);
      if (img && step.saveImage) {
        record.image = path.resolve(ROOT, step.saveImage);
        fs.writeFileSync(record.image, Buffer.from(img.data, 'base64'));
      }
      if (record.isError) record.ok = false;
    } catch (err) {
      record.ok = false;
      record.ms = Date.now() - started;
      record.error = String(err?.message ?? err);
    }
    results.push(record);
    const brief = record.ok
      ? `ok ${record.ms}ms`
      : `FAIL ${record.error ?? (record.text ?? '').slice(0, 400)}`;
    console.log(`[${i}] ${step.tool}: ${brief}`);
  }

  fs.writeFileSync(path.resolve(ROOT, outFile ?? 'mcp-result.json'), JSON.stringify({ results }, null, 2));
  await shutdown(results.every((r) => r.ok) ? 0 : 1);
}

async function shutdown(code) {
  if (stderrBuf.trim()) {
    const tail = stderrBuf.trim().split('\n').slice(-40).join('\n');
    console.error('--- server stderr (tail) ---');
    console.error(tail);
  }
  try {
    child.stdin.end();
  } catch {}
  setTimeout(() => {
    child.kill();
    process.exit(code);
  }, 150).unref();
}

main().catch((err) => {
  console.error('fatal:', err);
  child.kill();
  process.exit(2);
});
