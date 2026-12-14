"""P0.6: LIVE-API v1 stub serves the documented shapes.

This keeps E/G independent from the real compiler/loader/sim.  The stub is not
a correctness oracle: it only pins the JSON contract (keys, status codes,
error shape) so the console/MCP can be developed in parallel.
"""

from __future__ import annotations

import json
import sys
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "middleware" / "tests" / "python"
if str(FIXTURES) not in sys.path:
    sys.path.insert(0, str(FIXTURES))

from fixtures import ui_live_stub  # noqa: E402


def _json(url: str, payload: dict | None = None) -> tuple[int, dict]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


class TestLiveStub(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server, cls.thread, cls.url = ui_live_stub.start(port=0)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def test_status_shape(self) -> None:
        status, data = _json(self.url + "/api/status")
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        for key in ("session", "project", "stage", "lvgl_version", "spec_sha256",
                    "ui_bin_sha256", "build_sha256", "reload", "sim"):
            self.assertIn(key, data)
        self.assertEqual(data["lvgl_version"], "9.5.0")
        self.assertEqual(data["markup_version"], 1)

    def test_state_and_coverage(self) -> None:
        _, state = _json(self.url + "/api/state")
        self.assertIn("target_c", state["subjects"])
        self.assertIn(state["screen"], ("home", "settings"))
        _, cov = _json(self.url + "/api/coverage")
        self.assertTrue(cov["ok"])
        for key in ("interactive_widgets", "exercised", "commands", "events", "scenarios", "waivers"):
            self.assertIn(key, cov)

    def test_frame_is_png(self) -> None:
        with urllib.request.urlopen(self.url + "/api/frame.png", timeout=5) as resp:
            data = resp.read()
        self.assertEqual(resp.status, 200)
        self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")

    def test_send_and_log(self) -> None:
        _, sent = _json(self.url + "/api/send", {"kind": "cmd", "name": "TEMP_UP", "value": 0})
        self.assertTrue(sent["ok"])
        self.assertIn("state", sent)
        _, log = _json(self.url + "/api/log")
        self.assertTrue(log["entries"])

    def test_approve_requires_phrase(self) -> None:
        status, data = _json(self.url + "/api/approve", {"reviewer": "human"})
        self.assertEqual(status, 400)
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"]["code"], "LIVE_APPROVE")
        status, data = _json(self.url + "/api/approve", {"phrase": "approved", "reviewer": "human"})
        self.assertEqual(status, 200)
        self.assertTrue(data["ok"])
        self.assertIn("receipt", data)

    def test_error_shape(self) -> None:
        status, data = _json(self.url + "/api/unknown", {})
        self.assertEqual(status, 404)
        self.assertFalse(data["ok"])
        self.assertIn("code", data["error"])
        self.assertIn("message", data["error"])


if __name__ == "__main__":
    unittest.main()
