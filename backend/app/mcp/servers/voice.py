"""Voice and proactive MCP server."""

from __future__ import annotations

from typing import Any, Dict

from app.mcp.base import BaseMcpServer, McpServerConfig, ToolDefinition, ToolResult


class VoiceMcpServer(BaseMcpServer):
    server_type = "voice"

    def __init__(self, config: McpServerConfig):
        super().__init__(config)
        self._register_tools()

    def _engine(self):
        from app.voice import voice_engine
        return voice_engine

    def _ok(self, content: Any = None) -> ToolResult:
        return ToolResult(success=True, content=content)

    def _err(self, msg: str) -> ToolResult:
        return ToolResult(success=False, error=msg)

    def _register_tools(self) -> None:
        t = self.register_tool
        t(ToolDefinition("voice.capabilities", "Report voice/proactive capabilities", {"type": "object", "properties": {}}, "read"), self.capabilities)
        t(ToolDefinition("voice.tts", "Text-to-speech", {"type": "object", "properties": {"text": {"type": "string"}, "output_path": {"type": "string"}}, "required": ["text"]}, "execute"), self.tts)
        t(ToolDefinition("voice.schedule_reminder", "Schedule a reminder", {"type": "object", "properties": {"message": {"type": "string"}, "when": {"type": "string"}}, "required": ["message", "when"]}, "write"), self.schedule_reminder)
        t(ToolDefinition("voice.list_reminders", "List scheduled reminders", {"type": "object", "properties": {}}, "read"), self.list_reminders)
        t(ToolDefinition("voice.proactive_check", "Check for due proactive actions", {"type": "object", "properties": {}}, "read"), self.proactive_check)
        # Real-time voice conversations
        t(ToolDefinition("voice.start_session", "Start a real-time voice conversation session", {"type": "object", "properties": {"continuous": {"type": "boolean"}}}, "execute"), self.voice_start_session)
        t(ToolDefinition("voice.stop_session", "Stop the active voice session", {"type": "object", "properties": {}}, "execute"), self.voice_stop_session)
        t(ToolDefinition("voice.session_status", "Get voice session status", {"type": "object", "properties": {}}, "read"), self.voice_session_status)
        t(ToolDefinition("voice.detect_turn_end", "Detect conversation turn end from transcribed text", {"type": "object", "properties": {"text": {"type": "string"}, "silence_seconds": {"type": "number"}}, "required": ["text"]}, "read"), self.voice_detect_turn_end)
        # Proactive intelligence
        t(ToolDefinition("voice.add_proactive_rule", "Add a proactive intelligence rule", {"type": "object", "properties": {"name": {"type": "string"}, "condition": {"type": "string"}, "action": {"type": "string"}, "enabled": {"type": "boolean"}}, "required": ["name", "condition", "action"]}, "write"), self.voice_add_proactive_rule)
        t(ToolDefinition("voice.list_proactive_rules", "List all proactive rules", {"type": "object", "properties": {}}, "read"), self.voice_list_proactive_rules)
        t(ToolDefinition("voice.evaluate_proactive", "Evaluate proactive rules against context", {"type": "object", "properties": {"context": {"type": "object"}}}, "read"), self.voice_evaluate_proactive)

    def capabilities(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().capabilities())

    def tts(self, args: Dict[str, Any]) -> ToolResult:
        result = self._engine().text_to_speech(args["text"], args.get("output_path"))
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "TTS failed"))

    def schedule_reminder(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().schedule_reminder(args["message"], args["when"]))

    def list_reminders(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().list_reminders())

    def proactive_check(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().proactive_check())

    # ---- Real-time voice conversations (Step 14.3) ----

    def voice_start_session(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().start_voice_session(bool(args.get("continuous", False))))

    def voice_stop_session(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().stop_voice_session())

    def voice_session_status(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().voice_session_status())

    def voice_detect_turn_end(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().detect_turn_end(args["text"], float(args.get("silence_seconds", 1.0))))

    # ---- Proactive intelligence (Step 14.5) ----

    def voice_add_proactive_rule(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().add_proactive_rule(args["name"], args["condition"], args["action"], bool(args.get("enabled", True))))

    def voice_list_proactive_rules(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().list_proactive_rules())

    def voice_evaluate_proactive(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._engine().evaluate_proactive(args.get("context")))