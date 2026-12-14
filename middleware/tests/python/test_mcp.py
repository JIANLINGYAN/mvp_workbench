"""MCP stdio smoke tests (no browser, no network).

Covers the live-tool surface added by workstream G:

* the live tools exist and proxy to the LIVE-API HTTP console;
* ``aiui_design_approve`` is gone (agents cannot self-approve);
* ``aiui_design_request_approval`` only returns the console URL;
* live tools fail with ``LIVE_NO_SESSION`` when no console is listening;
* ``middleware/tooling/mcp/server.py`` stays standard-library only.

The live console is the committed P0.6 ``ui_live_stub`` (or a real in-process
``live_api`` session in the CLI tests), so no simulator/browser is needed.
"""

from __future__ import annotations

import ast
import json
import socket
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SERVER = ROOT / "middleware" / "tooling" / "mcp" / "server.py"
FIXTURE = ROOT / "test_examples" / "demo-2s"

TESTS_DIR = ROOT / "middleware" / "tests" / "python"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from fixtures import ui_live_stub  # noqa: E402

LIVE_TOOLS = {
    "aiui_live_status",
    "aiui_live_send",
    "aiui_live_shot",
    "aiui_live_scenario",
    "aiui_live_inspect",
    "aiui_live_apply",
}


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def rpc(lines: list[dict], env: dict[str, str] | None = None) -> list[dict]:
    payload = "\n".join(json.dumps(line) for line in lines) + "\n"
    proc = subprocess.run(
        [sys.executable, str(SERVER)],
        input=payload,
        capture_output=True,
        text=True,
        cwd=str(ROOT),
        timeout=120,
        env=env,
    )
    out = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


def call_tool(tool: str, arguments: dict) -> dict:
    """One initialize + one tools/call, returning the tool result."""
    messages = rpc(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {"name": tool, "arguments": arguments},
            },
        ]
    )
    return next(m for m in messages if m.get("id") == 2)["result"]


def tool_payload(result: dict) -> dict:
    return json.loads(result["content"][0]["text"])


