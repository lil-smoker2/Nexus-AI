# Cicard Tool — Project Overview

**Purpose:** A standalone electronic design tool that the Aura AI can call to design circuit boards, electronic systems, building models, and compound models. It runs in its own folder/process so that any failure inside cicard-tool **never** crashes or degrades the Aura chat AI.

## Design Principle: AI Isolation

The cicard-tool is **completely decoupled** from the Aura chat backend:

- Aura sends a design request → cicard-tool processes it → cicard-tool returns a result (or an error)
- If cicard-tool crashes, hangs, or returns garbage, Aura continues working normally
- The AI never waits on cicard-tool synchronously — all calls are fire-and-forget with a timeout
- No shared memory, no shared database, no shared Python process

## Phase 0 — Scaffold (Week 1)

| Step | Description | When | Deliverable | Failure Handling |
|------|-------------|------|-------------|------------------|
| 0.1 | Create folder structure (`src/`, `core/`, `designs/`, `models/`, `tests/`, `docs/`, `config/`) | Day 1 | Empty directory tree | N/A — filesystem only |
| 0.2 | Create `config/cicard.json` with tool settings (timeouts, max retries, output directories) | Day 1 | JSON config file | Falls back to built-in defaults if file missing |
| 0.3 | Create `src/cicard_server.py` — standalone HTTP server on port 8099 | Day 2-3 | Runnable server | Server binds only to localhost; if port busy, exits with clear error |
| 0.4 | Create `src/cicard_client.py` — Aura-side client with 5-second timeout | Day 3 | Python module | If client can't connect, returns `{ok: false, error: "cicard unavailable"}` and Aura continues |
| 0.5 | Write health-check endpoint `GET /health` | Day 3 | `/health` returns `{ok: true}` | If health fails, Aura marks cicard as offline and never retries that turn |

**Exit criterion:** Aura can send "ping" to cicard-tool and get `{ok: true}` back without affecting chat.

## Phase 1 — Circuit Board Design (Week 2-3)

| Step | Description | When | Deliverable | Failure Handling |
|------|-------------|------|-------------|------------------|
| 1.1 | `core/schematic.py` — parse netlist (components + connections) from JSON | Week 2 | Python module | Invalid netlist → returns `{ok: false, error: "bad netlist"}` |
| 1.2 | `core/pcb_layout.py` — place components and route traces (grid-based autorouter) | Week 2-3 | Layout engine | Placement failure → returns partial layout + error, never crashes |
| 1.3 | `core/gerber.py` — export Gerber RS-274X files for manufacturing | Week 3 | `.gbr` file writer | Export failure → returns `{ok: false, error: "gerber export failed"}` |
| 1.4 | `designs/` folder stores `.json` board designs + `.gbr` outputs | Week 3 | Storage layer | Disk full → returns `{ok: false, error: "no space"}` |
| 1.5 | Aura-side tool schema: `pcb_design({goal, components, constraints})` | Week 3 | JSON tool definition | If Aura sends malformed args, cicard validates and rejects with clear message |

**Exit criterion:** AI can request a simple 2-layer PCB and receive Gerber files + a placement image.


## Phase 2 — Electronic System & Compound Models (Week 4-5)

| Step | Description | When | Deliverable | Failure Handling |
|------|-------------|------|-------------|------------------|
| 2.1 | `core/system_model.py` — hierarchical block diagrams (power, signal, control subsystems) | Week 4 | System modeler | Circular dependency detected → returns `{ok: false, error: "circular system reference"}` |
| 2.2 | `core/compound_model.py` — combine multiple PCBs into one enclosure/assembly | Week 4-5 | Compound modeler | Mechanical interference → warning only, design still produced |
| 2.3 | `models/` folder stores 3D-ready STEP/OBJ exports of enclosures | Week 5 | Model exporter | Export failure → returns 2D dimension diagram instead |
| 2.4 | `core/bom.py` — generate Bill of Materials from any design | Week 5 | BOM generator | Missing part data → marks part as "TBD" instead of failing |
| 2.5 | Aura-side tool schema: `electronic_system({goal, subsystems, enclosure})` | Week 5 | JSON tool definition | Invalid subsystem names → returns list of valid subsystems |

