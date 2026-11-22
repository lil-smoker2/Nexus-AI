# NEXUS AI - Code Problems Report

Generated: 2026-11-21 (workspace inspection)

## Scope
- Inspected current workspace code and git state.
- Ran targeted checks: `PYTHONPATH=backend .venv/bin/python -m pytest -q` (143 passed, 792 warnings) and ad-hoc reproduction commands.
- This report focuses on concrete code/repo problems found during inspection; it is not a full security audit.

## Summary (Calculated)
- **Total problems identified:** 8
- **Severity breakdown:** High: 2, Medium: 4, Low: 2
- **Affected areas:** Application adapters (5), repository/workspace hygiene (1), browser automation integration (1), GUI/MCP efficiency (1)
- **Reproduced with command:** 2
- **Tests currently passing:** 143 passed, 0 failed (warnings present)

## Problems

### P1 - Terminal adapter advertises `detect_shell` but execution fails (High)
**Evidence**
- `backend/app/adapters/terminal.py` declares `supported_actions=["execute", "history", "shell_info", "detect_shell"]` and defines `action_detect_shell()`.
- `TerminalAdapter.execute()` overrides `BaseAdapter.execute()` but only handles `execute/history/shell_info`; it returns `Unknown action: detect_shell`.
- `AdapterManager.execute()` calls `adapter.execute(...)`, so BaseAdapter action dispatch is bypassed.

**Reproduction**
```bash
PYTHONPATH=backend .venv/bin/python -c "from app.adapters.manager import AdapterManager; print(AdapterManager(load_builtins=True).execute('terminal','detect_shell',{}))"
```
**Observed**
```text
{'ok': False, 'error': 'Unknown action: detect_shell', 'adapter': 'terminal', 'action': 'detect_shell'}
```

**Impact**
- API/spec contract mismatch; clients calling a declared supported action fail.
- MCP/API adapter execution for `terminal.detect_shell` is broken.

**Recommended fix**
- Either delegate unknown actions to `super().execute(...)` in `TerminalAdapter.execute()`, or explicitly handle `detect_shell`.
- Add regression test through `AdapterManager.execute("terminal","detect_shell",{})`.

---

### P2 - Adapter action dispatch contract is bypassed by overriding `execute()` (High)
**Evidence**
- `BaseAdapter.execute()` dispatches to `action_<name>` handlers and enforces supported-action contract.
- `TerminalAdapter` overrides `execute()` and only handles `execute/history/shell_info`, while spec declares `detect_shell` and defines `action_detect_shell()`.
- `AdapterManager.execute()` delegates to `adapter.execute()`; because of the override, `detect_shell` fails despite being declared supported.

**Reproduction**
```bash
PYTHONPATH=backend .venv/bin/python -c "from app.adapters.terminal import TerminalAdapter; print(TerminalAdapter().execute('detect_shell', {}))"
```
**Observed**
```text
{'ok': False, 'error': 'Unknown action: detect_shell'}
```

**Impact**
- Same class of bug can affect any adapter that overrides `execute()` without delegating unknown actions to `BaseAdapter.execute()`.
- Creates silent contract drift between declared capabilities and runtime behavior.

**Recommended fix**
- In adapters that override `execute()`, delegate unsupported/unknown actions to `super().execute(action, params)`.
- Add a base/manager test asserting every `supported_actions` entry is executable or explicitly marked unsupported with consistent error metadata.

---

### P3 - Terminal adapter command execution uses `shell=True` with no adapter-level policy guard (Medium)
**Evidence**
- `backend/app/adapters/terminal.py` executes commands via `subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout, cwd=cwd)`.
- No allow/deny policy, no approval gate, no cwd confinement in adapter.

**Impact**
- High-risk command execution surface if exposed to untrusted input or prompt injection.
- Inconsistent with `TerminalMcpServer` which has deny patterns/cwd root checks.

**Recommended fix**
- Add policy checks (deny patterns/allowlist), cwd restrictions, and/or explicit approval for destructive commands.
- Consider routing adapter execution through the hardened terminal MCP/service layer.

---

### P4 - Firefox adapter Playwright automation path is effectively unreachable (Medium)
**Evidence**
- `backend/app/adapters/firefox.py` obtains a `BrowserService` but only uses Playwright when `svc.is_available()` is true.
- `BrowserService.is_available()` is true only after `start()` succeeds; adapter never calls `start()`.
- Ad-hoc check: service created, `available False`; adapter falls back to launching Firefox process.

**Reproduction**
```bash
PYTHONPATH=backend .venv/bin/python - <<'PY'
from app.adapters.firefox import FirefoxAdapter
a=FirefoxAdapter(); svc=a._get_service()
print(type(svc).__name__, svc.is_available() if svc else None)
PY
```
**Observed**
```text
BrowserService False
```

**Impact**
- Declared Playwright-backed actions (`tabs`, `navigate`, `page_info`, `form_fill`) cannot work through the normal adapter flow unless service is externally started.
- `open_url` creates browser contexts/pages when started, but adapter has no lifecycle management; potential resource leak.

