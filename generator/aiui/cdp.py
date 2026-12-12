"""A tiny Chrome DevTools Protocol client (stdlib only).

Why not just ``chrome --screenshot``?  Headless screenshots proved
non-deterministic for text: the compositor may capture a frame before the web
font is applied, so labels disappear at random.  CDP lets us wait for
``document.fonts.ready`` plus two animation frames and then capture exactly the
device viewport.

Only what the design stage needs is implemented: launch, navigate, evaluate,
capture, close.
"""

from __future__ import annotations

import base64
import json
import os
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .browser import find_browser
from .errors import AIUIError, EnvironmentError


# ------------------------------------------------------------------ websocket
class _WebSocket:
    def __init__(self, url: str, timeout: float = 30.0) -> None:
        from urllib.parse import urlparse

        parsed = urlparse(url)
        if parsed.scheme != "ws":
            raise ValueError(f"only ws:// is supported: {url}")
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 80
        path = parsed.path or "/"
        if parsed.query:
            path += "?" + parsed.query
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        request = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n"
            "\r\n"
        )
        self.sock.sendall(request.encode("ascii"))
        response = self._read_until(b"\r\n\r\n")
        status = response.split(b"\r\n", 1)[0]
        if b"101" not in status:
            raise AIUIError("ENV_CDP", f"websocket handshake failed: {status!r}", "the browser may be blocked by policy", exit_code=3)

    def _read_until(self, marker: bytes) -> bytes:
        data = bytearray()
        while marker not in data:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise AIUIError("ENV_CDP", "websocket closed during handshake", "", exit_code=3)
            data.extend(chunk)
        return bytes(data)

    def _read_exact(self, n: int) -> bytes:
        data = bytearray()
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                raise AIUIError("ENV_CDP", "websocket closed", "", exit_code=3)
            data.extend(chunk)
        return bytes(data)

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        header = bytearray([0x80 | opcode])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack(">H", n))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack(">Q", n))
        mask = os.urandom(4)
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def send_text(self, text: str) -> None:
        self._send_frame(0x1, text.encode("utf-8"))

    def _recv_frame(self) -> tuple[bool, int, bytes]:
        first = self._read_exact(2)
        b1, b2 = first[0], first[1]
        fin = bool(b1 & 0x80)
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack(">H", self._read_exact(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self._read_exact(8))[0]
        mask = self._read_exact(4) if masked else b""
        payload = self._read_exact(n)
        if masked:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return fin, opcode, payload

    def recv_text(self) -> str:
        chunks: list[bytes] = []
        while True:
            fin, opcode, payload = self._recv_frame()
            if opcode == 0x9:  # ping
                self._send_frame(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            if opcode == 0x8:
                raise AIUIError("ENV_CDP", "websocket closed by browser", "", exit_code=3)
            if opcode in (0x1, 0x2):
                chunks.append(payload)
            elif opcode == 0x0:
                chunks.append(payload)
            if fin:
                return b"".join(chunks).decode("utf-8", "replace")

    def close(self) -> None:
        try:
            self._send_frame(0x8, b"")
        except Exception:  # noqa: BLE001
            pass
        try:
            self.sock.close()
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------- session
class _Session:
    def __init__(self, ws_url: str) -> None:
        self.ws = _WebSocket(ws_url)
        self.next_id = 1
        self.events: list[dict[str, Any]] = []

    def call(self, method: str, params: dict[str, Any] | None = None, *, timeout: float = 30.0) -> dict[str, Any]:
        msg_id = self.next_id
        self.next_id += 1
        self.ws.send_text(json.dumps({"id": msg_id, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            message = json.loads(self.ws.recv_text())
            if message.get("id") == msg_id:
                if "error" in message:
                    raise AIUIError(
                        "ENV_CDP",
                        f"{method} failed: {message['error'].get('message')}",
                        json.dumps(message["error"])[:400],
                        exit_code=3,
                    )
                return message.get("result") or {}
            if "method" in message:
                self.events.append(message)
        raise AIUIError("ENV_CDP", f"{method} timed out", "", exit_code=3)

    def wait_event(self, method: str, *, timeout: float = 30.0) -> dict[str, Any]:
        for i, event in enumerate(self.events):
            if event.get("method") == method:
                return self.events.pop(i)
        deadline = time.time() + timeout
        while time.time() < deadline:
            message = json.loads(self.ws.recv_text())
            if message.get("method") == method:
                return message
            if "method" in message:
                self.events.append(message)
        raise AIUIError("ENV_CDP", f"event {method} timed out", "", exit_code=3)

    def close(self) -> None:
        self.ws.close()


class Browser:
    """A reusable headless browser session (one process, many pages)."""

    def __init__(self, *, browser: str | Path | None = None, timeout: float = 45.0) -> None:
        self.exe = find_browser(browser)
        self.timeout = timeout
        self.tmp = Path(tempfile.mkdtemp(prefix="aiui-cdp-"))
        self.profile = self.tmp / "profile"
        self.home = self.tmp / "home"
        self.profile.mkdir()
        self.home.mkdir()
        self.log = self.tmp / "chrome.log"
        self.proc: subprocess.Popen[bytes] | None = None
        self.port: int | None = None
        self.target_id: str | None = None
        self.session: _Session | None = None
        self.width = 480
        self.height = 480
        self._start()

    # -- process ---------------------------------------------------------
    def _start(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        args = [
            str(self.exe),
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            "--disable-crash-reporter",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-sync",
            "--no-first-run",
            "--no-default-browser-check",
            "--hide-scrollbars",
            "--force-device-scale-factor=1",
            "--force-color-profile=srgb",
            "--font-render-hinting=none",
            "--mute-audio",
            f"--remote-debugging-port={self.port}",
            f"--user-data-dir={self.profile}",
            "about:blank",
        ]
        env = dict(os.environ)
        env["HOME"] = str(self.home)
        env["XDG_CONFIG_HOME"] = str(self.home / ".config")
        self._log_handle = self.log.open("wb")
        self.proc = subprocess.Popen(args, stdout=self._log_handle, stderr=subprocess.STDOUT, env=env)
        self._wait_for_port()
        self._open_target()

    def _wait_for_port(self) -> None:
        assert self.port is not None
        deadline = time.time() + 20.0
        while time.time() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                raise EnvironmentError(
                    "ENV_CDP",
                    "headless browser exited during startup",
                    self._log_tail(),
                )
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/json/version", timeout=1) as resp:
                    if resp.status == 200:
                        return
            except Exception:  # noqa: BLE001
                time.sleep(0.1)
        raise EnvironmentError("ENV_CDP", "headless browser did not open the debug port", self._log_tail())

    def _log_tail(self) -> str:
        try:
            data = self.log.read_bytes()[-800:]
            return data.decode("utf-8", "replace")
        except OSError:
            return ""

    def _open_target(self) -> None:
        assert self.port is not None
        url = f"http://127.0.0.1:{self.port}/json/new?{quote('about:blank')}"
        request = urllib.request.Request(url, method="PUT")
        with urllib.request.urlopen(request, timeout=5) as resp:
            info = json.loads(resp.read().decode("utf-8"))
        self.target_id = info["id"]
        self.session = _Session(info["webSocketDebuggerUrl"])
        self.session.call("Page.enable")
        self.session.call("Page.setLifecycleEventsEnabled", {"enabled": True})

    # -- page ------------------------------------------------------------
    def set_viewport(self, width: int, height: int) -> None:
        assert self.session is not None
        self.width = width
        self.height = height
        self.session.call(
            "Emulation.setDeviceMetricsOverride",
            {
                "width": width,
                "height": height,
                "deviceScaleFactor": 1,
                "mobile": False,
                "screenWidth": width,
                "screenHeight": height,
            },
        )

    def navigate(self, url: str, *, require_aiui_ready: bool = True, require_fonts: bool = True) -> None:
        assert self.session is not None
        self.session.call("Page.navigate", {"url": url})
        # Wait for load; the event may have been emitted before the response.
        try:
            self.session.wait_event("Page.loadEventFired", timeout=self.timeout)
        except AIUIError:
            pass
        self.wait_ready(require_aiui_ready=require_aiui_ready, require_fonts=require_fonts)

    def wait_ready(self, *, require_aiui_ready: bool = True, require_fonts: bool = True) -> None:
        assert self.session is not None
        expression = """
        (async () => {
          if (document.readyState !== "complete") {
            await new Promise((r) => document.addEventListener("load", r, { once: true }));
          }
          const faces = document.fonts ? Array.from(document.fonts) : [];
          // CSS-connected faces can report an error if the page was captured
          // while the data-URI font was still decoding; forcing load() retries
          // it deterministically.  A failure is reported, never screenshotted.
          await Promise.all(faces.map((f) => f.load().catch(() => null)));
          if (document.fonts && document.fonts.ready) await document.fonts.ready;
          await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
          const failed = faces.filter((f) => f.status === "error").map((f) => f.family);
          return {
            ready: !!window.__AIUI_READY__,
            title: document.title,
            bootError: window.__AIUI_BOOT_ERROR__ || null,
            fontStatus: document.fonts ? document.fonts.status : "n/a",
            failedFonts: failed,
          };
        })()
        """
        result = self.session.call(
            "Runtime.evaluate",
            {"expression": expression, "awaitPromise": True, "returnByValue": True},
            timeout=self.timeout,
        )
        value = (result.get("result") or {}).get("value") or {}
        if require_fonts and value.get("bootError"):
            raise AIUIError(
                "ENV_FONT",
                str(value["bootError"]),
                "the font file could not be decoded; convert it to TTF/OTF/WOFF and check the license",
                exit_code=3,
            )
        if require_aiui_ready and not value.get("ready"):
            raise AIUIError(
                "ENV_JS",
                "prototype did not finish booting (window.__AIUI_READY__ is false)",
                "open the prototype in a browser and check the console; the runtime is fixed and should not throw",
                exit_code=3,
            )

    def evaluate(self, expression: str, *, await_promise: bool = False) -> Any:
        assert self.session is not None
        result = self.session.call(
            "Runtime.evaluate",
            {
                "expression": expression,
                "awaitPromise": await_promise,
                "returnByValue": True,
            },
            timeout=self.timeout,
        )
        remote = result.get("result") or {}
        if result.get("exceptionDetails"):
            raise AIUIError("ENV_JS", f"page JS exception: {result['exceptionDetails'].get('text')}", "", exit_code=3)
        return remote.get("value")

    def screenshot(self, out: str | Path) -> dict[str, Any]:
        assert self.session is not None
        target = Path(out).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            target.unlink()
        result = self.session.call(
            "Page.captureScreenshot",
            {
                "format": "png",
                "fromSurface": True,
                "captureBeyondViewport": False,
            },
        )
        data = base64.b64decode(result["data"])
        target.write_bytes(data)
        size = _png_size(target)
        if size != (self.width, self.height):
            # Retry with an explicit clip; some Chrome builds ignore the
            # emulation override for the screenshot surface.
            result = self.session.call(
                "Page.captureScreenshot",
                {
                    "format": "png",
                    "fromSurface": True,
                    "clip": {"x": 0, "y": 0, "width": self.width, "height": self.height, "scale": 1},
                },
            )
            data = base64.b64decode(result["data"])
            target.write_bytes(data)
            size = _png_size(target)
        if size != (self.width, self.height):
            raise AIUIError(
                "ENV003",
                f"screenshot is {size}, expected {(self.width, self.height)}",
                "viewport emulation failed; report this browser version",
                exit_code=3,
            )
        return {"ok": True, "path": str(target), "width": self.width, "height": self.height, "bytes": len(data)}

    def html(self) -> str:
        return self.evaluate("document.documentElement.outerHTML") or ""

    def selftest(self) -> dict[str, Any]:
        text = self.evaluate("document.getElementById('aiui-selftest')?.textContent || ''") or ""
        if not text.strip():
            raise AIUIError(
                "ENV005",
                "prototype did not expose #aiui-selftest",
                "the page must load with ?selftest=1",
                exit_code=3,
            )
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise AIUIError("ENV006", f"scenario self-test returned invalid JSON: {exc}", text[:300], exit_code=3)

    def close(self) -> None:
        if self.session:
            self.session.close()
            self.session = None
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        try:
            self._log_handle.close()
        except Exception:  # noqa: BLE001
            pass
        import shutil

        shutil.rmtree(self.tmp, ignore_errors=True)

    def __enter__(self) -> "Browser":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()


def _png_size(path: Path) -> tuple[int, int] | None:
    try:
        with path.open("rb") as fh:
            head = fh.read(24)
    except OSError:
        return None
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", head[16:24])
