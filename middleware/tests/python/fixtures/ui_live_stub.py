#!/usr/bin/env python3
"""LIVE-API v1 stub for parallel workstreams (P0.6).

This is a *contract mock*, not the real session: it returns the documented JSON
shapes from ``middleware/docs/LIVE-API.md`` with canned data matching
``test_examples/ui-markup/app.ui.xml``.  A/B/C/E/G can develop and test against
it while the real compiler/loader/sim are still being built.

    python3 -m middleware.tests.python.fixtures.ui_live_stub --port 8787

No third-party dependencies.
"""

from __future__ import annotations

import argparse
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

ONE_PX_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+ip1sAAAAASUVORK5CYII="
)

SPEC_SHA = "0" * 64
BIN_SHA = "1" * 64
BUILD_SHA = "2" * 64


class StubState:
    def __init__(self) -> None:
        self.screen = "home"
        self.screen_index = 0
        self.subjects: dict[str, Any] = {
            "target_c": 21,
            "brightness": 70,
            "child_lock": False,
            "status": "AURA",
        }
        self.seq = 0
        self.log: list[dict[str, Any]] = []
        self.trace: list[dict[str, Any]] = []
        self.recording = False

    def bump(self, kind: str, name: str, value: Any = None) -> None:
        self.seq += 1
        entry = {"seq": self.seq, "kind": kind, "name": name}
        if value is not None:
            entry["value"] = value
        self.log.append(entry)
        if self.recording:
            self.trace.append({"kind": kind, "name": name, "value": value})

    def send(self, kind: str, name: str, value: Any) -> dict[str, Any]:
        if kind == "cmd":
            if name == "TEMP_UP":
                self.subjects["target_c"] = min(30, self.subjects["target_c"] + 1)
            elif name == "TEMP_DOWN":
                self.subjects["target_c"] = max(10, self.subjects["target_c"] - 1)
            elif name in ("GO_HOME", "GO_SETTINGS"):
                self.screen = "home" if name == "GO_HOME" else "settings"
                self.screen_index = 0 if self.screen == "home" else 1
            self.bump("cmd", name, value)
        elif kind == "event":
            if name == "TEMP_SENSOR":
                self.subjects["target_c"] = max(10, min(30, int(value or 0)))
            self.bump("event", name, value)
        elif kind == "tap":
            if name == "child_lock_switch":
                self.subjects["child_lock"] = not self.subjects["child_lock"]
            self.bump("tap", name, value)
        elif kind == "set":
            if name == "temp_slider":
                self.subjects["target_c"] = max(10, min(30, int(value or 0)))
            elif name == "brightness_slider":
                self.subjects["brightness"] = max(0, min(100, int(value or 0)))
            self.bump("set", name, value)
        elif kind == "state":
            self.subjects[name] = value
            self.bump("state", name, value)
        elif kind == "screen":
            self.screen = str(name)
            self.screen_index = 0 if self.screen == "home" else 1
            self.bump("screen", name, value)
        else:
            raise ValueError(f"unknown send kind {kind!r}")
        return {
            "ok": True,
            "state": {
                "screen": self.screen,
                "screen_index": self.screen_index,
                "subjects": dict(self.subjects),
                "seq": self.seq,
            },
        }

    def status(self) -> dict[str, Any]:
        return {
            "ok": True,
            "session": {"id": "stub-session", "started_at": "2026-12-14T21:50:00+08:00", "pid": 0},
            "project": "/stub/ui-markup",
            "stage": "live",
            "markup_version": 1,
            "lvgl_version": "9.5.0",
            "spec_sha256": SPEC_SHA,
            "ui_bin_sha256": BIN_SHA,
            "build_sha256": BUILD_SHA,
            "reload": {"last_ms": 12, "ok": True, "count": 3},
            "sim": {"running": True, "pid": 0, "fps": 60},
            "errors": [],
        }

    def tree(self) -> dict[str, Any]:
        return {
            "ok": True,
            "screens": [
                {
                    "id": "home",
                    "root": "home_root",
                    "widgets": [
                        {"name": "status_text", "type": "label", "parent": "home_root", "children": [], "rect": [12, 12, 216, 24], "node": 1},
                        {"name": "temp_value", "type": "label", "parent": "home_root", "children": [], "rect": [12, 48, 216, 40], "node": 2},
                        {"name": "temp_slider", "type": "slider", "parent": "home_root", "children": [], "rect": [72, 100, 96, 24], "node": 3},
                        {"name": "btn_plus", "type": "button", "parent": "home_root", "children": [], "rect": [180, 96, 48, 32], "node": 4},
                    ],
                },
                {
                    "id": "settings",
                    "root": "settings_root",
                    "widgets": [
                        {"name": "child_lock_switch", "type": "switch", "parent": "settings_root", "children": [], "rect": [12, 120, 48, 24], "node": 5},
                    ],
                },
            ],
        }

    def coverage(self) -> dict[str, Any]:
        return {
            "ok": True,
            "interactive_widgets": 8,
            "exercised": 8,
            "commands": 4,
            "events": 4,
            "scenarios": 6,
            "items": [
                {"kind": "widget", "id": "btn_plus", "screen": "home", "exercised": True, "via": "trace"},
                {"kind": "widget", "id": "temp_slider", "screen": "home", "exercised": True, "via": "scenario"},
                {"kind": "widget", "id": "child_lock_switch", "screen": "settings", "exercised": True, "via": "trace"},
            ],
            "waivers": [],
        }


