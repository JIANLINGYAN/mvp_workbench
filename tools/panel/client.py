"""Synchronous client for the SDL simulator's line protocol.

Used by ``aiui verify``, the web IO panel, and tests.  The simulator is spawned
headlessly (SDL dummy video) and every request is answered by a prefixed line.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path
from typing import Any

DEFAULT_TIMEOUT = 10.0


class SimClient:
    def __init__(self, exe: str | Path, cwd: str | Path, *, timeout: float = DEFAULT_TIMEOUT) -> None:
        self.exe = str(Path(exe).resolve())
        self.cwd = str(Path(cwd).resolve())
        self.timeout = timeout
        env = dict(os.environ)
        env.setdefault("SDL_VIDEODRIVER", "dummy")
        self.proc = subprocess.Popen(
            [self.exe, "--pipe", "--headless"],
            cwd=self.cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env=env,
        )
        self.lines: "queue.Queue[str]" = queue.Queue()
        self.log: list[str] = []
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            text = line.rstrip("\n")
            self.log.append(text)
            self.lines.put(text)

    def send(self, command: str) -> None:
        if self.proc.poll() is not None:
            raise RuntimeError("simulator exited:\n" + "\n".join(self.log[-20:]))
        assert self.proc.stdin is not None
        self.proc.stdin.write(command + "\n")
        self.proc.stdin.flush()

    def wait(self, prefix: str, *, timeout: float | None = None) -> str:
        deadline = time.time() + (timeout if timeout is not None else self.timeout)
        while time.time() < deadline:
            try:
                line = self.lines.get(timeout=max(0.01, deadline - time.time()))
            except queue.Empty:
                break
            if line.startswith(prefix):
                return line
            if line.startswith("ERR"):
                raise RuntimeError(line)
        raise TimeoutError(f"no {prefix!r} reply; tail:\n" + "\n".join(self.log[-20:]))

    def request(self, command: str, prefix: str, *, timeout: float | None = None) -> str:
        self.send(command)
        return self.wait(prefix, timeout=timeout)

    def state(self) -> dict[str, Any]:
        line = self.request("STATE?", "STATE ")
        return json.loads(line[len("STATE "):])

    def tree(self) -> dict[str, Any]:
        line = self.request("TREE?", "TREE ")
        return json.loads(line[len("TREE "):])

    def perf(self) -> dict[str, Any]:
        line = self.request("PERF?", "PERF ")
        return json.loads(line[len("PERF "):])

    def screen(self) -> int:
        line = self.request("SCREEN?", "SCREEN ")
        return int(line.split()[1])

    def snap(self, path: str | Path) -> Path:
        target = Path(path).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            target.unlink()
        line = self.request(f"SNAP {target}", f"SNAP {target}")
        if not target.is_file():
            raise RuntimeError(f"simulator did not write {target}")
        return target

    def cmd(self, name: str, arg: int = 0) -> None:
        line = self.request(f"CMD {name} {arg}", "OK ")
        if not line.startswith("OK"):
            raise RuntimeError(line)

    def event(self, name: str, arg: int = 0) -> None:
        self.request(f"EVENT {name} {arg}", "OK ")

    def tap(self, widget: str) -> None:
        self.request(f"TAP {widget}", "OK ")

    def set_widget(self, widget: str, value: int) -> None:
        self.request(f"SET {widget} {value}", "OK ")

    def set_state(self, subject: str, value: Any) -> None:
        self.request(f"STATE {subject}={value}", "OK ")

    def force_screen(self, name_or_index: str | int) -> None:
        self.request(f"SCREEN {name_or_index}", "OK ")

    def tick(self, ms: int = 100) -> None:
        self.request(f"TICK {ms}", "OK ")

    def close(self) -> None:
        if self.proc.poll() is None:
            try:
                self.send("QUIT")
                self.proc.wait(timeout=3)
            except Exception:  # noqa: BLE001
                self.proc.kill()
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
            if self.proc.stdout:
                self.proc.stdout.close()
        except Exception:  # noqa: BLE001
            pass

    def __enter__(self) -> "SimClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def run_script(exe: str | Path, cwd: str | Path, commands: list[str]) -> list[str]:
    """Run a list of protocol lines and return all output lines."""
    client = SimClient(exe, cwd)
    try:
        for command in commands:
            prefix = "OK " if command.split()[0] in ("CMD", "EVENT", "TAP", "SET", "STATE", "TICK", "SCREEN") else ""
            client.send(command)
            if prefix:
                client.wait(prefix)
        client.request("STATE?", "STATE ")
        return list(client.log)
    finally:
        client.close()
