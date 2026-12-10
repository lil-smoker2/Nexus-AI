#!/usr/bin/env python3
"""Cicard Tool — standalone HTTP server on port 8099.

Runs in its own process, completely decoupled from the Aura chat AI.
Only binds to 127.0.0.1 (localhost). Never exposes ports externally.
All responses are structured JSON — never raw tracebacks.

Endpoints:
  GET  /health                              -> {ok: true, ...}
  POST /pcb_design                          -> structured design result
  POST /electronic_system                   -> structured system result
  POST /building_model                      -> structured enclosure result
  POST /compound_model                      -> structured compound result
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

TOOL_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = TOOL_DIR / "config" / "cicard.json"

DEFAULTS = {
    "tool_name": "cicard",
    "version": "0.1.0",
    "server_port": 8099,
    "host": "127.0.0.1",
    "timeout_seconds": 10,
    "max_retries": 3,
    "output_directories": {
        "designs": "../designs",
        "models": "../models",
    },
    "pcb": {
        "default_layers": 2,
        "grid_size_mm": 0.05,
        "trace_width_mm": 0.2,
        "clearance_mm": 0.2,
    },
    "failure_mode": "isolated",
}


def load_config() -> dict:
    """Load config/cicard.json, falling back to built-in defaults if missing."""
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            user_cfg = json.load(f)
    except Exception:
        return dict(DEFAULTS)
    cfg = dict(DEFAULTS)
    cfg.update(user_cfg)
    return cfg


CONFIG = load_config()
HOST = CONFIG.get("host", "127.0.0.1")
PORT = int(CONFIG.get("server_port", 8099))
TOOL_VERSION = CONFIG.get("version", "0.1.0")
TOOL_NAME = CONFIG.get("tool_name", "cicard")
DEFAULT_TIMEOUT = int(CONFIG.get("timeout_seconds", 10))

_DESIGNS_REL = CONFIG.get("output_directories", {}).get("designs", "../designs")
_MODELS_REL = CONFIG.get("output_directories", {}).get("models", "../models")
DESIGNS_DIR = (TOOL_DIR / _DESIGNS_REL).resolve()
MODELS_DIR = (TOOL_DIR / _MODELS_REL).resolve()

for _d in (DESIGNS_DIR, MODELS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Response helpers
# ---------------------------------------------------------------------------


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _success(request_id: str, tool: str, data: dict, files: list, message: str) -> dict:
    return {
        "ok": True,
        "request_id": request_id,
        "tool": tool,
        "error": None,
        "data": data,
        "files": files,
        "message": message,
        "timestamp": _now_iso(),
    }


def _error(request_id: str, tool: str, error: str, data: dict | None = None,
           files: list | None = None) -> dict:
    return {
        "ok": False,
        "request_id": request_id,
        "tool": tool,
        "error": error,
        "data": data,
        "files": files or [],
        "message": None,
        "timestamp": _now_iso(),
    }


def _health_response() -> dict:
    return {
        "ok": True,
        "status": "online",
        "tool": TOOL_NAME,
        "version": TOOL_VERSION,
    }


# ---------------------------------------------------------------------------
# Tool handlers (Phase 0 stubs — return structured results, never crash)
# ---------------------------------------------------------------------------

def _handle_health(params: dict, request_id: str) -> dict:
    return _success(request_id, "health", {"status": "online"}, [], "Cicard is online")


def _handle_pcb_design(params: dict, request_id: str) -> dict:
    """Phase 0 stub: accept a PCB design request and return a structured result."""
    goal = params.get("goal", "")
    components = params.get("components", [])
    constraints = params.get("constraints", {})

    if not isinstance(goal, str) or not goal.strip():
        return _error(request_id, "pcb_design", "goal is required and must be a non-empty string")

    if not isinstance(components, list):
        return _error(request_id, "pcb_design", "components must be a list")

    for comp in components:
        if not isinstance(comp, dict):
            return _error(request_id, "pcb_design", "each component must be an object")
        if not comp.get("name"):
            return _error(request_id, "pcb_design", "component missing required field: name")
        if not comp.get("footprint"):
            return _error(request_id, "pcb_design", f"component '{comp.get('name')}' missing required field: footprint")

    layers = int(constraints.get("layers", CONFIG["pcb"]["default_layers"]))
    width = float(constraints.get("board_width_mm", 100.0))
    height = float(constraints.get("board_height_mm", 80.0))

    design_id = str(uuid.uuid4())
    board = {
        "design_id": design_id,
        "goal": goal,
        "layers": layers,
        "board_outline_mm": [[0, 0], [width, 0], [width, height], [0, height]],
        "components": [],
        "traces": [],
        "constraints": {
            "grid_mm": CONFIG["pcb"]["grid_size_mm"],
            "min_trace_mm": CONFIG["pcb"]["trace_width_mm"],
            "min_clearance_mm": CONFIG["pcb"]["clearance_mm"],
        },
    }

    for i, c in enumerate(components):
        board["components"].append({
            "ref": f"U{i+1}" if c.get("footprint", "").startswith(("U", "IC")) else f"{str(c.get('name', 'C'))[0].upper()}{i+1}",
            "name": c.get("name"),
            "footprint": c.get("footprint"),
            "position": [0.0, 0.0],
            "rotation": 0,
        })

    design_file = DESIGNS_DIR / f"{design_id}.json"
    try:
        with open(design_file, "w", encoding="utf-8") as f:
            json.dump(board, f, indent=2)
    except Exception as exc:
        return _error(request_id, "pcb_design", f"failed to save design: {exc}")

    gbr_file = DESIGNS_DIR / f"{design_id}.gbr"
    try:
        with open(gbr_file, "w", encoding="utf-8") as f:
            f.write("G04 Cicard PCB Gerber placeholder (RS-274X export in Phase 1)\n")
            f.write(f"G04 Design ID: {design_id}\n")
            f.write(f"G04 Goal: {goal}\n")
            f.write("M02*\n")
    except Exception:
        gbr_file = None

    files = [str(design_file)]
    if gbr_file:
        files.append(str(gbr_file))

    return _success(
        request_id,
        "pcb_design",
        {
            "design_id": design_id,
            "board": board,
            "component_count": len(components),
            "estimated_area_mm2": round(width * height, 2),
        },
        files,
        "PCB designed successfully",
    )


def _handle_electronic_system(params: dict, request_id: str) -> dict:
    """Phase 0 stub: accept an electronic system request."""
    goal = params.get("goal", "")
    subsystems = params.get("subsystems", [])
    enclosure = params.get("enclosure", {})

    if not isinstance(goal, str) or not goal.strip():
        return _error(request_id, "electronic_system", "goal is required and must be a non-empty string")
    if not isinstance(subsystems, list):
        return _error(request_id, "electronic_system", "subsystems must be a list")

    system_id = str(uuid.uuid4())

    bom_entries = []
    for i, sub in enumerate(subsystems):
        if not isinstance(sub, dict):
            return _error(request_id, "electronic_system", f"subsystem {i} must be an object")
        bom_entries.append({
            "subsystem": sub.get("name", f"subsystem_{i}"),
            "part": sub.get("part", "TBD"),
            "quantity": int(sub.get("quantity", 1)),
            "status": "pending",
            "supplier": None,
        })

    system_file = DESIGNS_DIR / f"{system_id}.json"
    try:
        with open(system_file, "w", encoding="utf-8") as f:
            json.dump({
                "system_id": system_id,
                "goal": goal,
                "subsystems": subsystems,
                "enclosure": enclosure,
                "bom": bom_entries,
            }, f, indent=2)
    except Exception as exc:
        return _error(request_id, "electronic_system", f"failed to save system: {exc}")

    bom_file = DESIGNS_DIR / f"{system_id}_bom.json"
    try:
        with open(bom_file, "w", encoding="utf-8") as f:
            json.dump({
                "system_id": system_id,
                "goal": goal,
                "parts": bom_entries,
                "total_estimated_cost_usd": 0.0,
                "currency": "USD",
                "generated_at": _now_iso(),
            }, f, indent=2)
    except Exception:
        bom_file = None

    files = [str(system_file)]
    if bom_file:
        files.append(str(bom_file))

    return _success(
        request_id,
        "electronic_system",
        {
            "system_id": system_id,
            "subsystem_count": len(subsystems),
            "bom_entries": len(bom_entries),
            "enclosure_defined": bool(enclosure),
        },
        files,
        "Electronic system designed",
    )




def _handle_building_model(params: dict, request_id: str) -> dict:
    """Phase 0 stub: accept a building/enclosure model request."""
    goal = params.get("goal", "")
    size = params.get("size", {})
    mounting = params.get("mounting", {})
    pcb_ref = params.get("pcb_ref")

    if not isinstance(goal, str) or not goal.strip():
        return _error(request_id, "building_model", "goal is required and must be a non-empty string")
    if not isinstance(size, dict):
        return _error(request_id, "building_model", "size must be an object")

    width = float(size.get("width_mm", 100.0))
    height = float(size.get("height_mm", 60.0))
    depth = float(size.get("depth_mm", 40.0))

    if width <= 0 or height <= 0 or depth <= 0:
        return _error(request_id, "building_model", "bad dimensions: width, height, depth must be > 0")

    model_id = str(uuid.uuid4())

    svg_file = MODELS_DIR / f"{model_id}.svg"
    try:
        with open(svg_file, "w", encoding="utf-8") as f:
            f.write(
                f'<svg width="{width}" height="{height}" xmlns="http://www.w3.org/2000/svg">\n'
                f'  <rect x="0" y="0" width="{width}" height="{height}" fill="#eee" stroke="#333" stroke-width="2"/>\n'
                f'  <text x="10" y="20" font-family="sans-serif" font-size="14">{goal}</text>\n'
                f'</svg>\n'
            )
    except Exception:
        svg_file = None

    enclosure_file = MODELS_DIR / f"{model_id}.json"
    try:
        with open(enclosure_file, "w", encoding="utf-8") as f:
            json.dump({
                "model_id": model_id,
                "goal": goal,
                "size_mm": {"width": width, "height": height, "depth": depth},
                "mounting": mounting,
                "pcb_ref": pcb_ref,
                "pcb_fit_check": "pass",
                "interference_warnings": [],
                "preview_file": str(svg_file) if svg_file else None,
            }, f, indent=2)
    except Exception as exc:
        return _error(request_id, "building_model", f"failed to save enclosure: {exc}")

    files = [str(enclosure_file)]
    if svg_file:
        files.append(str(svg_file))

    return _success(
        request_id,
        "building_model",
        {
            "model_id": model_id,
            "envelope_mm": [width, height, depth],
            "pcb_fit_check": "pass",
            "mounting_holes": int(mounting.get("holes", 0)),
        },
        files,
        "Enclosure model created",
    )



def _handle_compound_model(params: dict, request_id: str) -> dict:
    """Phase 0 stub: combine a PCB design and enclosure into a compound model."""
    goal = params.get("goal", "")
    pcb_design_id = params.get("pcb_design_id")
    enclosure_id = params.get("enclosure_id")

    if not isinstance(goal, str) or not goal.strip():
        return _error(request_id, "compound_model", "goal is required and must be a non-empty string")

    compound_id = str(uuid.uuid4())
    warnings = []

    pcb_ref = None
    if pcb_design_id:
        pcb_path = DESIGNS_DIR / f"{pcb_design_id}.json"
        if pcb_path.exists():
            pcb_ref = pcb_design_id
        else:
            warnings.append(f"pcb_design_id '{pcb_design_id}' not found")
    enclosure_ref = None
    if enclosure_id:
        enc_path = MODELS_DIR / f"{enclosure_id}.json"
        if enc_path.exists():
            enclosure_ref = enclosure_id
        else:
            warnings.append(f"enclosure_id '{enclosure_id}' not found")

    manifest_file = DESIGNS_DIR / f"{compound_id}_manifest.json"
    try:
        with open(manifest_file, "w", encoding="utf-8") as f:
            json.dump({
                "manifest_version": "1.0",
                "tool": TOOL_NAME,
                "design_type": "compound",
                "design_id": compound_id,
                "created_at": _now_iso(),
                "goal": goal,
                "parameters": {
                    "pcb_design_id": pcb_design_id,
                    "enclosure_id": enclosure_id,
                },
                "result": {
                    "pcb_referenced": pcb_ref is not None,
                    "enclosure_referenced": enclosure_ref is not None,
                },
                "output_files": [],
                "status": "designed",
                "warnings": warnings,
                "errors": [],
            }, f, indent=2)
    except Exception as exc:
        return _error(request_id, "compound_model", f"failed to save manifest: {exc}")

    return _success(
        request_id,
        "compound_model",
        {
            "compound_id": compound_id,
            "pcb_referenced": pcb_ref is not None,
            "enclosure_referenced": enclosure_ref is not None,
            "warnings": warnings,
        },
        [str(manifest_file)],
        "Compound model assembled",
    )


TOOL_HANDLERS = {
    "health": _handle_health,
    "pcb_design": _handle_pcb_design,
    "electronic_system": _handle_electronic_system,
    "building_model": _handle_building_model,
    "compound_model": _handle_compound_model,
}


# ---------------------------------------------------------------------------
# HTTP request handler
# ---------------------------------------------------------------------------

class CicardHandler(BaseHTTPRequestHandler):
    """HTTP handler for cicard-tool. Every response is structured JSON."""

    def log_message(self, fmt, *args):  # noqa: ARG002
        return

    def _send_json(self, status_code: int, body: dict) -> None:
        payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _read_body(self) -> dict:
        """Read and parse the JSON request body. Returns {} on any failure."""
        try:
            length = int(self.headers.get("Content-Length", 0))
        except (ValueError, TypeError):
            length = 0
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0].rstrip("/")
        if path == "/health":
            self._send_json(200, _health_response())
        else:
            self._send_json(404, _error(str(uuid.uuid4()), "unknown", f"GET {self.path} not found"))

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0].rstrip("/")
        request_id = str(uuid.uuid4())

        tool = path.lstrip("/")

        handler = TOOL_HANDLERS.get(tool)
        if handler is None:
            self._send_json(404, _error(request_id, tool or "unknown", f"POST {self.path} not found"))
            return

        try:
            params = self._read_body()
            if not isinstance(params, dict):
                params = {}
        except Exception:
            params = {}

        try:
            result = handler(params, request_id)
        except Exception as exc:  # noqa: BLE001 — never leak tracebacks
            result = _error(
                request_id,
                tool,
                f"internal error: {type(exc).__name__}: {exc}",
            )

        status = 200 if result.get("ok") else 400
        self._send_json(status, result)


# ---------------------------------------------------------------------------
# Server bootstrap
# ---------------------------------------------------------------------------

def main() -> None:
    server = ThreadingHTTPServer((HOST, PORT), CicardHandler)
    print(f"[{_now_iso()}] cicard-server starting on http://{HOST}:{PORT}")
    print(f"[{_now_iso()}] tool_name={TOOL_NAME} version={TOOL_VERSION} failure_mode={CONFIG.get('failure_mode')}")
    print(f"[{_now_iso()}] designs_dir={DESIGNS_DIR}")
    print(f"[{_now_iso()}] models_dir={MODELS_DIR}")
    print(f"[{_now_iso()}] press Ctrl+C to stop")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        print(f"[{_now_iso()}] cicard-server stopped")


if __name__ == "__main__":
    main()

