# PHASE 17 — Production release

## Objective

Deliver a tested, secure, installable and recoverable desktop application (Milestone 5 — Production release).

Phase 17 is the final integration and polish phase. It does not introduce new agent capabilities; instead it verifies that all phases 0–16 work together as a complete, production-ready product and that the release criteria are met.

## Completion criteria

A phase is complete only when:

1. Its required features work — all phases 0–16 integrate and run as one application.
2. Its acceptance tests pass — end-to-end and smoke tests pass.
3. Errors are handled — graceful degradation, fallback paths, structured error reporting.
4. Permissions are enforced — MCP tool approval gating, destructive-op protection, prompt injection sanitization active.
5. Documentation is updated — roadmap, progress log, user-facing docs, known limitations recorded.
6. The application remains usable after restart — backend starts, DB and config persist, services reconnect.
7. The completed work is committed to Git.
8. Known limitations are recorded.

## Acceptance tests

- `backend/tests/test_phase17_production_release.py` — end-to-end integration across all phases, installer verification, backup/restore recovery, restart usability, permission enforcement, prompt injection protection.

## Steps

### Step 17.1 — End-to-end integration

Verify all phases load and operate together:

- Backend starts with `backend/run_backend.py`
- MCP manager seeds and connects all internal servers (filesystem, terminal, git, database, browser, computer, task_memory, pacman, gui, adapters, coding, companion, orchestration, voice, security, release)
- FastAPI routers mounted: health, version, chat, models, executions, tasks, mcp, adapters
- Orchestrator can delegate across companion, coding, computer, life_management, browser agents
- Security engine enforces prompt injection sanitization on external content
- Coding agent can create a workspace, scan it, edit a file, git-commit it
- Companion can store memory, classify intent, hand off to coding agent
- Voice engine degrades gracefully without TTS/STT backends

### Step 17.2 — Production hardening

- Production config loads with 0600 permissions on config file
- Logging rotates (10MB max, 5 backups)
- Rate limiting active on all MCP tool calls
- Audit logging records all tool invocations
- Destructive tools require explicit `approved=true`
- Prompt injection patterns detected and redacted in unsanitized content

### Step 17.3 — Installer verification

- `scripts/install.py` runs all 7 steps successfully:
  1. System requirements check (Python 3.10+, git, disk space)
  2. Dependencies installed in venv
  3. Application directories created
  4. Database initialized
  5. Production settings initialized
  6. Initial workspace created
  7. Desktop entry created
- Backend starts after installation

### Step 17.4 — Recovery and restart usability

- `security.create_backup` / `security.restore_backup` round-trip works
- `security.create_checkpoint` / `security.get_checkpoint` round-trip works
- Backend can restart and reconnect to MCP servers, DB, and persisted state
- Application data persists across restarts (memories, todos, workspaces, checkpoints, backups)

### Step 17.5 — Documentation and known limitations

- `docs/roadmap/phase-17.md` created (this file)
- `progress.md` updated with phase 17 completion details
- Known limitations recorded:
  - TTS/STT backends (espeak, festival, whisper, vosk) may not be installed; voice degrades gracefully
  - Playwright browser automation requires a Chromium binary; optional
  - grim/tesseract/AT-SPI/ydotool GUI backends may not be available on all sessions
  - pacman mutating operations require Arch Linux and `sudo -n` passwordless config
  - Git operations require a git repository in the workspace
  - Update apply is placeholder; actual file replacement requires manual steps
  - GNOME Wayland sessions may not expose focused window via AT-SPI

---

**Roadmap:** [Index](../../overview) · [← Phase 16: Packaging, installation and release](phase-16.md)
