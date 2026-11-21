"""GNOME Files (Nautilus) application adapter."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

from app.adapters import AdapterSpec, BaseAdapter


class GnomeFilesAdapter(BaseAdapter):
    def __init__(self):
        super().__init__(AdapterSpec(
            identifier="gnome-files",
            name="GNOME Files",
            supported_versions=["nautilus 40+"],
            detection_rules={"executables": ["nautilus"], "desktop": ["org.gnome.Nautilus.desktop"]},
            automation_capabilities=["folder_navigation", "file_selection", "file_operations", "file_metadata"],
            required_dependencies=["nautilus"],
            api_integrations=["gio", "filesystem"],
            accessibility_requirements=["AT-SPI for GUI selection where available"],
            screenshot_templates=[],
            supported_actions=["open", "list_directory", "file_metadata", "copy", "move", "create_directory"],
            verification_rules=["path_exists", "entry_present"],
            known_limitations=["Deep GUI selection automation depends on AT-SPI; file operations use filesystem/GIO backend"],
        ))

    def detect(self) -> bool:
        return shutil.which("nautilus") is not None or shutil.which("gio") is not None

    def get_version(self) -> Optional[str]:
        if not shutil.which("nautilus"):
            return None
        try:
            p = subprocess.run(["nautilus", "--version"], capture_output=True, text=True, timeout=5)
            out = (p.stdout or p.stderr or "").strip()
            return out[:120] if out else None
        except Exception:
            return None

    def action_open(self, path: str) -> Dict[str, Any]:
        target = str(Path(path).expanduser())
        if not os.path.exists(target):
            return {"ok": False, "error": f"Path not found: {target}"}
        if shutil.which("nautilus"):
            try:
                p = subprocess.Popen(["nautilus", target])
                return {"ok": True, "pid": p.pid, "path": target, "backend": "nautilus"}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        if shutil.which("gio"):
            p = subprocess.run(["gio", "open", target], capture_output=True, text=True, timeout=10)
            return {"ok": p.returncode == 0, "path": target, "backend": "gio", "stderr": (p.stderr or "")[-1000:]}
        return {"ok": False, "error": "No nautilus/gio backend available"}

    def action_list_directory(self, path: str, include_hidden: bool = False, limit: int = 200) -> Dict[str, Any]:
        p = Path(path).expanduser()
        if not p.exists() or not p.is_dir():
            return {"ok": False, "error": f"Directory not found: {p}"}
        entries = []
        for child in sorted(p.iterdir(), key=lambda x: x.name.lower()):
            if not include_hidden and child.name.startswith("."):
                continue
            entries.append({"name": child.name, "path": str(child), "is_dir": child.is_dir(), "is_file": child.is_file()})
            if len(entries) >= max(1, min(int(limit), 1000)):
                break
        return {"ok": True, "path": str(p), "entries": entries, "count": len(entries)}

    def action_file_metadata(self, path: str) -> Dict[str, Any]:
        p = Path(path).expanduser()
        if not p.exists():
            return {"ok": False, "error": f"Path not found: {p}"}
        st = p.stat()
        return {
            "ok": True,
            "path": str(p),
            "name": p.name,
            "is_dir": p.is_dir(),
            "is_file": p.is_file(),
            "size": st.st_size,
            "mtime": st.st_mtime,
            "mode": oct(st.st_mode & 0o777),
        }

    def action_copy(self, source: str, destination: str, overwrite: bool = False) -> Dict[str, Any]:
        src = Path(source).expanduser()
        dst = Path(destination).expanduser()
        if not src.exists():
            return {"ok": False, "error": f"Source not found: {src}"}
        if dst.exists() and not overwrite:
            return {"ok": False, "error": f"Destination exists: {dst}"}
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_dir():
            if dst.exists() and overwrite:
                shutil.rmtree(dst)
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)
        return {"ok": True, "source": str(src), "destination": str(dst), "exists": dst.exists()}

    def action_move(self, source: str, destination: str, overwrite: bool = False) -> Dict[str, Any]:
        src = Path(source).expanduser()
        dst = Path(destination).expanduser()
        if not src.exists():
            return {"ok": False, "error": f"Source not found: {src}"}
        if dst.exists() and not overwrite:
            return {"ok": False, "error": f"Destination exists: {dst}"}
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists() and overwrite:
            if dst.is_dir():
                shutil.rmtree(dst)
            else:
                dst.unlink()
        shutil.move(str(src), str(dst))
        return {"ok": True, "source": str(src), "destination": str(dst), "exists": dst.exists()}

    def action_create_directory(self, path: str) -> Dict[str, Any]:
        p = Path(path).expanduser()
        p.mkdir(parents=True, exist_ok=True)
        return {"ok": True, "path": str(p), "exists": p.exists(), "is_dir": p.is_dir()}
