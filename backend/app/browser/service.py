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
import threading
import uuid
from typing import Any, Dict, Optional

try:  # playwright is optional
    from playwright.async_api import async_playwright
    from playwright.async_api._generated import (  # type: ignore
        Browser as _Browser,
        BrowserContext as _BrowserContext,
        Page as _Page,
    )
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
    ) -> None:
        self.headless = headless
        self.profiles_dir = profiles_dir
        self.default_timeout_ms = default_timeout_ms
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._thread: Optional[threading.Thread] = None
        self._playwright: Any = None
        self._browser: Optional[_Browser] = None
        self._contexts: Dict[str, _BrowserContext] = {}
        self._pages: Dict[str, Dict[str, Any]] = {}  # page_id -> {context_id, page}
        self._started = False
        self._start_error: Optional[str] = None
        self._lock = threading.Lock()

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
        return {"ok": True, "page_id": pid, "context_id": context_id}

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


_browser_service: Optional[BrowserService] = None


def get_browser_service() -> BrowserService:
    """Return a shared BrowserService instance."""
    global _browser_service
    if _browser_service is None:
        _browser_service = BrowserService()
    return _browser_service
