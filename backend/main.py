"""Aura — personal-AI backend.

Single streaming /chat endpoint. Tries online models in order
(Groq -> Gemini -> OpenRouter); the first that responds wins. If all
online models fail (e.g. no wifi / rate limits), lazily loads the local
Qwen .gguf via llama-cpp-python and answers locally.

The local model is NOT loaded at startup — only when the fallback is hit.

Tools are real (native) function calls: when the client sends tools=true,
the provider is given the tool schemas and returns structured tool_calls,
which the backend executes (via automation.run_action) in a loop until the
model produces a final answer. This is reliable — the model is told about
the tools by the API itself, not by a prompt.
"""
import asyncio
import base64
import copy
import importlib
import json
import mimetypes
import os
import sys
import threading
import time
import uuid
from pathlib import Path

import httpx

# backend/ must be importable for tool packages — but appended
# (not inserted at 0) so stdlib modules like `calendar` still win.
sys.path.append(os.path.dirname(__file__))
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel


def _load_env() -> None:
    path = os.path.join(os.path.dirname(__file__), ".env")
    if not os.path.exists(path):
        return
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


_load_env()


def _tool_actions(group: str):
    return importlib.import_module(f"tools.{group}.actions")


GROQ_KEY = os.getenv("GROQ_API_KEY", "")
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "")
OPENROUTER_KEY = os.getenv("OPENROUTER_API_KEY", "")

GROQ_MODEL = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openrouter/free")
LLAMA_MODEL_PATH = os.getenv("LLAMA_MODEL_PATH", "")

# Ordered online chain, then local Qwen fallback.
ONLINE_CHAIN = ["groq", "gemini", "openrouter"]

# Tool-call budget for one agent run. Long tasks legitimately need many steps,
# so this is generous and overridable via AURA_MAX_TOOL_STEPS in .env. The loop
# still exits early the moment the model stops asking for tools.
MAX_TOOL_STEPS = int(os.getenv("AURA_MAX_TOOL_STEPS", "80") or 80)

# Sent when the budget runs out, so the user gets a real summary of the work
# instead of an internal marker string.
STEP_LIMIT_NOTE = (
    "You have used every step in the current budget. Do not call any more tools. "
    "Summarise what you completed, what failed, and what still needs doing."
)


def _apply_video_template(messages: list, template_id: str | None,
                          inputs: dict | None = None) -> list:
    if not template_id:
        return messages
    result = _tool_actions("video")._video_template({
        "template_id": template_id,
        "inputs": inputs or {},
    })
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "video template not found"))
    system_message = _tool_actions("video")._video_template_system_message(
        result["template"], result["inputs"]
    )
    return [{"role": "system", "content": system_message}, *messages]

# Uploads: a dated inbox the agent can read, and the only place vision images
# may come from (so a request cannot ask the backend to inline arbitrary files).
UPLOAD_ROOT = Path.home() / ".local" / "share" / "aura" / "uploads"
UPLOAD_MAX_FILES = 100
UPLOAD_MAX_BYTES = 25 * 1024 * 1024
VISION_MIMES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
VISION_MAX_TOTAL = 12 * 1024 * 1024

