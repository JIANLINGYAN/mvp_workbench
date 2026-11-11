/**
 * Run the simulator with a command sequence and print EVERYTHING it says
 * (stdout + stderr), so a crash can be diagnosed.
 *
 *   node scripts/simrun.mjs "CMD DOWN" "CMD PUSH" ...
 */
import { spawn } from "child_process";
import * as path from "path";
import * as fs from "fs";
import { fileURLToPath } from "url";

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const exe = path.join(root, "engine", "build", "sim_sdl.exe");

const child = spawn(exe, [], {
    cwd: path.dirname(exe),
    env: { ...process.env, AIDOGUI_SIM_PIPE: "1" },
    stdio: ["pipe", "pipe", "pipe"]
});
let buf = "";
const pump = (tag) => (d) => {
    buf += String(d);
    let i;
    while ((i = buf.indexOf("\n")) >= 0) {
        const line = buf.slice(0, i).trim();
        buf = buf.slice(i + 1);
        if (line && !line.startsWith("STATE ") && !line.startsWith("STAT ")) {
            console.log(`${tag} ${line}`);
        }
    }
};
child.stdout.on("data", pump("out"));
child.stderr.on("data", pump("err"));
child.on("exit", (code, sig) => console.log(`exit code=${code} signal=${sig}`));

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
await wait(2500);
for (const cmd of process.argv.slice(2)) {
    console.log(`>>> ${cmd}`);
    child.stdin.write(cmd + "\n");
    await wait(500);
}
await wait(800);
child.stdin.write("QUIT\n");
await wait(400);
child.kill();
process.exit(0);
