"""Release MCP server: installation, production config, updates, backups."""

from __future__ import annotations

from typing import Any, Dict

from app.mcp.base import BaseMcpServer, McpServerConfig, ToolDefinition, ToolResult


class ReleaseMcpServer(BaseMcpServer):
    server_type = "release"

    def __init__(self, config: McpServerConfig):
        super().__init__(config)
        self._register_tools()

    def _ok(self, content: Any = None) -> ToolResult:
        return ToolResult(success=True, content=content)

    def _err(self, msg: str) -> ToolResult:
        return ToolResult(success=False, error=msg)

    def _register_tools(self) -> None:
        t = self.register_tool
        # Production config
        t(ToolDefinition("release.production_info", "Get production environment info", {"type": "object", "properties": {}}, "read"), self.production_info)
        t(ToolDefinition("release.setup_logging", "Configure production logging", {"type": "object", "properties": {"level": {"type": "string"}}}, "execute"), self.setup_logging)
        # Updates
        t(ToolDefinition("release.version", "Get current application version", {"type": "object", "properties": {}}, "read"), self.version)
        t(ToolDefinition("release.check_update", "Check for available updates", {"type": "object", "properties": {"target_version": {"type": "string"}}}, "read"), self.check_update)
        t(ToolDefinition("release.create_backup", "Create a backup before updating", {"type": "object", "properties": {"label": {"type": "string"}}}, "write"), self.create_backup)
        t(ToolDefinition("release.list_backups", "List available backups", {"type": "object", "properties": {}}, "read"), self.list_backups)
        t(ToolDefinition("release.verify_update", "Verify an update package", {"type": "object", "properties": {"update_path": {"type": "string"}}, "required": ["update_path"]}, "read"), self.verify_update)
        t(ToolDefinition("release.apply_update", "Apply an update", {"type": "object", "properties": {"update_path": {"type": "string"}}, "required": ["update_path"]}, "destructive"), self.apply_update)
        t(ToolDefinition("release.rollback", "Rollback to a backup", {"type": "object", "properties": {"backup_label": {"type": "string"}}, "required": ["backup_label"]}, "destructive"), self.rollback)

    def production_info(self, args: Dict[str, Any]) -> ToolResult:
        from app.production import get_production_info
        return self._ok(get_production_info())

    def setup_logging(self, args: Dict[str, Any]) -> ToolResult:
        from app.production import setup_logging
        logger = setup_logging(args.get("level", "INFO"))
        return self._ok({"ok": True, "level": args.get("level", "INFO"), "logger": logger.name})

    def version(self, args: Dict[str, Any]) -> ToolResult:
        from app.updates import update_manager
        return self._ok({"version": update_manager.current_version})

    def check_update(self, args: Dict[str, Any]) -> ToolResult:
        from app.updates import update_manager
        return self._ok(update_manager.check_update(args.get("target_version")))

    def create_backup(self, args: Dict[str, Any]) -> ToolResult:
        from app.updates import update_manager
        path = update_manager.create_backup(args.get("label", "manual"))
        if not path:
            return self._err("Backup creation failed")
        return self._ok({"backup": path})

    def list_backups(self, args: Dict[str, Any]) -> ToolResult:
        from app.updates import update_manager
        return self._ok(update_manager.list_backups())

    def verify_update(self, args: Dict[str, Any]) -> ToolResult:
        from app.updates import update_manager
        result = update_manager.verify_update(args["update_path"])
        return self._ok(result) if result.get("valid") else self._err(result.get("error", "Verification failed"))

    def apply_update(self, args: Dict[str, Any]) -> ToolResult:
        from app.updates import update_manager
        result = update_manager.apply_update(args["update_path"])
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "Update failed"))

    def rollback(self, args: Dict[str, Any]) -> ToolResult:
        from app.updates import update_manager
        result = update_manager.rollback(args["backup_label"])
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "Rollback failed"))