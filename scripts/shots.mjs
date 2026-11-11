/**
 * Capture a sequence of simulator screenshots in one run.
 *
 *   node scripts/shots.mjs <spec.json>
 *
 * spec.json: [ { "name": "mainmenu", "cmds": ["CMD UP", "STATE?"] }, ... ]
 *
 * Every entry becomes <outDir>/<name>.png. The simulator stays up between
 * the entries, so the cmds of one entry continue the state of the previous
 * one - that is how a whole user journey is captured.
 */
import { spawn, execFile } from "child_process";
import * as path from "path";
import * as fs from "fs";
import { fileURLToPath } from "url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const exe = path.join(root, "engine", "build", "sim_sdl.exe");
const specPath = process.argv[2];
const outDir = process.argv[3] || path.join(root, "engine", "build", "shots");

if (!fs.existsSync(exe)) {
    console.error(`simulator not built: ${exe}`);
    process.exit(1);
}
const steps = JSON.parse(fs.readFileSync(specPath, "utf8"));
fs.mkdirSync(outDir, { recursive: true });

const child = spawn(exe, [], {
    cwd: path.dirname(exe),
    env: { ...process.env, AIDOGUI_SIM_PIPE: "1" },
    stdio: ["pipe", "pipe", "pipe"]
});
let buf = "";
const states = [];
child.stdout.on("data", (d) => {
    buf += String(d);
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, i).trim();
        buf = buf.slice(i + 1);
        if (line.startsWith("STATE screen=")) states.push(line);
        else if (line && !line.startsWith("STAT ")) console.log(`  < ${line}`);
    }
});
child.stderr.on("data", (d) => {
    const text = String(d).trim();
    if (text) console.log(`  ! ${text.split("\n").join(" | ")}`);
});
child.on("exit", (code, sig) => console.log(`  ** simulator exited code=${code} signal=${sig}`));
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

await wait(2500);
for (const step of steps) {
    for (const cmd of step.cmds || []) {
        child.stdin.write(cmd + "\n");
        await wait(400);
    }
    await wait(300);
    const out = path.join(outDir, `${step.name}.png`);
    // The capture runs asynchronously: a blocking call would stall the
    // event loop, the simulator's stdout pipe would fill up and the
    // simulator would block on its next write.
    await new Promise((resolve) => {
        execFile("powershell", [
            "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", path.join(root, "scripts", "shot.ps1"),
            "-Out", out
        ], { encoding: "utf8" }, (err) => {
            if (err) {
                console.error(`capture failed for ${step.name}:`,
                    String(err.stdout || err.message).slice(0, 200));
            }
            resolve();
        });
    });
    const last = states[states.length - 1];
    console.log(`${step.name}: ${last || "(no state)"}`);
}

child.stdin.write("QUIT\n");
await wait(400);
child.kill();
process.exit(0);
