#!/usr/bin/env python3
"""Minimal stdio MCP server for the aiui design-first workflow.

The server is a thin, safe wrapper around the CLI: tool definitions come from
``aiui mcp-manifest`` (so they cannot drift), arguments are passed as an argv
list (never through a shell), and command output is returned as JSON text.

    python3 middleware/tooling/mcp/server.py

Client config:

    {"mcpServers":{"aiui":{
      "command":"python3",
      "args":["<component>/middleware/tooling/mcp/server.py"],
      "env":{"AIUI_PROJECT":"<project>"}
    }}}
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "middleware" / "generator"))

from aiui import version_string  # noqa: E402
from aiui.mcp_manifest import manifest  # noqa: E402

PROTOCOL = "2024-11-05"
DEFAULT_PROJECT = os.environ.get("AIUI_PROJECT", os.getcwd())
RUNNING = True


def send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def tool_specs() -> list[dict[str, Any]]:
    # ``command`` is internal; MCP clients only need name/description/schema.
    return [
        {"name": t["name"], "description": t["description"], "inputSchema": t["inputSchema"]}
        for t in manifest()["tools"]
    ]


def _tool(name: str) -> dict[str, Any]:
    for tool in manifest()["tools"]:
        if tool["name"] == name:
            return tool
    raise KeyError(name)


def _expand(name: str, args: dict[str, Any]) -> list[str]:
    tool = _tool(name)
    tokens = str(tool["command"]).split()
    out: list[str] = []
    for token in tokens:
        if token == "{inputs}":
            items = args.get("inputs")
            if not isinstance(items, list) or not items:
                raise ValueError("inputs must be a non-empty array")
            out.extend(str(item) for item in items)
        elif token == "{render_flag}":
            if args.get("render"):
                out.append("--render")
        elif token == "{check_flag}":
            if args.get("check"):
                out.append("--check")
        elif token.startswith("{") and token.endswith("}"):
            key = token[1:-1]
            value = args.get(key)
            if value is None or value == "" or value is False:
                raise ValueError(f"missing required argument: {key}")
            out.append(str(value))
        else:
            out.append(token)
    if name == "aiui_design_preview" and args.get("set"):
        pairs = ",".join(f"{k}:{v}" for k, v in (args["set"] or {}).items())
        if pairs:
            out += ["--set", pairs]
    return out


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    try:
        tool = _tool(name)
    except KeyError:
        return {"content": [{"type": "text", "text": f"unknown tool: {name}"}], "isError": True}

    if name == "aiui_design_approve":
        if not args.get("user_confirmed"):
            return {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            {
                                "ok": False,
                                "error": {
                                    "code": "E_CONFIRM",
                                    "message": "user_confirmed must be true",
                                    "hint": "ask the user, quote their exact approval words, then call again",
                                },
                            },
                            ensure_ascii=False,
                        ),
                    }
                ],
                "isError": True,
            }

    project = str(Path(args.get("project") or DEFAULT_PROJECT).expanduser().resolve())
    args = dict(args)
    args["project"] = project

    try:
        argv = _expand(name, args)
    except ValueError as exc:
        return {
            "content": [{"type": "text", "text": json.dumps({"ok": False, "error": {"code": "E_ARGS", "message": str(exc)}}, ensure_ascii=False)}],
            "isError": True,
        }

    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "middleware" / "generator") + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    try:
        proc = subprocess.run(
            [sys.executable, "-m", "aiui", *argv],
            capture_output=True,
            text=True,
            cwd=project if Path(project).is_dir() else None,
            env=env,
            timeout=180,
        )
    except subprocess.TimeoutExpired:
        return {
            "content": [{"type": "text", "text": json.dumps({"ok": False, "error": {"code": "E_TIMEOUT", "message": "tool timed out"}}, ensure_ascii=False)}],
            "isError": True,
        }

    text = proc.stdout.strip() or proc.stderr.strip()
    if not text:
        text = json.dumps({"ok": proc.returncode == 0}, ensure_ascii=False)
    return {"content": [{"type": "text", "text": text}], "isError": proc.returncode != 0}


def handle(req: dict[str, Any]) -> None:
    global RUNNING
    method = req.get("method")
    req_id = req.get("id")
    is_notification = req_id is None

    if method == "initialize":
        send(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": (req.get("params") or {}).get("protocolVersion") or PROTOCOL,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "aiui", "version": version_string()},
                },
            }
        )
        return
    if method in ("notifications/initialized", "initialized", "notifications/cancelled"):
        return
    if method == "ping":
        if not is_notification:
            send({"jsonrpc": "2.0", "id": req_id, "result": {}})
        return
    if method == "shutdown":
        if not is_notification:
            send({"jsonrpc": "2.0", "id": req_id, "result": None})
        RUNNING = False
        return
    if method == "tools/list":
        if not is_notification:
            send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": tool_specs()}})
        return
    if method == "tools/call":
        params = req.get("params") or {}
        result = call_tool(params.get("name", ""), params.get("arguments") or {})
        if not is_notification:
            send({"jsonrpc": "2.0", "id": req_id, "result": result})
        return
    if not is_notification:
        send({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"method not found: {method}"}})


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            continue
        for req in message if isinstance(message, list) else [message]:
            if isinstance(req, dict):
                handle(req)
        if not RUNNING:
            break
    return 0


if __name__ == "__main__":
    sys.exit(main())