STATE = StubState()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        pass

    def _json(self, data: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _png(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "image/png")
        self.send_header("Content-Length", str(len(ONE_PX_PNG)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(ONE_PX_PNG)

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/api/status":
            return self._json(STATE.status())
        if path == "/api/state":
            return self._json({"ok": True, "screen": STATE.screen, "screen_index": STATE.screen_index,
                               "subjects": dict(STATE.subjects), "seq": STATE.seq})
        if path == "/api/tree":
            return self._json(STATE.tree())
        if path == "/api/coverage":
            return self._json(STATE.coverage())
        if path == "/api/log":
            return self._json({"ok": True, "entries": STATE.log[-200:]})
        if path == "/api/perf":
            return self._json({"ok": True, "heap_used": 12345, "heap_free": 654321,
                               "frame_p50_us": 900, "frame_p95_us": 1400, "fps": 60.0})
        if path == "/api/frame.png":
            return self._png()
        return self._json({"ok": False, "error": {"code": "LIVE_BAD_REQUEST", "message": f"unknown GET {path}"}}, 404)

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._json({"ok": False, "error": {"code": "LIVE_BAD_REQUEST", "message": "invalid JSON"}}, 400)
        path = self.path.split("?", 1)[0]
        try:
            if path == "/api/send":
                return self._json(STATE.send(body.get("kind", "cmd"), body.get("name", ""), body.get("value", 0)))
            if path == "/api/replay":
                for step in body.get("steps") or []:
                    if "cmd" in step:
                        STATE.send("cmd", step["cmd"], step.get("arg", 0))
                    elif "event" in step:
                        STATE.send("event", step["event"], step.get("arg", 0))
                    elif "tap" in step:
                        STATE.send("tap", step["tap"], 0)
                    elif "set" in step:
                        STATE.send("set", step["set"], step.get("value", 0))
                return self._json({"ok": True, "pass": True, "checks": 1, "failures": [], "trace": {"steps": []}})
            if path == "/api/scenario/run":
                return self._json({"ok": True, "pass": True, "checks": 3, "failures": [], "trace": {"name": body.get("name")}})
            if path == "/api/scenario/record":
                action = body.get("action")
                if action == "start":
                    STATE.recording = True
                    STATE.trace = []
                    return self._json({"ok": True, "recording": True})
                if action == "stop":
                    STATE.recording = False
                    return self._json({"ok": True, "file": "design/traces/stub.json", "sha256": "3" * 64,
                                       "steps": len(STATE.trace)})
                return self._json({"ok": False, "error": {"code": "LIVE_BAD_REQUEST", "message": "action must be start|stop"}}, 400)
            if path == "/api/screenshot":
                return self._json({"ok": True, "file": "design/shots/stub.png", "sha256": "4" * 64,
                                   "width": 480, "height": 480})
            if path == "/api/inspect":
                return self._json({"ok": True, "node": 4, "id": "btn_plus", "type": "button",
                                   "screen": "home", "rect": [180, 96, 48, 32],
                                   "props": {"text": "+"}, "style": {}, "bind": None,
                                   "events": [{"on": "click", "cmd": "TEMP_UP"}],
                                   "source": {"file": "design/app.ui.xml", "line": 70, "column": 9}})
            if path == "/api/spec/apply":
                return self._json({"ok": True, "spec_sha256": SPEC_SHA, "diagnostics": [],
                                   "reload": {"ok": True, "ms": 9}})
            if path == "/api/approve":
                if not body.get("phrase"):
                    return self._json({"ok": False, "error": {"code": "LIVE_APPROVE",
                                                              "message": "phrase is required",
                                                              "hint": "the human must type their approval words in the console"}}, 400)
                return self._json({"ok": True, "receipt": "design/approved/receipt.json", "sha256": "5" * 64})
            if path == "/api/reload":
                return self._json({"ok": True, "reload": {"ok": True, "ms": 11, "count": STATE.seq}})
        except ValueError as exc:
            return self._json({"ok": False, "error": {"code": "LIVE_BAD_REQUEST", "message": str(exc)}}, 400)
        return self._json({"ok": False, "error": {"code": "LIVE_BAD_REQUEST", "message": f"unknown POST {path}"}}, 404)


def start(host: str = "127.0.0.1", port: int = 0) -> tuple[ThreadingHTTPServer, threading.Thread, str]:
    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, f"http://{host}:{server.server_address[1]}"


def main() -> int:
    parser = argparse.ArgumentParser(description="LIVE-API v1 stub")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()
    server, _thread, url = start(args.host, args.port)
    print(f"LIVE-API stub: {url}")
    try:
        while True:
            threading.Event().wait(3600)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