# ----------------------------- tool definitions ----------------------------
# One spec drives both the OpenAI `tools` schema and Gemini function
# declarations. Each entry: (name, description, properties, required).
# property value: (type, description) where type is a JSON-schema type.
_TOOL_SPEC = [
    ("ask_user", "Ask the user a short clarifying question with 2-4 concrete options "
                 "when the request is ambiguous or missing a detail you cannot infer. "
                 "The turn pauses until they answer.",
     {"question": ("string", "The question, one sentence"),
      "options": ("array", "2-4 short answer options as plain strings")}, ["question"]),
    ("list_dir", "List files in a directory.",
     {"path": ("string", "Directory path")}, []),
    ("read_file", "Read a text file.",
     {"path": ("string", "File path"), "max_chars": ("integer", "Max chars")}, ["path"]),
    ("write_file", "Write or append to a file.",
     {"path": ("string", "File path"), "content": ("string", "Text"),
      "append": ("boolean", "Append instead of overwrite")}, ["path", "content"]),
    ("search", "Find files by name substring.",
     {"path": ("string", "Root dir"), "pattern": ("string", "Substring"),
      "limit": ("integer", "Max results")}, ["pattern"]),
    ("move", "Move/rename a file.",
     {"src": ("string", "Source"), "dst": ("string", "Destination")}, ["src", "dst"]),
    ("open", "Launch a program.",
     {"cmd": ("string", "Command to run")}, ["cmd"]),
    ("list_windows", "List open desktop windows via accessibility.", {}, []),
    ("read_element", "Read a UI element's text by app/name/role.",
     {"app": ("string", "App name"), "name": ("string", "Element name"),
      "role": ("string", "Element role")}, []),
    ("click", "Click a UI element by app/name/role, or screen x/y.",
     {"app": ("string", "App"), "name": ("string", "Name"), "role": ("string", "Role"),
      "x": ("integer", "Screen X"), "y": ("integer", "Screen Y")}, []),
    ("type", "Type text into the focused/located element.",
     {"text": ("string", "Text to type"), "app": ("string", "App"),
      "name": ("string", "Element"), "role": ("string", "Role")}, ["text"]),
    ("press", "Press keys/hotkey.",
     {"keys": ("array", "Keys, e.g. [\"ctrl\",\"c\"]")}, ["keys"]),
    ("web_search", "Search the web (keyless).",
     {"query": ("string", "Query"), "limit": ("integer", "Max results")}, ["query"]),
    ("web_navigate", "Open a URL in a new tab in the already-running Chrome session.",
     {"url": ("string", "URL")}, ["url"]),
    ("web_buttons", "List clickable elements on the current page.", {}, []),
    ("web_click", "Click a web element by index, text, or selector.",
     {"index": ("integer", "Index"), "text": ("string", "Visible text"),
      "selector": ("string", "CSS selector")}, []),
    ("web_type", "Type into a web input.",
     {"selector": ("string", "CSS selector"), "name": ("string", "Input name"),
      "text": ("string", "Text"), "submit": ("boolean", "Press Enter after")}, ["text"]),
    ("web_text", "Read the visible text of the current page.",
     {"max_chars": ("integer", "Max chars")}, []),
    ("web_close", "Close the current tab if Aura opened it; never close the user's Chrome window.", {}, []),
    # Voice (offline, no API keys)
    ("voice_tts", "Speak text aloud using the local TTS engine.",
     {"text": ("string", "Text to speak"), "voice": ("string", "TTS voice, e.g. en"), "speed": ("integer", "Words per minute")}, ["text"]),
    ("voice_stt", "Listen to the microphone and transcribe speech offline (Vosk).",
     {"duration": ("integer", "Seconds to record")}, []),
    # Code interpreter (local, no API key)
    ("run_python", "Run a snippet of Python code and return stdout/stderr.",
     {"code": ("string", "Python source code"), "timeout": ("integer", "Max seconds")}, ["code"]),
    # Calendar (local .ics, no API key)
    ("calendar_list", "List upcoming calendar events.",
     {"limit": ("integer", "Max events")}, []),
    ("calendar_add", "Add a calendar event.",
     {"title": ("string", "Event title"), "when": ("string", "Start time, YYYY-MM-DD HH:MM"),
      "duration_min": ("integer", "Duration in minutes"), "description": ("string", "Event details")}, ["title"]),
    ("calendar_delete", "Delete a calendar event by title or uid.",
     {"title": ("string", "Title substring to match"), "uid": ("string", "Exact event UID")}, []),
    ("get_current_time", "Get the current local date/time and timezone from the system clock.", {}, []),
    # Email (offline, via SMTP/IMAP — no API key, configure EMAIL_* env vars)
    ("email_list", "List recent emails from Gmail in the connected Chrome session (no password).",
     {"limit": ("integer", "Max emails to return")}, []),
    ("email_read", "Read one email by its index from email_list, in Gmail.",
     {"index": ("integer", "Index from email_list"), "max_chars": ("integer", "Max body chars")}, ["index"]),
    ("email_send", "Open a prefilled Gmail compose tab in the connected Chrome session (no password). Set send=true to send.",
     {"to": ("string", "Recipient email address"), "subject": ("string", "Email subject"), "body": ("string", "Email body text"), "send": ("boolean", "Click Send automatically")}, ["to", "body"]),
    # Map (offline, OpenStreetMap — no API key)
    ("map_open", "Open a map for a place or address in a new tab in the connected Chrome session.",
     {"query": ("string", "Place or address to look up")}, ["query"]),
    # To-do list (local JSON, no API key)
    ("todo_add", "Add a task to the local to-do list.",
     {"text": ("string", "Task description")}, ["text"]),
    ("todo_list", "List all to-do tasks.", {}, []),
    ("todo_complete", "Mark a to-do task as done.",
     {"id": ("string", "Task ID")}, ["id"]),
    ("todo_delete", "Delete a to-do task.",
     {"id": ("string", "Task ID")}, ["id"]),
    # Task execution — AI produces its own to-dos, runs them, tracks pass/fail
    ("task_add", "Add a pending task to a goal.",
     {"goal": ("string", "Goal this task belongs to"), "text": ("string", "Task description")}, ["text"]),
    ("task_list", "List pending/done/failed tasks, optionally filtered by goal.",
     {"goal": ("string", "Goal filter (optional)")}, []),
    ("task_complete", "Mark a task as done (green dot).",
     {"task_id": ("string", "Task ID"), "result": ("string", "Result/outcome note")}, ["task_id"]),
    ("task_fail", "Mark a task as failed (red dot).",
     {"task_id": ("string", "Task ID"), "error": ("string", "Why it failed")}, ["task_id"]),
    ("task_delete", "Delete a task.",
     {"task_id": ("string", "Task ID")}, ["task_id"]),
    ("task_plan", "Create a plan of pending tasks for a goal and choose its best display_style from: cards, minimal, checklist, numbered, timeline, kanban, table, pills, progress, terminal, bento, editorial, outline, bands, icon, glass, stepper, chips, focus, stripes, compact, magazine.",
     {"goal": ("string", "Goal name"), "steps": ("array", "List of task step descriptions"), "display_style": ("string", "Choose the best todo-list display style for this plan.")}, ["goal", "steps", "display_style"]),
    ("task_goals", "List all goals with their tasks.", {}, []),
    ("lab_run", "Run a Monte Carlo simulation (thousands of trials) and return a statistical summary (mean, std, min, max, percentiles, histogram). Use for risk/probability/what-if/expected-value questions. Distributions: uniform(low,high), normal(mean,std), integers(low,high) where high is EXCLUSIVE, triangular(low,mode,high), exponential(scale), poisson(lam), binomial(n,p), bernoulli(p), choice(values,p), constant(value). Example spec: {runs:20000, variables:[{name:'d1',dist:'integers',low:1,high:7},{name:'d2',dist:'integers',low:1,high:7}], formula:'(d1+d2)>=9'}. The formula returns a value per trial; the summary mean of a boolean formula is the probability.",
     {"runs": ("integer", "Number of trials, e.g. 20000"),
      "variables": ("array", "Random inputs, each {name, dist, ...params}. Example: [{name:d1, dist:integers, low:1, high:7}]"),
      "formula": ("string", "Expression over the variable names, e.g. '(d1+d2)>=9' or 'demand*(price-cost)'"),
      "percentiles": ("array", "Percentiles to report, e.g. [5,50,95]"),
      "seed": ("integer", "Optional RNG seed for reproducibility")},
     ["variables", "formula"]),
    ("image_read", "Decode an image file and report its metadata: format, size, mode, dominant colors.",
     {"path": ("string", "Path to the image file")}, ["path"]),
    ("pdf_read", "Extract text from a PDF file (page by page). Returns page count and a text preview.",
     {"path": ("string", "Path to the PDF file"), "max_chars": ("integer", "Max characters to return")}, ["path"]),
    ("hack_list", "List available shell scripts in hack/.", {}, []),
    ("hack_request_permission", "Request permission to run a shell script (gated - no execution until approved).",
     {"script": ("string", "Script name, e.g. sysinfo.sh"), "args": ("array", "Command-line arguments")}, ["script"]),
    ("hack_approve", "Approve and execute a previously requested shell script.",
     {"request_id": ("string", "Request ID from hack_request_permission")}, ["request_id"]),
    ("hack_check_permission", "Check status of a pending permission request.",
     {"request_id": ("string", "Request ID from hack_request_permission")}, ["request_id"]),
    ("cicard_health", "Check the cicard design tool is online.", {}, []),
    ("pcb_design", "Design a PCB: return board layout JSON + Gerber files via the cicard tool.",
     {"goal": ("string", "Design goal"),
      "components": ("array", "[{name, footprint, ...}]"),
      "constraints": ("object", "Board constraints e.g. {layers, board_width_mm}")},
     ["goal", "components"]),
    ("electronic_system", "Design an electronic system (subsystems + BOM + enclosure) via cicard.",
     {"goal": ("string", "System goal"),
      "subsystems": ("array", "[{name, part, quantity}]"),
      "enclosure": ("object", "Enclosure spec")},
     ["goal", "subsystems"]),
    ("building_model", "Create a building/enclosure model for a PCB via cicard.",
     {"goal": ("string", "Model goal"),
      "size": ("object", "Size {width_mm, height_mm, depth_mm}"),
      "mounting": ("object", "Mounting spec"),
      "elements": ("array", "Architectural component names/objects from cicard_arch_components, e.g. [\"wall_panel\",\"lid_cover\"]"),
      "pcb_ref": ("string", "Referenced PCB design id")},
     ["goal"]),
    ("compound_model", "Combine a PCB + enclosure into one compound model via cicard.",
     {"goal": ("string", "Compound model goal"),
      "pcb_design_id": ("string", "PCB design id"),
      "enclosure_id": ("string", "Enclosure model id")},
      ["goal"]),
    ("cicard_components", "List electronic components available in the cicard library (real parts + footprints for pcb_design).",
     {"category": ("string", "Optional category filter, e.g. microcontroller, sensor, connector")}, []),
    ("cicard_arch_components", "List architectural components available in the cicard library (elements for building_model).",
     {"category": ("string", "Optional category filter, e.g. structure, opening, roof, enclosure")}, []),
    ("cicard_studio", "CiCard Studio: typed operations on a versioned, editable PCB project (brief, catalog-verified components, pin-to-net schematic, board, placement, routing, ERC/DRC, revision-stamped Gerber export, undo).",
     {"operation": ("string", "create|get|list|update_brief|add_component|remove_component|connect_pin|disconnect_pin|set_board|place_components|route_board|run_erc|run_drc|export|undo"),
      "project_id": ("string", "Studio project id from create (required except create/list)"),
      "goal": ("string", "Design goal (create/update_brief)"),
      "requirements": ("object", "Brief requirements e.g. {supply, interfaces, mounting}"),
      "assumptions": ("array", "Explicit brief assumptions (reviewable/editable)"),
      "component": ("object", "Component spec {name, ref?, footprint?, value?, pins?, pin_map?, size_mm?, position?, locked?}"),
      "name": ("string", "Catalog part name for add_component"),
      "ref": ("string", "Component ref e.g. U1 (remove/connect/disconnect)"),
      "net": ("string", "Net name e.g. GND, 3V3, SDA (connect/disconnect)"),
      "pin": ("string", "Pin number or named pin (connect/disconnect)"),
      "pin_map": ("object", "{pin_name: pin_number} for verified pin mapping"),
      "board": ("object", "Board spec {width_mm, height_mm, layers, rules, mounting_holes}")},
     ["operation"]),
    ("video_templates", "List editor-neutral video workflow templates and bundled asset paths for editing, CGI, VFX, graphics, color, and audio.",
     {}, []),
    ("video_template", "Load a video template contract by ID. Use its instruction and output schema to create a structured, editor-neutral plan; this does not execute edits or renders.",
     {"template_id": ("string", "Stable template ID from video_templates"),
      "inputs": ("object", "Optional values supplied for the template's input fields")}, ["template_id"]),
]


