"""Phase 10 tests: application adapter framework."""

from __future__ import annotations

import pytest

from app.adapters import AdapterSpec, BaseAdapter
from app.adapters.manager import AdapterManager
from app.mcp.base import McpServerConfig
from app.mcp.servers.adapters import AdaptersMcpServer


class DummyAdapter(BaseAdapter):
    def __init__(self):
        super().__init__(AdapterSpec(
            identifier="dummy",
            name="Dummy App",
            supported_versions=["1.0"],
            detection_rules={"permissions": {"require_approval_for": ["danger"]}},
            automation_capabilities=["test"],
            supported_actions=["ping", "danger"],
            verification_rules=["ok_true"],
        ))
        self.detected = True

    def detect(self) -> bool:
        return bool(self.detected)

    def get_version(self) -> str:
        return "1.2.3"

    def action_ping(self, value: str = "pong") -> dict:
        return {"ok": True, "value": value}

    def action_danger(self) -> dict:
        return {"ok": True, "danger": True}


def test_adapter_spec_and_base_capabilities():
    a = DummyAdapter()
    caps = a.capabilities()
    assert caps["identifier"] == "dummy"
    assert caps["detected"] is True
    assert caps["version"] == "1.2.3"
    assert "ping" in caps["supported_actions"]
    spec = a.spec.to_dict()
    assert spec["name"] == "Dummy App"
    assert spec["supported_versions"] == ["1.0"]


def test_adapter_execute_and_unknown_action():
    a = DummyAdapter()
    r = a.execute("ping", {"value": "hello"})
    assert r["ok"] is True
    assert r["value"] == "hello"
    r2 = a.execute("missing", {})
    assert r2["ok"] is False
    assert "not supported" in r2["error"].lower()


def test_manager_register_discover_health_execute():
    mgr = AdapterManager(load_builtins=False)
    mgr.register(DummyAdapter)
    adapters = mgr.list_adapters()
    assert any(x["identifier"] == "dummy" for x in adapters)
    det = mgr.detect_all()
    assert det["dummy"] is True
    health = mgr.health_check_all()["dummy"]
    assert health["healthy"] is True
    caps = mgr.capabilities("dummy")
    assert caps["ok"] is True
    assert caps["name"] == "Dummy App"
    # approval gating
    denied = mgr.execute("dummy", "danger", {})
    assert denied["ok"] is False
    assert denied.get("requires_approval") is True
    allowed = mgr.execute("dummy", "danger", {}, approved=True)
    assert allowed["ok"] is True


def test_manager_builtin_adapters_registered():
    mgr = AdapterManager(load_builtins=True)
    ids = {a["identifier"] for a in mgr.list_adapters()}
    # built-ins should be registered even if app not installed on host
    assert {"terminal", "gnome-files", "firefox", "libreoffice"}.issubset(ids)
    for ident in ["terminal", "gnome-files", "firefox", "libreoffice"]:
        caps = mgr.capabilities(ident)
        assert caps["ok"] is True
        assert "supported_actions" in caps


def test_adapters_mcp_server_tools():
    server = AdaptersMcpServer(McpServerConfig(id="test-adapters", name="adapters"))
    server.initialize()
    try:
        tools = {t["name"] for t in server.list_tools()}
        assert {"adapters.list", "adapters.detect", "adapters.capabilities", "adapters.health", "adapters.execute"}.issubset(tools)

        listing = server.call_tool("adapters.list", {})
        assert listing.success, listing.error
        assert listing.content["count"] >= 1

        det = server.call_tool("adapters.detect", {})
        assert det.success, det.error
        assert isinstance(det.content.get("detections"), dict)

        health = server.call_tool("adapters.health", {})
        assert health.success, health.error
        assert "health" in health.content

        # capabilities for known builtin
        caps = server.call_tool("adapters.capabilities", {"identifier": "terminal"})
        assert caps.success, caps.error
        assert caps.content["identifier"] == "terminal"

        # execute unknown adapter
        bad = server.call_tool("adapters.execute", {"identifier": "nope", "action": "x"})
        assert bad.success is False
    finally:
        server.close()


def test_terminal_adapter_safe_actions():
    mgr = AdapterManager(load_builtins=True)
    # execute through manager
    res = mgr.execute("terminal", "shell_info", {})
    assert res["ok"] is True
    assert "available" in res
    hist = mgr.execute("terminal", "history", {"limit": 5})
    assert hist["ok"] is True
    assert "history" in hist


def test_gnome_files_adapter_metadata_action(tmp_path):
    mgr = AdapterManager(load_builtins=True)
    f = tmp_path / "hello.txt"
    f.write_text("hi", encoding="utf-8")
    res = mgr.execute("gnome-files", "file_metadata", {"path": str(f)})
    assert res["ok"] is True
    assert res["is_file"] is True
    listing = mgr.execute("gnome-files", "list_directory", {"path": str(tmp_path)})
    assert listing["ok"] is True
    assert any(e["name"] == "hello.txt" for e in listing["entries"])