**Exit criterion:** AI can design a compound electronic system (e.g., "sensor board + main board in a waterproof box") and receive a BOM + enclosure model.


## Phase 3 — Building / Physical Models (Week 6-7)

| Step | Description | When | Deliverable | Failure Handling |
|------|-------------|------|-------------|------------------|
| 3.1 | `core/building_model.py` — parametric building/enclosure geometry (walls, cutouts, mounts) | Week 6 | Building modeler | Invalid dimensions → returns `{ok: false, error: "bad dimensions"}` |
| 3.2 | `core/model_compiler.py` — combine PCB + enclosure into one compound model | Week 6-7 | Model compiler | Interference between board and box → auto-adjusts enclosure size, logs warning |
| 3.3 | `designs/` exports combined `.json` manifest + rendered preview image | Week 7 | Design manifest | Render failure → returns wireframe SVG instead of image |
| 3.4 | Aura-side tool schema: `building_model({goal, size, mounting, pcb_ref})` | Week 7 | JSON tool definition | Referenced PCB missing → returns `{ok: false, error: "pcb not found"}` |

**Exit criterion:** AI can request a complete physical product (circuit board inside a custom enclosure) and receive a manufacturable model.


## Phase 4 — Integration with Aura (Week 8)

| Step | Description | When | Deliverable | Failure Handling |
|------|-------------|------|-------------|------------------|
| 4.1 | Register cicard tools in Aura's `actionMode` tool list | Week 8 | `cicard` namespace tools | If cicard-server is down, tools appear as "offline" in UI |
| 4.2 | Stream cicard progress to the **thoughts panel** (not main chat) | Week 8 | UI integration | UI update failure → silently ignored, chat continues |
| 4.3 | Display cicard results (Gerber, BOM, model previews) as widgets | Week 8 | Widget rendering | Widget render failure → falls back to plain text summary |
| 4.4 | End-to-end test: AI designs a product via cicard while chatting normally | Week 8 | Test report | Any cicard error is caught, reported in thoughts panel only |

**Exit criterion:** Full chat + cicard workflow works; killing cicard-server does not break chat.


## Failure Handling Rules (Golden Rules)

1. **Cicard never blocks Aura.** All calls have a 10-second timeout. On timeout: return `{ok: false, error: "cicard timeout"}` to the thoughts panel, chat continues.

2. **Cicard crashes don't kill Aura.** Cicard runs as a separate subprocess. If it dies, Aura's client gets connection refused and marks cicard offline.

3. **Bad input never crashes cicard.** Every tool validates arguments. Invalid input → structured error response, never a Python traceback to the user.

4. **Partial results are acceptable.** If a 4-layer board fails at layer 3, return layers 1-2 + error. Don't return nothing.

5. **No shared state.** Cicard writes to its own `designs/` and `models/` folders. Aura only reads returned JSON/file paths.


## Folder Structure

```
cicard-tool/
├── PROJECT_OVERVIEW.md      # This file
├── config/
│   └── cicard.json          # Tool configuration
├── src/
│   ├── cicard_server.py     # Standalone HTTP server (port 8099)
│   └── cicard_client.py     # Aura-side client wrapper
├── core/
│   ├── schematic.py         # Netlist parsing
│   ├── pcb_layout.py        # Component placement + trace routing
│   ├── gerber.py            # Gerber RS-274X export
│   ├── system_model.py      # Hierarchical block diagrams
│   ├── compound_model.py    # Multi-PCB assembly
│   ├── bom.py               # Bill of Materials
│   ├── building_model.py    # Enclosure/building geometry
│   └── model_compiler.py    # Combined PCB + enclosure
├── designs/                 # Output: .json board designs + manifests
├── models/                  # Output: 3D models (STEP/OBJ)
├── tests/                   # Unit tests for each core module
└── docs/                    # API spec, examples, troubleshooting
```

## Aura Integration Points

