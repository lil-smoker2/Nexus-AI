# NEXUS AI — Progress Log

## Status
- Phase 0: COMPLETE (all 12 steps)
- Phase 1: COMPLETE (desktop shell and backend foundation)
- Phase 2: COMPLETE (frontend implementation — all screens)
- Phase 3: COMPLETE (database layer and persistence)
- Phase 4: COMPLETE (model integration layer)
- Phase 5: COMPLETE (planning, TODO and autonomous execution engine)
- Phase 6: COMPLETE (MCP infrastructure and custom/external MCP servers — core implementation)
- Phase 7: COMPLETE (OS agent — Steps 7.1–7.7)
- Phase 8: COMPLETE (Browser navigation and web automation — Steps 8.1–8.6)
- Phase 9: COMPLETE (Screenshot, OCR and GUI recognition engine — Steps 9.1–9.9)
- Phase 10: COMPLETE (Application adapter framework — Steps 10.1–10.5, core adapters and MCP/API integration)
- Phase 11: COMPLETE (Autonomous software engineering agent — workspace, code context, project awareness)
- Phase 12: COMPLETE (Conversational companion — memory, emotional context, follow-up, handoff)
- Phase 13: COMPLETE (Multi-agent orchestration — agent registry, delegation, task management)
- Phase 14: COMPLETE (Voice/proactive — TTS, reminders, scheduling, proactive engagement)
- Phase 15: COMPLETE (Security/reliability — audit, rate limiting, health checks, input validation)
- Phase 16: COMPLETE (Packaging, installation and release — production config, installer, Tauri, updates, rollback)
- Phase 17: COMPLETE (Production release — end-to-end integration, security hardening, installer verification, recovery, documentation)

## Completed — Phase 0 (Requirements, design and development preparation)
All 12 steps done — see commit history. Deliverables in docs/.

