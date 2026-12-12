"""Local preview server for the prototype (stdlib only).

Serves the design directory and injects a tiny live-reload client into
``prototype.html``.  The file on disk is never modified: only the HTTP response
carries the reload snippet, so the approved artifact stays byte-identical.
"""

from __future__ import annotations

import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Any

from .paths import Project

RELOAD_SNIPPET = """
<script>
(function () {
  if (new URLSearchParams(location.search).get("noreload") === "1") return;
  var last = null;
  setInterval(function () {
    fetch("/__aiui/mtime", { cache: "no-store" })
      .then(function (r) { return r.text(); })
      .then(function (t) {
        if (last !== null && last !== t) location.reload();
        last = t;
      })
      .catch(function () {});
  }, 800);
})();
</script>
"""


class _Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args: Any, directory: str, **kwargs: Any) -> None:
        super().__init__(*args, directory=directory, **kwargs)

    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        # Keep the terminal clean; the page itself carries the state.
        pass

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, max-age=0")
        super().end_headers()

    def do_GET(self) -> None:  # noqa: N802
        if self.path.split("?", 1)[0] == "/__aiui/mtime":
            root = Path(self.directory)
            newest = 0.0
            for name in ("prototype.html", "prototype.spec.json"):
                path = root / name
                if path.is_file():
                    newest = max(newest, path.stat().st_mtime)
            body = f"{newest:.6f}".encode("ascii")
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        base = self.path.split("?", 1)[0]
        if base in ("/", "/prototype.html", "/index.html"):
            target = Path(self.directory) / "prototype.html"
            if not target.is_file():
                self.send_error(404, "prototype.html not built yet")
                return
            doc = target.read_text(encoding="utf-8")
            if "</body>" in doc:
                doc = doc.replace("</body>", RELOAD_SNIPPET + "\n</body>", 1)
            body = doc.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        super().do_GET()


def start(project: Project, host: str = "127.0.0.1", port: int = 0) -> tuple[ThreadingHTTPServer, Thread, str]:
    handler = lambda *args, **kwargs: _Handler(*args, directory=str(project.design_dir), **kwargs)  # noqa: E731
    server = ThreadingHTTPServer((host, port), handler)
    actual_port = server.server_address[1]
    url = f"http://{host}:{actual_port}/"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, url


def serve(project: Project, *, host: str = "127.0.0.1", port: int = 0, open_browser: bool = True) -> int:
    if not project.html_path.is_file():
        raise SystemExit("prototype.html does not exist; run `aiui design build` first")
    server, thread, url = start(project, host=host, port=port)
    print(f"aiui prototype: {url}  (Ctrl+C to stop)")
    print(f"spec: {project.spec_path}")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001
            pass
    try:
        thread.join()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
    return 0
