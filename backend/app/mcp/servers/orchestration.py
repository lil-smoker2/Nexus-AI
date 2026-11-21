"""Orchestration MCP server: multi-agent coordination and task delegation."""

from __future__ import annotations

from typing import Any, Dict

from app.mcp.base import BaseMcpServer, McpServerConfig, ToolDefinition, ToolResult


class OrchestrationMcpServer(BaseMcpServer):
    server_type = "orchestration"

    def __init__(self, config: McpServerConfig):
        super().__init__(config)
        self._register_tools()

    def _orch(self):
        from app.orchestration import orchestrator
        return orchestrator

    def _ok(self, content: Any = None) -> ToolResult:
        return ToolResult(success=True, content=content)

    def _err(self, msg: str) -> ToolResult:
        return ToolResult(success=False, error=msg)

    def _register_tools(self) -> None:
        t = self.register_tool
        t(ToolDefinition("orchestration.list_agents", "List all registered agents", {"type": "object", "properties": {}}, "read"), self.list_agents)
        t(ToolDefinition("orchestration.register_agent", "Register a new agent", {"type": "object", "properties": {"name": {"type": "string"}, "capabilities": {"type": "array", "items": {"type": "string"}}}, "required": ["name"]}, "write"), self.register_agent)
        t(ToolDefinition("orchestration.delegate", "Delegate a task to an agent", {"type": "object", "properties": {"agent": {"type": "string"}, "task": {"type": "string"}, "context": {"type": "object"}}, "required": ["agent", "task"]}, "execute"), self.delegate)
        t(ToolDefinition("orchestration.complete_task", "Mark a task as complete", {"type": "object", "properties": {"task_id": {"type": "string"}, "result": {}}, "required": ["task_id"]}, "write"), self.complete_task)
        t(ToolDefinition("orchestration.task_status", "Get task status", {"type": "object", "properties": {"task_id": {"type": "string"}}, "required": ["task_id"]}, "read"), self.task_status)
        t(ToolDefinition("orchestration.pending_tasks", "List pending tasks", {"type": "object", "properties": {}}, "read"), self.pending_tasks)
        t(ToolDefinition("orchestration.completed_tasks", "List completed tasks", {"type": "object", "properties": {}}, "read"), self.completed_tasks)
        # Shared memory access
        t(ToolDefinition("orchestration.memory_access", "Check if an agent can access a memory category", {"type": "object", "properties": {"agent": {"type": "string"}, "category": {"type": "string"}}, "required": ["agent", "category"]}, "read"), self.orchestration_memory_access)
        t(ToolDefinition("orchestration.set_memory_policy", "Set memory access categories for an agent", {"type": "object", "properties": {"agent": {"type": "string"}, "categories": {"type": "array", "items": {"type": "string"}}}, "required": ["agent", "categories"]}, "write"), self.orchestration_set_memory_policy)
        t(ToolDefinition("orchestration.get_memory_policies", "Get all memory access policies", {"type": "object", "properties": {}}, "read"), self.orchestration_get_memory_policies)
        # Conflict handling
        t(ToolDefinition("orchestration.record_conflict", "Record a conflict between agents", {"type": "object", "properties": {"type": {"type": "string"}, "description": {"type": "string"}, "agents": {"type": "array", "items": {"type": "string"}}, "resolution": {"type": "string"}}, "required": ["type", "description"]}, "write"), self.orchestration_record_conflict)
        t(ToolDefinition("orchestration.resolve_conflict", "Mark a conflict as resolved", {"type": "object", "properties": {"conflict_id": {"type": "string"}, "resolution": {"type": "string"}}, "required": ["conflict_id", "resolution"]}, "write"), self.orchestration_resolve_conflict)
        t(ToolDefinition("orchestration.list_conflicts", "List all conflicts", {"type": "object", "properties": {}}, "read"), self.orchestration_list_conflicts)
        # Agent monitoring
        t(ToolDefinition("orchestration.heartbeat", "Record an agent heartbeat", {"type": "object", "properties": {"agent": {"type": "string"}}, "required": ["agent"]}, "execute"), self.orchestration_heartbeat)
        t(ToolDefinition("orchestration.record_tool_usage", "Record tool usage by an agent", {"type": "object", "properties": {"agent": {"type": "string"}, "tool": {"type": "string"}}, "required": ["agent", "tool"]}, "execute"), self.orchestration_record_tool_usage)
        t(ToolDefinition("orchestration.record_error", "Record an agent error", {"type": "object", "properties": {"agent": {"type": "string"}, "error": {"type": "string"}, "context": {"type": "object"}}, "required": ["agent", "error"]}, "execute"), self.orchestration_record_error)
        t(ToolDefinition("orchestration.agent_status", "Get status of a specific agent", {"type": "object", "properties": {"agent": {"type": "string"}}, "required": ["agent"]}, "read"), self.orchestration_agent_status)
        t(ToolDefinition("orchestration.all_agent_status", "Get status of all agents", {"type": "object", "properties": {}}, "read"), self.orchestration_all_agent_status)
        t(ToolDefinition("orchestration.monitoring_summary", "Get overall orchestration monitoring summary", {"type": "object", "properties": {}}, "read"), self.orchestration_monitoring_summary)

    def list_agents(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().list_agents())

    def register_agent(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().register_agent(args["name"], args.get("capabilities", [])))

    def delegate(self, args: Dict[str, Any]) -> ToolResult:
        result = self._orch().delegate(args["agent"], args["task"], args.get("context"))
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "delegation failed"))

    def complete_task(self, args: Dict[str, Any]) -> ToolResult:
        result = self._orch().complete_task(args["task_id"], args.get("result"))
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "task not found"))

    def task_status(self, args: Dict[str, Any]) -> ToolResult:
        task = self._orch().get_task_status(args["task_id"])
        if not task:
            return self._err(f"Task not found: {args['task_id']}")
        return self._ok(task)

    def pending_tasks(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().pending_tasks())

    def completed_tasks(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().completed_tasks())

    # ---- Shared memory access (Step 13.3) ----

    def orchestration_memory_access(self, args: Dict[str, Any]) -> ToolResult:
        orch = self._orch()
        allowed = orch.memory_access_allowed(args["agent"], args["category"])
        return self._ok({"agent": args["agent"], "category": args["category"], "allowed": allowed})

    def orchestration_set_memory_policy(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().set_memory_policy(args["agent"], args["categories"]))

    def orchestration_get_memory_policies(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().get_memory_policies())

    # ---- Conflict handling (Step 13.5) ----

    def orchestration_record_conflict(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().record_conflict(args["type"], args["description"], args.get("agents"), args.get("resolution")))

    def orchestration_resolve_conflict(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().resolve_conflict(args["conflict_id"], args["resolution"]))

    def orchestration_list_conflicts(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().list_conflicts())

    # ---- Agent monitoring (Step 13.6) ----

    def orchestration_heartbeat(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().heartbeat(args["agent"]))

    def orchestration_record_tool_usage(self, args: Dict[str, Any]) -> ToolResult:
        self._orch().record_tool_usage(args["agent"], args["tool"])
        return self._ok({"ok": True})

    def orchestration_record_error(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().record_error(args["agent"], args["error"], args.get("context")))

    def orchestration_agent_status(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().agent_status(args["agent"]))

    def orchestration_all_agent_status(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().all_agent_status())

    def orchestration_monitoring_summary(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._orch().monitoring_summary())