| Aura Action | Cicard Tool Name | Where Result Appears |
|-------------|-----------------|----------------------|
| Design PCB | `cicard.pcb_design` | Thoughts panel widget + downloadable `.gbr` |
| Design system | `cicard.electronic_system` | Thoughts panel widget + BOM |
| Design enclosure | `cicard.building_model` | Thoughts panel widget + 3D preview |
| Full product | `cicard.compound_model` | Thoughts panel widget + full manifest |

**If cicard is unavailable:** The tool appears greyed-out in the thoughts panel with "Cicard offline" — chat is 100% unaffected.


## Communication Protocol: Aura ↔ Cicard

All communication happens over HTTP (localhost only) using JSON request/response. The cicard server binds to `127.0.0.1:8099` and never exposes ports externally.

### Request Format

```
POST /{tool_name}
Content-Type: application/json

{
  "tool": "pcb_design",
  "params": {
    "goal": "2-layer Arduino shield",
    "components": [...],
    "constraints": {...}
  },
  "request_id": "uuid-v4",
  "timeout_ms": 10000
}
```

### Response Format (always)

```
{
  "ok": true|false,
  "request_id": "uuid-v4",
  "tool": "pcb_design",
  "error": null | "human readable error",
  "data": { ... tool-specific result ... },
  "files": [ "/absolute/path/to/output.gbr", ... ],
  "timestamp": "ISO-8601"
}
```

### Tool Contracts

#### `cicard.pcb_design`

**Request:**
```json
{
  "goal": "string (required)",
  "components": [{"name": "string", "footprint": "string", "qty": int}],
  "constraints": {"layers": int, "board_width_mm": float, "board_height_mm": float}
}
```

**Success Response:**
```json
{
  "ok": true,
  "data": {
    "design_id": "string",
    "board": { ... },
    "component_count": int,
    "estimated_area_mm2": float
  },
  "files": ["/path/to/board.json", "/path/to/board.gbr"],
  "message": "PCB designed successfully"
}
```

**Error Response:**
```json
{
  "ok": false,
  "error": "Invalid component footprint: QFP-100 not found in library",
  "data": null,
  "files": []
}
```

#### `cicard.electronic_system`

**Request:**
```json
{
  "goal": "string (required)",
  "subsystems": [{"name": "string", "part": "string", "quantity": int}],
  "enclosure": {"type": "string", "size_mm": [w, h, d]}
}
```

**Success Response:**
```json
{
  "ok": true,
  "data": {
    "system_id": "string",
    "subsystem_count": int,
    "bom_entries": int,
    "enclosure_defined": true|false
  },
  "files": ["/path/to/system.json", "/path/to/bom.json"],
  "message": "Electronic system designed"
}
```

#### `cicard.building_model`

**Request:**
```json
{
  "goal": "string (required)",
  "size": {"width_mm": float, "height_mm": float, "depth_mm": float},
  "mounting": {"type": "wall|desk|dino", "holes": int},
  "pcb_ref": "string (optional design_id)"
}
```

**Success Response:**
```json
{
  "ok": true,
  "data": {
    "model_id": "string",
    "envelope_mm": [w, h, d],
    "pcb_fit_check": "pass|fail|warning",
    "mounting_holes": int
  },
  "files": ["/path/to/enclosure.json", "/path/to/enclosure.svg"],
  "message": "Enclosure model created"
}
```

#### `cicard.compound_model`

**Request:**
```json
{
  "goal": "string (required)",
  "pcb_design_id": "string (optional)",
  "enclosure_id": "string (optional)"
}
```

**Success Response:**
```json
{
  "ok": true,
  "data": {
    "compound_id": "string",
    "pcb_referenced": true|false,
    "enclosure_referenced": true|false,
    "warnings": ["string"]
  },
  "files": ["/path/to/compound_manifest.json"],
  "message": "Compound model assembled"
}
```

#### `cicard.health` (always available)

**Request:** `GET /health`

**Response:**
```json
{
  "ok": true,
  "status": "online",
  "tool": "cicard",
  "version": "0.1.0"
}
```


