"""Voice and proactive intelligence: TTS, STT, proactive engagement, scheduling."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class VoiceProactiveEngine:
    """Voice interaction and proactive intelligence."""

    def __init__(self):
        self.tts_available = shutil.which("espeak") is not None or shutil.which("festival") is not None
        self.stt_available = shutil.which("whisper") is not None or shutil.which("vosk-transcriber") is not None
        self._scheduled: List[Dict[str, Any]] = []
        self._listening = False
        self._voice_session: Optional[Dict[str, Any]] = None
        self._proactive_rules: List[Dict[str, Any]] = []
        self._proactive_events: List[Dict[str, Any]] = []

    def capabilities(self) -> Dict[str, Any]:
        return {
            "tts": {"available": self.tts_available, "backends": [b for b in ["espeak", "festival", "piper"] if shutil.which(b)]},
            "stt": {"available": self.stt_available, "backends": [b for b in ["whisper", "vosk-transcriber"] if shutil.which(b)]},
            "proactive": {"available": True, "features": ["scheduled_reminders", "follow_ups", "check_ins"]},
        }

    def text_to_speech(self, text: str, output_path: Optional[str] = None) -> Dict[str, Any]:
        """Convert text to speech."""
        if not self.tts_available:
            return {"ok": False, "error": "No TTS backend available (espeak/festival/piper)"}
        for backend in ["espeak", "festival", "piper"]:
            path = shutil.which(backend)
            if path:
                try:
                    if backend == "espeak":
                        cmd = [path, "-w", output_path or "/tmp/nexus_tts.wav", text]
                    elif backend == "festival":
                        cmd = [path, "--tts"]
                    else:  # piper
                        cmd = [path, "--output_file", output_path or "/tmp/nexus_tts.wav"]
                    p = subprocess.run(cmd, capture_output=True, text=True, timeout=30, input=text if backend != "espeak" else None)
                    if p.returncode == 0:
                        return {"ok": True, "backend": backend, "text": text[:100], "output": output_path or "/tmp/nexus_tts.wav"}
                except Exception as e:
                    continue
        return {"ok": False, "error": "All TTS backends failed"}

    def schedule_reminder(self, message: str, when: str) -> Dict[str, Any]:
        """Schedule a proactive reminder."""
        reminder = {
            "id": f"reminder-{len(self._scheduled)}",
            "message": message,
            "when": when,
            "status": "scheduled",
            "created_at": _utc_now_iso(),
        }
        self._scheduled.append(reminder)
        return reminder

    def list_reminders(self) -> List[Dict[str, Any]]:
        return list(self._scheduled)

    def proactive_check(self) -> Dict[str, Any]:
        """Check if any proactive actions are due."""
        due = [r for r in self._scheduled if r["status"] == "scheduled"]
        return {"due": due, "count": len(due)}

    # ---- Real-time voice conversations (Step 14.3) ----

    def start_voice_session(self, continuous: bool = False) -> Dict[str, Any]:
        """Step 14.3: Start a real-time voice conversation session."""
        if self._listening:
            return {"ok": False, "error": "Voice session already active"}
        self._listening = True
        session = {
            "id": f"voice-{int(time.time())}",
            "continuous": continuous,
            "started_at": _utc_now_iso(),
            "status": "listening",
            "tts_available": self.tts_available,
            "stt_available": self.stt_available,
        }
        self._voice_session = session
        return {"ok": True, "session": session}

    def stop_voice_session(self) -> Dict[str, Any]:
        """Stop the active voice conversation session."""
        if not self._listening:
            return {"ok": False, "error": "No active voice session"}
        session = self._voice_session
        session["status"] = "stopped"
        session["stopped_at"] = _utc_now_iso()
        self._listening = False
        self._voice_session = None
        return {"ok": True, "session": session}

    def voice_session_status(self) -> Dict[str, Any]:
        """Get the current voice session status."""
        return {
            "listening": self._listening,
            "session": self._voice_session,
            "tts_available": self.tts_available,
            "stt_available": self.stt_available,
        }

    def detect_turn_end(self, text: str, silence_seconds: float = 1.0) -> Dict[str, Any]:
        """Step 14.3: Detect conversation turn end from transcribed text."""
        # Simple heuristic: short sentences, question marks, or silence threshold suggest turn end
        ends_turn = bool(text.strip()) and (text.strip().endswith((".", "?", "!")) or len(text.split()) <= 3)
        return {"turn_end": ends_turn, "silence_seconds": silence_seconds, "text": text}

    # ---- Proactive intelligence (Step 14.5) ----

    def add_proactive_rule(self, name: str, condition: str, action: str, enabled: bool = True) -> Dict[str, Any]:
        """Step 14.5: Add a configurable proactive intelligence rule."""
        rule = {
            "id": f"rule-{len(self._proactive_rules) + 1}",
            "name": name,
            "condition": condition,
            "action": action,
            "enabled": enabled,
            "created_at": _utc_now_iso(),
            "trigger_count": 0,
        }
        self._proactive_rules.append(rule)
        return {"ok": True, "rule": rule}

    def list_proactive_rules(self) -> List[Dict[str, Any]]:
        """List all proactive intelligence rules."""
        return list(self._proactive_rules)

    def evaluate_proactive(self, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Step 14.5: Evaluate proactive rules against context and suggest actions."""
        context = context or {}
        suggestions = []
        now = datetime.now(timezone.utc)
        for rule in self._proactive_rules:
            if not rule.get("enabled"):
                continue
            # Simple heuristic: match condition keywords against context values
            ctx_str = json.dumps(context) if 'json' in dir() else str(context)
            matched = any(kw in ctx_str.lower() for kw in rule["condition"].lower().split())
            if matched:
                rule["trigger_count"] = rule.get("trigger_count", 0) + 1
                suggestions.append({
                    "rule_id": rule["id"],
                    "rule_name": rule["name"],
                    "suggested_action": rule["action"],
                    "condition": rule["condition"],
                })
        # Step 14.5: do not silently perform sensitive operations — only suggest
        return {
            "suggestions": suggestions,
            "count": len(suggestions),
            "evaluated_at": _utc_now_iso(),
            "silent_execution_disabled": True,
        }

    def list_proactive_events(self) -> List[Dict[str, Any]]:
        """List proactive events that have been detected."""
        return list(self._proactive_events)


voice_engine = VoiceProactiveEngine()