def _json_type(t: str) -> dict:
    if t == "array":
        return {"type": "array", "items": {"type": "string"}}
    return {"type": t}


# Array-of-objects props: _json_type() defaults items to strings, which makes
# models send plain strings for cicard lists — cicard requires objects.
_ARRAY_OBJECT_ITEMS = {
    ("pcb_design", "components"): {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Component name/part number"},
            "footprint": {"type": "string", "description": "Package footprint, e.g. QFN48, SOIC8, 0402"},
        },
        "required": ["name", "footprint"],
    },
    ("electronic_system", "subsystems"): {
        "type": "object",
        "properties": {
            "name": {"type": "string"},
            "part": {"type": "string"},
            "quantity": {"type": "integer"},
        },
    },
}


def _apply_array_object_items(name: str, properties: dict) -> None:
    for (tool, prop), items in _ARRAY_OBJECT_ITEMS.items():
        if tool == name and prop in properties:
            properties[prop]["items"] = items


_TASK_DISPLAY_STYLES = (
    "cards", "minimal", "checklist", "numbered", "timeline", "kanban", "table",
    "pills", "progress", "terminal", "bento", "editorial", "outline", "bands",
    "icon", "glass", "stepper", "chips", "focus", "stripes", "compact", "magazine",
)


def _apply_task_display_style_enum(name: str, properties: dict) -> None:
    if name == "task_plan" and "display_style" in properties:
        properties["display_style"]["enum"] = list(_TASK_DISPLAY_STYLES)


def build_openai_tools() -> list:
    tools = []
    for name, desc, props, req in _TOOL_SPEC:
        properties = {k: {**_json_type(v[0]), "description": v[1]} for k, v in props.items()}
        _apply_array_object_items(name, properties)
        _apply_task_display_style_enum(name, properties)
        tools.append({
            "type": "function",
            "function": {
                "name": name,
                "description": desc,
                "parameters": {"type": "object", "properties": properties, "required": req},
            },
        })
    return tools


def build_gemini_declarations() -> list:
    decls = []
    for name, desc, props, req in _TOOL_SPEC:
        properties = {k: {**_json_type(v[0]), "description": v[1]} for k, v in props.items()}
        _apply_array_object_items(name, properties)
        _apply_task_display_style_enum(name, properties)
        decls.append({
            "name": name,
            "description": desc,
            "parameters": {"type": "OBJECT", "properties": properties, "required": req},
        })
    return decls


OPENAI_TOOLS = build_openai_tools()
GEMINI_DECLS = build_gemini_declarations()

# Tool groups for per-task selection (keeps the schema small = fewer tokens).
_GROUPS = {
    "web": ["web_search", "web_navigate", "web_buttons", "web_click", "web_type", "web_text", "web_close"],
    "files": ["list_dir", "read_file", "write_file", "search", "move", "open"],
    "ui": ["list_windows", "read_element", "click", "type", "press"],
    "voice": ["voice_tts", "voice_stt"],
    "code": ["run_python"],
    "calendar": ["calendar_list", "calendar_add", "calendar_delete"],
    "lab": ["lab_run"],
    "image": ["image_read"],
    "pdf": ["pdf_read"],
    "hack": ["hack_list", "hack_request_permission", "hack_approve", "hack_check_permission"],
    "cicard": ["cicard_health", "pcb_design", "electronic_system", "building_model", "compound_model", "cicard_components", "cicard_arch_components", "cicard_studio"],
    "video": ["video_templates", "video_template"],
}
_BROWSER_LIVE_TOOLS = {
    "web_navigate", "web_buttons", "web_click", "web_type", "web_text", "web_close",
    "map_open",
}
_OPENAI_BY_NAME = {t["function"]["name"]: t for t in OPENAI_TOOLS}
_GEMINI_BY_NAME = {d["name"]: d for d in GEMINI_DECLS}

_WEB_KW = ["search the web", "google", "youtube", "website", "web", "url", "http",
           "navigate", "go to", "open ", "click", "link", "video", "play", "browser", "site"]
_FILE_KW = ["file", "folder", "directory", "downloads", "read", "write", "save", "move",
            "rename", "path", "/home", "txt", "document"]
_UI_KW = ["window", "application", "button", "desktop", "screen", "press", "hotkey", "focus"]
_VOICE_KW = ["speak", "say", "say this", "talk", "voice", "listen", "transcribe", "microphone", "hear"]
_CODE_KW = ["run python", "execute", "calculate", "compute", "code", "script", "math"]
_CAL_KW = ["calendar", "schedule", "appointment", "meeting", "event", "remind me at", "what's on my calendar"]
_TIME_KW = ["time", "clock", "what time", "current time", "what's the time", "what is the time", "what time is it"]
_EMAIL_KW = ["email", "mail", "send email", "read email", "check email", "inbox"]
_MAP_KW = ["map", "maps", "directions", "location", "address", "where is"]
_IMAGE_KW = ["image", "photo", "picture", "png", "jpg", "jpeg", "screenshot", "decode image"]
_PDF_KW = ["pdf", "pdf read", "extract pdf", "read pdf"]
_HACK_KW = ["hack", "shell", "script", "run script", "execute script", "sysinfo", "diskusage", "netinfo", "listproc"]
_CICARD_KW = ["cicard", "pcb", "circuit board", "gerber", "electronic system", "enclosure", "building model", "compound model", "schematic", "design", "build", "whoop", "drone", "quadcopter", "brushless", "motor", "frame", "device", "circuit", "board"]
_VIDEO_KW = ["video", "cgi", "vfx", "motion graphics", "color grade", "sound design", "lower third", "transition", "footage", "compositing"]
_LAB_KW = ["simulate", "simulation", "monte carlo", "montecarlo", "what if", "what-if", "expected value", "probability", "risk", "trials", "distribution", "outcome", "lab"]
_TODO_KW = ["todo", "to-do", "task", "tasks", "to do list", "task list", "plan", "to-do list"]


def select_tool_names(messages: list) -> list:
    """Pick relevant tools and always keep the agentic plan lifecycle available."""
    text = ""
    for m in reversed(messages):
        if m["role"] == "user":
            text = m["content"].lower()
            break
    names: set = {"task_plan", "task_complete", "task_fail", "task_goals"}
    matched = False
    if any(k in text for k in _WEB_KW):
        names |= set(_GROUPS["web"]); matched = True
    if any(k in text for k in _FILE_KW):
        names |= set(_GROUPS["files"]); matched = True
    if any(k in text for k in _UI_KW):
        names |= set(_GROUPS["ui"]); matched = True
    if any(k in text for k in _VOICE_KW):
        names |= set(_GROUPS["voice"]); matched = True
    if any(k in text for k in _CODE_KW):
        names |= set(_GROUPS["code"]); matched = True
    if any(k in text for k in _CAL_KW):
        names |= set(_GROUPS["calendar"]); matched = True
    if any(k in text for k in _TIME_KW):
        names.add("get_current_time"); matched = True
    if any(k in text for k in _EMAIL_KW):
        names |= {"email_send", "email_list"}; matched = True
    if any(k in text for k in _MAP_KW):
        names.add("map_open"); matched = True
    if any(k in text for k in _LAB_KW):
        names |= set(_GROUPS["lab"]); matched = True
    if any(k in text for k in _IMAGE_KW):
        names.add("image_read"); matched = True
    if any(k in text for k in _PDF_KW):
        names.add("pdf_read"); matched = True
    if any(k in text for k in _HACK_KW):
        names |= set(_GROUPS["hack"]); matched = True
    if any(k in text for k in _CICARD_KW):
        names |= set(_GROUPS["cicard"]); matched = True
    if any(k in text for k in _VIDEO_KW):
        names |= set(_GROUPS["video"]); matched = True
    if any(k in text for k in _TODO_KW):
        names |= {"todo_add", "todo_list", "todo_complete", "todo_delete",
                  "task_add", "task_list", "task_complete", "task_fail",
                  "task_plan", "task_goals"}; matched = True
    if not matched:
        names |= set(_GROUPS["web"]) | set(_GROUPS["files"])
    return [n for n in _OPENAI_BY_NAME if n in names]


