"""CLI tests for ``aiui live`` and the LIVE-API client commands.

The session is the real ``middleware/generator/aiui/live_api.py`` server with the
in-process stub transport (no simulator, no browser).  ``aiui live`` itself blocks
on purpose; these tests cover the attach subcommands
``status|send|shot|scenario|inspect|apply`` and their ``--json`` shapes.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import select
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[3]
for candidate in (ROOT / "middleware" / "generator", ROOT):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from aiui import cli  # noqa: E402
from middleware.generator.aiui import live_api  # noqa: E402

FIXTURE = ROOT / "test_examples" / "ui-markup" / "app.ui.xml"


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class LiveCliTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="aiui-cli-live-"))
        (self.tmp / "design").mkdir(parents=True)
        shutil.copy(FIXTURE, self.tmp / "design" / "app.ui.xml")
        self.server = live_api.start(self.tmp, sim="stub")
        self.url = self.server.url

    def tearDown(self) -> None:
        self.server.shutdown()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # -- helpers ---------------------------------------------------------
    def run_cli(self, *argv: str) -> tuple[int, str, str]:
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = cli.main(list(argv))
        return code, stdout.getvalue(), stderr.getvalue()

    def run_json(self, *argv: str) -> tuple[int, dict]:
        code, stdout, stderr = self.run_cli(*argv)
        self.assertTrue(stdout.strip(), f"no JSON on stdout (stderr={stderr!r})")
        return code, json.loads(stdout)

    # -- status ----------------------------------------------------------
    def test_status_json(self) -> None:
        code, data = self.run_json("live", "status", "--url", self.url, "--json")
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        for key in ("session", "project", "stage", "lvgl_version", "spec_sha256",
                    "ui_bin_sha256", "build_sha256", "reload", "sim"):
            self.assertIn(key, data)
        self.assertEqual(data["stage"], "live")
        self.assertEqual(data["lvgl_version"], "9.5.0")
        self.assertEqual(data["session"]["id"], self.server.session.session["id"])

    def test_status_human_output(self) -> None:
        code, stdout, _stderr = self.run_cli("live", "status", "--url", self.url)
        self.assertEqual(code, 0)
        self.assertIn("session:", stdout)
        self.assertIn("spec:", stdout)

    def test_leading_json_flag_is_preserved(self) -> None:
        # `aiui live --json status` must also be machine-readable.
        code, data = self.run_json("live", "--json", "status", "--url", self.url)
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])

    def test_url_env_fallback(self) -> None:
        env = {"AIUI_LIVE_URL": self.url}
        with mock.patch.dict(os.environ, env, clear=False):
            code, data = self.run_json("live", "status", "--json")
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])

    # -- send / shot / inspect ------------------------------------------
    def test_send_json_updates_state(self) -> None:
        code, data = self.run_json(
            "live", "send", "--url", self.url, "--kind", "cmd", "--name", "TEMP_UP",
            "--value", "0", "--json",
        )
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        self.assertEqual(data["state"]["subjects"]["target_c"], 22)
        self.assertIn("seq", data["state"])

    def test_shot_json_saves_file(self) -> None:
        code, data = self.run_json(
            "live", "shot", "--url", self.url, "--name", "home_idle",
            "--set", "target_c:22", "--json",
        )
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        self.assertTrue(data["file"].endswith("design/shots/home_idle.png"))
        self.assertGreater(data["width"], 0)
        self.assertGreater(data["height"], 0)
        self.assertEqual(len(data["sha256"]), 64)
        self.assertTrue((self.tmp / data["file"]).is_file())

    def test_inspect_json(self) -> None:
        state = self.server.session.state()
        tree = self.server.session.tree()
        screen = next(s for s in tree["screens"] if s["id"] == state["screen"])
        # inspect() hit-tests the widget list in reverse, so the last widget is
        # the topmost one under its own rect center.
        widget = next(
            w for w in reversed(screen["widgets"])
            if (w.get("rect") or [0, 0, 0, 0])[2] > 0 and (w.get("rect") or [0, 0, 0, 0])[3] > 0
        )
        rect = widget["rect"]
        cx, cy = rect[0] + rect[2] // 2, rect[1] + rect[3] // 2
        code, data = self.run_json(
            "live", "inspect", "--url", self.url, "--x", str(cx), "--y", str(cy), "--json",
        )
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        self.assertIn("id", data)
        self.assertIn("source", data)
        self.assertIn("rect", data)
        self.assertEqual(data["rect"], rect)
        self.assertEqual(data["id"], widget["name"])

    # -- scenario / apply ------------------------------------------------
    def test_scenario_json(self) -> None:
        code, data = self.run_json("live", "scenario", "--url", self.url, "--name", "temp_buttons", "--json")
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        self.assertTrue(data["pass"])
        self.assertGreater(data["checks"], 0)
        self.assertEqual(data["failures"], [])

    def test_scenario_record_stop_json(self) -> None:
        code, data = self.run_json("live", "scenario", "--url", self.url, "--record", "start", "--json")
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        code, data = self.run_json(
            "live", "scenario", "--url", self.url, "--record", "stop",
            "--save", "design/traces/live-cli.json", "--json",
        )
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        self.assertTrue(data["file"].endswith(".json"))

    def test_apply_json(self) -> None:
        ops = [{"op": "set-attr", "node": "btn_plus", "name": "text", "value": "Add"}]
        code, data = self.run_json("live", "apply", "--url", self.url, "--ops", json.dumps(ops), "--json")
        self.assertEqual(code, 0)
        self.assertTrue(data["ok"])
        self.assertEqual(len(data["spec_sha256"]), 64)
        self.assertTrue(data["reload"]["ok"])
        self.assertIn("diagnostics", data)
        # The edit really landed in the markup.
        self.assertIn('text="Add"', (self.tmp / "design" / "app.ui.xml").read_text(encoding="utf-8"))

    def test_apply_requires_ops(self) -> None:
        code, stdout, _stderr = self.run_cli("live", "apply", "--url", self.url, "--json")
        self.assertEqual(code, 2)
        data = json.loads(stdout)
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"]["code"], "E_ARGS")

    # -- server start ----------------------------------------------------
    def test_live_start_json_banner_and_attach(self) -> None:
        """`aiui live --json` prints a parseable banner, then serves; attach works."""
        env = dict(os.environ)
        env["PYTHONPATH"] = str(ROOT / "middleware" / "generator")
        env.pop("AIUI_LIVE_URL", None)
        proc = subprocess.Popen(
            [sys.executable, "-m", "aiui", "live", "--project", str(self.tmp),
             "--port", "0", "--sim", "stub", "--json"],
            cwd=str(ROOT), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        try:
            ready, _, _ = select.select([proc.stdout], [], [], 20)
            self.assertTrue(ready, "aiui live --json printed no banner within 20s")
            banner = json.loads(proc.stdout.readline())
            self.assertTrue(banner["ok"])
            self.assertTrue(banner["url"].startswith("http://127.0.0.1:"))
            self.assertTrue(banner["url"].endswith("/"))
            self.assertEqual(banner["sim"], "StubTransport")
            code, data = self.run_json("live", "status", "--url", banner["url"], "--json")
            self.assertEqual(code, 0)
            self.assertTrue(data["ok"])
            self.assertEqual(data["session"]["id"], banner["session"]["id"])
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:  # pragma: no cover - defensive
                proc.kill()
                proc.wait()
            proc.communicate()

    # -- errors ----------------------------------------------------------
    def test_status_without_session(self) -> None:
        url = f"http://127.0.0.1:{free_port()}"
        code, data = self.run_json("live", "status", "--url", url, "--json")
        self.assertEqual(code, 2)
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"]["code"], "LIVE_NO_SESSION")
        self.assertIn("aiui live", data["error"]["hint"])

    def test_server_error_code_is_preserved(self) -> None:
        ops = [{"op": "set-attr", "node": "does_not_exist", "name": "text", "value": "x"}]
        code, data = self.run_json("live", "apply", "--url", self.url, "--ops", json.dumps(ops), "--json")
        self.assertEqual(code, 1)
        self.assertFalse(data["ok"])
        self.assertEqual(data["error"]["code"], "LIVE_BAD_REQUEST")
        # A failed apply must leave the markup untouched.
        self.assertEqual(
            hashlib.sha256((self.tmp / "design" / "app.ui.xml").read_bytes()).hexdigest(),
            hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
        )

    # -- manifest --------------------------------------------------------
    def test_mcp_manifest_matches_live_contract(self) -> None:
        code, data = self.run_json("mcp-manifest", "--json")
        self.assertEqual(code, 0)
        names = [tool["name"] for tool in data["tools"]]
        self.assertEqual(len(names), 28)
        self.assertNotIn("aiui_design_approve", names)
        self.assertIn("aiui_design_request_approval", names)
        for name in ("aiui_live_status", "aiui_live_send", "aiui_live_shot",
                     "aiui_live_scenario", "aiui_live_inspect", "aiui_live_apply"):
            self.assertIn(name, names)


if __name__ == "__main__":
    unittest.main()
