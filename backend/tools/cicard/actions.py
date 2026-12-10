"""Cicard design-tool actions — Aura-side wrappers around the cicard client.

These call the standalone cicard server (port 8099) via cicard_client.py.
If cicard is offline, every handler returns a structured error and Aura
continues normally — cicard can never crash the chat.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict

from ..common import _err, _ok

_CICARD_SRC = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "..", "cicard-tool", "src")
)
if _CICARD_SRC not in sys.path:
    sys.path.insert(0, _CICARD_SRC)


def _client():
    import cicard_client

    return cicard_client


def _cicard_health(a: Dict[str, Any]) -> Dict[str, Any]:
    return _client().health()


def _pcb_design(a: Dict[str, Any]) -> Dict[str, Any]:
    goal = a.get("goal", "")
    components = a.get("components", [])
    constraints = a.get("constraints") or {}
    if not isinstance(goal, str) or not goal.strip():
        return _err("pcb_design: 'goal' required")
    if not isinstance(components, list):
        return _err("pcb_design: 'components' must be a list")
    return _client().pcb_design(goal, components, constraints)


def _electronic_system(a: Dict[str, Any]) -> Dict[str, Any]:
    goal = a.get("goal", "")
    subsystems = a.get("subsystems", [])
    enclosure = a.get("enclosure") or {}
    if not isinstance(goal, str) or not goal.strip():
        return _err("electronic_system: 'goal' required")
    if not isinstance(subsystems, list):
        return _err("electronic_system: 'subsystems' must be a list")
    return _client().electronic_system(goal, subsystems, enclosure)


def _building_model(a: Dict[str, Any]) -> Dict[str, Any]:
    goal = a.get("goal", "")
    size = a.get("size") or {}
    mounting = a.get("mounting") or {}
    pcb_ref = a.get("pcb_ref")
    if not isinstance(goal, str) or not goal.strip():
        return _err("building_model: 'goal' required")
    return _client().building_model(goal, size, mounting, pcb_ref)


def _compound_model(a: Dict[str, Any]) -> Dict[str, Any]:
    goal = a.get("goal", "")
    pcb_design_id = a.get("pcb_design_id")
    enclosure_id = a.get("enclosure_id")
    if not isinstance(goal, str) or not goal.strip():
        return _err("compound_model: 'goal' required")
    return _client().compound_model(goal, pcb_design_id, enclosure_id)
