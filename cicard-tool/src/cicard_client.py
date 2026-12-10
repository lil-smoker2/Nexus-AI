#!/usr/bin/env python3
"""Cicard client — Aura-side HTTP client for the standalone cicard-tool.

This client lives inside the Aura backend process. It talks to the cicard
server (port 8099, localhost only) over HTTP with a short timeout. If cicard
is offline, unreachable, or returns garbage, every method returns
{"ok": False, "error": "cicard unavailable: ..."} and Aura continues normally.

Design principle (see PROJECT_OVERVIEW.md): cicard is completely decoupled.
A cicard failure must never crash or degrade the Aura chat AI.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

BASE_URL = "http://127.0.0.1:8099"
TIMEOUT_SECONDS = 5  # hard cap: Aura never waits on cicard longer than this


def _post(tool: str, params: Dict[str, Any], timeout: Optional[float] = None) -> Dict[str, Any]:
    """POST a design request to the cicard server. Never raises."""
    timeout = TIMEOUT_SECONDS if timeout is None else timeout
    url = f"{BASE_URL}/{tool}"
    data = json.dumps(params).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        # Server responded with an error status — read the structured body.
        try:
            body = e.read().decode("utf-8", errors="replace")
            parsed = json.loads(body)
            if isinstance(parsed, dict):
                return parsed
        except Exception:
            pass
        return {"ok": False, "error": f"cicard unavailable: HTTP {e.code} {e.reason}"}
    except Exception as e:  # connection refused, timeout, DNS, etc.
        return {"ok": False, "error": f"cicard unavailable: {type(e).__name__}: {e}"}

    try:
        parsed = json.loads(body)
    except Exception:
        return {"ok": False, "error": "cicard unavailable: invalid JSON response"}
    if not isinstance(parsed, dict):
        return {"ok": False, "error": "cicard unavailable: malformed response"}
    return parsed


def _get_health(timeout: float = 3.0) -> Dict[str, Any]:
    """GET /health from the cicard server. Never raises."""
    url = f"{BASE_URL}/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except Exception as e:
        return {"ok": False, "error": f"cicard unavailable: {type(e).__name__}: {e}"}
    try:
        parsed = json.loads(body)
    except Exception:
        return {"ok": False, "error": "cicard unavailable: invalid JSON response"}
    if not isinstance(parsed, dict):
        return {"ok": False, "error": "cicard unavailable: malformed response"}
    return parsed


def health() -> Dict[str, Any]:
    return _get_health()


def pcb_design(goal: str, components: list, constraints: Optional[dict] = None) -> Dict[str, Any]:
    return _post("pcb_design", {
        "goal": goal,
        "components": components,
        "constraints": constraints or {},
    })


def electronic_system(goal: str, subsystems: list, enclosure: Optional[dict] = None) -> Dict[str, Any]:
    return _post("electronic_system", {
        "goal": goal,
        "subsystems": subsystems,
        "enclosure": enclosure or {},
    })


def building_model(goal: str, size: Optional[dict] = None, mounting: Optional[dict] = None,
                   pcb_ref: Optional[str] = None) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "goal": goal,
        "size": size or {},
        "mounting": mounting or {},
    }
    if pcb_ref is not None:
        params["pcb_ref"] = pcb_ref
    return _post("building_model", params)


def compound_model(goal: str, pcb_design_id: Optional[str] = None,
                   enclosure_id: Optional[str] = None) -> Dict[str, Any]:
    params: Dict[str, Any] = {"goal": goal}
    if pcb_design_id is not None:
        params["pcb_design_id"] = pcb_design_id
    if enclosure_id is not None:
        params["enclosure_id"] = enclosure_id
    return _post("compound_model", params)


def is_available(timeout: float = 2.0) -> bool:
    """True if cicard is online and healthy. Never raises."""
    h = _get_health(timeout=timeout)
    return bool(h.get("ok"))
