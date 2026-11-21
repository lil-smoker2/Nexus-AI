"""Security and reliability MCP server."""

from __future__ import annotations

from typing import Any, Dict

from app.mcp.base import BaseMcpServer, McpServerConfig, ToolDefinition, ToolResult


class SecurityMcpServer(BaseMcpServer):
    server_type = "security"

    def __init__(self, config: McpServerConfig):
        super().__init__(config)
        self._register_tools()

    def _engine(self):
        from app.security import security_engine
        return security_engine

    def _ok(self, content: Any = None) -> ToolResult:
        return ToolResult(success=True, content=content)

    def _err(self, msg: str) -> ToolResult:
        return ToolResult(success=False, error=msg)

    def _register_tools(self) -> None:
        t = self.register_tool
        t(ToolDefinition("security.audit", "Record an audit event", {"type": "object", "properties": {"action": {"type": "string"}, "actor": {"type": "string"}, "details": {"type": "object"}}, "required": ["action"]}, "write"), self.audit)
        t(ToolDefinition("security.audit_log", "Get audit log", {"type": "object", "properties": {"limit": {"type": "integer"}}}, "read"), self.audit_log)
        t(ToolDefinition("security.rate_limit", "Check rate limit", {"type": "object", "properties": {"key": {"type": "string"}, "max_requests": {"type": "integer"}, "window_seconds": {"type": "integer"}}, "required": ["key"]}, "read"), self.rate_limit)
        t(ToolDefinition("security.health", "System health summary", {"type": "object", "properties": {}}, "read"), self.health)
        # Prompt injection protection
        t(ToolDefinition("security.scan_injection", "Scan content for prompt injection", {"type": "object", "properties": {"content": {"type": "string"}, "source": {"type": "string"}}, "required": ["content"]}, "read"), self.security_scan_injection)
        t(ToolDefinition("security.sanitize", "Sanitize untrusted external content", {"type": "object", "properties": {"content": {"type": "string"}, "source": {"type": "string"}}, "required": ["content"]}, "read"), self.security_sanitize)
        t(ToolDefinition("security.injection_log", "List detected injection attempts", {"type": "object", "properties": {"limit": {"type": "integer"}}}, "read"), self.security_injection_log)
        # Agent reliability
        t(ToolDefinition("security.record_tool_call", "Record a tool call for reliability tracking", {"type": "object", "properties": {"agent": {"type": "string"}, "tool": {"type": "string"}, "success": {"type": "boolean"}, "duration_ms": {"type": "integer"}, "error": {"type": "string"}}, "required": ["agent", "tool", "success", "duration_ms"]}, "write"), self.security_record_tool_call)
        t(ToolDefinition("security.record_interrupted", "Record an interrupted task", {"type": "object", "properties": {"task_id": {"type": "string"}, "agent": {"type": "string"}, "reason": {"type": "string"}}, "required": ["task_id", "agent", "reason"]}, "write"), self.security_record_interrupted)
        t(ToolDefinition("security.record_duplicate", "Record a duplicate execution", {"type": "object", "properties": {"task_id": {"type": "string"}, "agent": {"type": "string"}}, "required": ["task_id", "agent"]}, "write"), self.security_record_duplicate)
        t(ToolDefinition("security.reliability_report", "Get agent reliability report", {"type": "object", "properties": {}}, "read"), self.security_reliability_report)
        # Recovery
        t(ToolDefinition("security.create_checkpoint", "Create a task checkpoint", {"type": "object", "properties": {"task_id": {"type": "string"}, "state": {"type": "object"}}, "required": ["task_id", "state"]}, "write"), self.security_create_checkpoint)
        t(ToolDefinition("security.get_checkpoint", "Get a task checkpoint", {"type": "object", "properties": {"task_id": {"type": "string"}}, "required": ["task_id"]}, "read"), self.security_get_checkpoint)
        t(ToolDefinition("security.list_checkpoints", "List all checkpoints", {"type": "object", "properties": {}}, "read"), self.security_list_checkpoints)
        t(ToolDefinition("security.create_backup", "Create a named backup", {"type": "object", "properties": {"name": {"type": "string"}, "data": {"type": "object"}}, "required": ["name", "data"]}, "write"), self.security_create_backup)
        t(ToolDefinition("security.list_backups", "List all backups", {"type": "object", "properties": {}}, "read"), self.security_list_backups)
        t(ToolDefinition("security.restore_backup", "Restore a named backup", {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}, "read"), self.security_restore_backup)
        t(ToolDefinition("security.export_memory", "Export all security state", {"type": "object", "properties": {}}, "read"), self.security_export_memory)

    def audit(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().audit(args["action"], args.get("actor", "system"), args.get("details")))

    def audit_log(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().get_audit_log(int(args.get("limit", 100))))

    def rate_limit(self, args: Dict[str, Any]) -> ToolResult:
        result = self._engine().check_rate_limit(args["key"], int(args.get("max_requests", 60)), int(args.get("window_seconds", 60)))
        return self._ok(result)

    def health(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().system_health())

    # ---- Prompt injection protection (Step 15.2) ----

    def security_scan_injection(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().scan_for_injection(args["content"], args.get("source", "unknown")))

    def security_sanitize(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().sanitize_content(args["content"], args.get("source", "unknown")))

    def security_injection_log(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().list_injection_detections(int(args.get("limit", 50))))

    # ---- Agent reliability (Step 15.3) ----

    def security_record_tool_call(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().record_tool_call(args["agent"], args["tool"], bool(args["success"]), int(args["duration_ms"]), args.get("error")))

    def security_record_interrupted(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().record_interrupted_task(args["task_id"], args["agent"], args["reason"]))

    def security_record_duplicate(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().record_duplicate_execution(args["task_id"], args["agent"]))

    def security_reliability_report(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().reliability_report())

    # ---- Recovery (Step 15.5) ----

    def security_create_checkpoint(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().create_checkpoint(args["task_id"], args["state"]))

    def security_get_checkpoint(self, args: Dict[str, Any]) -> ToolResult:
        result = self._engine().get_checkpoint(args["task_id"])
        return self._ok(result) if result else self._err(f"Checkpoint not found: {args['task_id']}")

    def security_list_checkpoints(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().list_checkpoints())

    def security_create_backup(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().create_backup(args["name"], args["data"]))

    def security_list_backups(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().list_backups())

    def security_restore_backup(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().restore_backup(args["name"]))

    def security_export_memory(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().export_memory())