## Data Models (JSON Schemas)

### Design Manifest (`.json`)

Every cicard output includes a manifest with this structure:

```json
{
  "manifest_version": "1.0",
  "tool": "cicard",
  "design_type": "pcb|system|enclosure|compound",
  "design_id": "uuid",
  "created_at": "ISO-8601",
  "goal": "string",
  "parameters": { ... },
  "result": { ... },
  "output_files": ["file1.gbr", "file2.json"],
  "status": "designed|partial|failed",
  "warnings": ["string"],
  "errors": ["string"]
}
```

### Board Design Data

```json
{
  "design_id": "uuid",
  "goal": "string",
  "layers": 2,
  "components": [
    {"ref": "R1", "name": "10k Resistor", "footprint": "0805", "position": [x_mm, y_mm], "rotation": 0}
  ],
  "traces": [{"net": "GND", "path": [[x1, y1], [x2, y2]], "width_mm": 0.2}],
  "constraints": {"grid_mm": 0.05, "min_trace_mm": 0.2, "min_clearance_mm": 0.2},
  "board_outline_mm": [[0, 0], [100, 0], [100, 80], [0, 80]]
}
```

### Bill of Materials (BOM)

```json
{
  "system_id": "uuid",
  "goal": "string",
  "parts": [
    {"subsystem": "power", "part": "LM7805", "quantity": 1, "status": "pending", "supplier": null}
  ],
  "total_estimated_cost_usd": 0.0,
  "currency": "USD",
  "generated_at": "ISO-8601"
}
```

### Enclosure Model

```json
{
  "model_id": "uuid",
  "goal": "string",
  "size_mm": {"width": 100.0, "height": 60.0, "depth": 40.0},
  "mounting": {"type": "desk", "holes": 4},
  "pcb_ref": "uuid|null",
  "pcb_fit_check": "pass",
  "interference_warnings": [],
  "preview_file": "enclosure.svg"
}
```


## UI/UX Design — Integration with Aura Thoughts Panel

### Widget Layout

All cicard results appear **only** in the thoughts panel (the smaller second chat area beside the main chat). The main chat area never shows cicard widgets.

#### PCB Design Widget

```
┌─────────────────────────────┐
│ cicard · pcb_design         │  (header)
│ 2-layer Arduino shield      │  (goal)
│ ─────────────────────────────│
│ Components: 12              │
│ Layers: 2                   │
│ Area: 8,500 mm²             │
│ ─────────────────────────────│
│ [Download .gbr] [View JSON] │  (action buttons)
│ [View placement]            │
└─────────────────────────────┘
```

#### System Design Widget

```
┌─────────────────────────────┐
│ cicard · electronic_system  │
│ Environmental Monitor       │
│ ─────────────────────────────│
│ Subsystems: 3               │
│ BOM entries: 27             │
│ Est. cost: $45.32           │
│ ─────────────────────────────│
│ [Download BOM] [View tree]  │
└─────────────────────────────┘
```

#### Enclosure Widget

```
┌─────────────────────────────┐
│ cicard · building_model     │
│ Weatherproof Box            │
│ ─────────────────────────────│
│ Size: 120×80×50 mm          │
│ Mounting: wall · 4 holes    │
│ PCB fit: pass               │
│ ─────────────────────────────│
│ [Preview SVG] [Download]    │
└─────────────────────────────┘
```

#### Error Widget (when cicard fails)

```
┌─────────────────────────────┐
│ cicard · error              │  (red accent)
│ PCB placement failed        │
│ ─────────────────────────────│
│ Cannot place U1: footprint  │
│ not in library              │
│ ─────────────────────────────│
│ [Retry] [Dismiss]           │
└─────────────────────────────┘
```

### Behavior Rules

- Cicard widgets stack at the **top** of the thoughts panel (newest first)
- Each widget shows a state badge: `designed`, `partial`, `failed`, `offline`
- Clicking "Download" opens the file in the system file manager
- If cicard is offline, all cicard tool buttons show "Cicard unavailable" and are unclickable
- The main chat area is **never** interrupted by cicard activity