def tools_for(names: list):
    return [_OPENAI_BY_NAME[n] for n in names], [_GEMINI_BY_NAME[n] for n in names]

# Prompt fallback used only for the local Qwen model (no native tools).
TOOLS_SCHEMA = (
    "You have tools. To use one, reply with ONLY a JSON object (no prose). "
    "The system runs it and returns the result.\n"
    + "\n".join(f'  {{"action":"{n}",...}}' for n, _, _, _ in _TOOL_SPEC)
    + "\nReply with only the JSON object."
)

ASK_INSTRUCTION = (
    "You may call ask_user when a request is genuinely ambiguous or is missing a "
    "detail you cannot infer — which file, which account, which approach, what "
    "time range. Ask one question per turn, with 2-4 short concrete options. "
    "Never ask about something the conversation already answers, and never ask "
    "just to confirm you understood. Once the user answers, continue the task."
)

# Instructs the model to plan a to-do list and follow it (Kilo-style), so the
# frontend can render live progress as each task is completed/failed.
PLAN_INSTRUCTION = (
    "ACTIONS MODE IS ON. You MUST manage work with a to-do list.\n\n"
    "WORKFLOW (always follow this):\n"
    "1. Base planning only on the latest user request. Never recreate or show "
    "tasks from a previous request unless the user explicitly asks to continue it. "
    "For a latest request that involves more than one step, first call task_plan "
    "with a short 'goal' and an ordered list of concrete 'steps'. This creates "
    "the user's to-do list. Also choose the best display_style for the plan "
    "from the task_plan options; the UI starts with your choice, then shuffles "
    "through other layouts while the task panel is open.\n"
    "2. Then execute the steps one at a time by calling the appropriate tools.\n"
    "3. After finishing each step, call task_complete with that task's id "
    "(or task_fail if it could not be done) so the user sees live progress.\n"
    "4. Do not repeat a step. When all steps are done, write the final answer "
    "to the user.\n"
    "5. If the request is simple (one step), just answer directly — no plan needed.\n"
    "Never skip step 1 when the request is multi-step. The frontend renders "
    "your task plan as a live checklist the user can watch.\n"
    "CICARD FIRST: If the request involves designing a PCB, circuit board, "
    "electronic system, enclosure, building model, compound model, drone, or "
    "device, call cicard_health FIRST (before task_plan and before any other "
    "tool) to open cicard, then actually GENERATE the design by calling the "
    "matching tool (pcb_design / electronic_system / building_model / "
    "compound_model). Do NOT merely describe the thing or write a guide/BOM/"
    "instructions in text when cicard can build it — always call the cicard "
    "tools to produce real output files, then briefly summarize what was "
    "generated. For pcb_design, components MUST be objects like "
    "{\"name\":\"STM32F411\",\"footprint\":\"QFN48\"} — never plain strings — "
    "and every component needs a footprint (guess a standard package like "
    "QFN48/SOIC8/0402 if unsure). Cicard has built-in libraries: call "
    "cicard_components / cicard_arch_components to pick real electronic "
    "parts and architectural elements, and pass architectural elements to "
    "building_model via its elements list. For a proper PCB project (schematic "
    "nets, placement, routing, ERC/DRC, Gerber export), prefer cicard_studio: "
    "create -> add_component (with pin_map for verified parts) -> connect_pin "
    "per net -> set_board -> run_erc -> place_components -> route_board -> "
    "run_drc -> export. Reuse the project_id from create in every later call, "
    "fix ERC/DRC errors it reports instead of inventing geometry, and use undo "
    "to revert a bad step."
)

TASKS_MARK = "\u0002TASKS\u0002"
TASKS_END = "\u0003"
# A clarifying question from the agent: \u0004ASK\u0004{json}\u0005. The stream
# ends there and the client renders the question with its options.
ASK_MARK = "\u0004ASK\u0004"
ASK_END = "\u0005"

# Steering: while a run streams, the client POSTs to /steer. The instruction is
# held per run id and injected into the agent loop at the next step boundary, so
# the run keeps the tool work it has already done instead of restarting.
STEER_MARK = "\u0006STEER\u0006"
STEER_END = "\u0007"
# A Cicard tool is about to execute: \u0010CICARD_PROGRESS\u0010{tool}\u0011.
CICARD_PROGRESS_MARK = "\u0010CICARD_PROGRESS\u0010"
CICARD_PROGRESS_END = "\u0011"
# One executed tool call: \u0008STEP\u0008{json}\u0009 with tool, ok, summary
# and a capped result body the client can render as output.
STEP_MARK = "\u0008STEP\u0008"
STEP_END = "\u0009"
# Browser progress and preview events are sent only to the chat stream.
BROWSER_UI_MARK = "\u0012CHROME_UI\u0012"
BROWSER_UI_END = "\u0013"
STEP_BODY_LIMIT = 6000
MAX_PENDING_STEERS = 8
STEER_NOTE = "[Steering instruction from the user — apply it from here on: {text}]"
RUN_TTL_S = 900

_RUNS_LOCK = threading.Lock()
_RUN_STEERS: dict = {}
_RUN_TS: dict = {}


def _register_run(run_id: str) -> None:
    now = time.time()
    with _RUNS_LOCK:
        for stale in [k for k, ts in _RUN_TS.items() if now - ts > RUN_TTL_S]:
            _RUN_TS.pop(stale, None)
            _RUN_STEERS.pop(stale, None)
        _RUN_STEERS[run_id] = []
        _RUN_TS[run_id] = now


def _drop_run(run_id: str) -> None:
    with _RUNS_LOCK:
        _RUN_STEERS.pop(run_id, None)
        _RUN_TS.pop(run_id, None)


def _add_steer(run_id: str, text: str) -> bool:
    with _RUNS_LOCK:
        bucket = _RUN_STEERS.get(run_id)
        if bucket is None or len(bucket) >= MAX_PENDING_STEERS:
            return False
        bucket.append(text)
        return True


def _drain_steers(run_id) -> list:
    if not run_id:
        return []
    with _RUNS_LOCK:
        bucket = _RUN_STEERS.get(run_id)
        if not bucket:
            return []
        items = list(bucket)
        bucket.clear()
        return items

app = FastAPI(title="Aura")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    tools: bool | None = None
    # Client-generated id so it can POST /steer while this run is streaming.
    run_id: str | None = None
    # Absolute paths of uploaded images (must live under UPLOAD_ROOT).
    images: list[str] | None = None
    video_template_id: str | None = None
    video_template_inputs: dict | None = None


class SteerRequest(BaseModel):
    run_id: str
    text: str


class ActRequest(BaseModel):
    model_config = {"extra": "allow"}
    action: str
    path: str | None = None
    content: str | None = None
    append: bool | None = None
    max_chars: int | None = None
    pattern: str | None = None
    limit: int | None = None
    src: str | None = None
    dst: str | None = None
    cmd: str | None = None
    app: str | None = None
    name: str | None = None
    role: str | None = None
    text: str | None = None
    keys: object | None = None
    x: int | None = None
    y: int | None = None
    query: str | None = None
    q: str | None = None
    url: str | None = None
    index: int | None = None
    selector: str | None = None
    submit: bool | None = None
    headless: bool | None = None
    key: str | None = None
    tags: object | None = None
    code: str | None = None
    script: str | None = None
    timeout: int | None = None


