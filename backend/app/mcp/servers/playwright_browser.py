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
        self.service = BrowserService(
            headless=bool(config.config.get("headless", True)),
            downloads_dir=config.config.get("downloads_dir"),
            allowed_domains=config.config.get("allowed_domains"),
            denied_domains=config.config.get("denied_domains"),
        )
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
        t(ToolDefinition("browser.page_understand", "Inspect a page: title, URL, DOM tree, accessible names/roles, forms, buttons, links, inputs, tables, downloadable links", {"type": "object", "properties": {"page_id": {"type": "string"}}, "required": ["page_id"]}, "read"), self.page_understand)
        t(ToolDefinition("browser.dialogs", "List captured dialogs (alert/confirm/prompt/beforeunload) for a page; dialogs are dismissed, never accepted", {"type": "object", "properties": {"page_id": {"type": "string"}}, "required": ["page_id"]}, "read"), self.dialogs)
        t(ToolDefinition("browser.click", "Click the first element matching a selector", {"type": "object", "properties": {"page_id": {"type": "string"}, "selector": {"type": "string"}, "timeout_ms": {"type": "integer"}}, "required": ["page_id", "selector"]}, "execute"), self.click)
        t(ToolDefinition("browser.fill", "Fill an input/textarea matching a selector with a value (value is not logged)", {"type": "object", "properties": {"page_id": {"type": "string"}, "selector": {"type": "string"}, "value": {"type": "string"}, "timeout_ms": {"type": "integer"}}, "required": ["page_id", "selector", "value"]}, "execute"), self.fill)
        t(ToolDefinition("browser.type", "Type text into an element matching a selector character by character", {"type": "object", "properties": {"page_id": {"type": "string"}, "selector": {"type": "string"}, "value": {"type": "string"}, "delay_ms": {"type": "integer"}}, "required": ["page_id", "selector", "value"]}, "execute"), self.type_text)
        t(ToolDefinition("browser.select", "Select option(s) in a select element matching a selector", {"type": "object", "properties": {"page_id": {"type": "string"}, "selector": {"type": "string"}, "value": {"type": "string"}, "values": {"type": "array", "items": {"type": "string"}}, "timeout_ms": {"type": "integer"}}, "required": ["page_id", "selector"]}, "execute"), self.select_option)
        t(ToolDefinition("browser.scroll", "Scroll the page by delta or scroll an element into view", {"type": "object", "properties": {"page_id": {"type": "string"}, "selector": {"type": "string"}, "delta_x": {"type": "integer"}, "delta_y": {"type": "integer"}}, "required": ["page_id"]}, "execute"), self.scroll)
        t(ToolDefinition("browser.extract", "Extract visible text from an element or evaluate a JS snippet", {"type": "object", "properties": {"page_id": {"type": "string"}, "selector": {"type": "string"}, "js": {"type": "string"}, "timeout_ms": {"type": "integer"}}, "required": ["page_id"]}, "read"), self.extract)
        t(ToolDefinition("browser.download", "Navigate to a URL and save the first download to the configured downloads dir", {"type": "object", "properties": {"page_id": {"type": "string"}, "url": {"type": "string"}, "save_as": {"type": "string"}, "timeout_ms": {"type": "integer"}}, "required": ["page_id", "url"]}, "execute"), self.download)
        t(ToolDefinition("browser.upload", "Set a file input matching a selector to local file paths", {"type": "object", "properties": {"page_id": {"type": "string"}, "selector": {"type": "string"}, "file_paths": {"type": "array", "items": {"type": "string"}}, "timeout_ms": {"type": "integer"}}, "required": ["page_id", "selector", "file_paths"]}, "execute"), self.upload)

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

    def page_understand(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.page_understand(str(args.get("page_id")))
        return self._wrap(result)

    def dialogs(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.page_dialogs(str(args.get("page_id")))
        return self._wrap(result)

    def click(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.click(
            page_id=str(args.get("page_id")),
            selector=str(args.get("selector")),
            timeout_ms=args.get("timeout_ms"),
        )
        return self._wrap(result)

    def fill(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.fill(
            page_id=str(args.get("page_id")),
            selector=str(args.get("selector")),
            value=str(args.get("value")),
            timeout_ms=args.get("timeout_ms"),
        )
        return self._wrap(result)

    def type_text(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.type_text(
            page_id=str(args.get("page_id")),
            selector=str(args.get("selector")),
            value=str(args.get("value")),
            delay_ms=args.get("delay_ms"),
        )
        return self._wrap(result)

    def select_option(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.select_option(
            page_id=str(args.get("page_id")),
            selector=str(args.get("selector")),
            value=args.get("value"),
            values=args.get("values"),
            timeout_ms=args.get("timeout_ms"),
        )
        return self._wrap(result)

    def scroll(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.scroll(
            page_id=str(args.get("page_id")),
            selector=args.get("selector"),
            delta_x=int(args.get("delta_x", 0) or 0),
            delta_y=int(args.get("delta_y", 0) or 0),
        )
        return self._wrap(result)

    def extract(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.extract(
            page_id=str(args.get("page_id")),
            selector=args.get("selector"),
            js=args.get("js"),
            timeout_ms=args.get("timeout_ms"),
        )
        return self._wrap(result)

    def download(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.download(
            page_id=str(args.get("page_id")),
            url=str(args.get("url")),
            save_as=args.get("save_as"),
            timeout_ms=args.get("timeout_ms"),
        )
        return self._wrap(result)

    def upload(self, args: Dict[str, Any]) -> ToolResult:
        self._require_running()
        result = self.service.upload(
            page_id=str(args.get("page_id")),
            selector=str(args.get("selector")),
            file_paths=list(args.get("file_paths") or []),
            timeout_ms=args.get("timeout_ms"),
        )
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
