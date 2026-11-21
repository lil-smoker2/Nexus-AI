"""Application adapter MCP server.

Exposes the AdapterManager to agents: list adapters, detect, capabilities,
health, and execute adapter actions.
"""

from __future__ import annotations

from typing import Any, Dict

from app.adapters.manager import adapter_manager
from app.mcp.base import BaseMcpServer, McpServerConfig, ToolDefinition, ToolResult


class AdaptersMcpServer(BaseMcpServer):
    server_type = "adapters"

    def __init__(self, config: McpServerConfig):
        super().__init__(config)
        self._register_tools()

    def _ok(self, content: Any = None) -> ToolResult:
        return ToolResult(success=True, content=content)

    def _err(self, msg: str, content: Any = None) -> ToolResult:
        return ToolResult(success=False, error=msg, content=content)

    def _register_tools(self) -> None:
        t = self.register_tool
        t(ToolDefinition(
            "adapters.list",
            "List registered application adapters with detection/capability summary",
            {"type": "object", "properties": {"detected_only": {"type": "boolean"}}},
            "read",
        ), self.list_adapters)
        t(ToolDefinition(
            "adapters.detect",
            "Detect whether adapter applications are installed/available",
            {"type": "object", "properties": {"identifier": {"type": "string"}}},
            "read",
        ), self.detect)
        t(ToolDefinition(
            "adapters.capabilities",
            "Get capabilities/spec for an adapter",
            {"type": "object", "properties": {"identifier": {"type": "string"}}, "required": ["identifier"]},
            "read",
        ), self.capabilities)
        t(ToolDefinition(
            "adapters.health",
            "Run adapter health checks (all or one)",
            {"type": "object", "properties": {"identifier": {"type": "string"}}},
            "read",
        ), self.health)
        t(ToolDefinition(
            "adapters.execute",
            "Execute a supported action on an application adapter",
            {
                "type": "object",
                "properties": {
                    "identifier": {"type": "string"},
                    "action": {"type": "string"},
                    "params": {"type": "object"},
                    "approved": {"type": "boolean"},
                },
                "required": ["identifier", "action"],
            },
            "execute",
        ), self.execute)

    def list_adapters(self, args: Dict[str, Any]) -> ToolResult:
        detected_only = bool(args.get("detected_only", False))
        adapters = adapter_manager.list_adapters(detected_only=detected_only)
        return self._ok({"adapters": adapters, "count": len(adapters), "load_errors": adapter_manager.load_errors})

    def detect(self, args: Dict[str, Any]) -> ToolResult:
        identifier = args.get("identifier")
        if identifier:
            adapter = adapter_manager.get(str(identifier))
            if not adapter:
                return self._err(f"Adapter not found: {identifier}")
            try:
                detected = bool(adapter.detect())
                version = adapter.get_version() if detected else None
                return self._ok({"identifier": adapter.identifier, "detected": detected, "version": version})
            except Exception as exc:
                return self._err(str(exc), {"identifier": str(identifier), "detected": False})
        return self._ok({"detections": adapter_manager.detect_all()})

    def capabilities(self, args: Dict[str, Any]) -> ToolResult:
        identifier = str(args.get("identifier") or "").strip()
        if not identifier:
            return self._err("identifier is required")
        caps = adapter_manager.capabilities(identifier)
        if not caps.get("ok"):
            return self._err(caps.get("error", "Adapter not found"), caps)
        return self._ok(caps)

    def health(self, args: Dict[str, Any]) -> ToolResult:
        identifier = args.get("identifier")
        if identifier:
            adapter = adapter_manager.get(str(identifier))
            if not adapter:
                return self._err(f"Adapter not found: {identifier}")
            return self._ok(adapter.health_check())
        return self._ok({"health": adapter_manager.health_check_all()})

    def execute(self, args: Dict[str, Any]) -> ToolResult:
        identifier = str(args.get("identifier") or "").strip()
        action = str(args.get("action") or "").strip()
        if not identifier or not action:
            return self._err("identifier and action are required")
        params = args.get("params") or {}
        if not isinstance(params, dict):
            return self._err("params must be an object")
        approved = bool(args.get("approved", False))
        result = adapter_manager.execute(identifier, action, params=params, approved=approved)
        if result.get("ok"):
            return self._ok(result)
        return self._err(result.get("error", "Adapter execution failed"), result)