@app.get("/health")
def health():
    return {
        "status": "ok",
        "chain": ONLINE_CHAIN + ["qwen"],
        "keys": {
            "groq": bool(GROQ_KEY),
            "gemini": bool(GEMINI_KEY),
            "openrouter": bool(OPENROUTER_KEY),
        },
        "qwen_path": bool(LLAMA_MODEL_PATH),
        "tools": len(_TOOL_SPEC),
    }


@app.get("/browser/live.mjpeg")
async def browser_live(request: Request):
    if request.headers.get("origin") != "null":
        raise HTTPException(status_code=403, detail="Live browser stream is local-only.")

    browser = _tool_actions("browser")

    async def frames():
        last_revision = -1
        while not await request.is_disconnected():
            frame, revision, status, _ = await asyncio.to_thread(browser._web_live_frame)
            if frame and revision != last_revision:
                yield (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(frame)}\r\n\r\n".encode("ascii")
                    + frame
                    + b"\r\n"
                )
                last_revision = revision
            if status == "error":
                return
            elif status == "idle" and last_revision >= 0:
                return
            await asyncio.sleep(0.02)

    return StreamingResponse(
        frames(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "X-Accel-Buffering": "no",
            "Cross-Origin-Resource-Policy": "cross-origin",
        },
    )


# --------------------------- plain streaming (no tools) --------------------

async def _stream_openai_compatible(url: str, key: str, model: str, messages: list):
    payload = {"model": model, "messages": messages, "stream": True}
    async with httpx.AsyncClient(timeout=120) as client:
        async with client.stream(
            "POST", url, headers={"Authorization": f"Bearer {key}"}, json=payload
        ) as r:
            if r.status_code != 200:
                raise RuntimeError(f"{url} -> HTTP {r.status_code}")
            async for line in r.aiter_lines():
                if not line or not line.startswith("data: "):
                    continue
                data = line[6:]
                if data == "[DONE]":
                    break
                try:
                    delta = json.loads(data)["choices"][0]["delta"].get("content", "")
                except Exception:
                    delta = ""
                if delta:
                    yield delta


async def _stream_gemini(messages: list, images=None):
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent?key={GEMINI_KEY}"
    )
    system = "\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = []
    for m in messages:
        role = m["role"]
        if role == "system":
            continue
        # Assistant turns must be sent back as "model", otherwise every
        # follow-up loses the conversation context.
        contents.append({
            "role": "model" if role == "assistant" else "user",
            "parts": [{"text": m["content"]}],
        })
    if images:
        for c in reversed(contents):
            if c["role"] == "user":
                c["parts"] += [
                    {"inline_data": {"mime_type": im["mime"], "data": im["b64"]}} for im in images
                ]
                break
    body = {"contents": contents}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(url, json=body)
        if r.status_code != 200:
            raise RuntimeError(f"gemini -> HTTP {r.status_code}")
        parts = r.json()["candidates"][0]["content"].get("parts", [])
        text = "".join(p.get("text", "") for p in parts)
        if text:
            yield text


_qwen = None


def _qwen_complete(messages: list) -> str:
    global _qwen
    if _qwen is None:
        from llama_cpp import Llama

        _qwen = Llama(model_path=LLAMA_MODEL_PATH, n_ctx=4096, verbose=False)
    out = _qwen.create_chat_completion(messages=messages, max_tokens=512)
    return out["choices"][0]["message"]["content"]


# ------------------------- native tool-calling agent -----------------------

def _exec_tool(name: str, args: dict) -> dict:
    from automation import run_action

    payload = {"action": name}
    if isinstance(args, dict):
        payload.update(args)
    try:
        return run_action(payload)
    except Exception as e:
        return {"ok": False, "error": str(e)}


SEP = "@@AURA_ANSWER@@"


def _summ(result: dict) -> str:
    try:
        s = json.dumps(result, ensure_ascii=False)
    except Exception:
        s = str(result)
    s = s.replace("\n", " ")
    return s if len(s) <= 140 else s[:137] + "..."


def _collect_images(paths):
    """Read uploaded images into inline data for vision-capable providers.

    Only files under the upload inbox are eligible: this endpoint must not become
    a way to read an arbitrary local file and ship it to a cloud model.
    """
    if not paths:
        return []
    root = str(UPLOAD_ROOT.resolve())
    out, total = [], 0
    for raw in paths:
        try:
            p = Path(str(raw)).resolve()
        except Exception:
            continue
        if not str(p).startswith(root + os.sep) or not p.is_file():
            continue
        mime = mimetypes.guess_type(p.name)[0] or ""
        if mime not in VISION_MIMES:
            continue
        try:
            data = p.read_bytes()
        except Exception:
            continue
        total += len(data)
        if total > VISION_MAX_TOTAL:
            break
        out.append({"mime": mime, "b64": base64.b64encode(data).decode("ascii")})
    return out


def _step_json(name: str, ok: bool, summary: str, result) -> str:
    """Wire payload for one tool call: summary plus a capped result body.

    The body travels as a JSON string so the client can decide how to render it
    (stdout, file list, search hits, or raw JSON) without guessing.
    """
    body = None
    if result is not None:
        try:
            body = json.dumps(result, ensure_ascii=False)
        except Exception:
            body = str(result)
        # Cicard design payloads (full board/BOM) need more room than chatty steps.
        limit = 60000 if name in (
            "pcb_design", "electronic_system", "building_model", "compound_model",
            "cicard_components", "cicard_arch_components", "cicard_studio",
        ) else STEP_BODY_LIMIT
        if len(body) > limit:
            body = body[:limit] + "\u2026"
    return json.dumps(
        {"tool": name, "ok": bool(ok), "summary": summary, "body": body},
        ensure_ascii=False,
    )


async def _openai_agent(url: str, key: str, model: str, messages: list, tools: list, run_id=None):
    """Yield ('step', name, ok, detail) / ('steer', text) events, then ('final', text)."""
    msgs = copy.deepcopy(messages)
    async with httpx.AsyncClient(timeout=120) as client:
        for _ in range(MAX_TOOL_STEPS):
            # Pick up anything the user steered into this run since the last step.
            for steer_text in _drain_steers(run_id):
                msgs.append({"role": "user", "content": STEER_NOTE.format(text=steer_text)})
                yield ("steer", steer_text)
            body = {"model": model, "messages": msgs, "tools": tools, "tool_choice": "auto"}
            r = await client.post(url, headers={"Authorization": f"Bearer {key}"}, json=body)
            if r.status_code != 200:
                raise RuntimeError(f"{url} -> HTTP {r.status_code}")
            msg = r.json()["choices"][0]["message"]
            calls = msg.get("tool_calls")
            if not calls:
                yield ("final", msg.get("content") or "")
                return
            msgs.append(msg)
            for tc in calls:
                fn = tc.get("function", {})
                name = fn.get("name", "")
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except Exception:
                    args = {}
                if name == "ask_user":
                    # Hand the question to the client and stop this turn.
                    yield ("ask", args)
                    return
                if name in _GROUPS["cicard"]:
                    yield ("cicard_progress", name, args)
                if name in _BROWSER_LIVE_TOOLS:
                    yield ("browser_progress", name, args)
                result = await asyncio.to_thread(_exec_tool, name, args)
                yield ("step", name, bool(result.get("ok", True)), _summ(result), result)
                msgs.append({
                    "role": "tool",
                    "tool_call_id": tc.get("id"),
                    "content": json.dumps(result, ensure_ascii=False),
                })

    # Budget exhausted: one more call with no tools, so the user gets a real
    # summary of the work instead of an internal marker.
    try:
        wrap = msgs + [{"role": "user", "content": STEP_LIMIT_NOTE}]
        async with httpx.AsyncClient(timeout=120) as wrap_client:
            r = await wrap_client.post(
                url, headers={"Authorization": f"Bearer {key}"}, json={"model": model, "messages": wrap}
            )
        if r.status_code == 200:
            text = r.json()["choices"][0]["message"].get("content") or ""
            if text.strip():
                yield ("final", text)
                return
    except Exception:
        pass
    yield ("final", f"(stopped after {MAX_TOOL_STEPS} tool steps without a final answer)")


