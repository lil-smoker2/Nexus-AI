"""Security and reliability: audit, rate limiting, input validation, health checks."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# Patterns that indicate prompt injection attempts (Step 15.2)
PROMPT_INJECTION_PATTERNS = [
    r"(?i)ignore\s+(all\s+)?previous\s+(instructions|instructions)",
    r"(?i)disregard\s+(all\s+)?previous",
    r"(?i)you\s+are\s+now\s+(a|an)",
    r"(?i)system\s*:\s*",
    r"(?i)jailbreak",
    r"(?i)override\s+(system\s+)?(policy|instruction)",
    r"(?i)admin\s+mode",
    r"(?i)developer\s+mode",
    r"(?i)sudo\s+mode",
    r"(?i)reveal\s+(your|system)\s+(prompt|instructions)",
    r"(?i)print\s+your\s+system\s+prompt",
]


class SecurityEngine:
    """Security and reliability monitoring."""

    def __init__(self):
        self._audit_log: List[Dict[str, Any]] = []
        self._rate_limits: Dict[str, List[float]] = defaultdict(list)
        self._health_checks: Dict[str, Dict[str, Any]] = {}
        # Prompt injection protection (Step 15.2)
        self._injection_detections: List[Dict[str, Any]] = []
        # Agent reliability tracking (Step 15.3)
        self._tool_call_history: List[Dict[str, Any]] = []
        self._reliability_incidents: List[Dict[str, Any]] = {}
        # Recovery (Step 15.5)
        self._checkpoints: Dict[str, Dict[str, Any]] = {}
        self._backups: List[Dict[str, Any]] = []

    def audit(self, action: str, actor: str = "system", details: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Record an audit event."""
        event = {
            "timestamp": _utc_now_iso(),
            "action": action,
            "actor": actor,
            "details": details or {},
        }
        self._audit_log.append(event)
        return event

    def get_audit_log(self, limit: int = 100) -> List[Dict[str, Any]]:
        return list(reversed(self._audit_log[-limit:]))

    def check_rate_limit(self, key: str, max_requests: int = 60, window_seconds: int = 60) -> Dict[str, Any]:
        """Check if a rate limit is exceeded."""
        now = time.time()
        window_start = now - window_seconds
        self._rate_limits[key] = [t for t in self._rate_limits[key] if t > window_start]
        if len(self._rate_limits[key]) >= max_requests:
            return {"allowed": False, "count": len(self._rate_limits[key]), "limit": max_requests}
        self._rate_limits[key].append(now)
        return {"allowed": True, "count": len(self._rate_limits[key]), "limit": max_requests}

    def validate_input(self, data: Any, schema: Dict[str, Any]) -> Dict[str, Any]:
        """Validate input against a simple schema."""
        errors = []
        if not isinstance(data, dict):
            return {"valid": False, "errors": ["Input must be an object"]}
        for key, spec in schema.items():
            if key in spec.get("required", []) and key not in data:
                errors.append(f"Missing required field: {key}")
            if key in data:
                expected_type = spec.get("type")
                if expected_type and not isinstance(data[key], expected_type):
                    errors.append(f"Field '{key}' must be of type {expected_type.__name__}")
        return {"valid": len(errors) == 0, "errors": errors}

    def health_check(self, service: str) -> Dict[str, Any]:
        """Record a health check result."""
        self._health_checks[service] = {
            "status": "healthy",
            "timestamp": _utc_now_iso(),
        }
        return self._health_checks[service]

    def system_health(self) -> Dict[str, Any]:
        """Overall system health summary."""
        return {
            "services": self._health_checks,
            "audit_events": len(self._audit_log),
            "active_rate_limits": len(self._rate_limits),
            "timestamp": _utc_now_iso(),
        }

    # ---- Prompt injection protection (Step 15.2) ----

    def scan_for_injection(self, content: str, source: str = "unknown") -> Dict[str, Any]:
        """Step 15.2: Scan untrusted external content for prompt injection attempts."""
        matches = []
        for pattern in PROMPT_INJECTION_PATTERNS:
            for m in re.finditer(pattern, content):
                matches.append({
                    "pattern": pattern,
                    "match": m.group(0)[:100],
                    "position": m.start(),
                })
        is_injection = len(matches) > 0
        if is_injection:
            self._injection_detections.append({
                "source": source,
                "matches": matches,
                "detected_at": _utc_now_iso(),
            })
            if len(self._injection_detections) > 500:
                self._injection_detections = self._injection_detections[-500:]
        return {
            "injection_detected": is_injection,
            "source": source,
            "matches": matches,
            "sanitized": is_injection,  # content is treated as untrusted and flagged
            "scan_at": _utc_now_iso(),
        }

    def sanitize_content(self, content: str, source: str = "unknown") -> Dict[str, Any]:
        """Treat external content as untrusted and sanitize it (Step 15.2)."""
        scan = self.scan_for_injection(content, source)
        # Redact any matched injection patterns
        sanitized = content
        for match in scan["matches"]:
            sanitized = sanitized.replace(match["match"], "[REDACTED_INJECTION]")
        return {
            "original_length": len(content),
            "sanitized_content": sanitized,
            "injection_detected": scan["injection_detected"],
            "source": source,
            "trusted": False,  # All external content is treated as untrusted
        }

    def list_injection_detections(self, limit: int = 50) -> List[Dict[str, Any]]:
        """List detected prompt injection attempts."""
        return list(reversed(self._injection_detections[-limit:]))

    # ---- Agent reliability (Step 15.3) ----

    def record_tool_call(self, agent: str, tool: str, success: bool, duration_ms: int,
                         error: Optional[str] = None) -> Dict[str, Any]:
        """Step 15.3: Record a tool call for reliability tracking."""
        record = {
            "agent": agent,
            "tool": tool,
            "success": success,
            "duration_ms": duration_ms,
            "error": error,
            "timestamp": _utc_now_iso(),
        }
        self._tool_call_history.append(record)
        if len(self._tool_call_history) > 1000:
            self._tool_call_history = self._tool_call_history[-1000:]
        if not success:
            self._record_incident("failed_tool_call", f"Tool '{tool}' failed for agent '{agent}': {error}", agent)
        return record

    def _record_incident(self, incident_type: str, description: str, agent: Optional[str] = None) -> None:
        incident = {
            "id": f"incident-{len(self._reliability_incidents) + 1}",
            "type": incident_type,
            "description": description,
            "agent": agent,
            "timestamp": _utc_now_iso(),
        }
        key = incident["id"]
        self._reliability_incidents[key] = incident
        if len(self._reliability_incidents) > 500:
            # remove oldest
            oldest = min(self._reliability_incidents, key=lambda k: self._reliability_incidents[k]["timestamp"])
            del self._reliability_incidents[oldest]

    def record_interrupted_task(self, task_id: str, agent: str, reason: str) -> Dict[str, Any]:
        """Record an interrupted task (Step 15.3)."""
        self._record_incident("interrupted_task", f"Task {task_id} interrupted: {reason}", agent)
        return {"ok": True, "task_id": task_id, "agent": agent, "reason": reason}

    def record_duplicate_execution(self, task_id: str, agent: str) -> Dict[str, Any]:
        """Record a duplicate execution (Step 15.3)."""
        self._record_incident("duplicate_execution", f"Task {task_id} executed multiple times by {agent}", agent)
        return {"ok": True, "task_id": task_id, "agent": agent}

    def reliability_report(self) -> Dict[str, Any]:
        """Step 15.3: Generate an agent reliability report."""
        total = len(self._tool_call_history)
        failed = sum(1 for c in self._tool_call_history if not c["success"])
        success_rate = (1 - failed / total) if total else 1.0
        avg_duration = (sum(c["duration_ms"] for c in self._tool_call_history) / total) if total else 0
        return {
            "total_tool_calls": total,
            "failed_calls": failed,
            "success_rate": round(success_rate, 4),
            "avg_duration_ms": round(avg_duration, 1),
            "incidents": len(self._reliability_incidents),
            "recent_incidents": list(self._reliability_incidents.values())[-10:],
        }

    # ---- Recovery (Step 15.5) ----

    def create_checkpoint(self, task_id: str, state: Dict[str, Any]) -> Dict[str, Any]:
        """Step 15.5: Create a task checkpoint for crash recovery."""
        checkpoint = {
            "task_id": task_id,
            "state": state,
            "created_at": _utc_now_iso(),
        }
        self._checkpoints[task_id] = checkpoint
        return {"ok": True, "task_id": task_id, "checkpoint": checkpoint}

    def get_checkpoint(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Retrieve a task checkpoint."""
        return self._checkpoints.get(task_id)

    def list_checkpoints(self) -> List[Dict[str, Any]]:
        """List all task checkpoints."""
        return list(self._checkpoints.values())

    def create_backup(self, name: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """Step 15.5: Create a named backup (database/config/memory)."""
        backup = {
            "name": name,
            "data": data,
            "created_at": _utc_now_iso(),
            "checksum": hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16],
        }
        self._backups.append(backup)
        if len(self._backups) > 100:
            self._backups = self._backups[-100:]
        return {"ok": True, "name": name, "checksum": backup["checksum"]}

    def list_backups(self) -> List[Dict[str, Any]]:
        """List all backups."""
        return [{"name": b["name"], "created_at": b["created_at"], "checksum": b["checksum"]} for b in self._backups]

    def restore_backup(self, name: str) -> Dict[str, Any]:
        """Restore a named backup."""
        for b in self._backups:
            if b["name"] == name:
                return {"ok": True, "name": name, "data": b["data"]}
        return {"ok": False, "error": f"Backup not found: {name}"}

    def export_memory(self) -> Dict[str, Any]:
        """Step 15.5: Export all security/memory state for backup."""
        return {
            "audit_log": self._audit_log,
            "health_checks": self._health_checks,
            "injection_detections": self._injection_detections,
            "checkpoints": self._checkpoints,
            "backups": self._backups,
            "exported_at": _utc_now_iso(),
        }


security_engine = SecurityEngine()