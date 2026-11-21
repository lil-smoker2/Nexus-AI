"""Phase 9 GUI recognition tests: capabilities, graceful degradation, and tool registration."""

import pytest

from app.mcp.base import McpServerConfig
from app.mcp.servers.gui_recognition import GuiRecognitionMcpServer


@pytest.fixture(scope="module")
def gui_server():
    server = GuiRecognitionMcpServer(McpServerConfig(id="test-gui", name="gui"))
    server.initialize()
    yield server
    server.close()


def test_gui_capabilities(gui_server):
    res = gui_server.call_tool("gui.capabilities", {})
    assert res.success, res.error
    caps = res.content
    assert "screenshot" in caps
    assert "ocr" in caps
    assert "template_matching" in caps
    assert "accessibility" in caps
    assert "input_injection" in caps
    # Each capability should report supported true/false
    for key in ("screenshot", "ocr", "template_matching", "accessibility", "input_injection"):
        assert "supported" in caps[key], key


def test_gui_tools_registered(gui_server):
    tools = [t["name"] for t in gui_server.list_tools()]
    expected = {
        "gui.capabilities", "gui.screenshot", "gui.ocr",
        "gui.register_template", "gui.match_template",
        "gui.classify_elements", "gui.accessibility_tree",
        "gui.recognize_interface",
        "gui.mouse_move", "gui.mouse_click", "gui.keyboard_input",
        "gui.keyboard_shortcut", "gui.scroll",
        "gui.verify_action", "gui.fallback_inspect",
    }
    assert expected.issubset(set(tools)), f"Missing tools: {expected - set(tools)}"


def test_gui_screenshot_graceful_without_compositor(gui_server):
    """Screenshot should fail gracefully on GNOME Wayland without grim screencopy."""
    res = gui_server.call_tool("gui.screenshot", {})
    # Either succeeds (if compositor supports it) or fails gracefully
    assert res.success or res.error is not None
    if not res.success:
        assert res.error is not None


def test_gui_ocr_graceful_without_tesseract(gui_server):
    """OCR should fail gracefully when tesseract is not installed."""
    res = gui_server.call_tool("gui.ocr", {"image_path": "/nonexistent.png"})
    assert res.success is False


def test_gui_accessibility_graceful_without_gi(gui_server):
    """Accessibility should fail gracefully when gi/at-spi is not available."""
    res = gui_server.call_tool("gui.accessibility_tree", {})
    assert res.success is False or "applications" in res.content


def test_gui_mouse_move_graceful(gui_server):
    """Mouse move should report backend availability."""
    res = gui_server.call_tool("gui.mouse_move", {"x": 100, "y": 100})
    # Either succeeds or reports no backend
    assert res.success or res.error is not None


def test_gui_keyboard_input_graceful(gui_server):
    """Keyboard input should report backend availability."""
    res = gui_server.call_tool("gui.keyboard_input", {"text": "hello"})
    assert res.success or res.error is not None


def test_gui_fallback_inspect_structure(gui_server):
    """Fallback inspect should return a structured result even when backends are unavailable."""
    res = gui_server.call_tool("gui.fallback_inspect", {})
    assert res.success
    assert "timestamp" in res.content
    assert "accessibility" in res.content