class TestMCP(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.stub, cls.stub_thread, cls.stub_url = ui_live_stub.start(port=0)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.stub.shutdown()
        cls.stub.server_close()

    def test_initialize_and_tools_list(self) -> None:
        messages = rpc(
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            ]
        )
        init = next(m for m in messages if m.get("id") == 1)
        self.assertEqual(init["result"]["serverInfo"]["name"], "aiui")
        tools = next(m for m in messages if m.get("id") == 2)
        names = {t["name"] for t in tools["result"]["tools"]}
        self.assertIn("aiui_status", names)
        self.assertIn("aiui_design_request_approval", names)
        self.assertTrue(LIVE_TOOLS <= names)
        # No agent-side approval path: the only approval help is the URL.
        self.assertNotIn("aiui_design_approve", names)
        self.assertEqual(len(names), 28)

    def test_status_tool(self) -> None:
        result = call_tool("aiui_status", {"project": str(FIXTURE)})
        self.assertFalse(result["isError"])
        data = tool_payload(result)
        self.assertIn(data["stage"], ("approved", "extracted", "generated", "verified", "accepted"))

    def test_no_approve_tool_exists(self) -> None:
        result = call_tool(
            "aiui_design_approve",
            {"project": str(FIXTURE), "by": "tester", "confirmation": "not a user"},
        )
        self.assertTrue(result["isError"])
        self.assertIn("unknown tool", result["content"][0]["text"])

    def test_request_approval_returns_console_url(self) -> None:
        # With a running console the URL + session id are returned, never a receipt.
        result = call_tool("aiui_design_request_approval", {"url": self.stub_url})
        self.assertFalse(result["isError"])
        data = tool_payload(result)
        self.assertTrue(data["ok"])
        self.assertEqual(data["console_url"], self.stub_url + "/")
        self.assertTrue(data["running"])
        self.assertEqual(data["session"]["id"], "stub-session")
        self.assertNotIn("receipt", data)

    def test_request_approval_without_session_still_returns_url(self) -> None:
        url = f"http://127.0.0.1:{free_port()}"
        result = call_tool("aiui_design_request_approval", {"url": url})
        self.assertFalse(result["isError"])
        data = tool_payload(result)
        self.assertTrue(data["ok"])
        self.assertEqual(data["console_url"], url + "/")
        self.assertFalse(data["running"])
        self.assertIn("how_to_start", data)
        self.assertNotIn("receipt", data)

    def test_live_tools_report_no_session(self) -> None:
        url = f"http://127.0.0.1:{free_port()}"
        calls = {
            "aiui_live_status": {"url": url},
            "aiui_live_send": {"url": url, "kind": "cmd", "name": "TEMP_UP"},
            "aiui_live_shot": {"url": url, "name": "home_idle"},
            "aiui_live_scenario": {"url": url, "name": "temp_buttons"},
            "aiui_live_inspect": {"url": url, "x": 10, "y": 10},
            "aiui_live_apply": {"url": url, "ops": [{"op": "set-attr", "node": "x", "name": "text", "value": "y"}]},
        }
        messages = rpc(
            [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}]
            + [
                {
                    "jsonrpc": "2.0",
                    "id": index,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": arguments},
                }
                for index, (name, arguments) in enumerate(calls.items(), start=2)
            ]
        )
        for index, name in enumerate(calls, start=2):
            result = next(m for m in messages if m.get("id") == index)["result"]
            self.assertTrue(result["isError"], name)
            self.assertIn("LIVE_NO_SESSION", result["content"][0]["text"], name)

    def test_live_tools_proxy_to_session(self) -> None:
        calls = [
            ("aiui_live_status", {"url": self.stub_url}),
            ("aiui_live_shot", {"url": self.stub_url, "name": "home_idle", "set": {"target_c": 22}}),
            ("aiui_live_inspect", {"url": self.stub_url, "x": 200, "y": 110}),
            ("aiui_live_apply", {
                "url": self.stub_url,
                "ops": [{"op": "set-attr", "node": "btn_plus", "name": "text", "value": "Add"}],
            }),
            ("aiui_live_send", {"url": self.stub_url, "kind": "cmd", "name": "TEMP_UP"}),
            ("aiui_live_scenario", {"url": self.stub_url, "name": "temp_buttons"}),
        ]
        messages = rpc(
            [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}]
            + [
                {
                    "jsonrpc": "2.0",
                    "id": index,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": arguments},
                }
                for index, (name, arguments) in enumerate(calls, start=2)
            ]
        )
        payloads = {}
        for index, (name, _arguments) in enumerate(calls, start=2):
            result = next(m for m in messages if m.get("id") == index)["result"]
            self.assertFalse(result["isError"], result["content"][0]["text"])
            payloads[name] = tool_payload(result)

        self.assertEqual(payloads["aiui_live_status"]["lvgl_version"], "9.5.0")
        self.assertEqual(payloads["aiui_live_status"]["session"]["id"], "stub-session")
        self.assertTrue(payloads["aiui_live_shot"]["file"].endswith(".png"))
        self.assertEqual(payloads["aiui_live_shot"]["width"], 480)
        self.assertEqual(payloads["aiui_live_inspect"]["id"], "btn_plus")
        self.assertEqual(payloads["aiui_live_apply"]["spec_sha256"], "0" * 64)
        self.assertTrue(payloads["aiui_live_apply"]["reload"]["ok"])
        self.assertTrue(payloads["aiui_live_send"]["ok"])
        self.assertIn("state", payloads["aiui_live_send"])
        self.assertTrue(payloads["aiui_live_scenario"]["pass"])

    def test_server_is_stdlib_only(self) -> None:
        tree = ast.parse(SERVER.read_text(encoding="utf-8"))
        roots: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                roots.add(node.module.split(".")[0])
        allowed = set(sys.stdlib_module_names) | {"aiui"}
        self.assertEqual(sorted(roots - allowed), [])


if __name__ == "__main__":
    unittest.main()
