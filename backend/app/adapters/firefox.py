"""Firefox application adapter.

Uses Playwright browser service when available for automation; falls back to
launch/open behavior when browser automation runtime is unavailable.
"""

from __future__ import annotations

import shutil
import subprocess
from typing import Any, Dict, Optional

from app.adapters import AdapterSpec, BaseAdapter


class FirefoxAdapter(BaseAdapter):
    def __init__(self):
        super().__init__(AdapterSpec(
            identifier="firefox",
            name="Firefox",
            supported_versions=["firefox"],
            detection_rules={"executables": ["firefox"]},
            automation_capabilities=["browser_interaction", "tab_management", "form_interaction", "downloads"],
            required_dependencies=["firefox"],
            api_integrations=["playwright", "xdg-open"],
            accessibility_requirements=["AT-SPI optional; Playwright DOM preferred"],
            screenshot_templates=[],
            supported_actions=["open_url", "tabs", "navigate", "page_info", "form_fill"],
            verification_rules=["url_matches", "page_title_present"],
            known_limitations=["Full tab/form automation requires Playwright browser runtime; adapter provides safe fallback behavior"],
        ))
        self._service = None

    def detect(self) -> bool:
        return shutil.which("firefox") is not None

    def get_version(self) -> Optional[str]:
        if not shutil.which("firefox"):
            return None
        try:
            p = subprocess.run(["firefox", "--version"], capture_output=True, text=True, timeout=5)
            out = (p.stdout or p.stderr or "").strip()
            return out[:120] if out else None
        except Exception:
            return None

    def _get_service(self):
        if self._service is None:
            try:
                from app.browser.service import BrowserService
                self._service = BrowserService()
            except Exception:
                self._service = False
        return self._service if self._service is not False else None

    def _ensure_playwright_service(self):
        svc = self._get_service()
        if svc is None:
            return None, {"ok": False, "error": "Playwright browser service unavailable", "available": False}
        if svc.is_available():
            return svc, None
        try:
            started = svc.start()
        except Exception as exc:
            return None, {"ok": False, "error": f"Playwright browser service unavailable: {exc}", "available": False}
        if not started.get("ok"):
            return None, {"ok": False, "error": started.get("error", "Playwright browser service unavailable"), "available": False}
        return svc, None

    def action_open_url(self, url: str) -> Dict[str, Any]:
        if not url:
            return {"ok": False, "error": "url is required"}
        svc, err = self._ensure_playwright_service()
        if svc is not None:
            try:
                ctx = svc.create_context()
                if not ctx.get("ok"):
                    return ctx
                page = svc.new_page(str(ctx.get("context_id")))
                if not page.get("ok"):
                    return page
                nav = svc.navigate(str(page.get("page_id")), url)
                nav["context_id"] = ctx.get("context_id")
                nav["page_id"] = page.get("page_id")
                nav["backend"] = "playwright"
                return nav
            except Exception as exc:
                return {"ok": False, "error": str(exc)}
        # fallback: launch firefox with URL
        if not shutil.which("firefox"):
            return {"ok": False, "error": err.get("error") if isinstance(err, dict) else "firefox executable not found"}
        try:
            p = subprocess.Popen(["firefox", str(url)])
            return {"ok": True, "pid": p.pid, "url": url, "backend": "firefox-process", "note": "Playwright runtime unavailable; opened URL in Firefox process"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def action_tabs(self) -> Dict[str, Any]:
        svc, err = self._ensure_playwright_service()
        if err:
            return err
        return svc.list_pages()

    def action_navigate(self, page_id: str, url: str) -> Dict[str, Any]:
        svc, err = self._ensure_playwright_service()
        if err:
            return err
        return svc.navigate(page_id, url)

    def action_page_info(self, page_id: str) -> Dict[str, Any]:
        svc, err = self._ensure_playwright_service()
        if err:
            return err
        return svc.page_info(page_id)

    def action_form_fill(self, page_id: str, selector: str, value: str) -> Dict[str, Any]:
        svc, err = self._ensure_playwright_service()
        if err:
            return err
        return svc.fill(page_id, selector, value)