async def _gemini_agent(messages: list, decls: list, run_id=None, images=None):
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent?key={GEMINI_KEY}"
    )
    system_text = "\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = []
    for m in messages:
        if m["role"] == "system":
            continue
        role = "model" if m["role"] == "assistant" else "user"
        contents.append({"role": role, "parts": [{"text": m["content"]}]})
    if images:
        for c in reversed(contents):
            if c["role"] == "user":
                c["parts"] += [
                    {"inline_data": {"mime_type": im["mime"], "data": im["b64"]}} for im in images
                ]
                break
    async with httpx.AsyncClient(timeout=120) as client:
        for _ in range(MAX_TOOL_STEPS):
            for steer_text in _drain_steers(run_id):
                contents.append({"role": "user", "parts": [{"text": STEER_NOTE.format(text=steer_text)}]})
                yield ("steer", steer_text)
            body = {"contents": contents, "tools": [{"function_declarations": decls}]}
            if system_text:
                body["systemInstruction"] = {"parts": [{"text": system_text}]}
            r = await client.post(url, json=body)
            if r.status_code != 200:
                raise RuntimeError(f"gemini -> HTTP {r.status_code}")
            parts = r.json()["candidates"][0]["content"]["parts"]
            calls = [p["functionCall"] for p in parts if "functionCall" in p]
            if not calls:
                yield ("final", "".join(p.get("text", "") for p in parts))
                return
            contents.append({"role": "model", "parts": parts})
            for call in calls:
                name = call.get("name", "")
                if name == "ask_user":
                    yield ("ask", call.get("args", {}))
                    return
                if name in _GROUPS["cicard"]:
                    yield ("cicard_progress", name, call.get("args", {}))
                if name in _BROWSER_LIVE_TOOLS:
                    yield ("browser_progress", name, call.get("args", {}))
                result = await asyncio.to_thread(_exec_tool, name, call.get("args", {}))
                yield ("step", name, bool(result.get("ok", True)), _summ(result), result)
                contents.append({
                    "role": "user",
                    "parts": [{"functionResponse": {"name": name, "response": result}}],
                })

    # Budget exhausted: one more call with no tools so the user gets a summary.
    try:
        wrap = {"contents": contents + [{"role": "user", "parts": [{"text": STEP_LIMIT_NOTE}]}]}
        if system_text:
            wrap["systemInstruction"] = {"parts": [{"text": system_text}]}
        async with httpx.AsyncClient(timeout=120) as wrap_client:
            r = await wrap_client.post(url, json=wrap)
        if r.status_code == 200:
            parts = r.json()["candidates"][0]["content"]["parts"]
            text = "".join(p.get("text", "") for p in parts)
            if text.strip():
                yield ("final", text)
                return
    except Exception:
        pass
    yield ("final", f"(stopped after {MAX_TOOL_STEPS} tool steps without a final answer)")


async def run_agent(messages: list, run_id=None, images=None):
    """Yield agent events; the first provider that yields a 'final' wins."""
    names = select_tool_names(messages)
    # Always allow planning/task tools so the model can build and follow a to-do.
    names = list(dict.fromkeys(list(names) + [
        "ask_user",
        "task_plan", "task_list", "task_complete", "task_fail", "task_add", "task_goals",
        "cicard_health", "pcb_design", "electronic_system", "building_model", "compound_model",
        "cicard_components", "cicard_arch_components", "cicard_studio",
    ]))
    openai_tools, gemini_decls = tools_for(names)
    plan_msgs = [
        {"role": "system", "content": PLAN_INSTRUCTION + "\n\n" + ASK_INSTRUCTION}
    ] + copy.deepcopy(messages)
    # Cicard first: on a design request, open cicard before anything else so the
    # UI lights up and shows cicard coming online ahead of the design steps.
    _latest_user = ""
    for _m in reversed(messages):
        if isinstance(_m, dict) and _m.get("role") == "user":
            _latest_user = str(_m.get("content", ""))
            break
    if any(k in _latest_user.lower() for k in _CICARD_KW):
        yield ("cicard_progress", "planning", {"goal": _latest_user})
        try:
            _pres = await asyncio.to_thread(_exec_tool, "cicard_health", {})
            _ok = bool(_pres.get("ok", True))
            yield ("step", "cicard_health", _ok, "opening cicard…" if _ok else "cicard unavailable")
        except Exception as exc:
            yield (
                "step",
                "cicard_health",
                False,
                "CiCard health check failed",
                {"ok": False, "error": str(exc)},
            )
    # Only Gemini is sent image data, so it goes first when images are attached.
    order = ONLINE_CHAIN if not images else ["gemini"] + [n for n in ONLINE_CHAIN if n != "gemini"]
    for name in order:
        gen = None
        try:
            if name == "groq" and GROQ_KEY:
                gen = _openai_agent(
                    "https://api.groq.com/openai/v1/chat/completions", GROQ_KEY, GROQ_MODEL, plan_msgs, openai_tools, run_id
                )
            elif name == "gemini" and GEMINI_KEY:
                gen = _gemini_agent(plan_msgs, gemini_decls, run_id, images)
            elif name == "openrouter" and OPENROUTER_KEY:
                gen = _openai_agent(
                    "https://openrouter.ai/api/v1/chat/completions", OPENROUTER_KEY, OPENROUTER_MODEL, plan_msgs, openai_tools, run_id
                )
            if gen is None:
                continue
            async for ev in gen:
                yield ev
                if ev[0] == "final":
                    return
        except Exception:
            continue
    # Local Qwen fallback (prompt-based, single tool round).
    if LLAMA_MODEL_PATH and os.path.exists(LLAMA_MODEL_PATH):
        try:
            msgs = [{"role": "system", "content": TOOLS_SCHEMA + "\n\n" + PLAN_INSTRUCTION + "\n\n" + ASK_INSTRUCTION}] + copy.deepcopy(messages)
            for steer_text in _drain_steers(run_id):
                msgs.append({"role": "user", "content": STEER_NOTE.format(text=steer_text)})
                yield ("steer", steer_text)
            text = await asyncio.to_thread(_qwen_complete, msgs)
            parsed = None
            try:
                parsed = json.loads(text.strip())
            except Exception:
                parsed = None
            if isinstance(parsed, dict) and parsed.get("action"):
                if parsed["action"] == "ask_user":
                    yield ("ask", parsed)
                    return
                if parsed["action"] in _GROUPS["cicard"]:
                    yield ("cicard_progress", parsed["action"], parsed)
                if parsed["action"] in _BROWSER_LIVE_TOOLS:
                    yield ("browser_progress", parsed["action"], parsed)
                result = await asyncio.to_thread(_exec_tool, parsed["action"], parsed)
                yield ("step", parsed["action"], bool(result.get("ok", True)), _summ(result), result)
                msgs2 = msgs + [
                    {"role": "assistant", "content": text},
                    {"role": "user", "content": "[Tool result] " + json.dumps(result, ensure_ascii=False)},
                ]
                text = await asyncio.to_thread(_qwen_complete, msgs2)
            yield ("final", text)
        except Exception as e:
            yield ("final", f"[aura error: qwen {e}]")
        return
    yield ("final", "[aura error: all models unavailable]")


# -------------------------------- endpoints --------------------------------

@app.get("/video/templates")
def video_templates():
    return _tool_actions("video")._video_templates({})


