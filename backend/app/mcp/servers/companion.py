"""Companion MCP server: conversation, memory, emotional context, follow-up, handoff."""

from __future__ import annotations

from typing import Any, Dict

from app.mcp.base import BaseMcpServer, McpServerConfig, ToolDefinition, ToolResult


class CompanionMcpServer(BaseMcpServer):
    server_type = "companion"

    def __init__(self, config: McpServerConfig):
        super().__init__(config)
        self._register_tools()

    def _engine(self):
        from app.companion import companion_engine
        return companion_engine

    def _ok(self, content: Any = None) -> ToolResult:
        return ToolResult(success=True, content=content)

    def _err(self, msg: str) -> ToolResult:
        return ToolResult(success=False, error=msg)

    def _register_tools(self) -> None:
        t = self.register_tool
        # Conversation
        t(ToolDefinition("companion.start_conversation", "Start a new conversation", {"type": "object", "properties": {"topic": {"type": "string"}}}, "execute"), self.start_conversation)
        t(ToolDefinition("companion.detect_emotion", "Detect emotional context in text", {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}, "read"), self.detect_emotion)
        # Memory
        t(ToolDefinition("companion.remember", "Store a memory", {"type": "object", "properties": {"category": {"type": "string"}, "key": {"type": "string"}, "value": {}, "importance": {"type": "integer"}}, "required": ["category", "key", "value"]}, "write"), self.remember)
        t(ToolDefinition("companion.recall", "Retrieve memories", {"type": "object", "properties": {"category": {"type": "string"}, "query": {"type": "string"}}}, "read"), self.recall)
        t(ToolDefinition("companion.semantic_recall", "Retrieve memories using semantic similarity", {"type": "object", "properties": {"query": {"type": "string"}, "top_k": {"type": "integer"}}, "required": ["query"]}, "read"), self.semantic_recall)
        # Life Management integration
        t(ToolDefinition("companion.create_todo", "Create a TODO via Life Management Agent", {"type": "object", "properties": {"title": {"type": "string"}, "due": {"type": "string"}, "priority": {"type": "integer"}}, "required": ["title"]}, "write"), self.create_todo)
        t(ToolDefinition("companion.list_todos", "List all TODOs", {"type": "object", "properties": {}}, "read"), self.list_todos)
        t(ToolDefinition("companion.complete_todo", "Mark a TODO complete", {"type": "object", "properties": {"todo_id": {"type": "string"}}, "required": ["todo_id"]}, "write"), self.complete_todo)
        t(ToolDefinition("companion.create_reminder", "Create a reminder via Life Management Agent", {"type": "object", "properties": {"message": {"type": "string"}, "when": {"type": "string"}}, "required": ["message", "when"]}, "write"), self.create_reminder)
        t(ToolDefinition("companion.list_reminders", "List all reminders", {"type": "object", "properties": {}}, "read"), self.list_reminders)
        t(ToolDefinition("companion.list_memories", "List all memories", {"type": "object", "properties": {}}, "read"), self.list_memories)
        t(ToolDefinition("companion.delete_memory", "Delete a memory", {"type": "object", "properties": {"category": {"type": "string"}, "key": {"type": "string"}}, "required": ["category", "key"]}, "destructive"), self.delete_memory)
        # Episodes
        t(ToolDefinition("companion.record_episode", "Record an episodic memory", {"type": "object", "properties": {"topic": {"type": "string"}, "summary": {"type": "string"}, "outcome": {"type": "string"}}, "required": ["topic", "summary"]}, "write"), self.record_episode)
        # Unfinished
        t(ToolDefinition("companion.track_unfinished", "Track an unfinished conversation item", {"type": "object", "properties": {"item": {"type": "string"}, "status": {"type": "string"}, "waiting_for": {"type": "string"}}, "required": ["item"]}, "write"), self.track_unfinished)
        t(ToolDefinition("companion.get_unfinished", "Get unfinished conversation items", {"type": "object", "properties": {}}, "read"), self.get_unfinished)
        t(ToolDefinition("companion.evaluate_follow_up", "Evaluate whether to follow up on a topic", {"type": "object", "properties": {"topic": {"type": "string"}}, "required": ["topic"]}, "read"), self.evaluate_follow_up)
        # Proactive
        t(ToolDefinition("companion.should_engage", "Check if proactive engagement is appropriate", {"type": "object", "properties": {}}, "read"), self.should_engage)
        # Handoff
        t(ToolDefinition("companion.classify_intent", "Classify a conversation item's intent", {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}, "read"), self.classify_intent)
        t(ToolDefinition("companion.handoff", "Classify and hand off to the appropriate agent", {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}, "execute"), self.handoff)
        # Profile
        t(ToolDefinition("companion.update_profile", "Update the personal profile", {"type": "object", "properties": {"key": {"type": "string"}, "value": {}}, "required": ["key", "value"]}, "write"), self.update_profile)

    def start_conversation(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().start_conversation(args.get("topic")))

    def detect_emotion(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().detect_emotional_context(args["text"]))

    def remember(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().remember(args["category"], args["key"], args["value"], int(args.get("importance", 1))))

    def recall(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().recall(args.get("category"), args.get("query")))

    def semantic_recall(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().semantic_recall(args["query"], int(args.get("top_k", 5))))

    def create_todo(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().create_todo(args["title"], args.get("due"), int(args.get("priority", 1))))

    def list_todos(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().list_todos())

    def complete_todo(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().complete_todo(args["todo_id"]))

    def create_reminder(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().create_reminder(args["message"], args["when"]))

    def list_reminders(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().list_reminders())

    def list_memories(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().list_memories())

    def delete_memory(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().delete_memory(args["category"], args["key"]))

    def record_episode(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().record_episode(args["topic"], args["summary"], args.get("outcome")))

    def track_unfinished(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().track_unfinished(args["item"], args.get("status", "open"), args.get("waiting_for")))

    def get_unfinished(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().get_unfinished())

    def evaluate_follow_up(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().evaluate_follow_up(args["topic"]))

    def should_engage(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().should_proactively_engage())

    def classify_intent(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().classify_intent(args["text"]))

    def handoff(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().handoff_to_agent(args["text"]))

    def update_profile(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().update_profile(args["key"], args["value"]))