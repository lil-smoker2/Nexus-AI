"""Playwright browser MCP server.

Wraps :class:`app.browser.service.BrowserService` as an internal MCP server so
the orchestrator and frontend can drive a real browser (navigation, tabs,
profiles, page info). Degrades gracefully when Playwright is not installed.

Tools require the `playwright` package plus a browser binary
(`pip install playwright && playwright install chromium`). When unavailable the
server reports itself disconnected and each tool returns an unavailability
error instead of crashing the backend.
"""

from __future__ import annotations

from typing import Any, Dict

from app.browser.service import BrowserService, HAS_PLAYWRIGHT, BrowserNotAvailableError
from app.mcp.base import BaseMcpServer, McpServerConfig, ToolDefinition, ToolResult


class PlaywrightBrowserMcpServer(BaseMcpServer):
    server_type = "playwright-browser"

    def __init__(self, config: McpServerConfig):
        super().__init__(config)
        self.service = BrowserService()
        self._register_tools()

    # ---- tool registration ----

    def _register_tools(self) -> None:
        t = self.register_tool
        t(ToolDefinition("browser.capabilities", "Report browser automation availability and requirements", {"type": "object", "properties": {}}, "read"), self.capabilities)
        t(ToolDefinition("browser.start", "Start the headless browser (Playwright/Chromium)", {"type": "object", "properties": {"headless": {"type": "boolean"}}}, "execute"), self.start)
        t(ToolDefinition("browser.stop", "Stop the browser and release resources", {"type": "object", "properties": {}}, "execute"), self.stop)
        t(ToolDefinition("browser.create_context", "Create a browser context/profile (session)", {"type": "object", "properties": {"profile_id": {"type": "string"}, "persistent": {"type": "boolean"}, "storage_state": {"type": "string"}}, "required": []}, "execute"), self.create_context)
        t(ToolDefinition("browser.close_context", "Close a browser context", {"type": "object", "properties": {"context_id": {"type": "string"}}, "required": ["context_id"]}, "execute"), self.close_context)
        t(ToolDefinition("browser.list_contexts", "List active browser contexts", {"type": "object", "properties": {}}, "read"), self.list_contexts)
        t(ToolDefinition("browser.new_page", "Open a new page/tab in a context", {"type": "object", "properties": {"context_id": {"type": "string"}}, "required": ["context_id"]}, "execute"), self.new_page)
        t(ToolDefinition("browser.navigate", "Navigate a page to a URL and wait for load", {"type": "object", "properties": {"page_id": {"type": "string"}, "url": {"type": "string"}, "wait_until": {"type": "string"}, "timeout_ms": {"type": "integer"}}, "required": ["page_id", "url"]}, "execute"), self.navigate)
        t(ToolDefinition("browser.page_info", "Get page title and URL", {"type": "object", "properties": {"page_id": {"type": "string"}}, "required": ["page_id"]}, "read"), self.page_info)
        t(ToolDefinition("browser.go_back", "Navigate back in page history", {"type": "object", "properties": {"page_id": {"type": "string"}}, "required": ["page_id"]}, "execute"), self.go_back)
        t(ToolDefinition("browser.go_forward", "Navigate forward in page history", {"type": "object", "properties": {"page_id": {"type": "string"}}, "required": ["page_id"]}, "execute"), self.go_forward)
        t(ToolDefinition("browser.close_page", "Close a page/tab", {"type": "object", "properties": {"page_id": {"type": "string"}}, "required": ["page_id"]}, "execute"), self.close_page)
        t(ToolDefinition("browser.list_pages", "List open pages/tabs", {"type": "object", "properties": {}}, "read"), self.list_pages)

    # ---- handlers ----

    def capabilities(self, args: Dict[str, Any]) -> ToolResult:
        return ToolResult(success=True, content={
            "available": HAS_PLAYWRIGHT,
            "running": self.service.is_available(),
            "requirement": "pip install playwright && playwright install chromium",
            "server_type": self.server_type,
        })

    def start(self, args: Dict[str, Any]) -> ToolResult:
        headless = bool(args.get("headless", True))
        self.service.headless = headless
        result = self.service.start()
        if result.get("ok"):
            self.connected = True
            return ToolResult(success=True, content=result)
        return ToolResult(success=False, error=result.get("error", "failed to start browser"))

    def stop(self, args: Dict[str, Any]) -> ToolResult:
        result = self.service.stop()
        self.connected = False
        if result.get("ok"):
            return ToolResult(success=True, content=result)
        return ToolResult(success=False, error=result.get("error", "failed to stop browser"))

    def create_context(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.create_context(
            profile_id=args.get("profile_id"),
            persistent=bool(args.get("persistent", False)),
            storage_state=args.get("storage_state"),
        )
        return self._wrap(result)

    def close_context(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.close_context(str(args.get("context_id")))
        return self._wrap(result)

    def list_contexts(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.list_contexts()
        return self._wrap(result)

    def new_page(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.new_page(str(args.get("context_id")))
        return self._wrap(result)

    def navigate(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.navigate(
            page_id=str(args.get("page_id")),
            url=str(args.get("url")),
            wait_until=str(args.get("wait_until") or "load"),
            timeout_ms=args.get("timeout_ms"),
        )
        return self._wrap(result)

    def page_info(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.page_info(str(args.get("page_id")))
        return self._wrap(result)

    def go_back(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.go_back(str(args.get("page_id")))
        return self._wrap(result)

    def go_forward(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.go_forward(str(args.get("page_id")))
        return self._wrap(result)

    def close_page(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.close_page(str(args.get("page_id")))
        return self._wrap(result)

    def list_pages(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.list_pages()
        return self._wrap(result)

    # ---- internal ----

    def _require_running(self) -> None:
        if not HAS_PLAYWRIGHT:
            raise BrowserNotAvailableError("playwright is not installed")
        if not self.service.is_available():
            raise BrowserNotAvailableError("browser is not started; call browser.start")

    def _wrap(self, result: Dict[str, Any]) -> ToolResult:
        if result.get("ok"):
            return ToolResult(success=True, content=result)
        return ToolResult(success=False, error=result.get("error", "unknown browser error"))
