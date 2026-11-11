/**
 * Screenshot the LVGL simulator.
 *
 *   node scripts/shot.mjs <out.png> [pipe command ...]
 *
 * Starts engine/build/sim_sdl.exe in pipe mode, sends the given pipe lines
 * (CMD / SET / STATE?), then captures the window via scripts/shot.ps1.
 * The capture uses PrintWindow, so it works even when the simulator is
 * covered by other windows.
 */
import { spawn, execFileSync } from "child_process";
import * as path from "path";
import * as fs from "fs";
import { fileURLToPath } from "url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const exe = path.join(root, "engine", "build", "sim_sdl.exe");
const out = process.argv[2] || path.join(root, "engine", "build", "shot.png");
const commands = process.argv.slice(3);

if (!fs.existsSync(exe)) {
    console.error(`simulator not built: ${exe}`);
    console.error("build it first:  python -m core.cli build <project>");
    process.exit(1);
}

const child = spawn(exe, [], {
    cwd: path.dirname(exe),
    env: { ...process.env, AIDOGUI_SIM_PIPE: "1" },
    stdio: ["pipe", "pipe", "pipe"]
});
let buf = "";
child.stdout.on("data", (d) => {
    buf += String(d);
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, i).trim();
        buf = buf.slice(i + 1);
        if (line) console.log("  <", line);
    }
});
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

await wait(2500);
for (const cmd of commands) {
    child.stdin.write(cmd + "\n");
    await wait(800);
}
await wait(600);

try {
    console.log(
        execFileSync(
            "powershell",
            [
                "-NoProfile", "-ExecutionPolicy", "Bypass",
                "-File", path.join(root, "scripts", "shot.ps1"),
                "-Out", out
            ],
            { encoding: "utf8" }
        ).trim()
    );
} catch (e) {
    console.error("capture failed:", String(e.stdout || e.message).slice(0, 400));
}

child.stdin.write("QUIT\n");
await wait(500);
child.kill();
process.exit(0);
