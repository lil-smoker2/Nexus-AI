"""Cicard design-tool actions — Aura-side wrappers around the cicard client.

These call the standalone cicard server (port 8099) via cicard_client.py.
If cicard is offline, every handler returns a structured error and Aura
continues normally — cicard can never crash the chat.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict

_PKG_RE = re.compile(
    r"\b(QFN|SOIC|DIP|TQFP|LQFP|BGA|0402|0603|0805|1206|SOT-?23|TO-?220|MSOP|WLCSP)\d*\b",
    re.I,
)


def _footprint_guess(text: Any) -> str:
    m = _PKG_RE.search(str(text or ""))
    return m.group(0).upper() if m else "generic"


def _norm_components(raw: Any) -> list:
    """Accept strings or partial dicts from the model; cicard requires
    objects with name + footprint."""
    out = []
    for c in raw or []:
        if isinstance(c, str):
            name = c.strip()
            if name:
                out.append({"name": name, "footprint": _footprint_guess(name)})
        elif isinstance(c, dict):
            name = c.get("name") or c.get("part") or c.get("footprint") or "component"
            comp = dict(c)
            comp["name"] = str(name)
            if not comp.get("footprint"):
                comp["footprint"] = _footprint_guess(name)
            out.append(comp)
    return out


def _norm_subsystems(raw: Any) -> list:
    out = []
    for s in raw or []:
        if isinstance(s, str):
            if s.strip():
                out.append({"name": s.strip()})
        elif isinstance(s, dict):
            out.append(dict(s))
    return out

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
    components = _norm_components(components)
    constraints = constraints if isinstance(constraints, dict) else {}
    return _client().pcb_design(goal, components, constraints)


def _electronic_system(a: Dict[str, Any]) -> Dict[str, Any]:
    goal = a.get("goal", "")
    subsystems = a.get("subsystems", [])
    enclosure = a.get("enclosure") or {}
    if not isinstance(goal, str) or not goal.strip():
        return _err("electronic_system: 'goal' required")
    if not isinstance(subsystems, list):
        return _err("electronic_system: 'subsystems' must be a list")
    subsystems = _norm_subsystems(subsystems)
    enclosure = enclosure if isinstance(enclosure, dict) else {}
    return _client().electronic_system(goal, subsystems, enclosure)


def _building_model(a: Dict[str, Any]) -> Dict[str, Any]:
    goal = a.get("goal", "")
    size = a.get("size") or {}
    mounting = a.get("mounting") or {}
    pcb_ref = a.get("pcb_ref")
    elements = a.get("elements") or []
    if not isinstance(goal, str) or not goal.strip():
        return _err("building_model: 'goal' required")
    if not isinstance(elements, list):
        return _err("building_model: 'elements' must be a list")
    size = size if isinstance(size, dict) else {}
    mounting = mounting if isinstance(mounting, dict) else {}
    return _client().building_model(goal, size, mounting, pcb_ref, elements or None)


def _cicard_components(a: Dict[str, Any]) -> Dict[str, Any]:
    category = a.get("category") or None
    if category is not None and not isinstance(category, str):
        return _err("cicard_components: 'category' must be a string")
    return _client().electronic_components(category)


def _cicard_arch_components(a: Dict[str, Any]) -> Dict[str, Any]:
    category = a.get("category") or None
    if category is not None and not isinstance(category, str):
        return _err("cicard_arch_components: 'category' must be a string")
    return _client().architectural_components(category)


def _compound_model(a: Dict[str, Any]) -> Dict[str, Any]:
    goal = a.get("goal", "")
    pcb_design_id = a.get("pcb_design_id")
    enclosure_id = a.get("enclosure_id")
    if not isinstance(goal, str) or not goal.strip():
        return _err("compound_model: 'goal' required")
    return _client().compound_model(goal, pcb_design_id, enclosure_id)


_STUDIO_OPS = {
    "create", "get", "list", "update_brief", "add_component", "remove_component",
    "connect_pin", "disconnect_pin", "set_board", "place_components",
    "route_board", "run_erc", "run_drc", "export", "undo",
}
_STUDIO_PARAMS = (
    "project_id", "goal", "requirements", "assumptions", "component", "name",
    "ref", "footprint", "category", "value", "pins", "pin_map", "size_mm",
    "position", "rotation", "locked", "net", "pin", "board", "width_mm",
    "height_mm", "layers", "rules", "mounting_holes", "description",
)


def _cicard_studio(a: Dict[str, Any]) -> Dict[str, Any]:
    """CiCard Studio: typed ops on a versioned, editable PCB project.

    create -> project_id (save it; every later op needs it). Workflow:
    create, update_brief, add_component (catalog-verified parts; unresolved
    parts are flagged), connect_pin (pin-to-net schematic), set_board,
    run_erc, place_components, route_board, run_drc, export (Gerber files
    stamped with the source revision; refused while DRC has errors), undo.
    """
    operation = str(a.get("operation") or "").strip()
    if operation not in _STUDIO_OPS:
        return _err(
            "cicard_studio: 'operation' must be one of " + ", ".join(sorted(_STUDIO_OPS))
        )
    if operation == "create" and not str(a.get("goal") or "").strip():
        return _err("cicard_studio: 'goal' required for create")
    if operation not in ("create", "list") and not str(a.get("project_id") or "").strip():
        return _err(f"cicard_studio: 'project_id' required for {operation}")
    params = {k: a[k] for k in _STUDIO_PARAMS if k in a and a[k] is not None}
    return _client().studio(operation, **params)
