"""MCP stdio smoke tests (no browser, no network)."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SERVER = ROOT / "middleware" / "tooling" / "mcp" / "server.py"
FIXTURE = ROOT / "test_examples" / "demo-2s"


def rpc(lines: list[dict]) -> list[dict]:
    payload = "\n".join(json.dumps(line) for line in lines) + "\n"
    proc = subprocess.run(
        [sys.executable, str(SERVER)],
        input=payload,
        capture_output=True,
        text=True,
        cwd=str(ROOT),
        timeout=60,
    )
    out = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


class TestMCP(unittest.TestCase):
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
        self.assertIn("aiui_design_approve", names)
        self.assertEqual(len(names), 22)

    def test_status_tool(self) -> None:
        messages = rpc(
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "aiui_status", "arguments": {"project": str(FIXTURE)}},
                },
            ]
        )
        result = next(m for m in messages if m.get("id") == 2)["result"]
        self.assertFalse(result["isError"])
        data = json.loads(result["content"][0]["text"])
        self.assertIn(data["stage"], ("approved", "extracted", "generated", "verified", "accepted"))

    def test_approve_requires_user_confirmation(self) -> None:
        messages = rpc(
            [
                {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {
                        "name": "aiui_design_approve",
                        "arguments": {
                            "project": str(FIXTURE),
                            "by": "tester",
                            "confirmation": "not a user",
                        },
                    },
                },
            ]
        )
        result = next(m for m in messages if m.get("id") == 2)["result"]
        self.assertTrue(result["isError"])
        self.assertIn("E_CONFIRM", result["content"][0]["text"])


if __name__ == "__main__":
    unittest.main()
