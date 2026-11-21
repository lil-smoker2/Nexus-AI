"""LibreOffice application adapter.

Provides document/spreadsheet operations through available backends:
- soffice/UNO (if available) for rich automation
- local filesystem inspection for basic document metadata
- safe capability reporting when no backend is present
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional

from app.adapters import AdapterSpec, BaseAdapter


class LibreOfficeAdapter(BaseAdapter):
    def __init__(self):
        super().__init__(AdapterSpec(
            identifier="libreoffice",
            name="LibreOffice",
            supported_versions=["libreoffice"],
            detection_rules={"executables": ["soffice", "libreoffice"]},
            automation_capabilities=["document_creation", "spreadsheet_operations", "document_inspection", "uno_automation"],
            required_dependencies=["libreoffice"],
            api_integrations=["soffice", "uno"],
            accessibility_requirements=["AT-SPI optional; UNO preferred"],
            screenshot_templates=[],
            supported_actions=["open_document", "create_document", "inspect_document", "convert_document", "list_recent"],
            verification_rules=["file_exists", "export_exists"],
            known_limitations=["UNO scripting not fully wired; conversion requires soffice headless; GUI automation limited on Wayland"],
        ))

    def _soffice(self) -> Optional[str]:
        return shutil.which("soffice") or shutil.which("libreoffice")

    def detect(self) -> bool:
        return self._soffice() is not None

    def get_version(self) -> Optional[str]:
        soffice = self._soffice()
        if not soffice:
            return None
        try:
            p = subprocess.run([soffice, "--version"], capture_output=True, text=True, timeout=8)
            out = (p.stdout or p.stderr or "").strip()
            return out[:160] if out else None
        except Exception:
            return None

    def action_open_document(self, path: str) -> Dict[str, Any]:
        soffice = self._soffice()
        target = str(Path(path).expanduser())
        if not Path(target).exists():
            return {"ok": False, "error": f"Document not found: {target}"}
        if not soffice:
            return {"ok": False, "error": "LibreOffice (soffice) not found"}
        try:
            p = subprocess.Popen([soffice, target])
            return {"ok": True, "pid": p.pid, "path": target}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def action_create_document(self, path: str, content: str = "") -> Dict[str, Any]:
        target = Path(path).expanduser()
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            # Basic local creation; real format conversion can be done via convert_document
            target.write_text(content, encoding="utf-8")
            return {"ok": True, "path": str(target), "exists": target.exists(), "bytes": target.stat().st_size}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def action_inspect_document(self, path: str) -> Dict[str, Any]:
        target = Path(path).expanduser()
        if not target.exists():
            return {"ok": False, "error": f"Document not found: {target}"}
        st = target.stat()
        return {
            "ok": True,
            "path": str(target),
            "name": target.name,
            "suffix": target.suffix.lower(),
            "size": st.st_size,
            "mtime": st.st_mtime,
            "is_file": target.is_file(),
        }

    def action_convert_document(self, path: str, outdir: str, target_format: str = "pdf") -> Dict[str, Any]:
        soffice = self._soffice()
        src = Path(path).expanduser()
        out = Path(outdir).expanduser()
        if not soffice:
            return {"ok": False, "error": "LibreOffice (soffice) not found"}
        if not src.exists():
            return {"ok": False, "error": f"Source not found: {src}"}
        out.mkdir(parents=True, exist_ok=True)
        cmd = [soffice, "--headless", "--convert-to", target_format, "--outdir", str(out), str(src)]
        try:
            p = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            expected = out / f"{src.stem}.{target_format}"
            return {
                "ok": p.returncode == 0 and expected.exists(),
                "exit_code": p.returncode,
                "stdout": (p.stdout or "")[-2000:],
                "stderr": (p.stderr or "")[-2000:],
                "output": str(expected),
                "exists": expected.exists(),
            }
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": "Conversion timed out"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def action_list_recent(self, limit: int = 20) -> Dict[str, Any]:
        # Best-effort: inspect common LO recent config locations; do not fail hard.
        candidates = [
            Path.home() / ".config/libreoffice/4/user/registrymodifications.xcu",
            Path.home() / ".config/libreoffice/4/user/registrymodifications.xcu.bak",
        ]
        existing = [str(p) for p in candidates if p.exists()]
        return {
            "ok": True,
            "available": bool(existing),
            "recent_sources": existing[: max(1, min(int(limit), 20))],
            "note": "Recent-document parsing not fully implemented; sources reported for inspection.",
        }
