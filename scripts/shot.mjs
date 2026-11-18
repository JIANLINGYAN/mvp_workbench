/**
 * Exact-pixel screenshot of the simulator.
 *
 *   node scripts/shot.mjs <out.png> [pipe line ...]
 *
 * Starts engine/build/sim_sdl.exe in pipe mode, sends the given pipe lines
 * (CMD / SET / GOTO ...), then asks the simulator for a `/SNAP`: LVGL renders
 * the screen into its own buffer, so the PNG is exactly
 * SCREEN_WIDTH x SCREEN_HEIGHT - no window frame, no DPI scaling, and it works
 * while the window is covered.
 *
 * (scripts/shot.ps1 still captures the window; it is only useful for seeing the
 * host chrome around the LCD, never for a pixel diff.)
 */
import { spawn } from "child_process";
import * as path from "path";
import * as fs from "fs";
import { fileURLToPath } from "url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const exe = path.join(root, "engine", "build", "sim_sdl.exe");
const out = path.resolve(process.argv[2] || path.join(root, "engine", "build", "shot.png"));
const commands = process.argv.slice(3);

if (!fs.existsSync(exe)) {
    console.error(`simulator not built: ${exe}`);
    console.error("build it first:  python -m core.cli build <project>");
    process.exit(1);
}

fs.mkdirSync(path.dirname(out), { recursive: true });
if (fs.existsSync(out)) fs.unlinkSync(out);

const child = spawn(exe, [], {
    cwd: path.dirname(exe),
    env: { ...process.env, AIDOGUI_SIM_PIPE: "1" },
    stdio: ["pipe", "pipe", "pipe"]
});

let lines = [];
let pending = "";
child.stdout.on("data", (chunk) => {
    pending += chunk.toString();
    let index;
    while ((index = pending.indexOf("\n")) >= 0) {
        const line = pending.slice(0, index).trim();
        pending = pending.slice(index + 1);
        if (line) lines.push(line);
    }
});
child.stderr.on("data", (chunk) => process.stderr.write(chunk));

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function waitFor(predicate, from, timeoutMs) {
    const deadline = Date.now() + timeoutMs;
    while (Date.now() < deadline) {
        for (const line of lines.slice(from)) {
            if (predicate(line)) return line;
        }
        await sleep(20);
    }
    return null;
}

const boot = await waitFor((line) => line.startsWith("STATE "), 0, 20000);
if (!boot) {
    console.error("simulator did not boot (no STATE line)");
    child.kill();
    process.exit(1);
}
console.log("  <", boot);

for (const command of commands) {
    const from = lines.length;
    child.stdin.write(command + "\n");
    await waitFor(
        (line) =>
            line.startsWith("ACK ") ||
            line.startsWith("ERR ") ||
            line.startsWith("STATE "),
        from,
        5000
    );
    console.log("  >", command);
}

const from = lines.length;
child.stdin.write(`SNAP ${out}\n`);
const ack = await waitFor(
    (line) => line.startsWith("ACK SNAP") || line.startsWith("ERR SNAP"),
    from,
    20000
);
console.log(ack ? "  <" + ack : "  < SNAP timed out");

child.stdin.write("QUIT\n");
await sleep(300);
child.kill();

if (!fs.existsSync(out)) {
    console.error(`no screenshot written: ${out}`);
    process.exit(1);
}
console.log(`saved ${out} (${fs.statSync(out).size} bytes)`);
process.exit(0);