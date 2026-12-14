#!/usr/bin/env python3
"""Web IO panel for a generated aiui project.

The panel is deliberately thin: it owns one simulator process, translates HTTP
requests into protocol lines, and serves a static single-page UI.  All logic
(command/event/state effects) stays in the generated M/V code.

    aiui panel --project <dir>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from middleware.tooling.devpanel.client import SimClient  # noqa: E402
from middleware.tooling.vision import CompareOptions, HeatmapOptions, compare_files, create_heatmap  # noqa: E402

STATIC = Path(__file__).resolve().parent / "static"


class PanelState:
    def __init__(self, project: Path) -> None:
        self.project = project
        self.panel_path = project / "panel" / "panel.json"
        self.manifest = json.loads(self.panel_path.read_text(encoding="utf-8"))
        self.sim = project / "build" / "sim_sdl"
        self.client: SimClient | None = None
        self.lock = threading.RLock()
        self.shots_dir = project / "reference"
        self.cache_dir = project / ".aiui" / "panel"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def get_client(self) -> SimClient:
        with self.lock:
            if self.client is None or self.client.proc.poll() is not None:
                if not self.sim.is_file():
                    raise RuntimeError("simulator not built; run `aiui build`")
                self.client = SimClient(self.sim, self.project)
                self.client.tick(30)
            return self.client

    def close(self) -> None:
        with self.lock:
            if self.client:
                self.client.close()
                self.client = None

    def state(self) -> dict:
        return self.get_client().state()

    def tree(self) -> dict:
        return self.get_client().tree()

    def perf(self) -> dict:
        return self.get_client().perf()

    def send(self, kind: str, name: str = "", value: int = 0) -> dict:
        client = self.get_client()
        if kind == "cmd":
            client.cmd(name, int(value))
        elif kind == "event":
            client.event(name, int(value))
        elif kind == "tap":
            client.tap(name)
        elif kind == "set":
            client.set_widget(name, int(value))
        elif kind == "state":
            client.set_state(name, value)
        elif kind == "screen":
            client.force_screen(name)
        else:
            raise ValueError(f"unknown action {kind!r}")
        client.tick(30)
        return client.state()

    def frame(self) -> Path:
        client = self.get_client()
        target = self.cache_dir / "frame.png"
        client.tick(30)
        client.snap(target)
        return target

    def replay(self, steps: list[dict]) -> dict:
        client = self.get_client()
        for step in steps:
            if "cmd" in step:
                client.cmd(step["cmd"], int(step.get("arg", 0)))
            elif "event" in step:
                client.event(step["event"], int(step.get("arg", 0)))
            elif "tap" in step:
                client.tap(step["tap"])
            elif "set" in step:
                client.set_widget(step["set"], int(step.get("value", 0)))
            elif "state" in step:
                client.set_state(step["state"], step.get("value", 0))
            elif "screen" in step:
                client.force_screen(step["screen"])
            client.tick(20)
        return client.state()

    def diff(self, reference: str) -> dict:
        ref = self.shots_dir / reference
        if not ref.is_file():
            raise FileNotFoundError(reference)
        current = self.frame()
        report = compare_files(ref, current, CompareOptions(max_ratio=0.05, max_mean=10.0))
        heat = self.cache_dir / "heatmap.png"
        create_heatmap(ref, current, heat, options=HeatmapOptions(mode="overlay"))
        return {"report": report, "heatmap": "/api/heatmap.png", "frame": "/api/frame.png"}


class Handler(BaseHTTPRequestHandler):
    state: PanelState

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        pass

    def _json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path: Path, content_type: str) -> None:
        if not path.is_file():
            self.send_error(404)
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            with self.state.lock:
                if path in ("/", "/index.html"):
                    return self._file(STATIC / "index.html", "text/html; charset=utf-8")
                if path == "/app.js":
                    return self._file(STATIC / "app.js", "application/javascript; charset=utf-8")
                if path == "/style.css":
                    return self._file(STATIC / "style.css", "text/css; charset=utf-8")
                if path == "/AIUISans.woff":
                    return self._file(STATIC / "AIUISans.woff", "font/woff")
                if path == "/api/panel":
                    return self._json({"project": str(self.state.project), **self.state.manifest})
                if path == "/api/state":
                    return self._json(self.state.state())
                if path == "/api/tree":
                    return self._json(self.state.tree())
                if path == "/api/perf":
                    return self._json(self.state.perf())
                if path == "/api/frame.png":
                    frame = self.state.frame()
                    return self._file(frame, "image/png")
                if path == "/api/heatmap.png":
                    return self._file(self.state.cache_dir / "heatmap.png", "image/png")
                if path.startswith("/reference/"):
                    return self._file(self.state.shots_dir / path[len("/reference/"):], "image/png")
                if path == "/api/log":
                    sim = self.state.client
                    return self._json({"log": (sim.log[-200:] if sim else [])})
        except Exception as exc:  # noqa: BLE001
            return self._json({"ok": False, "error": str(exc)}, 503)
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._json({"ok": False, "error": "invalid JSON"}, 400)
        parsed = urlparse(self.path)
        try:
            with self.state.lock:
                if parsed.path == "/api/send":
                    data = self.state.send(body.get("kind", "cmd"), body.get("name", ""), body.get("value", 0))
                    return self._json({"ok": True, "state": data})
                if parsed.path == "/api/replay":
                    return self._json({"ok": True, "state": self.state.replay(body.get("steps") or [])})
                if parsed.path == "/api/diff":
                    return self._json({"ok": True, **self.state.diff(body.get("reference", ""))})
                if parsed.path == "/api/close":
                    self.state.close()
                    return self._json({"ok": True})
        except Exception as exc:  # noqa: BLE001
            return self._json({"ok": False, "error": str(exc)}, 503)
        self.send_error(404)


def serve(project: Path, host: str = "127.0.0.1", port: int = 0, open_browser: bool = True) -> int:
    state = PanelState(project)
    handler = type("BoundHandler", (Handler,), {"state": state})
    server = ThreadingHTTPServer((host, port), handler)
    url = f"http://{host}:{server.server_address[1]}/"
    print(f"aiui panel: {url}")
    print(f"project:    {project}")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        state.close()
        server.server_close()
    return 0


def serve_live(
    project: Path,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    sim: str = "auto",
    markup_path: Path | None = None,
    allow_remote: bool = False,
    open_browser: bool = False,
    receipt_timeout: int = 30,
) -> int:
    """Launch the LIVE-API v1 console (``middleware/generator/aiui/live_api.py``).

    This is additive: ``aiui panel`` keeps using :func:`serve` above.  Workstream
    G can wire an ``aiui live`` CLI command in one line:

        from middleware.tooling.devpanel.server import serve_live
        return serve_live(Path(args.project).resolve(), host=args.host,
                          port=args.port, allow_remote=args.allow_remote)

    The live server is also runnable standalone without the CLI::

        python3 -m middleware.generator.aiui.live_api --project <dir> --sim stub
    """

    from datetime import timedelta

    from middleware.generator.aiui import live_api

    LiveError = live_api.LiveError
    live_api.SESSION_TTL = timedelta(minutes=max(1, int(receipt_timeout)))

    try:
        server = live_api.start(
            project,
            markup_path=markup_path,
            host=host,
            port=port,
            sim=sim,
            allow_remote=allow_remote,
        )
    except LiveError as exc:
        print(f"live: {exc.code}: {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"hint: {exc.hint}", file=sys.stderr)
        return 2
    session = server.session
    print(f"aiui live: {server.url}/", flush=True)
    print(f"project:   {session.project}")
    print(f"markup:    {session.model.rel_path}")
    print(f"sim:       {type(session.transport).__name__}")
    if open_browser:
        try:
            webbrowser.open(server.url + "/")
        except Exception:  # noqa: BLE001
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default=".")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=0)
    ap.add_argument("--no-open", action="store_true")
    args = ap.parse_args(argv)
    return serve(Path(args.project).resolve(), args.host, args.port, not args.no_open)


if __name__ == "__main__":
    sys.exit(main())