## Error Scenarios & Recovery

| Scenario | Detection | Recovery | Impact on Aura |
|----------|-----------|----------|----------------|
| Cicard server not running | Connection refused on port 8099 | Mark "Cicard offline" in UI; disable cicard tools | None — chat continues normally |
| Cicard request timeout (>10s) | Client-side timeout | Return `{ok: false, error: "cicard timeout"}` to thoughts panel | None — chat continues |
| Cicard returns invalid JSON | JSON parse error | Return `{ok: false, error: "cicard malformed response"}` | None — chat continues |
| Invalid tool arguments | Server-side validation | Return `{ok: false, error: "description"}` with details | None — chat continues |
| Disk full when saving design | File write exception | Return `{ok: false, error: "no space"}` | None — chat continues |
| Missing component footprint | Library lookup failure | Return `{ok: false, error: "footprint not found"}` | None — chat continues |
| PCB placement failure | Autorouter cannot place all components | Return partial layout + `{ok: false, error: "partial placement"}` | None — chat continues |
| Gerber export failure | File write exception | Return `{ok: false, error: "gerber export failed"}` | None — chat continues |
| Referenced design not found | File existence check | Return `{ok: false, error: "pcb not found"}` | None — chat continues |

**Recovery flow:** After any cicard error, the user can retry the same request, modify parameters, or dismiss the error widget. Aura chat state is never affected.


## Testing Strategy

### Unit Tests (`tests/`)
- `test_schematic.py` — netlist parsing, invalid input rejection
- `test_pcb_layout.py` — component placement, trace routing, partial failure
- `test_gerber.py` — Gerber file generation, malformed board handling
- `test_system_model.py` — subsystem validation, circular dependency detection
- `test_bom.py` — BOM generation, missing part handling
- `test_building_model.py` — dimension validation, interference checking
- `test_compound_model.py` — manifest assembly, missing reference handling

### Integration Tests
- Health endpoint returns online
- Each tool accepts valid input and returns expected structure
- Each tool rejects invalid input with structured error (never crashes)
- Server handles concurrent requests without corruption
- Server restart preserves previously saved designs

### Isolation Tests (Critical)
- Kill cicard-server process → Aura chat continues uninterrupted
- Send malformed JSON to cicard → returns error, never traceback to user
- Send 100 rapid requests → server remains responsive
- Fill disk space → returns "no space" error, never crashes

### Exit Criterion for Testing
All 4 integration scenarios pass: valid input works, invalid input is rejected, server crashes don't affect Aura, partial results are returned when possible.


## Deployment Architecture

### Process Model

```
Aura Chat Backend (port 8000)        Cicard Tool Server (port 8099)
┌─────────────────┐                  ┌─────────────────┐
│  Main chat loop │                  │  cicard_server  │
│  (tools=false   │                  │  (standalone    │
│   for chat)     │   HTTP/JSON      │   process)      │
└────────┬────────┘                  └────────┬────────┘
         │ localhost:8099                     │
         └────────────────────────────────────┘
                  No shared memory, no shared DB
```

### Startup Order

1. Aura backend starts (port 8000)
2. Cicard server starts independently (port 8099)
3. Aura performs health check on cicard at startup
4. If cicard is down, Aura marks tools as "offline" but continues normally
5. If cicard comes up later, Aura re-checks health and enables tools

### Configuration

`config/cicard.json` controls:
- `server_port` — HTTP listen port (default 8099)
- `host` — bind address (default 127.0.0.1, never 0.0.0.0)
- `timeout_seconds` — tool execution timeout (default 10)
- `max_retries` — client retry count (default 3)
- `output_directories` — where designs and models are saved
- `pcb` — default PCB constraints (layers, grid, trace width, clearance)
- `failure_mode` — always "isolated"

### No Shared Dependencies

- Cicard uses only Python standard library + optional third-party libs (kiCad, FreeCAD, etc. when available)
- Aura backend never imports cicard modules
- No shared database, no shared file locks, no shared state
- Communication is strictly HTTP request/response over localhost


