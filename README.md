# NEXUS AI

Autonomous multi-agent desktop AI application.

## Roadmap

- `overview` — Master Software Development Roadmap index and cross-phase guidance (17 phases)
- `docs/roadmap/` — Detailed roadmap, split into one file per phase
- `NEXUS_AI_Revised_Master_Roadmap.md` — Implementation-oriented specification (17 phases)
- `docs/` — Product requirements, technical architecture, and UI specifications

## Frontend direction

The primary interaction is a companion chat workspace with a persistent navigation rail, a dedicated avatar stage, a central conversation, and an optional context panel for user-facing activity and memory controls. See [the chat experience specification](docs/chat-experience.md) and [the visual preview](docs/nexus-ai-chat-preview.svg). The preview is a design reference, not a claim that every depicted interaction is already implemented.

## Development approach

Modular, incremental, test-driven, security-first. Build one reliable layer at a time, test it, document it, then continue.

## Initial platform

Arch Linux, GNOME, Wayland.

## Backend tools

Aura tool implementations are grouped by capability under `backend/tools/`
(browser, desktop, email, filesystem, productivity, voice, and related
services). `backend/automation.py` remains the compatibility entry point and
routes existing action names to those packages.

## Browser automation

Browser automation never launches Chrome. Browser tools attach only to a running Chrome
instance that was started with remote debugging enabled, then open requested
pages in new tabs. Set `AURA_WEB_DEBUGGER=127.0.0.1:9222` in `backend/.env` and
start Chrome with `--remote-debugging-port=9222` before starting Aura. For
example, on Linux:

```sh
google-chrome --remote-debugging-port=9222 --user-data-dir="$HOME/.aura/chrome-debug-profile"
```

Chrome must be started this way before Aura can attach; an already-running
regular Chrome session cannot have remote debugging enabled afterward. Recent
Chrome versions also require a separate user-data directory for remote
debugging.

## License

Private
