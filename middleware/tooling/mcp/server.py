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

The ``aiui_live_*`` tools proxy to a running ``aiui live`` console (LIVE-API v1;
default ``http://127.0.0.1:8787``, override with ``AIUI_LIVE_URL``).  This server
never starts a session and never approves; approval is human-only in the console.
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

#: Live tools never start a session here: they shell out to `aiui live ... --url`,
#: which talks to the already-running console (LIVE-API v1).  The default URL can
#: be overridden per call or with AIUI_LIVE_URL.
LIVE_DEFAULT_URL = "http://127.0.0.1:8787"
LIVE_TOOLS = {
    "aiui_live_status",
    "aiui_live_send",
    "aiui_live_shot",
    "aiui_live_scenario",
    "aiui_live_inspect",
    "aiui_live_apply",
}
REQUEST_APPROVAL = "aiui_design_request_approval"


def send(message: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def _text_result(payload: dict[str, Any], *, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
        "isError": is_error,
    }


def _default_live_url(raw: Any = None) -> str:
    url = str(raw or "").strip() or os.environ.get("AIUI_LIVE_URL") or LIVE_DEFAULT_URL
    return url.rstrip("/")


def _probe_live(url: str) -> dict[str, Any]:
    """Best-effort GET /api/status so request_approval can report the session."""
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(url + "/api/status", timeout=2.0) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return {"running": False, "reason": str(getattr(exc, "reason", exc))}
    return {
        "running": bool(isinstance(data, dict) and data.get("ok")),
        "session": data.get("session") if isinstance(data, dict) else None,
        "project": data.get("project") if isinstance(data, dict) else None,
    }


def _arg_text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


def _set_pairs(value: Any) -> str:
    if not isinstance(value, dict):
        raise ValueError("set must be an object")
    return ",".join(f"{key}:{_arg_text(item)}" for key, item in value.items())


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
        elif token.startswith("{json:"):
            key = token[len("{json:"):-1]
            value = args.get(key)
            if value is None:
                raise ValueError(f"missing required argument: {key}")
            out.append(json.dumps(value, ensure_ascii=False, separators=(",", ":")))
        elif token == "{shot_args}":
            if args.get("screen"):
                out += ["--screen", str(args["screen"])]
            if args.get("set"):
                out += ["--set", _set_pairs(args["set"])]
        elif token == "{scenario_args}":
            if not any(args.get(key) for key in ("name", "steps", "record")):
                raise ValueError("scenario needs name, steps or record")
            if args.get("name"):
                out += ["--name", str(args["name"])]
            if args.get("steps"):
                out += ["--steps", _arg_text(args["steps"])]
            if args.get("record"):
                out += ["--record", str(args["record"])]
            if args.get("save"):
                out += ["--save", str(args["save"])]
        elif token.startswith("{") and token.endswith("}"):
            key = token[1:-1]
            value = args.get(key)
            if value is None or value == "" or value is False:
                raise ValueError(f"missing required argument: {key}")
            out.append(_arg_text(value))
        else:
            out.append(token)
    if name == "aiui_design_preview" and args.get("set"):
        pairs = ",".join(f"{k}:{v}" for k, v in (args["set"] or {}).items())
        if pairs:
            out += ["--set", pairs]
    return out


def call_tool(name: str, args: dict[str, Any]) -> dict[str, Any]:
    try:
        _tool(name)
    except KeyError:
        return {"content": [{"type": "text", "text": f"unknown tool: {name}"}], "isError": True}

    if name == REQUEST_APPROVAL:
        # Never approves: only tells the agent where the human must approve.
        url = _default_live_url(args.get("url"))
        probe = _probe_live(url)
        payload: dict[str, Any] = {
            "ok": True,
            "console_url": url + "/",
            "running": probe.get("running", False),
            "session": probe.get("session"),
            "instructions": (
                "Ask the human to open console_url, review the live device, then type "
                "their approval words and click Approve. The agent must never run "
                "`aiui design approve` or POST /api/approve on the user's behalf."
            ),
        }
        if not payload["running"]:
            payload["how_to_start"] = "aiui live --project <dir>"
            payload["reason"] = probe.get("reason")
        return _text_result(payload)

    if name in LIVE_TOOLS:
        args = dict(args)
        if not args.get("url"):
            args["url"] = _default_live_url()
        if name == "aiui_live_send" and "value" not in args:
            args["value"] = 0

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