@app.get("/video/templates/{template_id}")
def video_template(template_id: str):
    result = _tool_actions("video")._video_template({"template_id": template_id})
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("error", "video template not found"))
    return result


@app.get("/video/assets/{asset_category}/{filename}")
def video_asset(asset_category: str, filename: str):
    asset_path = _tool_actions("video")._video_asset_path(asset_category, filename)
    if asset_path is None:
        raise HTTPException(status_code=404, detail="video asset not found")
    return FileResponse(asset_path)


@app.post("/steer")
async def steer(req: SteerRequest):
    """Inject an instruction into a run that is already streaming.

    Returns {ok: true} once it is queued for pickup at the next agent step. When
    the run has already finished, returns {ok: false, active: false} so the
    client can fall back to sending it as a normal turn.
    """
    run_id = (req.run_id or "").strip()[:64]
    text = (req.text or "").strip()[:2000]
    if not run_id or not text:
        return {"ok": False, "error": "run_id and text are required"}
    if not _add_steer(run_id, text):
        return {"ok": False, "error": "no active run", "active": False}
    return {"ok": True, "run_id": run_id}


@app.post("/chat")
async def chat(req: ChatRequest):
    messages = [{"role": m.role, "content": m.content} for m in req.messages]
    messages = _apply_video_template(
        messages, req.video_template_id, req.video_template_inputs
    )
    images = _collect_images(req.images)
    run_id = (req.run_id or "").strip()[:64]
    # Only agent runs can be steered: plain mode has no step loop to steer into.
    if run_id and req.tools:
        _register_run(run_id)

    if req.tools:
        async def gen_tools():
            _tasks = _tool_actions("tasks")
            _tasks.reset_tasks()
            selected_tools = set(select_tool_names(messages))
            yield BROWSER_UI_MARK + json.dumps({
                "phase": "turn_start",
                "browser_expected": bool(selected_tools & _BROWSER_LIVE_TOOLS),
                "cicard_expected": bool(selected_tools & set(_GROUPS["cicard"])),
            }, ensure_ascii=False) + BROWSER_UI_END

            def tasks_payload():
                try:
                    return _tasks.list_goals({}).get("goals", [])
                except Exception:
                    return []

            answer = ""
            cicard_seen = False
            yield TASKS_MARK + json.dumps(tasks_payload(), ensure_ascii=False) + TASKS_END
            async for ev in run_agent(messages, run_id, images):
                if ev[0] == "step":
                    name, ok, detail = ev[1], ev[2], ev[3]
                    result = ev[4] if len(ev) > 4 else None
                    if name in _GROUPS["cicard"]:
                        cicard_seen = True
                    # One row in the client's run ledger, with renderable output.
                    yield STEP_MARK + _step_json(name, ok, detail, result) + STEP_END
                    if name in _BROWSER_LIVE_TOOLS:
                        browser_state = _tool_actions("browser")._web_live_snapshot(-1)
                        yield BROWSER_UI_MARK + json.dumps({
                            "phase": "complete",
                            "tool": name,
                            "ok": ok,
                            "summary": detail,
                            "state": browser_state,
                        }, ensure_ascii=False) + BROWSER_UI_END
                    # Push the live to-do state so the UI can tick items off.
                    yield TASKS_MARK + json.dumps(tasks_payload(), ensure_ascii=False) + TASKS_END
                elif ev[0] == "steer":
                    # Confirm the steering instruction was picked up by the loop.
                    yield STEER_MARK + json.dumps({"text": ev[1]}, ensure_ascii=False) + STEER_END
                elif ev[0] == "cicard_progress":
                    cicard_seen = True
                    yield CICARD_PROGRESS_MARK + json.dumps(
                        {"tool": ev[1], "arguments": ev[2]}, ensure_ascii=False
                    ) + CICARD_PROGRESS_END
                elif ev[0] == "browser_progress":
                    yield BROWSER_UI_MARK + json.dumps({
                        "phase": "start",
                        "tool": ev[1],
                        "arguments": ev[2],
                    }, ensure_ascii=False) + BROWSER_UI_END
                elif ev[0] == "ask":
                    # The agent wants an answer before doing anything else: send
                    # the question and end the stream without a final answer.
                    yield ASK_MARK + json.dumps(ev[1], ensure_ascii=False) + ASK_END
                    if run_id:
                        _drop_run(run_id)
                    return
                else:
                    answer = ev[1]
                    if ev[0] == "final" and cicard_seen:
                        yield CICARD_PROGRESS_MARK + json.dumps(
                            {"tool": "finished"}, ensure_ascii=False
                        ) + CICARD_PROGRESS_END
            yield SEP + "\n"
            for i in range(0, len(answer), 24):
                yield answer[i:i + 24]
                await asyncio.sleep(0.01)
            if run_id:
                _drop_run(run_id)

        return StreamingResponse(gen_tools(), media_type="text/plain")

    async def _text_chain():
        committed = False
        for name in ONLINE_CHAIN:
            try:
                if name == "groq" and GROQ_KEY:
                    async for d in _stream_openai_compatible(
                        "https://api.groq.com/openai/v1/chat/completions", GROQ_KEY, GROQ_MODEL, messages
                    ):
                        committed = True
                        yield d
                elif name == "gemini" and GEMINI_KEY:
                    async for d in _stream_gemini(messages):
                        committed = True
                        yield d
                elif name == "openrouter" and OPENROUTER_KEY:
                    async for d in _stream_openai_compatible(
                        "https://openrouter.ai/api/v1/chat/completions", OPENROUTER_KEY, OPENROUTER_MODEL, messages
                    ):
                        committed = True
                        yield d
                else:
                    continue
                if committed:
                    return
            except Exception:
                if committed:
                    return
                continue

        if LLAMA_MODEL_PATH and os.path.exists(LLAMA_MODEL_PATH):
            try:
                # Signal the client to show a "loading local model" animation
                # while the .gguf is lazily loaded (no internet fallback path).
                yield "\u0001LOCAL_LOADING\u0001"
                text = await asyncio.to_thread(_qwen_complete, messages)
                if text:
                    yield text
                return
            except Exception as e:
                yield f"\n[aura error: qwen {e}]"
                return
        yield "\n[aura error: all models unavailable]"

    async def gen():
        # With images attached, Gemini goes first: it is the only provider here
        # that is sent image data. If it cannot answer, the text chain still runs
        # so the turn is not lost (the files remain readable from disk).
        if images and GEMINI_KEY:
            committed = False
            try:
                async for d in _stream_gemini(messages, images):
                    committed = True
                    yield d
                if committed:
                    return
            except Exception:
                if committed:
                    return
        async for d in _text_chain():
            yield d

    return StreamingResponse(gen(), media_type="text/plain")


def _safe_rel(rel: str, fallback: str) -> str:
    """Keep a browser-supplied relative path inside the upload folder."""
    rel = (rel or "").replace("\\", "/").strip("/")
    parts = [p for p in rel.split("/") if p and p not in (".", "..")]
    if not parts:
        parts = [fallback]
    return "/".join(parts[-8:])  # cap depth so a deep tree cannot escape


