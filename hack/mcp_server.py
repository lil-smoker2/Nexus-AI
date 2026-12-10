#!/usr/bin/env python3
"""Aura Hack MCP Server — stdio-based MCP server for shell script execution.

All shell execution is gated behind an explicit permission flow:
  1. Client calls `hack_request_permission` → creates a pending request (no execution)
  2. Client calls `hack_approve` with the request ID → executes the script and returns output

Scripts live in the `hack/` directory next to this server. Only `.sh` files in that
directory are executable — arbitrary shell strings are never accepted.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional

HACK_DIR = Path(__file__).resolve().parent
PENDING_FILE = HACK_DIR / ".pending_permissions.json"


def _load_pending() -> Dict[str, Any]:
    try:
        return json.loads(PENDING_FILE.read_text())
    except Exception:
        return {}


def _save_pending(data: Dict[str, Any]) -> None:
    PENDING_FILE.write_text(json.dumps(data, indent=2))


def _list_scripts() -> list[dict]:
    """List all executable .sh scripts in hack/."""
    scripts: list[dict] = []
    if HACK_DIR.is_dir():
        for f in sorted(HACK_DIR.glob("*.sh")):
            scripts.append({
                "name": f.name,
                "path": str(f),
                "executable": os.access(f, os.X_OK),
            })
    return scripts


def _rpc_response(id_: Any, result: Any = None, error: Any = None) -> dict:
    resp: dict[str, Any] = {"jsonrpc": "2.0", "id": id_}
    if error is not None:
        resp["error"] = error
    else:
        resp["result"] = result
    return resp


def _handle_list_scripts(_params: dict) -> dict:
    return {"scripts": _list_scripts()}


def _handle_request_permission(params: dict) -> dict:
    """Create a pending permission request. Does NOT execute anything."""
    script = params.get("script")
    args = params.get("args", [])
    if not script or not isinstance(script, str):
        return {"error": "Missing 'script' parameter"}

    # Validate the script exists in hack/
    scripts = {s["name"]: s for s in _list_scripts()}
    if script not in scripts:
        return {"error": f"Script '{script}' not found in hack/ directory"}

    import uuid

    request_id = str(uuid.uuid4())
    pending = _load_pending()
    pending[request_id] = {
        "script": script,
        "args": args if isinstance(args, list) else [str(args)],
        "status": "pending",
    }
    _save_pending(pending)
    return {
        "request_id": request_id,
        "script": script,
        "args": pending[request_id]["args"],
        "status": "pending",
        "message": f"Permission requested to run '{script}'. Call hack_approve with request_id='{request_id}' to execute.",
    }


def _handle_approve(params: dict) -> dict:
    """Approve a pending request and execute the script."""
    request_id = params.get("request_id")
    if not request_id:
        return {"error": "Missing 'request_id' parameter"}

    pending = _load_pending()
    if request_id not in pending:
        return {"error": f"No pending request with id '{request_id}'"}

    entry = pending[request_id]
    if entry.get("status") != "pending":
        return {"error": f"Request '{request_id}' already {entry.get('status')}"}

    script_name = entry["script"]
    args = entry.get("args", [])

    # Resolve script path
    scripts = {s["name"]: s for s in _list_scripts()}
    if script_name not in scripts:
        return {"error": f"Script '{script_name}' no longer exists"}

    script_path = scripts[script_name]["path"]
    cmd = [script_path] + args

    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=60,
            cwd=str(HACK_DIR),
        )
        output = {
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }

        # Mark as completed
        entry["status"] = "completed"
        entry["result"] = output
        _save_pending(pending)

        return {
            "request_id": request_id,
            "script": script_name,
            "executed": True,
            **output,
        }
    except subprocess.TimeoutExpired:
        entry["status"] = "timeout"
        _save_pending(pending)
        return {
            "request_id": request_id,
            "script": script_name,
            "error": "Script timed out after 60 seconds",
            "returncode": -1,
        }
    except Exception as e:
        entry["status"] = "error"
        _save_pending(pending)
        return {"request_id": request_id, "script": script_name, "error": str(e)}


def _handle_check_permission(params: dict) -> dict:
    """Check the status of a pending request."""
    request_id = params.get("request_id")
    if not request_id:
        return {"error": "Missing 'request_id' parameter"}
    pending = _load_pending()
    if request_id not in pending:
        return {"exists": False}
    entry = pending[request_id]
    return {"exists": True, "request_id": request_id, **entry}


TOOLS = {
    "list_scripts": _handle_list_scripts,
    "hack_request_permission": _handle_request_permission,
    "hack_approve": _handle_approve,
    "hack_check_permission": _handle_check_permission,
}


def _handle_initialize(params: dict) -> dict:
    return {
        "protocolVersion": "2024-11-05",
        "capabilities": {"tools": {}},
        "serverInfo": {"name": "aura-hack-mcp", "version": "1.0.0"},
    }


def _handle_tools_list(params: dict) -> dict:
    return {
        "tools": [
            {
                "name": "list_scripts",
                "description": "List available shell scripts in hack/",
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "hack_request_permission",
                "description": "Request permission to run a shell script (no execution yet). Returns a request_id.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "script": {"type": "string", "description": "Script name (e.g. sysinfo.sh)"},
                        "args": {"type": "array", "items": {"type": "string"}, "description": "Command-line arguments"},
                    },
                    "required": ["script"],
                },
            },
            {
                "name": "hack_approve",
                "description": "Approve and execute a previously requested script. Requires request_id from hack_request_permission.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "request_id": {"type": "string", "description": "Request ID from hack_request_permission"},
                    },
                    "required": ["request_id"],
                },
            },
            {
                "name": "hack_check_permission",
                "description": "Check status of a pending permission request.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "request_id": {"type": "string"},
                    },
                    "required": ["request_id"],
                },
            },
        ]
    }


def _handle_tools_call(params: dict) -> dict:
    name = params.get("name")
    arguments = params.get("arguments", {}) or {}
    handler = TOOLS.get(name)
    if handler is None:
        return {"error": f"Unknown tool '{name}'"}
    try:
        return handler(arguments)
    except Exception as e:
        return {"error": str(e)}


def main() -> None:
    # stdio loop: read JSON-RPC requests line by line, write responses
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}) + "\n")
            sys.stdout.flush()
            continue

        id_ = msg.get("id")
        method = msg.get("method")
        params = msg.get("params", {}) or {}

        if method == "initialize":
            result = _handle_initialize(params)
        elif method == "tools/list":
            result = _handle_tools_list(params)
        elif method == "tools/call":
            result = _handle_tools_call(params)
        elif method == "notifications/initialized":
            # Acknowledge, no response needed
            continue
        else:
            result = {"error": {"code": -32601, "message": f"Method not found: {method}"}}

        # Only send responses for requests that have an id and produce a result
        if id_ is not None or "error" in (result or {}):
            sys.stdout.write(json.dumps(_rpc_response(id_, result=result)) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()
