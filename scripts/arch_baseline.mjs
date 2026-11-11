/**
 * Behavioural baseline for the MVP code architecture refactor.
 *
 *   node scripts/arch_baseline.mjs record <project>   # capture a golden file
 *   node scripts/arch_baseline.mjs verify <project>   # compare against it
 *
 * Drives the simulator over the pipe with a fixed command script and compares
 * the normalised log. After the refactor (physical layering, renaming, user/
 * directory) the behaviour must be byte-identical - only the file layout and
 * the names change.
 *
 * Golden files live in scripts/baselines/<project>.txt
 */
import { spawn } from "child_process";
import * as path from "path";
import * as fs from "fs";
import { fileURLToPath } from "url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const mode = process.argv[2];
const project = process.argv[3];
const goldenDir = path.join(here, "baselines");

if (!mode || !project) {
    console.error("usage: node scripts/arch_baseline.mjs <record|verify> <project>");
    process.exit(2);
}

const exe = path.join(root, "engine", "build", "sim_sdl.exe");
if (!fs.existsSync(exe)) {
    console.error(`simulator not built: ${exe}`);
    process.exit(2);
}

/** Fixed script: navigate, toggle, adjust, read state. */
const SCRIPT = [
    "STATE?",
    "CMD LOGIN",
    "STATE?",
    "SET selected_user_index 2",
    "CMD INC_COUNTER",
    "STATE?",
    "CMD LOGIN",
    "STATE?",
    "QUIT"
];

const child = spawn(exe, [], {
    cwd: path.dirname(exe),
    env: { ...process.env, AIDOGUI_SIM_PIPE: "1" },
    stdio: ["pipe", "pipe", "pipe"]
});

let buf = "";
const lines = [];
child.stdout.on("data", (d) => {
    buf += String(d);
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, i).trim();
        buf = buf.slice(i + 1);
        if (line) lines.push(line);
    }
});
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

await wait(2500);
for (const cmd of SCRIPT) {
    child.stdin.write(cmd + "\n");
    await wait(450);
}
await wait(600);
child.kill();

/** Keep only the meaningful lines and drop values that may legitimately drift.
 *
 * The simulator dumps the state every 250 ms, so the raw line count depends
 * on timing. Consecutive identical STATE lines are therefore collapsed - the
 * state only changes when a command changes it, which makes the sequence
 * deterministic.
 */
function normalise(all) {
    const out = [];
    let lastState = null;
    for (const line of all) {
        if (/^\[presenter\]|^ACK /.test(line)) {
            out.push(line.trim());
            continue;
        }
        if (/^STATE screen=/.test(line)) {
            if (line.trim() === lastState) continue;
            lastState = line.trim();
            out.push(line.trim());
            continue;
        }
    }
    return out.join("\n");
}

const actual = normalise(lines);
const golden = path.join(goldenDir, `${project}.txt`);

if (mode === "record") {
    fs.mkdirSync(goldenDir, { recursive: true });
    fs.writeFileSync(golden, actual + "\n", "utf8");
    console.log(`recorded ${golden} (${actual.split("\n").length} lines)`);
    process.exit(0);
}

if (!fs.existsSync(golden)) {
    console.error(`no golden file for "${project}" - run: node scripts/arch_baseline.mjs record ${project}`);
    process.exit(2);
}
const expected = fs.readFileSync(golden, "utf8").trim();
if (expected === actual.trim()) {
    console.log(`BASELINE OK  ${project} (${actual.split("\n").length} lines)`);
    process.exit(0);
}
console.error(`BASELINE FAILED  ${project}`);
const a = expected.split("\n");
const b = actual.trim().split("\n");
for (let i = 0; i < Math.max(a.length, b.length); i++) {
    if (a[i] !== b[i]) {
        console.error(`  line ${i + 1}`);
        console.error(`    expected: ${a[i]}`);
        console.error(`    actual  : ${b[i]}`);
    }
}
process.exit(1);