@app.post("/upload")
async def upload(files: list[UploadFile] = File(...), paths: str = Form(None)):
    """Store attached files in a dated inbox and return their absolute paths.

    `paths` is an optional JSON array parallel to `files`, holding each file's
    relative path (folder uploads), so directory structure is preserved. The
    client then puts those paths in the prompt; the agent reads them with its
    normal file tools.
    """
    rels: list = []
    if paths:
        try:
            parsed = json.loads(paths)
            if isinstance(parsed, list):
                rels = [str(p) for p in parsed]
        except Exception:
            rels = []

    if len(files) > UPLOAD_MAX_FILES:
        return {"ok": False, "error": f"too many files (max {UPLOAD_MAX_FILES})"}

    base = UPLOAD_ROOT / time.strftime("%Y-%m-%d") / (time.strftime("%H%M%S") + "-" + uuid.uuid4().hex[:6])
    base.mkdir(parents=True, exist_ok=True)

    saved = []
    for i, item in enumerate(files):
        rel = _safe_rel(rels[i] if i < len(rels) else "", item.filename or f"file-{i + 1}")
        target = base / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        size = 0
        too_big = False
        with open(target, "wb") as out:
            while True:
                chunk = await item.read(256 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > UPLOAD_MAX_BYTES:
                    too_big = True
                    break
                out.write(chunk)
        if too_big:
            try:
                target.unlink()
            except Exception:
                pass
            saved.append({"name": Path(rel).name, "rel": rel,
                          "error": f"larger than {UPLOAD_MAX_BYTES // (1024 * 1024)} MB"})
            continue
        saved.append({
            "name": Path(rel).name,
            "rel": rel,
            "path": str(target),
            "size": size,
            "mime": item.content_type or mimetypes.guess_type(rel)[0] or "application/octet-stream",
        })

    accepted = [s for s in saved if s.get("path")]
    return {"ok": True, "dir": str(base), "files": saved, "count": len(accepted)}


@app.post("/act")
async def act(req: ActRequest):
    from automation import run_action

    return run_action(req.model_dump())


class TTSRequest(BaseModel):
    text: str
    voice: str | None = "en"
    speed: int | None = 160


class PiperTTSRequest(BaseModel):
    text: str
    output_wav: str | None = None


@app.post("/voice/tts")
async def voice_tts(req: TTSRequest):
    """Synthesize text to speech using Piper (realistic female voice) with espeak-ng fallback.

    Returns WAV audio that the browser can play directly.
    """
    _voice = _tool_actions("voice")
    from fastapi.responses import Response

    result = _voice.tts(req.text, voice=req.voice, speed=req.speed)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error", "tts failed")}
    wav_bytes = result.get("wav_bytes")
    if not wav_bytes:
        return {"ok": False, "error": "no audio produced"}
    return Response(content=wav_bytes, media_type="audio/wav")


@app.post("/voice/tts/piper")
async def voice_tts_piper(req: PiperTTSRequest):
    """Synthesize text to speech with Piper only (no espeak fallback).

    Returns WAV audio on success, or {ok: false, error} as JSON. When output_wav
    is given, the same audio is also written to that path.
    """
    _voice = _tool_actions("voice")
    from fastapi.responses import Response

    result = await asyncio.to_thread(_voice.piper_tts, req.text)
    if not result.get("ok"):
        return result
    wav_bytes = result.get("wav_bytes")
    if not wav_bytes:
        return {"ok": False, "error": "no audio produced"}
    if req.output_wav:
        try:
            with open(req.output_wav, "wb") as f:
                f.write(wav_bytes)
        except Exception as e:
            return {"ok": False, "error": f"cannot write {req.output_wav}: {e}"}
    return Response(content=wav_bytes, media_type="audio/wav")


class STTRequest(BaseModel):
    duration: int | None = 5


@app.post("/voice/stt")
async def voice_stt(req: STTRequest):
    _voice = _tool_actions("voice")

    return _voice.stt(duration=req.duration)


@app.post("/voice/transcribe")
async def voice_transcribe(file: UploadFile = File(...)):
    """Transcribe an uploaded audio file (WAV/PCM) captured in the browser."""
    _voice = _tool_actions("voice")

    data = await file.read()
    if not data:
        return {"ok": False, "error": "empty upload"}
    return _voice.transcribe_bytes(data)


class DictateRequest(BaseModel):
    chunk_ms: int | None = 300
    energy_threshold: float | None = 0.02
    silence_chunks: int | None = 4
    max_utterance_s: int | None = 30
    engine: str | None = "whisper"


@app.post("/voice/dictate")
async def voice_dictate(req: DictateRequest):
    """Continuous dictation with Voice Activity Detection.

    Streams SSE-style events as the user speaks:
      data: {"event": "listening"}
      data: {"event": "speech_start"}
      data: {"event": "utterance", "text": "...", "engine": "whisper-tiny"}
      data: {"event": "error", "error": "..."}
      data: {"event": "stopped"}

    The client should keep the connection open and display each utterance
    as it arrives. Close the connection to stop dictation.
    """
    _voice = _tool_actions("voice")
    import json as _json

    async def gen():
        # dictate_stream() is a blocking audio generator, so it runs in a worker
        # thread and hands events to this coroutine through an asyncio queue.
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()
        stop = threading.Event()
        done = object()

        def _worker():
            try:
                for event in _voice.dictate_stream(
                    sample_rate=16000,
                    chunk_ms=req.chunk_ms or 300,
                    energy_threshold=req.energy_threshold or 0.02,
                    silence_chunks=req.silence_chunks or 4,
                    max_utterance_s=req.max_utterance_s or 30,
                    engine=req.engine or "whisper",
                ):
                    if stop.is_set():
                        break
                    loop.call_soon_threadsafe(queue.put_nowait, event)
            except Exception as e:
                loop.call_soon_threadsafe(queue.put_nowait, {"event": "error", "error": str(e)})
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, done)

        threading.Thread(target=_worker, name="aura-dictate", daemon=True).start()
        try:
            while True:
                event = await queue.get()
                if event is done:
                    break
                yield f"data: {_json.dumps(event, ensure_ascii=False)}\n\n"
        finally:
            # Client closed the connection: stop pulling audio.
            stop.set()

    return StreamingResponse(gen(), media_type="text/event-stream")


def _load_calendar_module():
    return _tool_actions("calendar")


@app.get("/calendar")
async def calendar_list(limit: int = 10):
    _cal_mod = _load_calendar_module()
    return _cal_mod.list_events(limit=limit)


class CalendarAddRequest(BaseModel):
    title: str
    when: str | None = None
    duration_min: int | None = 60
    description: str | None = ""


@app.post("/calendar/add")
async def calendar_add(req: CalendarAddRequest):
    _cal_mod = _load_calendar_module()
    return _cal_mod.add_event(
        title=req.title, when=req.when,
        duration_min=req.duration_min, description=req.description or "",
    )


class CalendarDeleteRequest(BaseModel):
    title: str | None = None
    uid: str | None = None


@app.post("/calendar/delete")
async def calendar_delete(req: CalendarDeleteRequest):
    _cal_mod = _load_calendar_module()
    return _cal_mod.delete_event(title=req.title, uid=req.uid)


# ------------------------------- task endpoints ----------------------------

@app.get("/tasks")
async def tasks_list(goal: str | None = None):
    _tasks = _tool_actions("tasks")

    return _tasks.list_tasks({"goal": goal} if goal else {})


@app.get("/tasks/goals")
async def tasks_goals():
    _tasks = _tool_actions("tasks")

    return _tasks.list_goals({})


class TaskAddRequest(BaseModel):
    goal: str | None = None
    text: str


@app.post("/tasks/add")
async def tasks_add(req: TaskAddRequest):
    _tasks = _tool_actions("tasks")

    return _tasks.add_task({"goal": req.goal, "text": req.text})


class TaskUpdateRequest(BaseModel):
    task_id: str
    result: str | None = None
    error: str | None = None


@app.post("/tasks/complete")
async def tasks_complete(req: TaskUpdateRequest):
    _tasks = _tool_actions("tasks")

    return _tasks.complete_task({"task_id": req.task_id, "result": req.result})


@app.post("/tasks/fail")
async def tasks_fail(req: TaskUpdateRequest):
    _tasks = _tool_actions("tasks")

    return _tasks.fail_task({"task_id": req.task_id, "error": req.error or "task failed"})


class TaskDeleteRequest(BaseModel):
    task_id: str


@app.post("/tasks/delete")
async def tasks_delete(req: TaskDeleteRequest):
    _tasks = _tool_actions("tasks")

    return _tasks.delete_task({"task_id": req.task_id})
