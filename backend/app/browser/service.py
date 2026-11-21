"""Playwright-backed browser automation service.

Provides browser initialization, persistent profiles/sessions, tab management,
navigation with page-load detection, and shutdown. All public methods are
synchronous (safe to call from the sync MCP tool handlers) and delegate to a
dedicated asyncio event loop running in a daemon thread.

Playwright is optional: when the `playwright` package (and a browser binary)
is not installed the service reports itself unavailable instead of crashing,
so the rest of NEXUS AI keeps working.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import os
import threading
import time
import urllib.parse
import uuid
from typing import Any, Dict, List, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    # Real Playwright types for type checkers only; not imported at runtime
    # when Playwright is absent so the backend keeps working without it.
    from playwright.async_api._generated import (  # type: ignore[import-not-found]
        Browser as _Browser,
        BrowserContext as _BrowserContext,
        Page as _Page,
    )

try:  # playwright is optional
    from playwright.async_api import async_playwright  # type: ignore[import-not-found]
    HAS_PLAYWRIGHT = True
except Exception:  # pragma: no cover - playwright not installed in this env
    async_playwright = None  # type: ignore[assignment]
    _Browser = Any  # type: ignore[assignment, misc]
    _BrowserContext = Any  # type: ignore[assignment, misc]
    _Page = Any  # type: ignore[assignment, misc]
    HAS_PLAYWRIGHT = False


class BrowserNotAvailableError(RuntimeError):
    """Raised when Playwright is not installed or the browser failed to start."""


class BrowserService:
    """Synchronous wrapper around an asynchronous Playwright browser."""

    def __init__(
        self,
        headless: bool = True,
        profiles_dir: Optional[str] = None,
        default_timeout_ms: int = 30000,
        downloads_dir: Optional[str] = None,
        allowed_domains: Optional[List[str]] = None,
        denied_domains: Optional[List[str]] = None,
    ) -> None:
        self.headless = headless
        self.profiles_dir = profiles_dir
        self.default_timeout_ms = default_timeout_ms
        self.downloads_dir = downloads_dir
        # Normalized lower-case domains without scheme/port for matching.
        self.allowed_domains = self._normalize_domains(allowed_domains)
        self.denied_domains = self._normalize_domains(denied_domains)
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._playwright: Any = None
        self._browser: Optional[_Browser] = None
        self._contexts: Dict[str, _BrowserContext] = {}
        self._pages: Dict[str, Dict[str, Any]] = {}  # page_id -> {context_id, page}
        self._started = False
        self._start_error: Optional[str] = None
        self._lock = threading.Lock()
        # Dialogs (alert/confirm/prompt/beforeunload) captured per page. Never
        # auto-accepted: they are recorded and dismissed so the agent can
        # request user intervention for login/CAPTCHA-style blockers.
        self._dialogs: Dict[str, List[Dict[str, Any]]] = {}

    # ---- lifecycle ----

    def is_available(self) -> bool:
        if not HAS_PLAYWRIGHT:
            return False
        with self._lock:
            return self._started and self._browser is not None and self._start_error is None

    def start(self) -> Dict[str, Any]:
        """Launch Playwright and Chromium (headless). Idempotent."""
        if not HAS_PLAYWRIGHT:
            return {"ok": False, "error": "playwright is not installed (pip install playwright && playwright install chromium)"}
        with self._lock:
            if self._started:
                if self._start_error:
                    return {"ok": False, "error": self._start_error}
                return {"ok": True, "headless": self.headless}
            self._thread = threading.Thread(target=self._run_loop, daemon=True, name="nexus-browser-loop")
            self._thread.start()
            # wait for start to complete or fail
            deadline = asyncio.get_event_loop().time() if False else None
        # wait up to 30s for the loop to report started/failed
        import time as _time
        for _ in range(300):
            with self._lock:
                if self._started:
                    if self._start_error:
                        return {"ok": False, "error": self._start_error}
                    return {"ok": True, "headless": self.headless}
                if self._thread is not None and not self._thread.is_alive():
                    return {"ok": False, "error": self._start_error or "browser loop exited"}
            _time.sleep(0.1)
        return {"ok": False, "error": "timed out waiting for browser to start"}

    def stop(self) -> Dict[str, Any]:
        """Close all contexts, the browser, and stop Playwright."""
        with self._lock:
            if not self._started:
                return {"ok": True}
            loop = self._loop
            browser = self._browser
        if loop is not None and browser is not None:
            try:
                future = asyncio.run_coroutine_threadsafe(self._async_stop(), loop)
                future.result(timeout=self.default_timeout_ms / 1000.0)
            except Exception as exc:  # pragma: no cover - defensive
                return {"ok": False, "error": str(exc)}
        with self._lock:
            self._started = False
            self._browser = None
            self._contexts.clear()
            self._pages.clear()
        return {"ok": True}

    def _run_loop(self) -> None:
        """Thread entry: run a persistent asyncio event loop."""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        with self._lock:
            self._loop = loop
        try:
            loop.run_until_complete(self._async_start())
            with self._lock:
                self._started = True
            loop.run_forever()
        except Exception as exc:  # pragma: no cover - defensive
            with self._lock:
                self._start_error = str(exc)
                self._started = True
        finally:
            try:
                loop.close()
            except Exception:
                pass

    async def _async_start(self) -> None:
        self._playwright = await async_playwright().start()  # type: ignore[attr-defined]
        self._browser = await self._playwright.chromium.launch(headless=self.headless)  # type: ignore[attr-defined]

    async def _async_stop(self) -> None:
        for page_id in list(self._pages):
            try:
                await self._pages[page_id]["page"].close()
            except Exception:
                pass
        self._pages.clear()
        for context_id in list(self._contexts):
            try:
                await self._contexts[context_id].close()
            except Exception:
                pass
        self._contexts.clear()
        if self._browser is not None:
            try:
                await self._browser.close()
            except Exception:
                pass
            self._browser = None
        if self._playwright is not None:
            try:
                await self._playwright.stop()
            except Exception:
                pass
            self._playwright = None

    # ---- helpers ----

    def _require_started(self) -> None:
        if not HAS_PLAYWRIGHT:
            raise BrowserNotAvailableError("playwright is not installed")
        if not self.is_available():
            raise BrowserNotAvailableError("browser is not started")

    def _run(self, coro) -> Any:
        self._require_started()
        with self._lock:
            loop = self._loop
        if loop is None:
            raise BrowserNotAvailableError("event loop is not running")
        future = asyncio.run_coroutine_threadsafe(coro, loop)
        return future.result(timeout=self.default_timeout_ms / 1000.0)

    def _new_id(self) -> str:
        return str(uuid.uuid4())

    # ---- security helpers ----

    @staticmethod
    def _normalize_domains(domains: Optional[List[str]]) -> Optional[List[str]]:
        if not domains:
            return None
        out = []
        for d in domains:
            d = str(d).strip().lower()
            if not d:
                continue
            # strip scheme, then path, then port, keeping host only
            d = d.split("://")[-1]
            d = d.split("/")[0]
            d = d.split(":")[0]
            if d:
                out.append(d)
        return out or None

    def _domain(self, url: str) -> str:
        try:
            return urllib.parse.urlparse(url).hostname or ""
        except Exception:
            return ""

    def _domain_allowed(self, url: str) -> bool:
        """Return True if navigating to url is permitted by allow/deny lists.

        Deny list takes precedence. If an allow list is configured, only listed
        domains are reachable.
        """
        host = self._domain(url)
        if not host:
            return False
        if self.denied_domains and host in self.denied_domains:
            return False
        if self.allowed_domains is not None and host not in self.allowed_domains:
            return False
        return True

    # ---- contexts (profiles / sessions) ----

    def create_context(
        self,
        profile_id: Optional[str] = None,
        persistent: bool = False,
        storage_state: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create a browser context (profile/session). Returns context id."""
        cid = profile_id or self._new_id()

        async def _create() -> _BrowserContext:
            if persistent and self.profiles_dir:
                import os
                user_data_dir = os.path.join(self.profiles_dir, cid)
                return await self._browser.new_context(storage_state=storage_state)  # type: ignore[attr-defined]
                # note: persistent playwright contexts use launch_persistent_context;
                # here we use regular contexts with optional storage_state for portability.
            return await self._browser.new_context()  # type: ignore[attr-defined]

        try:
            ctx = self._run(_create())
        except Exception as exc:
            return {"ok": False, "error": str(exc), "context_id": cid}
        self._contexts[cid] = ctx
        return {"ok": True, "context_id": cid, "persistent": bool(persistent)}

    def close_context(self, context_id: str) -> Dict[str, Any]:
        async def _close() -> None:
            ctx = self._contexts.pop(context_id, None)
            if ctx is not None:
                await ctx.close()

        try:
            self._run(_close())
        except KeyError:
            return {"ok": False, "error": f"context not found: {context_id}"}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "context_id": context_id}

    def list_contexts(self) -> Dict[str, Any]:
        with self._lock:
            ids = list(self._contexts.keys())
        return {"ok": True, "contexts": ids, "count": len(ids)}

    # ---- pages (tabs) ----

    def new_page(self, context_id: str) -> Dict[str, Any]:
        """Open a new page (tab) in a context. Returns page id."""
        with self._lock:
            ctx = self._contexts.get(context_id)
        if ctx is None:
            return {"ok": False, "error": f"context not found: {context_id}"}

        pid = self._new_id()

        async def _new() -> _Page:
            return await ctx.new_page()  # type: ignore[attr-defined]

        try:
            page = self._run(_new())
        except Exception as exc:
            return {"ok": False, "error": str(exc), "page_id": pid}
        self._pages[pid] = {"context_id": context_id, "page": page}
        self._dialogs.setdefault(pid, [])
        # Record unexpected dialogs and dismiss them (never auto-accept), so the
        # agent can surface login/CAPTCHA-style blockers for user intervention.
        try:
            page.on("dialog", lambda d: self._on_dialog(pid, d))  # type: ignore[attr-defined]
        except Exception:
            pass
        return {"ok": True, "page_id": pid, "context_id": context_id}

    def _on_dialog(self, page_id: str, dialog: Any) -> None:
        entry = {
            "type": getattr(dialog, "type", "dialog"),
            "message": getattr(dialog, "message", ""),
            "default_value": getattr(dialog, "default_value", ""),
            "at": time.time(),
        }
        with self._lock:
            self._dialogs.setdefault(page_id, []).append(entry)
            if len(self._dialogs[page_id]) > 50:
                self._dialogs[page_id] = self._dialogs[page_id][-50:]
        # Dismiss (never accept) so automation doesn't blindly confirm
        # logins, purchases, or CAPTCHA-style dialogs.
        try:
            loop = self._loop
            if loop is not None:
                asyncio.run_coroutine_threadsafe(dialog.dismiss(), loop)  # type: ignore[attr-defined]
        except Exception:
            pass

    def navigate(
        self,
        page_id: str,
        url: str,
        wait_until: str = "load",
        timeout_ms: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Navigate a page to a URL and wait for page load. Returns page info."""
        with self._lock:
            entry = self._pages.get(page_id)
        if entry is None:
            return {"ok": False, "error": f"page not found: {page_id}"}
        page: _Page = entry["page"]  # type: ignore[assignment]
        if not self._domain_allowed(url):
            return {"ok": False, "error": f"navigation to {url} is not permitted by domain policy", "page_id": page_id, "url": url}

        async def _nav() -> Dict[str, Any]:
            timeout = timeout_ms or self.default_timeout_ms
            await page.goto(url, wait_until=wait_until, timeout=timeout)  # type: ignore[attr-defined]
            return {
                "url": page.url,
                "title": await page.title(),
                "wait_until": wait_until,
            }

        try:
            info = self._run(_nav())
        except Exception as exc:
            return {"ok": False, "error": str(exc), "page_id": page_id, "url": url}
        entry.update({"url": info.get("url"), "title": info.get("title")})
        return {"ok": True, "page_id": page_id, **info}

    def page_info(self, page_id: str) -> Dict[str, Any]:
        with self._lock:
            entry = self._pages.get(page_id)
        if entry is None:
            return {"ok": False, "error": f"page not found: {page_id}"}
        page: _Page = entry["page"]  # type: ignore[assignment]

        async def _info() -> Dict[str, Any]:
            return {"url": page.url, "title": await page.title()}  # type: ignore[attr-defined]

        try:
            info = self._run(_info())
        except Exception as exc:
            return {"ok": False, "error": str(exc), "page_id": page_id}
        return {"ok": True, "page_id": page_id, **info}

    def go_back(self, page_id: str) -> Dict[str, Any]:
        return self._navigation_action(page_id, "go_back")

    def go_forward(self, page_id: str) -> Dict[str, Any]:
        return self._navigation_action(page_id, "go_forward")

    def _navigation_action(self, page_id: str, action: str) -> Dict[str, Any]:
        with self._lock:
            entry = self._pages.get(page_id)
        if entry is None:
            return {"ok": False, "error": f"page not found: {page_id}"}
        page: _Page = entry["page"]

        async def _act() -> None:
            if action == "go_back":
                await page.go_back()  # type: ignore[attr-defined]
            else:
                await page.go_forward()  # type: ignore[attr-defined]

        try:
            self._run(_act())
        except Exception as exc:
            return {"ok": False, "error": str(exc), "page_id": page_id}
        return self.page_info(page_id)

    def close_page(self, page_id: str) -> Dict[str, Any]:
        with self._lock:
            entry = self._pages.pop(page_id, None)
        if entry is None:
            return {"ok": False, "error": f"page not found: {page_id}"}
        page: _Page = entry["page"]

        async def _close() -> None:
            await page.close()  # type: ignore[attr-defined]

        try:
            self._run(_close())
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "page_id": page_id}

    def list_pages(self) -> Dict[str, Any]:
        with self._lock:
            pages = [
                {"page_id": pid, "context_id": e.get("context_id"), "url": e.get("url"), "title": e.get("title")}
                for pid, e in self._pages.items()
            ]
        return {"ok": True, "pages": pages, "count": len(pages)}

    def page_dialogs(self, page_id: str) -> Dict[str, Any]:
        """Return captured dialogs for a page (alert/confirm/prompt/beforeunload).

        Dialogs are dismissed automatically (never accepted). A non-empty list
        typically signals a login wall, CAPTCHA, or confirmation that requires
        user intervention rather than blind automation.
        """
        with self._lock:
            dialogs = list(self._dialogs.get(page_id, []))
        return {"ok": True, "page_id": page_id, "dialogs": dialogs, "count": len(dialogs)}

    def page_understand(self, page_id: str) -> Dict[str, Any]:
        """Return a structured snapshot of the page: title, URL, DOM tree,
        accessible names/roles, forms, buttons, links, inputs, tables and
        downloadable-resource links. Sensitive input values are never included.

        Runs a single browser-side evaluate so the snapshot is a consistent
        point-in-time view. Degrades gracefully when Playwright is unavailable.
        """
        with self._lock:
            entry = self._pages.get(page_id)
        if entry is None:
            return {"ok": False, "error": f"page not found: {page_id}"}
        page: _Page = entry["page"]

        async def _understand() -> Dict[str, Any]:
            return await page.evaluate(PAGE_UNDERSTAND_SCRIPT)  # type: ignore[attr-defined]

        try:
            snapshot = self._run(_understand())
        except Exception as exc:
            return {"ok": False, "error": str(exc), "page_id": page_id}
        return {"ok": True, "page_id": page_id, "snapshot": snapshot}

    def click(self, page_id: str, selector: str, timeout_ms: Optional[int] = None) -> Dict[str, Any]:
        """Click the first element matching selector."""
        with self._lock:
            entry = self._pages.get(page_id)
        if entry is None:
            return {"ok": False, "error": f"page not found: {page_id}"}
        page: _Page = entry["page"]

        async def _act() -> None:
            await page.click(selector, timeout=timeout_ms or self.default_timeout_ms)  # type: ignore[attr-defined]

        try:
            self._run(_act())
        except Exception as exc:
            return {"ok": False, "error": str(exc), "page_id": page_id, "selector": selector}
        return self.page_info(page_id)

    def fill(self, page_id: str, selector: str, value: str, timeout_ms: Optional[int] = None) -> Dict[str, Any]:
        """Fill an input/textarea matching selector with value.

        The value is never echoed back in results or audit logs (credential
        protection). Returns the resulting page info on success.
        """
        with self._lock:
            entry = self._pages.get(page_id)
        if entry is None:
            return {"ok": False, "error": f"page not found: {page_id}"}
        page: _Page = entry["page"]

        async def _act() -> None:
            await page.fill(selector, value, timeout=timeout_ms or self.default_timeout_ms)  # type: ignore[attr-defined]

        try:
            self._run(_act())
        except Exception as exc:
            return {"ok": False, "error": str(exc), "page_id": page_id, "selector": selector}
        return self.page_info(page_id)

    def type_text(self, page_id: str, selector: str, value: str, delay_ms: Optional[int] = None) -> Dict[str, Any]:
        """Type value into the element matching selector character by character.

        The value is never echoed back in results or audit logs.
        """
        with self._lock:
            entry = self._pages.get(page_id)
        if entry is None:
            return {"ok": False, "error": f"page not found: {page_id}"}
        page: _Page = entry["page"]

        async def _act() -> None:
            await page.type(selector, value, delay=delay_ms)  # type: ignore[attr-defined]

        try:
            self._run(_act())
        except Exception as exc:
            return {"ok": False, "error": str(exc), "page_id": page_id, "selector": selector}
        return self.page_info(page_id)

    def select_option(self, page_id: str, selector: str, value: Optional[str] = None, values: Optional[List[str]] = None, timeout_ms: Optional[int] = None) -> Dict[str, Any]:
        """Select option(s) in a select element matching selector."""
        with self._lock:
            entry = self._pages.get(page_id)
        if entry is None:
            return {"ok": False, "error": f"page not found: {page_id}"}
        page: _Page = entry["page"]
        options: Optional[List[str]] = values if values is not None else ([value] if value is not None else None)
        if options is None:
            return {"ok": False, "error": "value or values is required", "page_id": page_id, "selector": selector}

        async def _act() -> None:
            await page.select_option(selector, options, timeout=timeout_ms or self.default_timeout_ms)  # type: ignore[attr-defined]

        try:
            self._run(_act())
        except Exception as exc:
            return {"ok": False, "error": str(exc), "page_id": page_id, "selector": selector}
        return self.page_info(page_id)

    def scroll(self, page_id: str, selector: Optional[str] = None, delta_x: int = 0, delta_y: int = 0) -> Dict[str, Any]:
        """Scroll the page by delta_x/delta_y, or scroll an element into view."""
        with self._lock:
            entry = self._pages.get(page_id)
        if entry is None:
            return {"ok": False, "error": f"page not found: {page_id}"}
        page: _Page = entry["page"]

        if selector:
            async def _act() -> None:
                await page.locator(selector).scroll_into_view_if_needed()  # type: ignore[attr-defined]
        else:
            async def _act() -> None:
                await page.mouse.wheel(delta_x, delta_y)  # type: ignore[attr-defined]

        try:
            self._run(_act())
        except Exception as exc:
            return {"ok": False, "error": str(exc), "page_id": page_id, "selector": selector}
        return self.page_info(page_id)

    def extract(self, page_id: str, selector: Optional[str] = None, js: Optional[str] = None, timeout_ms: Optional[int] = None) -> Dict[str, Any]:
        """Extract visible text from the element matching selector, or evaluate a
        JS snippet and return its result. Provide only one of selector/js.
        """
        with self._lock:
            entry = self._pages.get(page_id)
        if entry is None:
            return {"ok": False, "error": f"page not found: {page_id}"}
        page: _Page = entry["page"]

        try:
            if js is not None:
                async def _eval() -> Any:
                    return await page.evaluate(js)  # type: ignore[attr-defined]
                result = self._run(_eval())
            else:
                if not selector:
                    return {"ok": False, "error": "selector or js is required", "page_id": page_id}
                async def _text() -> Any:
                    return await page.locator(selector).text_content(timeout=timeout_ms or self.default_timeout_ms)  # type: ignore[attr-defined]
                result = self._run(_text())
        except Exception as exc:
            return {"ok": False, "error": str(exc), "page_id": page_id}
        return {"ok": True, "page_id": page_id, "result": result}

    def download(self, page_id: str, url: str, save_as: Optional[str] = None, timeout_ms: Optional[int] = None) -> Dict[str, Any]:
        """Navigate to url and save the first download to the configured downloads dir.

        Downloads are restricted to downloads_dir (set at construction); without it
        downloads are disabled. Best-effort: requires Playwright + a browser binary.
        """
        with self._lock:
            entry = self._pages.get(page_id)
        if entry is None:
            return {"ok": False, "error": f"page not found: {page_id}"}
        page: _Page = entry["page"]
        if not self.downloads_dir:
            return {"ok": False, "error": "downloads_dir is not configured; downloads are disabled"}
        os.makedirs(self.downloads_dir, exist_ok=True)
        base = save_as or os.path.basename(urllib.parse.urlparse(url).path) or "download"
        base = os.path.basename(base)  # prevent path traversal
        dest = os.path.join(self.downloads_dir, base)

        loop = self._loop
        done = threading.Event()
        outcome: Dict[str, Any] = {"ok": False}

        def on_download(download: Any) -> None:
            try:
                asyncio.run_coroutine_threadsafe(download.save_as(dest), loop).result(timeout=self.default_timeout_ms / 1000.0)
                outcome["ok"] = True
                outcome["path"] = dest
            except Exception as exc:  # pragma: no cover - best effort without a browser
                outcome["error"] = str(exc)
            finally:
                done.set()

        page.on("download", on_download)  # type: ignore[attr-defined]
        try:
            self._run(page.goto(url, wait_until="commit", timeout=timeout_ms or self.default_timeout_ms))  # type: ignore[attr-defined]
        except Exception as exc:
            try:
                page.remove_listener("download", on_download)  # type: ignore[attr-defined]
            except Exception:
                pass
            return {"ok": False, "error": str(exc), "page_id": page_id, "url": url}
        done.wait(timeout=(timeout_ms or self.default_timeout_ms) / 1000.0)
        try:
            page.remove_listener("download", on_download)  # type: ignore[attr-defined]
        except Exception:
            pass
        if outcome.get("ok"):
            return {"ok": True, "page_id": page_id, "url": url, "path": dest, "saved": True}
        return {"ok": False, "error": outcome.get("error", "no download started within timeout"), "page_id": page_id, "url": url}

    def upload(self, page_id: str, selector: str, file_paths: List[str], timeout_ms: Optional[int] = None) -> Dict[str, Any]:
        """Set the file input matching selector to the given local file paths.

        Each path must exist on disk. Only user-authorized paths should be passed.
        """
        with self._lock:
            entry = self._pages.get(page_id)
        if entry is None:
            return {"ok": False, "error": f"page not found: {page_id}"}
        page: _Page = entry["page"]
        resolved: List[str] = []
        for p in file_paths:
            if not os.path.isfile(p):
                return {"ok": False, "error": f"file not found: {p}", "page_id": page_id}
            resolved.append(os.path.abspath(p))

        async def _act() -> None:
            await page.set_input_files(selector, resolved, timeout=timeout_ms or self.default_timeout_ms)  # type: ignore[attr-defined]

        try:
            self._run(_act())
        except Exception as exc:
            return {"ok": False, "error": str(exc), "page_id": page_id, "selector": selector}
        return {"ok": True, "page_id": page_id, "selector": selector, "files": resolved}


# Browser-side snippet executed once per page_understand call. Returns a
# consistent, JSON-serializable snapshot (DOM tree, accessible names/roles,
# forms, buttons, links, inputs, tables, downloadable links). Sensitive input
# values are deliberately excluded.
PAGE_UNDERSTAND_SCRIPT = r"""
(function(){
var SKIP={script:1,style:1,meta:1,link:1,noscript:1,template:1,head:1};
var ROLE={button:'button',input:'input',a:'link',select:'combobox',textarea:'textbox',table:'table',form:'form',nav:'navigation',main:'main',header:'banner',footer:'contentinfo',aside:'complementary',section:'region',article:'article',ul:'list',ol:'list',li:'listitem',h1:'heading',h2:'heading',h3:'heading',h4:'heading',h5:'heading',h6:'heading',img:'img',progress:'progressbar',meter:'meter'};
var DL=/\.(pdf|zip|tar|gz|docx?|xlsx?|pptx?|csv|exe|dmg|pkg|jpe?g|png|gif|mp4|mp3|wav|txt|json|xml)$/i;
function name(el){
 if(!el)return null;
 var a=el.getAttribute('aria-label');if(a)return a.trim();
 var lb=el.getAttribute('aria-labelledby');if(lb){var n=lb.split(/\s+/).map(function(i){var e=document.getElementById(i);return e?e.textContent.trim():'';}).filter(Boolean);if(n.length)return n.join(' ');}
 var alt=el.getAttribute('alt');if(alt!==null)return alt.trim();
 if(el.id){var l=document.querySelector('label[for="'+el.id+'"]');if(l)return l.textContent.trim();}
 var tn=(el.tagName||'').toLowerCase();
 if(tn==='input'||tn==='textarea'||tn==='select'){var pl=el.closest('label');if(pl)return pl.textContent.trim();}
 return (el.textContent||'').trim().slice(0,200)||null;
}
function role(el){
 var r=el.getAttribute('role');if(r)return r;
 var tn=(el.tagName||'').toLowerCase();if(ROLE[tn])return ROLE[tn];
 if(tn==='input')return el.getAttribute('type')||'text';
 return tn;
}
function bb(el){try{var r=el.getBoundingClientRect();return[Math.round(r.x),Math.round(r.y),Math.round(r.width),Math.round(r.height)];}catch(e){return null;}}
function walk(el,d){
 if(d>12||!el||el.nodeType!==1)return null;
 var tn=(el.tagName||'').toLowerCase();if(SKIP[tn])return null;
 var node={tag:tn,role:role(el),name:name(el),attrs:{},bbox:bb(el),children:[]};
 var W=['id','class','type','name','href','src','alt','placeholder','aria-label','aria-labelledby','target','download','method','action','for','checked','disabled','readonly','required','multiple','maxlength','min','max','step'];
 for(var i=0;i<W.length;i++){var v=el.getAttribute(W[i]);if(v!==null)node.attrs[W[i]]=v;}
 for(var j=0;j<el.childElementCount;j++){var c=walk(el.children[j],d+1);if(c)node.children.push(c);}
 return node;
}
var root=document.documentElement||document.body;
var snap={title:document.title,url:location.href,dom:walk(root,0)};
snap.forms=Array.prototype.map.call(document.forms,function(f){return{action:f.action,method:f.method,id:f.id,name:f.name,elements:Array.prototype.map.call(f.elements,function(e){return{tag:(e.tagName||'').toLowerCase(),type:e.getAttribute('type'),name:e.getAttribute('name'),id:e.getAttribute('id'),name_accessible:name(e),role:role(e),required:!!e.required,disabled:!!e.disabled};})};});
snap.buttons=Array.prototype.map.call(document.querySelectorAll('button,[role="button"],input[type="button"],input[type="submit"],input[type="reset"]'),function(el){return{name:name(el),role:role(el),type:el.getAttribute('type'),disabled:!!el.disabled,bbox:bb(el)};});
snap.links=Array.prototype.map.call(document.querySelectorAll('a[href]'),function(el){return{name:name(el)||el.textContent.trim().slice(0,200),href:el.href,text:el.textContent.trim().slice(0,300),download:el.getAttribute('download'),is_download:DL.test(el.href),bbox:bb(el)};});
snap.inputs=Array.prototype.map.call(document.querySelectorAll('input,select,textarea'),function(el){return{tag:(el.tagName||'').toLowerCase(),type:el.getAttribute('type')||'',name:el.getAttribute('name'),id:el.getAttribute('id'),name_accessible:name(el),placeholder:el.getAttribute('placeholder'),required:!!el.required,disabled:!!el.disabled,role:role(el),bbox:bb(el)};});
snap.tables=Array.prototype.map.call(document.querySelectorAll('table'),function(t){var rows=Array.prototype.map.call(t.rows,function(r){return Array.prototype.map.call(r.cells,function(c){return{text:c.textContent.trim(),colspan:c.colSpan,rowspan:c.rowSpan};});});return{caption:t.caption?t.caption.textContent.trim():'',rows:rows,row_count:t.rows.length};});
return snap;
})()
"""
_browser_service: Optional[BrowserService] = None


def get_browser_service() -> BrowserService:
    """Return a shared BrowserService instance."""
    global _browser_service
    if _browser_service is None:
        _browser_service = BrowserService()
    return _browser_service
