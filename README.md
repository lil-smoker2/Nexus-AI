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

Browser tools start Chromium/Chrome lazily on the first browser action, then open
requested pages in new tabs. Set `AURA_WEB_DEBUGGER=127.0.0.1:9222` in
`backend/.env`. Aura uses a separate profile at
`~/.config/aura/chrome-debug-profile` (or `$XDG_CONFIG_HOME/aura/chrome-debug-profile`)
and retries startup/attachment a limited number of times. This keeps Aura separate
from your regular Chrome profile; sign-ins in your regular browser are not shared.

Aura looks for Chromium or Google Chrome on `PATH`. If neither is installed, or
the debugger address is not loopback, browser automation returns an actionable
error. You can also start a debugger-enabled browser manually at the configured
loopback address.

## License

Private
