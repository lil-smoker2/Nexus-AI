from __future__ import annotations
import json
import os
import subprocess
import sys
import threading
from typing import Any, Dict, Optional
from ..common import _ok, _err

_HACK_PROC: Optional[subprocess.Popen] = None
_HACK_LOCK = threading.Lock()
def _hack_client() -> subprocess.Popen:
    """Get or start the MCP server subprocess."""
    global _HACK_PROC
    if _HACK_PROC is not None and _HACK_PROC.poll() is None:
        return _HACK_PROC
    mcp_path = os.path.join(os.path.dirname(__file__), "..", "..", "..", "hack", "mcp_server.py")
    mcp_path = os.path.abspath(mcp_path)
    _HACK_PROC = subprocess.Popen(
        [sys.executable, mcp_path],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )
    # Initialize the MCP session
    _hack_rpc("initialize", {})
    _hack_rpc("notifications/initialized", {}, notify=True)
    return _HACK_PROC

def _hack_rpc(method: str, params: dict, notify: bool = False, req_id: int = 1) -> dict:
    """Send a JSON-RPC request to the MCP server and read one response."""
    proc = _hack_client()
    assert proc.stdin is not None and proc.stdout is not None
    msg = {"jsonrpc": "2.0", "method": method, "params": params}
    if not notify:
        msg["id"] = req_id
    proc.stdin.write(json.dumps(msg) + "\n")
    proc.stdin.flush()
    if notify:
        return {}
    line = proc.stdout.readline()
    if not line:
        err = proc.stderr.read() if proc.stderr else ""
        raise RuntimeError(f"MCP server closed stream ({err.strip()})")
    return json.loads(line)

def _hack_list(a: Dict[str, Any]) -> Dict[str, Any]:
    """List available shell scripts in hack/."""
    try:
        result = _hack_rpc("tools/list", {})
        tools = result.get("result", {}).get("tools", [])
        scripts = []
        for t in tools:
            if t.get("name") == "list_scripts":
                pass
        # Call list_scripts tool specifically
        result = _hack_rpc("tools/call", {"name": "list_scripts", "arguments": {}})
        return result.get("result", result)
    except Exception as e:
        return _err(f"hack_list: {e}")

def _hack_request_permission(a: Dict[str, Any]) -> Dict[str, Any]:
    """Request permission to run a script. Does NOT execute."""
    script = a.get("script")
    args = a.get("args", [])
    if not script:
        return _err("hack_request_permission: 'script' required")
    result = _hack_rpc("tools/call", {"name": "hack_request_permission", "arguments": {"script": script, "args": args}})
    return result.get("result", result)

def _hack_approve(a: Dict[str, Any]) -> Dict[str, Any]:
    """Approve and execute a pending request."""
    request_id = a.get("request_id")
    if not request_id:
        return _err("hack_approve: 'request_id' required")
    result = _hack_rpc("tools/call", {"name": "hack_approve", "arguments": {"request_id": request_id}})
    return result.get("result", result)

def _hack_check_permission(a: Dict[str, Any]) -> Dict[str, Any]:
    """Check status of a pending request."""
    request_id = a.get("request_id")
    if not request_id:
        return _err("hack_check_permission: 'request_id' required")
    result = _hack_rpc("tools/call", {"name": "hack_check_permission", "arguments": {"request_id": request_id}})
    return result.get("result", result)
