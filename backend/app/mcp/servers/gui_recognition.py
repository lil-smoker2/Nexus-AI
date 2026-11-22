"""GUI recognition MCP server: screenshot, OCR, templates, accessibility, fusion, interaction."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional

from app.mcp.base import BaseMcpServer, McpServerConfig, ToolDefinition, ToolResult


class GuiRecognitionMcpServer(BaseMcpServer):
    server_type = "gui"

    def __init__(self, config: McpServerConfig):
        super().__init__(config)
        cfg = config.config or {}
        self.screenshots_dir = cfg.get("screenshots_dir")
        self.templates_dir = cfg.get("templates_dir")
        self._service_instance = None
        self._register_tools()

    def _service(self):
        if self._service_instance is None:
            from app.gui.service import GuiRecognitionService
            self._service_instance = GuiRecognitionService(
                screenshots_dir=self.screenshots_dir,
                templates_dir=self.templates_dir,
            )
        return self._service_instance

    def _ok(self, content: Any = None) -> ToolResult:
        return ToolResult(success=True, content=content)

    def _err(self, msg: str) -> ToolResult:
        return ToolResult(success=False, error=msg)

    def _register_tools(self) -> None:
        t = self.register_tool
        # 9.1: Screen capture
        t(ToolDefinition("gui.capabilities", "Report GUI recognition capability availability", {"type": "object", "properties": {}}, "read"), self.capabilities)
        t(ToolDefinition("gui.screenshot", "Capture a screenshot (optionally specific monitor or region)", {"type": "object", "properties": {"path": {"type": "string"}, "monitor": {"type": "string"}, "region": {"type": "string"}}}, "read"), self.screenshot)
        # 9.2: OCR
        t(ToolDefinition("gui.ocr", "Run OCR on an image (text, bbox, confidence, language)", {"type": "object", "properties": {"image_path": {"type": "string"}, "lang": {"type": "string"}, "region": {"type": "string"}}, "required": ["image_path"]}, "read"), self.ocr)
        # 9.3: Template recognition
        t(ToolDefinition("gui.register_template", "Register a template image for matching", {"type": "object", "properties": {"name": {"type": "string"}, "image_path": {"type": "string"}, "version": {"type": "integer"}}, "required": ["name", "image_path"]}, "write"), self.register_template)
        t(ToolDefinition("gui.match_template", "Match a registered template in a screenshot", {"type": "object", "properties": {"screenshot_path": {"type": "string"}, "template_name": {"type": "string"}, "version": {"type": "integer"}, "threshold": {"type": "number"}, "region": {"type": "string"}}, "required": ["screenshot_path", "template_name"]}, "read"), self.match_template)
        # 9.4: Visual element classification
        t(ToolDefinition("gui.classify_elements", "Classify UI elements (rectangles, text) in an image", {"type": "object", "properties": {"image_path": {"type": "string"}}, "required": ["image_path"]}, "read"), self.classify_elements)
        # 9.5: Accessibility
        t(ToolDefinition("gui.accessibility_tree", "Get AT-SPI accessibility tree for an app or desktop", {"type": "object", "properties": {"app_name": {"type": "string"}}}, "read"), self.accessibility_tree)
        # 9.6: Fusion
        t(ToolDefinition("gui.recognize_interface", "Fuse a11y + OCR + templates + window into one representation", {"type": "object", "properties": {"screenshot_path": {"type": "string"}, "app_name": {"type": "string"}}}, "read"), self.recognize_interface)
        # 9.7: GUI interaction
        t(ToolDefinition("gui.mouse_move", "Move mouse cursor", {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}}, "required": ["x", "y"]}, "execute"), self.mouse_move)
        t(ToolDefinition("gui.mouse_click", "Click at coordinates", {"type": "object", "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}, "button": {"type": "string"}}, "required": ["x", "y"]}, "execute"), self.mouse_click)
        t(ToolDefinition("gui.keyboard_input", "Type text", {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}, "execute"), self.keyboard_input)
        t(ToolDefinition("gui.keyboard_shortcut", "Send a keyboard shortcut", {"type": "object", "properties": {"keys": {"type": "string"}}, "required": ["keys"]}, "execute"), self.keyboard_shortcut)
        t(ToolDefinition("gui.scroll", "Scroll up/down/left/right", {"type": "object", "properties": {"direction": {"type": "string"}, "amount": {"type": "integer"}}}, "execute"), self.scroll)
        # 9.8: Verification
        t(ToolDefinition("gui.verify_action", "Verify an action via OCR/template/region checks", {"type": "object", "properties": {"screenshot_path": {"type": "string"}, "expected_text": {"type": "string"}, "template_name": {"type": "string"}, "template_version": {"type": "integer"}}, "required": ["screenshot_path"]}, "read"), self.verify_action)
        # 9.9: Fallback
        t(ToolDefinition("gui.fallback_inspect", "Application-independent fallback: inspect window + a11y + screenshot + OCR + templates", {"type": "object", "properties": {"app_name": {"type": "string"}}}, "read"), self.fallback_inspect)

    def capabilities(self, args: Dict[str, Any]) -> ToolResult:
        return self._ok(self._service().capabilities())

    def screenshot(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().capture_screenshot(
            path=args.get("path"),
            monitor=args.get("monitor"),
            region=args.get("region"),
        )
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "screenshot failed"))

    def ocr(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().ocr(
            image_path=args["image_path"],
            lang=args.get("lang", "eng"),
            region=args.get("region"),
        )
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "OCR failed"))

    def register_template(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().register_template(
            name=args["name"],
            image_path=args["image_path"],
            version=int(args.get("version", 1)),
        )
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "template registration failed"))

    def match_template(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().match_template(
            screenshot_path=args["screenshot_path"],
            template_name=args["template_name"],
            version=int(args.get("version", 1)),
            threshold=float(args.get("threshold", 0.8)),
            region=args.get("region"),
        )
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "template matching failed"))

    def classify_elements(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().classify_elements(args["image_path"])
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "classification failed"))

    def accessibility_tree(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().accessibility_tree(args.get("app_name"))
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "accessibility failed"))

    def recognize_interface(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().recognize_interface(
            screenshot_path=args.get("screenshot_path"),
            app_name=args.get("app_name"),
        )
        return self._ok(result)

    def mouse_move(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().mouse_move(int(args["x"]), int(args["y"]))
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "mouse move failed"))

    def mouse_click(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().mouse_click(int(args["x"]), int(args["y"]), args.get("button", "left"))
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "mouse click failed"))

    def keyboard_input(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().keyboard_input(args["text"])
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "keyboard input failed"))

    def keyboard_shortcut(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().keyboard_shortcut(args["keys"])
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "shortcut failed"))

    def scroll(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().scroll(args.get("direction", "down"), int(args.get("amount", 3)))
        return self._ok(result) if result.get("ok") else self._err(result.get("error", "scroll failed"))

    def verify_action(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().verify_action(
            screenshot_path=args["screenshot_path"],
            expected_text=args.get("expected_text"),
            template_name=args.get("template_name"),
            template_version=int(args.get("template_version", 1)),
        )
        return self._ok(result)

    def fallback_inspect(self, args: Dict[str, Any]) -> ToolResult:
        result = self._service().fallback_inspect(args.get("app_name"))
        return self._ok(result)