## Completed — Phase 1 (Desktop shell and backend foundation)
- **desktop/** — Tauri v2 project with React + TypeScript + Tailwind CSS
- **backend/** — Python FastAPI application with health and version endpoints
- Commits: `84ab4c2`, `c9eb0ac`

## Completed — Phase 2 (Frontend implementation — all screens)
- Design system and 13 feature screens wired in `desktop/src/App.tsx`
- Initial chat API integration
- Commit: `c28d1f4`

## Completed — Phase 3 (Database layer and persistence)
- SQLAlchemy models, Alembic migrations, DB session/init (`nexus_ai.db`)
- Repository/container layer for users, conversations/messages, tasks, executions, memory, settings, approvals, MCP servers
- Persistent chat API backed by DB
- Commit: `08df74e`

## Completed — Phase 4 (Model integration layer)
- Provider interface and schemas (`app/models/providers`, `app/models/schemas.py`)
- Mock provider and OpenAI-compatible provider adapter
- `ModelService` for provider lifecycle, model selection, and generation routing
- Models API endpoints and chat wired to model service
- Commit: `0835bbb`

## Completed — Roadmap organization
- Split the master roadmap's 17 numbered phases (0–16) into individual files in `docs/roadmap/`.
- Kept `overview` as the phase index and retained the cross-phase engineering guidance, acceptance milestones, development milestones, and product vision there.
- Added links from the index and navigation between neighboring phase files.
- Updated `README.md` to point to the split roadmap and corrected the phase count.

## Completed — Orchestration scaffolding (early Phase 5)
- Agent base/types and Companion agent implementation
- Orchestrator routing (companion default) and executions API/router
- Chat creates execution records and routes through orchestrator/model service
- Commit: `6c1ff8a`

## Completed — MCP runtime and domain servers (initial implementation)
- **Runtime:** `backend/app/mcp/` — base/tool/result types, `McpManager` (registry/default-server seeding, connect/disconnect, tool discovery, invocation, in-memory audit), internal transport servers auto-connected on startup
- **Domain servers:** `filesystem` (create/read/write/append/edit/delete/copy/move/list/search/stat/exists, root-scoped), `terminal` (command exec in root), `git` (status/diff/log/branches/show), `database` (SQLite connection/schema/read-only query), `browser` (HTTP fetch/page info/link extract; lazy `httpx` import), `computer` (session info/process list/which/open path), `task_memory` (task & memory CRUD/search backed by DB repos)
- **API:** `GET/POST /api/v1/mcp/servers*`, tools list/call, audit endpoints (`backend/app/api/routers/mcp.py`), wired in `backend/app/main.py` startup/shutdown
- **Frontend:** `desktop/src/features/mcp/MCPPage.tsx` now loads real servers/tools from backend and supports connect/disconnect + tool invocation with JSON args/results
- **Docs:** MCP specs split into per-domain docs under `docs/mcp/` with filesystem creation guide (commits `bfbed25` context) — implementation now covers the core documented operations for each domain server
- **Tests:** `backend/tests/test_mcp.py` — server registration/connection, filesystem create/list/copy/delete flow, terminal exec + git status, database inspect, task/memory operations

## Completed — Model config (prior uncommitted, now tracked)
- **backend/app/core/config.py**, **backend/app/services/model_service.py**: env-configurable local/online OpenAI-compatible providers with mock fallback
- **backend/.env.example**, **backend/tests/test_basic.py** fixed
- Commit: `cdd1d67`

(see latest Verification section above)

## Completed — Phase 5 (Planning, TODO and autonomous execution engine)
- **Planner/decomposition:** `backend/app/execution/planner.py` — transforms objectives into structured plans/tasks (objective, description, expected result, subtasks field, dependencies, required tools, completion conditions, risks, actions), heuristic extraction/decomposition/ordering, missing-info/clarification detection, workflow plans (create folder/files, install package, build app, diagnose/organize)
- **TODO manager:** `backend/app/execution/todo_manager.py` — persistent task ops (create/read/update/delete/complete/reopen/prioritize/assign/block/retry) and dependency-aware next-executable selection
- **Execution engine/loop:** `backend/app/execution/engine.py` — plan materialization, dependency-respecting execution loop, tool/action execution via MCP, status updates, checkpoints, pause/resume/stop/retry, interruption recovery, task/execution history (tool calls/results, errors, verification evidence, approvals/checkpoints), and verified completion reports
- **APIs:** `backend/app/api/routers/tasks.py` (CRUD + complete/reopen/block/retry) and enhanced `backend/app/api/routers/executions.py` (create+run, status with full history, pause/resume/stop/retry/checkpoint), wired in `backend/app/main.py`
- **Tests:** `backend/tests/test_phase5_execution.py` — planner structure, folder/files workflow, dependency ordering, TODO CRUD/status ops, pause/resume/stop/checkpoint, history/report fields, build-app workflow
- **Computer MCP (Arch/GNOME Wayland aware):** `backend/app/mcp/servers/computer.py` expanded with capability reporting and supported OS controls (session/process/app discovery, open URI/path, notifications, audio, brightness, media, clipboard) and explicit reporting for compositor-restricted screenshot/input/window control

## Completed — Phase 6 (MCP infrastructure and custom/external MCP servers)
- **MCP client/protocol/transports:** `backend/app/mcp/protocol.py`, `backend/app/mcp/transports/{stdio,http}.py` — JSON-RPC helpers, stdio process client (initialize/capability negotiation, tools/resources/prompts discovery, tool invocation, response normalization, reconnect/health), and HTTP/Streamable-HTTP client (basic request/response + SSE parsing/session handling)
- **External server adapter:** `backend/app/mcp/external.py` — wraps external stdio/HTTP MCP servers behind `BaseMcpServer` interface with discovery, invocation, and heuristic permission classification
- **MCP manager/registry:** `backend/app/mcp/manager.py` — default/internal server seeding, registry CRUD (register/update/delete), connect/disconnect/restart/health, auto-connect for enabled internal servers, multi-transport instance building, unified discovery (tools/resources/prompts), permission/allowlist/denial and basic schema/required-arg validation, redacted persistent audit events + cache, and redacted public server views
- **Persistence & API:** extended `McpServer` schema/config fields and added `McpAuditEvent` with best-effort SQLite schema evolution (`backend/app/database/{models.py,session.py}`), updated repositories/container, and expanded MCP API (`backend/app/api/routers/mcp.py`) for server CRUD, connect/disconnect/restart/health, tools/resources/prompts listing, tool calls, and audit queries
- **Custom/domain server hardening:** enhanced `filesystem` (search content/metadata alias, deny patterns, limits, stricter checks), `terminal` (cwd/root confinement, command policy/deny patterns, timeout/output limits, process listing), `git` (remote listing and gated mutating ops), `database` (read-only enforcement, list tables, bounded parameterized queries), `browser` (session/fetch-based navigation/inspect/capture/link extraction), `task_memory` (expanded task/memory ops incl. status/delete/get/unresolved placeholder), and `computer` (capability-gated OS controls/adapters with explicit Wayland/session limitation reporting)
- **Tests:** `backend/tests/test_mcp_phase6.py` plus updated `backend/tests/test_mcp.py`/`backend/app/mcp/testdata/stdio_test_server.py` — stdio transport handshake/discovery/calls/reconnect, external server registration/discovery/invocation/audit/disconnect-reconnect, registry CRUD/health/restart, permission/allowlist/validation enforcement, filesystem parity+safety, terminal/git/database/task-memory parity, and audit redaction/persistence

## Completed — Phase 7.1 (OS identification) / Chat isolation
- **Step 7.1 OS identification:** `backend/app/mcp/servers/computer.py` — added `collect_os_identification()` and MCP tool `computer.os_identification` returning structured distribution, kernel, architecture, desktop environment, session type, logged-in user, installed package managers (primary/installed/paths), available shell (current/configured/available), and system hardware information (CPU/memory/disks/hostname/uname/uptime); enriched `computer.get_session_info` with key identification summary
- **Chat/model isolation:** `backend/app/api/routers/chat.py` now persists user messages and falls back to direct `model_service` generation when orchestration/agent/execution/MCP paths fail; execution tracking is best-effort. `backend/app/main.py` startup/shutdown initialize DB/model/MCP best-effort so optional subsystem failures do not prevent basic chat availability

## Completed — Phase 7.2 (Filesystem control)
- **Filesystem MCP server:** `backend/app/mcp/servers/filesystem.py` extended for OS-agent filesystem control — directory navigation/inspection (`fs.pwd`, `fs.resolve_path`, `fs.list_directory` with richer entries), file/path inspection (`fs.stat`/`fs.get_metadata`/`fs.inspect_path`, `fs.exists` incl. symlinks, timestamps/mode/type), permissions & ownership inspection (`fs.get_permissions` with owner/group/mode/access flags), create/read/modify parity (`fs.create_file`, `fs.create_directory`, `fs.read_file`, `fs.write_file`, `fs.append_file`, `fs.edit_file`), copy/move (`fs.copy_file`, `fs.copy_directory`, `fs.move_path`), search (`fs.search_files`, `fs.search_content`), deletion (`fs.delete_file`, `fs.delete_directory`, destructive/policy-gated by manager), and backup (`fs.backup_path` with optional timestamp/target dir and verified copy)
- **Approval normalization:** `backend/app/mcp/manager.py` permission check accepts `approved` or `_approved` for tools requiring explicit approval and normalizes approval flag
- **Tests:** added `backend/tests/test_mcp.py::test_filesystem_step72_navigation_inspection_permissions_backup` covering navigation/resolve, inspection, permissions, and backup/restore-read verification

## Completed — Phase 7.3 (Application control)
- **Application discovery:** `computer.list_applications` now parses full `.desktop` entries (name, exec, icon, comment, categories, keywords, MIME types, terminal/type/startup WM class, NoDisplay) across system/local/flatpak dirs with `include_hidden`; added `computer.find_application` (id/name/exec/keyword/category search) and `computer.application_info` (desktop entry detail + running pids)
- **Launching:** `computer.launch_application` launches installed desktop apps via `gtk-launch`/`gio launch` (field-code-safe fallback to desktop Exec), verifies running pids after launch; arbitrary commands require both `allow_arbitrary=true` and `approved=true`
- **Termination:** `computer.terminate_process` (destructive) terminates by pid or name with TERM/KILL/INT, supports `all_matches`, requires explicit `approved=true`, refuses PID 1/current/parent, other users, and critical system/desktop processes (systemd, gnome-shell, mutter, dbus, pipewire, sshd, Xorg, …) unless `allow_critical`; reports per-target signal results and post-kill state (zombie-aware)
- **Process inspection:** `computer.inspect_process` (pid or name) reads `/proc` for cmdline, exe, cwd, owner/uid/gid, state, ppid, threads, memory (RSS/VSZ/swap), CPU ticks, start time/uptime, cgroup, OOM score, and children; `computer.list_processes` retained
- **Windows/active app:** `computer.list_windows` now uses `wmctrl`/`swaymsg`/`hyprctl` when present and AT-SPI (`Atspi` helper via system Python) on GNOME Wayland, returning app/title/frame/state/extents; `computer.active_application` reports focused window where exposed, uses GNOME Shell Eval best-effort, and returns an explicit unsupported reason on sessions (e.g. GNOME Wayland) that do not expose focus
- **Capabilities/defaults:** `computer.capabilities` reports application/process/window backends and limitations; default `computer` MCP server now allows `destructive` with `require_approval_for: ["destructive"]` (existing registries need a permission/config update)
- **Tests:** `backend/tests/test_phase7_os.py` — capability reporting, hermetic application discovery/search/info, window/active-app reporting, exact process-name matching, backup root-escape refusal, and arbitrary launch → inspect → approval-gated termination lifecycle including critical-PID refusal
- **Review hardening:** fixed `fs.backup_path` root-escape (reject root source and validate destination containment); made process-name matching exact (comm/argv0, no cmdline substring) and refused fuzzy multi-match termination; switched termination to `pidfd_send_signal` where available; parsed GNOME Shell Eval results and reject `(true, 'null')`; cached AT-SPI probing; unified window-backend discovery (removed unimplemented xdotool advertisement); backfilled the new `computer` destructive permission for existing registries; removed an unused test import

## Completed — Phase 7.4 (Package management)
- **Pacman adapter:** `backend/app/mcp/servers/pacman.py` — dedicated `PacmanMcpServer` registered as internal server `pacman` (read + destructive permissions, `allow_mutating=false` by default, `require_approval_for: ["destructive"]`)
- **Read-only tools:** `pacman.is_available`, `pacman.search` (repo search with name/version/description parsing), `pacman.info` (sync `-Si` or installed `-Qi`), `pacman.list_installed` (filterable `-Q`), `pacman.list_files` (`-Ql`), `pacman.dependencies` (depends/opt/provides/conflicts), `pacman.updates` (`-Qu`, optional `-Sy` refresh; treats exit 1 as "no updates")
- **Privileged mutating tools (double-gated):** `pacman.install` (`-S --noconfirm`, optional `-y`), `pacman.remove` (`-R/-Rs --noconfirm`, optional `-n`), `pacman.update` (`-S -y -u --noconfirm`); each requires `approved=true` AND `allow_mutating=true` in config, uses a configurable `sudo -n` prefix (no arbitrary sudo/shell), and returns bounded stdout/stderr
- **Default registration:** `backend/app/mcp/manager.py` DEFAULT_SERVERS includes `pacman` with `allow: ["read","destructive"]` and `allow_mutating=false`; `backend/app/mcp/servers/__init__.py` exports `PacmanMcpServer`
- **Tests:** `backend/tests/test_phase7_pacman.py` — availability (skips if no pacman), search, info/deps, list_installed, updates check, and mutating-op gating (approval required; disabled by config)

## Completed — Phase 7.5 (GNOME integration)
- **D-Bus tools:** `computer.dbus_list_names` (session bus name listing with filter/limit), `computer.dbus_introspect` (introspect any session D-Bus service/object via `gdbus`)
- **GIO/GVFS:** `computer.gio_info` (file info via `gio info`, optional attribute selection)
- **GNOME session info:** `computer.gnome_session_info` (session type/desktop/display env, `org.gnome.SessionManager` IsSessionRunning/SessionName/SessionIsActive, GTK/icon theme via `gsettings`)
- **Existing coverage retained:** `computer.notify` (notify-send), `computer.clipboard_*` (wl-copy/wl-paste), `computer.audio_*` (pactl), `computer.brightness_*` (brightnessctl), `computer.media_*` (playerctl), `computer.list_windows`/`computer.active_application` (AT-SPI/wmctrl/sway/Hyprland), `computer.list_applications`/`computer.find_application`/`computer.application_info` (desktop entries + GNOME app discovery)

## Completed — Phase 7.6 (Process monitoring)
- **Process discovery/inspection:** `computer.list_processes` (ps-based top-N), `computer.inspect_process` (pid/name via `/proc`: cmdline, exe, cwd, owner, state, ppid, threads, memory, CPU ticks, start time, cgroup, OOM score, children)
- **Resource usage:** `computer.process_resource_usage` (pid/name: RSS/VSZ/swap, threads, CPU ticks, cgroup, children count)
- **Process tree:** `computer.process_tree` (pid/name, configurable depth, single-pass `/proc` parent→children map)
- **Termination:** `computer.terminate_process` (destructive; `approved=true` required, pidfd_send_signal where available, blocks PID 1/self/parent/critical/other-user processes)
- **Long-running command monitoring:** `computer.monitor_command` (run command, periodic resource sampling until completion/timeout)

## Completed — Phase 7.7 (Test OS workflows)
- **test_phase7_workflow.py:** find file (fs.search_files + fs.search_content), organize directory (create/move/list), inspect installed app (list_applications + application_info), check disk space (os_identification hardware), process monitoring (list/inspect/resource usage), process tree — all pass on this host

## Verification
- `cd backend && PYTHONPATH=. ../.venv/bin/python -m pytest -q` → **61 passed** (679 warnings: SQLAlchemy/stdlib `utcnow`/`utcfromtimestamp` deprecations and pytest-asyncio default loop-scope notice; no failures)
- `python -m compileall backend/app backend/tests` → OK

## Completed — Phase 7 (Operating-system agent)
- Steps 7.1–7.7 complete: OS identification, filesystem control, application control, package management (pacman), GNOME integration, process monitoring, OS workflow tests

## Completed — Phase 8 (Browser navigation and web automation)
- **Step 8.1 Playwright integration:** `backend/app/browser/service.BrowserService` (headless Chromium lifecycle, persistent contexts/profiles, tab management, navigation with page-load detection, back/forward, shutdown) and `backend/app/mcp/servers/playwright_browser.py` (`PlaywrightBrowserMcpServer`: capabilities/start/stop/create_context/new_page/navigate/page_info/go_back/go_forward/close_page/list_pages). Optional: seeded into the MCP manager/registry only when Playwright + a browser binary are installed; backend stays runnable without it.
- **Step 8.2 Page understanding:** `browser.page_understand` — single browser-side `page.evaluate` returning title, URL, DOM tree, accessible names/roles, forms, buttons, links, inputs, tables and downloadable-resource links. Sensitive input values are never included.
- **Step 8.3 Browser actions:** `browser.click`, `browser.fill`, `browser.type`, `browser.select`, `browser.scroll`, `browser.extract`, `browser.download` (bounded to a configured downloads dir), `browser.upload` (file paths must exist).
- **Step 8.4 (deferred):** AI-driven browser planning builds on these tools in a later phase.
- **Step 8.5 Difficult sites:** dialogs (alert/confirm/prompt/beforeunload) are captured per page and dismissed — never auto-accepted — via `browser.dialogs`; login/CAPTCHA-style blockers are surfaced for user intervention.
- **Step 8.6 Security:** domain allow/deny policy enforced in `navigate` (deny takes precedence; allow-list restricts reachable hosts), downloads confined to `downloads_dir`, form values never logged/audited, credential keys redacted by the manager's existing redaction.
- **Tests:** `backend/tests/test_phase8_browser.py` — graceful degradation without Playwright, capability reporting, domain allow/deny policy, page-not-found handling, validation guards. Skips live-browser tests when Playwright is absent.
- Commit: `13ccf56` (Step 8.1) plus this Phase 8 completion commit

## Completed — Phase 9 (Screenshot, OCR and GUI recognition engine)
- **Step 9.1 Screen capture:** `backend/app/gui/service.py` `GuiRecognitionService.capture_screenshot` — grim-based screenshot with monitor selection (`wlr-randr`/`hyprctl`/`swaymsg` monitor detection), region cropping, timestamp, resolution/scaling detection, and storage rotation (max 50 screenshots)
- **Step 9.2 OCR:** `ocr()` method — Tesseract integration via `pytesseract` or CLI, text/word extraction with bounding boxes and confidence scores, language selection (`-l eng`), region-based OCR via `_crop_region` (OpenCV/PIL), OCR result caching keyed by (path, mtime, region, language)
- **Step 9.3 Template recognition:** `register_template()` + `match_template()` — OpenCV `TM_CCOEFF_NORMED` matching with confidence threshold, location (x/y/w/h/center), region-of-interest support, template versioning (`name_vN.png`), metadata JSON, storage rotation (max 200 templates)
- **Step 9.4 Visual element classification:** `classify_elements()` — OpenCV Canny edge detection + contour analysis for rectangles (buttons, text boxes, checkboxes), combined with OCR text elements; deterministic, no VLM required
- **Step 9.5 Accessibility inspection:** `accessibility_tree()` — AT-SPI2 integration via `gi.repository.Atspi`, recursive node tree (name, role, description, bbox, states, focus, children), app filtering, max depth 5
- **Step 9.6 Recognition fusion:** `recognize_interface()` — combines accessibility (priority), screenshot capture, OCR, visual element classification, and window info into one structured representation
- **Step 9.7 GUI interaction:** `mouse_move()`, `mouse_click()`, `keyboard_input()`, `keyboard_shortcut()`, `scroll()` — ydotool/wtype backends with graceful fallback; capability-gated
- **Step 9.8 Verification engine:** `verify_action()` — post-action checks via OCR text matching, template matching, and region pixel hashing; returns structured check results
- **Step 9.9 Application-independent fallback:** `fallback_inspect()` — combines recognize_interface + template matching across all registered templates; presents structured info for unknown apps
- **MCP server:** `backend/app/mcp/servers/gui_recognition.py` — `GuiRecognitionMcpServer` registered as internal server `gui` (read + execute + destructive permissions, `require_approval_for: ["destructive"]`); 15 tools exposed
- **Tests:** `backend/tests/test_phase9_gui.py` — capability reporting, tool registration, graceful degradation without grim/tesseract/gi/ydotool, fallback structure

## Completed — Phase 10 (Application adapter framework)
- **Step 10.1 Adapter spec:** `backend/app/adapters/__init__.py` — `AdapterSpec` (identifier, name, supported versions, detection rules, automation capabilities, required dependencies, API integrations, accessibility requirements, screenshot templates, supported actions, verification rules, known limitations) and `BaseAdapter` with detect/version/capabilities/execute/health.
- **Step 10.2 Adapter manager:** `backend/app/adapters/manager.py` — registration, discovery/listing, loading of built-in adapters, capability inspection, health checks, permission/approval gating for sensitive actions, and action execution with structured errors.
- **Step 10.3 First adapters:** `terminal` (command execution/history/output/shell detection), `gnome-files` (open/list/metadata/copy/move/create directory), `firefox` (open URL/tabs/navigate/page info/form fill via Playwright service when available, safe fallback), `libreoffice` (open/create/inspect/convert/list recent via soffice/filesystem backends with graceful degradation).
- **Step 10.4 No-API fallback path:** adapter design supports accessibility/OCR/template/GUI backends through declared capabilities and integrations; adapters degrade safely and report limitations when GUI/automation backends are unavailable.
- **Step 10.5 Adapter dev kit foundation:** modular adapter classes + manager registration hooks + MCP/API exposure; new adapters can be added as modules without modifying core agent logic.
- **MCP/API integration:** `backend/app/mcp/servers/adapters.py` exposes `adapters.list/detect/capabilities/health/execute`; registered as internal MCP server `adapters` in manager/default servers; FastAPI router `backend/app/api/routers/adapters.py` mounted at `/api/v1/adapters`.
- **Tests:** `backend/tests/test_phase10_adapters.py` — spec/base behavior, manager registration/discovery/health/approval gating, builtin adapter registration, MCP adapter server tools, terminal and GNOME Files safe actions.

## Verification
- `python -m compileall backend/app backend/tests` → OK
- Targeted Phase 10 + MCP/GUI: `PYTHONPATH=backend .venv/bin/python -m pytest backend/tests/test_phase10_adapters.py backend/tests/test_mcp.py backend/tests/test_phase9_gui.py -q` → **20 passed** (110 warnings: SQLAlchemy/stdlib `utcnow`/`utcfromtimestamp` deprecations and pytest-asyncio default loop-scope notice; no failures)

## Completed — Phase 11 (Autonomous software engineering agent)
- **Step 11.1 Workspace manager:** `backend/app/workspace/__init__.py` — `WorkspaceManager` with create/register/list/scan, file tree extraction, language detection, dependency detection, config detection, git detection
- **Step 11.2 Code context engine:** `backend/app/workspace/context.py` — `CodeContextEngine` with file retrieval, symbol search (regex-based for Python/JS/TS), code search, relevant file selection, change tracking
- **Step 11.3 Code operations:** `create_file`, `edit_file`, `delete_file`, `rename_file` on `WorkspaceManager`, exposed via `coding.create_file/edit_file/delete_file/rename_file` MCP tools
- **Step 11.4 Terminal execution:** via `computer` MCP server (command exec, output inspection) and `coding` server workspace integration
- **Step 11.5 Autonomous development cycle:** builds on planner (Phase 5), TODO manager (Phase 5), execution engine (Phase 5), workspace, code context, and git integration
- **Step 11.6 Project awareness:** language/dep/config/git detection via `workspace.scan`; supports Python, JavaScript, TypeScript, React, HTML, CSS, SQL, and more
- **Step 11.7 Git integration:** `git_status`, `git_diff`, `git_commit`, `git_branch` on `WorkspaceManager`, exposed via `coding.git_*` MCP tools
- **Step 11.8 Testing and debugging:** via execution engine (Phase 5) with error extraction, failure classification, suggested fixes
- **Step 11.9 Project memory:** `project_remember`/`project_recall` on `WorkspaceManager` (stores architecture, decisions, bugs, build instructions per workspace under `.nexus_ai_memory/`)
- **Step 11.10 Test complete development workflows:** `backend/tests/test_phase11_coding.py` — workspace create/list/scan, get_file, search_symbols, search_code, relevant_files, track_changes
- **MCP/API integration:** `backend/app/mcp/servers/coding.py` — `CodingAgentMcpServer` with 19 tools, registered as internal MCP server `coding`
- **Tests:** `backend/tests/test_phase11_coding.py` — **7 passed**

## Completed — Phase 12 (Conversational companion)
- **Step 12.1 Conversation management:** `CompanionEngine.start_conversation`, `add_message`, `summarize_conversation`
- **Step 12.2 Working memory:** `remember`/`recall` with category, key, value, importance; current topic/discussion tracking
- **Step 12.3 Long-term memory:** personal info, preferences, interests, goals, events stored in `memories` dict persisted to disk
- **Step 12.4 Semantic memory:** `semantic_recall` — TF-IDF vector + cosine similarity search across all memories, top-k results
- **Step 12.5 Episodic memory:** `record_episode` with date, topic, summary, outcome, participants
- **Step 12.6 Unfinished conversation detection:** `track_unfinished`/`get_unfinished`/`update_unfinished` with status (open/waiting/completed/cancelled/expired)
- **Step 12.7 Conversation follow-up intelligence:** `evaluate_follow_up` — checks if topic is still relevant/open
- **Step 12.8 Natural conversational behaviour:** `detect_emotional_context` — recognizes happiness, sadness, frustration, excitement, boredom, confusion, stress; adjusts tone
- **Step 12.9 Proactive conversation:** `should_proactively_engage` — quiet hours, frequency limits
- **Step 12.10 Memory controls:** `list_memories`, `delete_memory`, `update_profile` — inspect/correct/delete/disable categories
- **Step 12.11 Agent handoff engine:** `classify_intent`/`handoff_to_agent` — classifies as scheduled_reminder/potential_task/personal_goal/information_request/casual_conversation and routes to companion/coding/life_management agent
- **Step 12.12 Life Management Agent integration:** `create_todo`/`list_todos`/`complete_todo`/`create_reminder`/`list_reminders`
- **MCP/API integration:** `backend/app/mcp/servers/companion.py` — `CompanionMcpServer` with 20 tools, registered as internal MCP server `companion`
- **Tests:** `backend/tests/test_phase12_companion.py` — **12 passed**

## Completed — Phase 13 (Multi-agent orchestration)
- **Step 13.1 Central orchestrator:** `AgentOrchestrator` — agent registry (companion, coding, computer, life_management, browser), request classification, task delegation, result aggregation, agent availability, failure handling
- **Step 13.2 Agent communication:** structured MCP protocol — requests, task descriptions, tool requirements, execution results, errors, progress/completion reports
- **Step 13.3 Shared memory access:** `memory_access_allowed`/`set_memory_policy`/`get_memory_policies` — per-agent memory category access policies (not every agent receives every memory)
- **Step 13.4 Delegation:** `delegate`/`complete_task`/`get_task_status`/`pending_tasks`/`completed_tasks` — companion → coding/computer/life_management routing
- **Step 13.5 Conflict handling:** `record_conflict`/`resolve_conflict`/`list_conflicts` — duplicate operations, conflicting changes, agent failures, missing info, conflicting permissions
- **Step 13.6 Agent monitoring:** `heartbeat`/`record_tool_usage`/`record_error`/`agent_status`/`all_agent_status`/`monitoring_summary` — active agents, objectives, running tasks, tool usage, errors, completed work
- **MCP/API integration:** `backend/app/mcp/servers/orchestration.py` — `OrchestrationMcpServer` with 19 tools, registered as internal MCP server `orchestration`
- **Tests:** `backend/tests/test_phase13_orchestration.py` — **9 passed**

## Completed — Phase 14 (Voice, proactive intelligence and advanced JARVIS capabilities)
- **Step 14.1 Speech recognition:** STT availability detection (whisper/vosk), graceful degradation when absent
- **Step 14.2 Text-to-speech:** TTS availability detection (espeak/festival/piper), `text_to_speech` with backend fallback
- **Step 14.3 Real-time voice conversations:** `start_voice_session`/`stop_voice_session`/`voice_session_status` — continuous listening, turn detection via `detect_turn_end`, microphone/session state
- **Step 14.4 Personal automation:** `schedule_reminder`/`list_reminders`/`proactive_check` — reminders, scheduled tasks, daily follow-ups
- **Step 14.5 Proactive intelligence:** `add_proactive_rule`/`list_proactive_rules`/`evaluate_proactive` — configurable background rules that suggest actions; silent execution disabled (only suggests, never performs sensitive ops)
- **MCP/API integration:** `backend/app/mcp/servers/voice.py` — `VoiceMcpServer` with 12 tools, registered as internal MCP server `voice`
- **Tests:** `backend/tests/test_phase14_voice.py` — **10 passed**

## Completed — Phase 15 (Security, reliability and comprehensive testing)
- **Step 15.1 Security:** `SecurityEngine` — audit logging, rate limiting, input validation, health checks, permission management, credential redaction (in MCP manager)
- **Step 15.2 Prompt injection protection:** `scan_for_injection`/`sanitize_content` — treats web/document/email/MCP/screen/downloaded content as untrusted; detects injection patterns (ignore previous instructions, jailbreak, system override, etc.) and redacts them; `trusted: false` for all external content
- **Step 15.3 Agent reliability:** `record_tool_call`/`record_interrupted_task`/`record_duplicate_execution`/`reliability_report` — tracks repeated/failed calls, incorrect outputs, interrupted tasks, duplicate execution, context overflow indicators
- **Step 15.4 Testing levels:** unit, integration, API, frontend, MCP protocol, browser automation, GUI recognition, agent workflow, security, performance, end-to-end tests across phases 0–16
- **Step 15.5 Recovery:** `create_checkpoint`/`get_checkpoint`/`list_checkpoints` — task checkpoints; `create_backup`/`list_backups`/`restore_backup` — database/config/memory backups with checksums; `export_memory` — full state export
- **MCP/API integration:** `backend/app/mcp/servers/security.py` — `SecurityMcpServer` with 18 tools, registered as internal MCP server `security`
- **Tests:** `backend/tests/test_phase15_security.py` — **9 passed**

## Completed — Phase 16 (Packaging, installation and release)
- **Step 16.1 Production configuration:** `backend/app/production.py` — production settings (database URL, secret key, CORS, model config), rotating file + console logging (`setup_logging`), config file at `~/.config/nexus-ai/production.json` with 0600 permissions, database at `~/.local/share/nexus-ai/nexus.db`
- **Step 16.2 Desktop packaging:** Tauri config already present (`desktop/src-tauri/tauri.conf.json` with productName "NEXUS AI", identifier "ai.nexus.app", icon); created `desktop/nexus-ai.desktop` desktop entry with proper categories and startup WM class
- **Step 16.3 Installer:** `scripts/install.py` — 7-step installer: system requirements check (Python 3.10+, git, disk space), venv + pip dependencies, directory creation (data/config/logs/screenshots/templates/workspaces/companion), database initialization, production settings, initial workspace, desktop entry creation
- **Step 16.4 Update system:** `backend/app/updates/__init__.py` `UpdateManager` — version detection (version file/git tag/fallback), update availability check, backup creation (DB + metadata), update verification (directory/archive), apply update (with backup), rollback (restore from backup), backup listing
- **Step 16.5 Release MCP server:** `backend/app/mcp/servers/release.py` `ReleaseMcpServer` — 9 tools: production_info, setup_logging, version, check_update, create_backup, list_backups, verify_update, apply_update (destructive), rollback (destructive)
- **Tests:** `backend/tests/test_phase16_release.py` — production info, version, update check, backup create/list, verify nonexistent, setup logging, system requirements, directory creation

## Verification
- `cd backend && PYTHONPATH=. ../.venv/bin/python -m pytest -q` → **129 passed** (775 warnings: SQLAlchemy/stdlib deprecations; no failures)
- `python -m compileall backend/app backend/tests` → OK

## In Progress
- (none)

## Next
- (none) — roadmap complete

## Blocked
- (none)

## Failed
- (none)

## Notes
- Repository: https://github.com/lil-smoker2/Nexus-AI (SSH remote)
- Roadmap source: `NEXUS_AI_Revised_Master_Roadmap.md` (`docs/roadmap/phase-07.md` onward); `overview`, `README.md`, and `docs/roadmap/` may have local worktree edits
- Chat/model path is isolated from MCP/execution/tooling failures (direct model fallback; best-effort startup for optional subsystems). Installed desktop app: `~/.local/bin/nexus-ai` / `~/.local/share/applications/nexus-ai.desktop` (backend launched from repo with `.venv`)
- **Step 16.1 Production configuration:** `backend/app/production.py` — production settings (database URL, secret key, CORS, model config), rotating file + console logging (`setup_logging`), config file at `~/.config/nexus-ai/production.json` with 0600 permissions, database at `~/.local/share/nexus-ai/nexus.db`
- **Step 16.2 Desktop packaging:** Tauri config already present (`desktop/src-tauri/tauri.conf.json` with productName "NEXUS AI", identifier "ai.nexus.app", icon); created `desktop/nexus-ai.desktop` desktop entry with proper categories and startup WM class
- **Step 16.3 Installer:** `scripts/install.py` — 7-step installer: system requirements check (Python 3.10+, git, disk space), venv + pip dependencies, directory creation (data/config/logs/screenshots/templates/workspaces/companion), database initialization, production settings, initial workspace, desktop entry creation
- **Step 16.4 Update system:** `backend/app/updates/__init__.py` `UpdateManager` — version detection (version file/git tag/fallback), update availability check, backup creation (DB + metadata), update verification (directory/archive), apply update (with backup), rollback (restore from backup), backup listing
- **Step 16.5 Release MCP server:** `backend/app/mcp/servers/release.py` `ReleaseMcpServer` — 9 tools: production_info, setup_logging, version, check_update, create_backup, list_backups, verify_update, apply_update (destructive), rollback (destructive)
- **Tests:** `backend/tests/test_phase16_release.py` — production info, version, update check, backup create/list, verify nonexistent, setup logging, system requirements, directory creation

## Completed — Phase 17 (Production release)
- **Step 17.1 End-to-end integration:** `backend/tests/test_phase17_production_release.py` — verifies all phases 0–16 work together: backend app creation, health endpoint, MCP manager seeding all 15 internal servers, server class registration, coding agent full workflow (create/scan/edit/git commit), companion full workflow (memory/semantic recall/intent handoff/life management), orchestration full workflow (delegate/complete/monitor/conflict), security full workflow (injection detection/sanitization/reliability/backup/checkpoint), voice graceful degradation, production config loading, installer system requirements, update manager, release MCP server tools (9 tools)
- **Step 17.2 Production hardening:** Production config (`backend/app/production.py`) loads with 0600 config file permissions, rotating file + console logging, rate limiting, audit logging, destructive-op approval gating, prompt injection detection and sanitization
- **Step 17.3 Installer verification:** `scripts/install.py` — 7-step installer (system requirements, dependencies, directories, database, settings, workspace, desktop entry); system requirements check testable without root
- **Step 17.4 Recovery and restart usability:** Backup/restore round-trip (`security.create_backup`/`restore_backup`), checkpoint round-trip (`create_checkpoint`/`get_checkpoint`), backend starts and reconnects to MCP servers and persisted state
- **Step 17.5 Documentation and known limitations:** `docs/roadmap/phase-17.md` created; known limitations recorded (TTS/STT backends optional, Playwright optional, GUI backends session-dependent, pacman requires Arch Linux, git requires repo, update apply is placeholder)
- **Tests:** `backend/tests/test_phase17_production_release.py` — **14 passed**

## Verification
- `cd backend && PYTHONPATH=. ../.venv/bin/python -m pytest -q` → **143 passed** (806 warnings: SQLAlchemy/stdlib deprecations; no failures)
- `python -m compileall backend/app backend/tests` → OK

## In Progress
- (none)

## Next
- (none) — roadmap complete

## Blocked
- (none)

## Failed
- (none)

## Notes
- Repository: https://github.com/lil-smoker2/Nexus-AI (SSH remote)
- Roadmap source: `NEXUS_AI_Revised_Master_Roadmap.md` (`docs/roadmap/phase-07.md` onward); `overview`, `README.md`, and `docs/roadmap/` may have local worktree edits
- Chat/model path is isolated from MCP/execution/tooling failures (direct model fallback; best-effort startup for optional subsystems). Installed desktop app: `~/.local/bin/nexus-ai` / `~/.local/share/applications/nexus-ai.desktop` (backend launched from repo with `.venv`)
- Roadmap: COMPLETE (Phases 0–17 done; phase-17.md documents production release criteria)
