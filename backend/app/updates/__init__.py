"""Update system: version detection, update availability, verification, migration, rollback."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _app_data_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))) / "nexus-ai"


VERSION_FILE = _app_data_dir() / "version.json"
BACKUP_DIR = _app_data_dir() / "backups"


class UpdateManager:
    """Manages application updates, migrations, and rollbacks."""

    def __init__(self):
        self.current_version = self._get_current_version()
        self.backup_dir = BACKUP_DIR
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def _get_current_version(self) -> str:
        """Get the current application version."""
        # Try version file first
        if VERSION_FILE.exists():
            try:
                data = json.loads(VERSION_FILE.read_text())
                return data.get("version", "0.1.0")
            except Exception:
                pass
        # Try git tag
        try:
            result = subprocess.run(
                ["git", "describe", "--tags", "--always"],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode == 0:
                return result.stdout.strip()
        except Exception:
            pass
        # Fallback
        return "0.1.0"

    def check_update(self, target_version: Optional[str] = None) -> Dict[str, Any]:
        """Check if an update is available."""
        target = target_version or self.current_version
        return {
            "current_version": self.current_version,
            "target_version": target,
            "update_available": target != self.current_version,
            "checked_at": _utc_now_iso(),
        }

    def create_backup(self, label: str = "pre-update") -> str:
        """Create a backup before updating."""
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        backup_name = f"{label}_{ts}"
        backup_path = self.backup_dir / backup_name

        try:
            backup_path.mkdir(parents=True, exist_ok=True)
            # Backup the database if it exists
            db_path = _app_data_dir() / "nexus.db"
            if db_path.exists():
                shutil.copy2(db_path, backup_path / "nexus.db")
            # Always create a marker so the backup is valid
            (backup_path / "backup_info.json").write_text(json.dumps({
                "label": label,
                "created_at": _utc_now_iso(),
                "version": self.current_version,
            }, indent=2))
            return str(backup_path)
        except Exception:
            pass

        return ""

    def verify_update(self, update_path: str) -> Dict[str, Any]:
        """Verify an update before applying."""
        path = Path(update_path)
        if not path.exists():
            return {"valid": False, "error": f"Update not found: {update_path}"}

        # Check it's a directory or archive
        if path.is_dir():
            # Check for expected files
            required = ["backend", "desktop"]
            missing = [r for r in required if not (path / r).exists()]
            if missing:
                return {"valid": False, "error": f"Missing: {missing}"}
        elif path.suffix in (".zip", ".tar.gz", ".tgz"):
            # Archive verification would go here
            pass
        else:
            return {"valid": False, "error": "Unsupported update format"}

        return {"valid": True, "path": str(path)}

    def apply_update(self, update_path: str) -> Dict[str, Any]:
        """Apply an update (placeholder for actual update logic)."""
        verify = self.verify_update(update_path)
        if not verify["valid"]:
            return verify

        backup = self.create_backup("pre-update")

        # In a real implementation, this would:
        # 1. Stop the backend
        # 2. Extract/copy new files
        # 3. Run database migrations
        # 4. Restart the backend
        # For now, just record the update
        return {
            "ok": True,
            "backup": backup,
            "message": "Update prepared (manual steps required for file replacement)",
            "update_path": update_path,
        }

    def rollback(self, backup_label: str) -> Dict[str, Any]:
        """Rollback to a previous backup."""
        backup_path = self.backup_dir / backup_label
        if not backup_path.exists():
            return {"ok": False, "error": f"Backup not found: {backup_label}"}

        # Restore database
        db_backup = backup_path / "nexus.db"
        db_path = _app_data_dir() / "nexus.db"
        if db_backup.exists():
            shutil.copy2(db_backup, db_path)
            return {"ok": True, "restored": str(db_path), "from": str(backup_path)}

        return {"ok": False, "error": "No database backup found"}

    def list_backups(self) -> List[Dict[str, Any]]:
        """List available backups."""
        backups = []
        for d in self.backup_dir.iterdir():
            if d.is_dir():
                backups.append({
                    "name": d.name,
                    "path": str(d),
                    "created": datetime.fromtimestamp(d.stat().st_mtime, tz=timezone.utc).isoformat(),
                })
        return sorted(backups, key=lambda x: x["created"], reverse=True)

    def update_version_file(self, version: str) -> None:
        """Update the version file."""
        VERSION_FILE.parent.mkdir(parents=True, exist_ok=True)
        VERSION_FILE.write_text(json.dumps({
            "version": version,
            "updated_at": _utc_now_iso(),
        }, indent=2))


update_manager = UpdateManager()