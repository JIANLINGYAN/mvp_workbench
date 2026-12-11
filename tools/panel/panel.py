#!/usr/bin/env python3
"""上位机面板：启动 SDL 仿真器(--pipe)，发命令、点控件、看状态、截图预览。

    SIM_EXAMPLE=AA_device ./tools/scripts/build.sh
    python tools/panel/panel.py --example AA_device

行协议见 tools/engine/host/sim_main.c：
    CMD/EVENT/TAP/SET/STATE?/SNAP/QUIT
"""
from __future__ import annotations

import argparse
import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load_contract(path: Path) -> dict:
    d = json.loads(path.read_text(encoding="utf-8"))
    return {"subjects": [s["name"] for s in d.get("subjects", [])],
            "commands": [c["name"] for c in d.get("commands", [])],
            "events": [e["name"] for e in d.get("events", [])]}


class SimProcess:
    def __init__(self, exe: Path, cwd: Path):
        env = dict(os.environ)
        env["AIDOGUI_SIM_PIPE"] = "1"
        self.proc = subprocess.Popen(
            [str(exe), "--pipe"], cwd=str(cwd),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1, env=env)
        self.lines: queue.Queue[str] = queue.Queue()
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.lines.put(line.rstrip("\n"))

    def send(self, cmd: str) -> None:
        if self.proc.poll() is None and self.proc.stdin is not None:
            self.proc.stdin.write(cmd + "\n")
            self.proc.stdin.flush()

    def stop(self) -> None:
        if self.proc.poll() is None:
            try:
                self.send("QUIT")
                self.proc.wait(timeout=2)
            except Exception:
                self.proc.kill()


class Panel:
    def __init__(self, sim: SimProcess, contract: dict, shots: Path):
        import tkinter as tk
        from tkinter import ttk

        self.tk, self.sim, self.shots = tk, sim, shots
        self.photo = None
        self.pending: Path | None = None

        self.root = tk.Tk()
        self.root.title("aiui 上位机面板")
        self.root.geometry("980x640")
        left = ttk.Frame(self.root, padding=8)
        left.pack(side="left", fill="y")
        right = ttk.Frame(self.root, padding=8)
        right.pack(side="left", fill="both", expand=True)

        self.state_var = tk.StringVar(value="state: -")
        ttk.Label(right, textvariable=self.state_var, font=("Consolas", 11),
                  anchor="w").pack(fill="x")

        ttk.Label(left, text="命令（-> M）").pack(anchor="w")
        for name in contract["commands"]:
            ttk.Button(left, text=name, width=22,
                       command=lambda n=name: (sim.send(f"CMD {n} 0"), sim.send("STATE?"))
                       ).pack(fill="x", pady=1)

        ttk.Label(left, text="事件（-> M）").pack(anchor="w", pady=(8, 0))
        for name in contract["events"]:
            ttk.Button(left, text=name, width=22,
                       command=lambda n=name: (sim.send(f"EVENT {n} 0"), sim.send("STATE?"))
                       ).pack(fill="x", pady=1)

        ttk.Label(left, text="控件（V）").pack(anchor="w", pady=(8, 0))
        self.tap = ttk.Combobox(left, width=22)
        self.tap.pack(fill="x", pady=1)
        ttk.Button(left, text="TAP 点击", command=self.on_tap).pack(fill="x", pady=1)
        self.setv = ttk.Entry(left, width=22)
        self.setv.pack(fill="x", pady=1)
        ttk.Button(left, text="SET 控件 值", command=self.on_set).pack(fill="x", pady=1)

        ttk.Button(left, text="STATE?", command=lambda: sim.send("STATE?")).pack(fill="x", pady=(8, 1))
        ttk.Button(left, text="SNAP 截图", command=self.on_snap).pack(fill="x", pady=1)

        ttk.Label(left, text="subjects").pack(anchor="w", pady=(8, 0))
        self.list = tk.Listbox(left, height=8, width=26)
        for s in contract["subjects"]:
            self.list.insert("end", s)
        self.list.pack(fill="x")

        self.log = tk.Text(right, height=10, state="disabled")
        self.log.pack(fill="x")
        self.canvas = tk.Label(right, text="（截图会显示在这里）", relief="sunken")
        self.canvas.pack(fill="both", expand=True, pady=6)
        self.root.after(50, self.poll)
        self.root.after(400, lambda: sim.send("WIDGETS?"))

    def on_tap(self) -> None:
        w = self.tap.get().strip()
        if w:
            self.sim.send(f"TAP {w}")
            self.sim.send("STATE?")
            self.root.after(300, lambda: self.sim.send("WIDGETS?"))

    def on_set(self) -> None:
        parts = self.setv.get().split()
        if len(parts) == 2:
            self.sim.send(f"SET {parts[0]} {parts[1]}")
            self.sim.send("STATE?")

    def on_snap(self) -> None:
        self.shots.mkdir(parents=True, exist_ok=True)
        path = (self.shots / "panel_shot.png").resolve()
        if path.exists():
            path.unlink()
        self.pending = path
        self.sim.send(f"SNAP {path}")

    def log_line(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def show_image(self, path: Path) -> None:
        try:
            img = self.tk.PhotoImage(file=str(path))
        except Exception as exc:  # noqa: BLE001
            self.log_line(f"[panel] cannot load {path}: {exc}")
            return
        if img.width() > 900:
            img = img.subsample(max(1, img.width() // 900))
        self.photo = img
        self.canvas.configure(image=img, text="")

    def poll(self) -> None:
        try:
            while True:
                line = self.sim.lines.get_nowait()
                self.log_line(line)
                if line.startswith("STATE "):
                    self.state_var.set("state:" + line[6:])
                elif line.startswith("WIDGETS "):
                    names = [n for n in line[8:].split(",") if n]
                    self.tap["values"] = names
                    if names and not self.tap.get():
                        self.tap.set(names[0])
                elif line.startswith("SNAP ") and self.pending:
                    self.show_image(self.pending)
                    self.pending = None
        except queue.Empty:
            pass
        self.root.after(50, self.poll)
        self.root.after(400, lambda: sim.send("WIDGETS?"))

    def run(self) -> None:
        try:
            self.root.mainloop()
        finally:
            self.sim.stop()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--example", default="AA_device")
    ap.add_argument("--sim", default=None)
    ap.add_argument("--contract", default=None)
    ap.add_argument("--check", action="store_true", help="只解析契约，不打开窗口")
    args = ap.parse_args()

    example_dir = ROOT / "examples" / args.example
    contract_path = Path(args.contract) if args.contract else example_dir / "contract" / "contract.json"
    sim_exe = Path(args.sim) if args.sim else ROOT / "tools" / "engine" / "build" / "sim_sdl"

    if not contract_path.is_file():
        print(f"contract not found: {contract_path}", file=sys.stderr)
        return 2
    contract = load_contract(contract_path)
    if args.check:
        print(json.dumps({"example": args.example, "sim": str(sim_exe), **contract}, indent=2))
        return 0
    if not sim_exe.is_file():
        print(f"simulator not built: {sim_exe}\n"
              f"run: SIM_EXAMPLE={args.example} ./tools/scripts/build.sh", file=sys.stderr)
        return 2

    sim = SimProcess(sim_exe, example_dir)
    Panel(sim, contract, example_dir / "build" / "shots").run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