**Recommended fix**
- Add explicit `start/stop` actions or lazy-start with clear lifecycle ownership.
- Track created context/page IDs and provide cleanup; or reuse managed MCP browser server.

---

### P5 - Adapter permission model is coarse and easy to bypass by design gaps (Medium)
**Evidence**
- `AdapterManager.execute()` only enforces `detection_rules.permissions.require_approval_for`.
- No standard destructive/write/execute permission classes in adapter spec.
- `AdaptersMcpServer` exposes `adapters.execute` as MCP permission `execute`; arbitrary adapter actions are gated only by adapter-specific approval lists.

**Impact**
- Sensitive adapter actions may be exposed without consistent approval/policy enforcement.
- Security behavior depends on each adapter remembering to add custom approval rules.

**Recommended fix**
- Extend `AdapterSpec` with action-level permission metadata (read/write/execute/destructive, requires_approval).
- Enforce centralized checks in manager and MCP server; audit adapter executions.

---

### P6 - GUI MCP server recreates `GuiRecognitionService` per tool call (Medium)
**Evidence**
- `backend/app/mcp/servers/gui_recognition.py` `_service()` instantiates `GuiRecognitionService(...)` for every tool call.
- `GuiRecognitionService` contains OCR cache and lock state, but per-call instantiation discards cache.

**Impact**
- Avoidable overhead on repeated OCR/template operations.
- Cache behavior is not effective across calls, reducing performance.

**Recommended fix**
- Lazily create and reuse one `GuiRecognitionService` instance per MCP server; invalidate/recreate only when config changes.

---

### P7 - Repository/workspace hygiene artifacts and unrelated changes (Low)
**Evidence**
- `__pycache__` directories exist outside `.venv` (count: 32 at inspection time). They are gitignored but add workspace noise.
- `builtin_adapters_dir` exists at repo root and is empty (leftover scratch artifact).
- Unrelated desktop icon changes present in git state: modified `desktop/src-tauri/icons/icon.png`, untracked `desktop/src-tauri/icons/icon-128.png`.
- `problem.md` is newly created (this report) and currently untracked.

**Impact**
- Increases risk of accidental commits/confusion during review and packaging.

**Recommended fix**
- Clean gitignored/scratch artifacts as needed.
- Review whether icon changes and this report should be committed.

---

### P8 - Deprecation warnings indicate future behavior breakage risk (Low)
**Evidence**
- Pytest run: `143 passed, 792 warnings` including widespread `datetime.datetime.utcnow()` deprecations and pytest-asyncio loop-scope warning.

**Impact**
- Not failing now, but increases upgrade risk and hides important warnings in test output.

**Recommended fix**
- Migrate to timezone-aware UTC datetimes (`datetime.now(datetime.UTC)`).
- Set pytest-asyncio default fixture loop scope explicitly.

## Calculation Notes
- Problem count = 8 identified issues listed above.
- Severity scoring used: High = broken contract/repo integrity or major security exposure; Medium = functional/security/maintainability gaps; Low = hygiene/future-risk.
- Test baseline from command: `PYTHONPATH=backend .venv/bin/python -m pytest -q` -> `143 passed, 792 warnings in 30.40s`.


## Resolution Status (2026-11-22)

- **P1 Fixed:** `TerminalAdapter.execute()` now delegates unknown actions to `BaseAdapter.execute()` and handles `detect_shell`; regression confirmed via manager/adapter execution.
- **P2 Fixed:** Documented as dispatch-contract issue (not missing tracked files) and addressed by P1 fix + contract-preserving delegation.
- **P3 Fixed:** Terminal adapter adds deny-pattern safety policy, cwd existence normalization/check, and marks `execute` as approval-required in detection rules/permissions; dangerous commands like `rm -rf /` are blocked.
- **P4 Fixed:** Firefox adapter lazily starts Playwright `BrowserService` when needed for automation actions; falls back to Firefox process launch when Playwright runtime is unavailable.
- **P5 Fixed:** `AdapterSpec` now includes `action_permissions`; `AdapterManager.execute()` enforces action permission allow/approval checks with safe heuristic fallback for undeclared actions.
- **P6 Fixed:** `GuiRecognitionMcpServer` lazily creates and reuses a single `GuiRecognitionService` instance per server.
- **P7 Fixed:** Removed empty `builtin_adapters_dir` and cleaned `backend/**/__pycache__`; unrelated desktop icon changes remain in git state and were not reverted.
- **P8 Partially fixed:** Replaced `datetime.utcnow()`/`utcfromtimestamp()` in app code with timezone-aware UTC datetimes and added pytest asyncio loop-scope config (`pyproject.toml`, `backend/pyproject.toml`). Remaining 17 warnings are from FastAPI `on_event` deprecation in `app/main.py` and SQLAlchemy internal warning observed in tests.

**Post-fix test baseline:** `PYTHONPATH=backend .venv/bin/python -m pytest -q` -> **143 passed, 0 failed, 17 warnings** (down from 792 warnings).

