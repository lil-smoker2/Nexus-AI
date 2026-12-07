# Privacy Policy

**Last updated:** December 7, 2026

## 1. Introduction

Welcome to **Nexus** (also developed and run locally as **Aura**).

This Privacy Policy explains how our desktop personal AI application handles, collects, uses, stores, and protects information when you interact with Nexus.

We value user privacy and aim to minimize the collection and external transmission of personal information by running core storage, voice processing, calendar/task management, and fallback AI inference locally on your device.

## 2. Information We Collect and Process

Depending on how you configure and use Nexus, the application may process:

- **Conversations and UI Preferences:** Your chat messages, recent conversation context (up to the last 14 messages sent per request, and up to 30 messages persisted locally in browser `localStorage`), optional display name, mood selection, theme, and feature toggles (`Actions`, `Speak`, `Dictate`).
- **Persistent Memory, Tasks, and Calendar Data:** Facts you ask the AI to remember (`backend/memory.json`), goal-based task plans (`backend/tasks.json`), local to-do items (`~/.local/share/aura/todos.json`), and local calendar events (`~/.local/share/aura/calendar.ics`).
- **Voice and Audio Data:** When microphone input, dictation, or text-to-speech is used, audio is captured via your browser microphone (`getUserMedia`) or local system audio tools (`parecord` / `arecord`) and processed **locally on your machine** using offline speech-to-text (`Whisper tiny` / `Vosk`) and text-to-speech (`Piper` / `espeak-ng`) models. Audio is not sent to external cloud speech APIs.
- **Desktop, File, Web, and Email Actions (Optional Actions Mode):** When **Actions mode** is enabled and you request a task, the application may read/write/search local files, inspect or interact with desktop UI elements (via AT-SPI2 / `pyautogui`), execute local Python snippets or Monte Carlo simulations, check your local system clock/timezone, or automate a local Chrome profile (`~/.aura/chrome-profile`), including reading or composing Gmail messages in your logged-in browser session when requested.
- **Configuration and Technical Logs:** Local API configuration and environment variables in `backend/.env` (such as provider API keys and local `.gguf` model paths) and local backend runtime logs (`.aura_backend.log`).

We do not intentionally collect sensitive personal information unless you explicitly provide it in a conversation, memory, or user-authorized action.

## 3. How We Use Information

Information is used solely to:

- Generate AI responses (including injecting up to 40 locally stored user memories into chat context for personalization).
- Execute user-requested tools and multi-step tasks (file management, web search, calendar, to-dos, voice, simulations, and browser/desktop automation).
- Persist your local chat history, preferences, memories, tasks, and calendar across sessions.
- Maintain local application performance and troubleshoot technical issues via local logs.

## 4. Third-Party Services

Nexus operates as a local-first application, but depending on your configuration and requests, it may connect to the following external services:

- **Online AI Model Providers:** When configured with API keys in `backend/.env` and online connectivity is available, the backend attempts providers in order — **Groq**, **Google Gemini**, and **OpenRouter** — one model at a time. Your recent chat messages and locally stored user memories sent in the prompt are transmitted to whichever active provider handles your request.
- **Offline Local Fallback:** If you are offline or all online providers fail/are unconfigured, Nexus lazily loads and runs a local **Qwen `.gguf`** model via `llama-cpp-python` entirely on your machine, without sending prompts externally.
- **Search, Maps, and Web Tools:** Keyless web search queries use **DuckDuckGo** and **Wikipedia**; map lookups open **OpenStreetMap**; web/email automation interacts with websites you visit (such as **Gmail**) through your local Chrome session.
- **Frontend Assets:** `aura.html` loads typography and rendering libraries from **Google Fonts** (`fonts.googleapis.com`) and **jsDelivr** (`cdn.jsdelivr.net` for `marked` and `KaTeX`).

All external providers and websites operate under their own privacy policies and data-handling practices.

## 5. Data Storage and Security

- **Local-First Storage:** Conversation history and UI settings are stored in your browser's `localStorage`. Memories, tasks, to-dos, calendar `.ics` files, voice models, local `.gguf` models, and runtime logs are stored locally on your machine.
- **Cloud Processing:** Where online AI providers or web services are used, transmitted prompts and queries are processed on those providers' servers.
- **Security Practices:** The local backend server binds to `127.0.0.1` (localhost). API keys and authentication credentials in `backend/.env` and local key files must be stored securely and must not be exposed publicly.
- **Local Execution Risk:** Enabling Actions mode allows local file operations, UI automation, browser automation, and Python execution; you should review sensitive actions (such as sending emails with `send=true` or running code) carefully.

## 6. Data Sharing

We do not sell, rent, or trade users' personal information.

Information is transmitted to third-party AI or web providers only when required to fulfill your requests (such as generating an online model reply or performing a web search) or if required to comply with applicable legal obligations.

## 7. Data Retention and Deletion

Nexus has no central developer-hosted database; all persistent application data resides locally under your control:

- **Chat History & Preferences:** Clearable anytime via the **"Start fresh"** button in the UI or by clearing browser `localStorage` for the app.
- **Memories, Tasks, To-dos, and Calendar:** Deletable via built-in deletion tools/actions or by deleting `backend/memory.json`, `backend/tasks.json`, `~/.local/share/aura/todos.json`, and `~/.local/share/aura/calendar.ics`.
- **Browser Profile & Logs:** Deletable by removing `~/.aura/chrome-profile` and `.aura_backend.log`.
- **Third-Party Providers:** Data transmitted to Groq, Google Gemini, OpenRouter, or visited websites is subject to those providers' respective retention and deletion policies.

## 8. User Rights

Because your data is stored locally on your device, you have direct control to access, modify, export, or delete it at any time. For data processed by third-party AI providers, you may exercise applicable access, correction, or deletion rights directly under those providers' privacy policies and relevant data protection laws.

## 9. Changes to This Policy

This Privacy Policy may be updated when application functionality or data-handling practices change.

Updated versions will be published at `https://github.com/lil-smoker2/Nexus-AI/blob/main/PRIVACY.md`.

## 10. Contact Information

For privacy-related questions, contact:

**Project:** Nexus

**Developer:** lil-smoker2

**Email:** mucherudavid83@gmail.com

**Project Repository:** https://github.com/lil-smoker2/Nexus-AI
