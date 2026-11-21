"""Terminal adapter: command execution, history, output inspection, shell detection."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any, Dict, List, Optional

from app.adapters import AdapterSpec, BaseAdapter


class TerminalAdapter(BaseAdapter):
    """Adapter for terminal/shell interaction."""

    def __init__(self):
        spec = AdapterSpec(
            identifier="terminal",
            name="Terminal",
            supported_versions=["*"],
            detection_rules={"shell": True},
            automation_capabilities=["execute", "history", "output_inspect"],
            required_dependencies=[],
            supported_actions=["execute", "history", "shell_info", "detect_shell"],
            known_limitations=["Commands run in a subshell; no persistent state between calls"],
        )
        super().__init__(spec)
        self._history: List[Dict[str, Any]] = []

    def detect(self) -> bool:
        return shutil.which("sh") is not None or shutil.which("bash") is not None

    def get_version(self) -> Optional[str]:
        shell = os.environ.get("SHELL", "")
        if shell:
            try:
                p = subprocess.run([shell, "--version"], capture_output=True, text=True, timeout=5)
                if p.returncode == 0:
                    return p.stdout.strip().splitlines()[0] if p.stdout.strip() else None
            except Exception:
                pass
        return None

    def execute(self, action: str, params: Dict[str, Any]) -> Dict[str, Any]:
        if action == "execute":
            return self._execute_command(params)
        elif action == "history":
            return self._get_history()
        elif action == "shell_info":
            return self._shell_info()
        return {"ok": False, "error": f"Unknown action: {action}"}

    def _execute_command(self, params: Dict[str, Any]) -> Dict[str, Any]:
        command = params.get("command", "").strip()
        if not command:
            return {"ok": False, "error": "command is required"}
        timeout = min(int(params.get("timeout", 30)), 300)
        cwd = params.get("cwd") or None
        try:
            p = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=timeout, cwd=cwd)
            record = {
                "command": command,
                "exit_code": p.returncode,
                "stdout": p.stdout[:8000],
                "stderr": p.stderr[:4000],
                "cwd": cwd or os.getcwd(),
            }
            self._history.append(record)
            return {"ok": p.returncode == 0, **record}
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "Command timed out", "command": command}
        except Exception as e:
            return {"ok": False, "error": str(e), "command": command}

    def _get_history(self) -> Dict[str, Any]:
        limit = min(len(self._history), 100)
        return {"ok": True, "history": list(reversed(self._history[-limit:])), "count": len(self._history)}

    def _shell_info(self) -> Dict[str, Any]:
        return {
            "ok": True,
            "shell": os.environ.get("SHELL"),
            "shells_available": [s for s in ["/bin/sh", "/bin/bash", "/usr/bin/zsh", "/usr/bin/fish"] if os.path.exists(s)],
            "available": [os.path.basename(s) for s in ["/bin/sh", "/bin/bash", "/usr/bin/zsh", "/usr/bin/fish"] if os.path.exists(s)],
            "basename": os.path.basename(os.environ.get("SHELL") or "") or None,
            "cwd": os.getcwd(),
            "user": os.environ.get("USER"),
            "hostname": os.uname().nodename,
        }

    def action_shell_info(self) -> Dict[str, Any]:
        return self._shell_info()

    def action_detect_shell(self) -> Dict[str, Any]:
        return self._shell_info()