## Current Diagnosis (2026-11-22)

The project does not currently have a reproduced application-code test failure.

**Verified passing checks**
- Backend: `PYTHONPATH=backend .venv/bin/python -m pytest -q` -> **143 passed, 0 failed, 17 warnings** in 34.29 seconds.
- Frontend: `npm run build` in `desktop/` -> **TypeScript and Vite production build passed**.

**No P1-P8 regressions were reproduced**
- The previously reported terminal, adapter-dispatch, adapter-policy, Firefox, GUI MCP, deprecation, and workspace-hygiene findings are not blocking the current suite.
- The worktree is currently clean; no unrelated modified or untracked files were found during this check.

### P9 - Backend tests depend on an explicit `PYTHONPATH` when launched from the repository root (Low)
**Evidence**
- Running `cd backend && pytest -q` produced collection errors for every test importing `app.*`: `ModuleNotFoundError: No module named 'app'`.
- Running `PYTHONPATH=backend .venv/bin/python -m pytest -q` from the repository root collected and passed all 143 tests.

**Impact**
- Developers or CI configurations that invoke pytest without repository-root `PYTHONPATH` see false project-wide failures.
- The test command is currently environment-sensitive rather than consistently package-aware.

**Recommended fix**
- Add `backend` to the root pytest configuration via `pythonpath = ["backend"]`, or configure the backend package as an editable/installable package and document the canonical test command.
- Add a small CI smoke test that invokes the repository's documented command.

### P10 - Remaining runtime and framework deprecation warnings (Low)
**Evidence**
- 17 warnings remain in the passing backend suite:
  - Pydantic V2 class-based `config` usage in chat, executions, and tasks schemas.
  - FastAPI deprecated `on_event("startup" / "shutdown")` lifecycle handlers in `backend/app/main.py`.
  - A Starlette/FastAPI TestClient deprecation recommending `httpx2`.

**Impact**
- The project remains compatible now, but framework upgrades may break lifecycle or schema behavior.

**Recommended fix**
- Replace class-based Pydantic config with `ConfigDict`.
- Migrate FastAPI startup/shutdown handlers to lifespan context.
- Replace or upgrade the TestClient stack when pinned dependencies support `httpx2`, then rerun the suite.

### P11 - Frontend build emits a Vite output-location warning (Low)
**Evidence**
- `desktop/vite.config.ts` sets `build.outDir: '../dist'`, while Vite warns that the output directory is outside the desktop project root.
- The build still succeeds and writes the production bundle to `/home/david/Documents/AI/dist`.

**Impact**
- This is not a build failure, but it makes it less clear which directory owns generated output and whether stale bundles are cleaned.

**Recommended fix**
- Use `outDir: 'dist'` with a Tauri/build configuration adjustment, or explicitly document and retain the repository-root output directory and set `emptyOutDir: true` in `desktop/vite.config.ts`.

### P12 - Desktop launcher opened the backend only, and backend did not start automatically (High)
**Evidence**
- Both source and installed `nexus-ai.desktop` files used `Exec=...run_backend.py`; they did not launch the Tauri UI.
- Both desktop entries contained shell quoting reserved by the desktop-entry specification.
- The React app exposed a backend Connect button but had no startup effect, so a normal UI launch showed `Disconnected`.

**Impact**
- Clicking the application entry could appear to do nothing or show only "could not connect to localhost".
- Opening the UI separately did not bring up the required API service automatically.

**Fix applied**
- Changed the source desktop entry to execute the Tauri application binary.
- Updated the installer to choose the release binary when present, otherwise the debug binary.
- Added an application startup effect that invokes `start_backend` and waits for `/health`.
- Verified the backend responds at `http://127.0.0.1:8000/health`.

### P13 - Tauri frontend startup could not connect because it was the only backend launcher (High)
**Evidence**
- The React startup effect was not sufficient to establish the backend in a clean Tauri launch.
- A clean app launch had no Python/Uvicorn process, so `/health` and `/api/v1/chat` were unreachable.
- The Tauri WebView also lacked an explicit CSP `connect-src` allowance for `127.0.0.1:8000`.
- Backend CORS only recognized `tauri://localhost` and did not list Tauri's `http://tauri.localhost` origin.

**Fix applied**
- Added Rust-side automatic backend startup in the Tauri `setup` hook.
- Changed the backend child process to inherit stdout/stderr so startup failures are visible.
- Added `http://127.0.0.1:8000` and `http://localhost:8000` to Tauri CSP `connect-src`.
- Added Tauri localhost and HTTP-origin variants to backend CORS configuration.
- Rebuilt the frontend and Tauri executable.

**Verification**
- Tauri process and its backend Python/Uvicorn process are both running.
- `GET http://127.0.0.1:8000/health` returns status `ok`, service `NEXUS AI`, database `connected`.
- `GET http://127.0.0.1:8000/api/v1/chat` returns the persisted conversation list.
