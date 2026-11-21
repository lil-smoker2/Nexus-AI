"""Phase 11 coding agent tests: workspace management, code context, project awareness."""

import os
import tempfile

import pytest

from app.mcp.base import McpServerConfig
from app.mcp.servers.coding import CodingAgentMcpServer


@pytest.fixture(scope="module")
def coding_server():
    server = CodingAgentMcpServer(McpServerConfig(id="test-coding", name="coding"))
    server.initialize()
    yield server
    server.close()


@pytest.fixture
def temp_workspace():
    """Create a temporary workspace with sample files."""
    with tempfile.TemporaryDirectory() as tmpdir:
        # Python file
        with open(os.path.join(tmpdir, "main.py"), "w") as f:
            f.write("class Greeter:\n    def greet(self, name):\n        return f'Hello {name}'\n\ndef main():\n    print(Greeter().greet('world'))\n")
        # JS file
        with open(os.path.join(tmpdir, "app.js"), "w") as f:
            f.write("function greet(name) {\n  return 'Hello ' + name;\n}\n\nclass App {\n  constructor() {}\n}\n")
        # Config
        with open(os.path.join(tmpdir, "package.json"), "w") as f:
            f.write('{"name": "test", "version": "1.0.0"}\n')
        # README
        with open(os.path.join(tmpdir, "README.md"), "w") as f:
            f.write("# Test Project\n\nA test workspace.\n")
        yield tmpdir


def test_workspace_create_and_list(coding_server):
    with tempfile.TemporaryDirectory() as tmpdir:
        res = coding_server.call_tool("coding.workspace_create", {"path": tmpdir, "name": "test_ws"})
        assert res.success, res.error
        assert res.content["id"] == "test_ws"

        listing = coding_server.call_tool("coding.workspace_list", {})
        assert res.success
        assert any(w["id"] == "test_ws" for w in listing.content)


def test_workspace_scan(coding_server, temp_workspace):
    coding_server.call_tool("coding.workspace_register", {"path": temp_workspace, "name": "scan_test"})
    res = coding_server.call_tool("coding.workspace_scan", {"workspace_id": "scan_test"})
    assert res.success, res.error
    assert res.content["file_count"] >= 4
    assert "Python" in res.content["languages"]
    assert "JavaScript" in res.content["languages"]
    assert "npm" in res.content["dependencies"]


def test_get_file(coding_server, temp_workspace):
    coding_server.call_tool("coding.workspace_register", {"path": temp_workspace, "name": "file_test"})
    res = coding_server.call_tool("coding.get_file", {"workspace_id": "file_test", "path": "main.py"})
    assert res.success, res.error
    assert "class Greeter" in res.content["content"]
    assert res.content["total_lines"] >= 5


def test_search_symbols(coding_server, temp_workspace):
    coding_server.call_tool("coding.workspace_register", {"path": temp_workspace, "name": "sym_test"})
    res = coding_server.call_tool("coding.search_symbols", {"workspace_id": "sym_test", "query": "greet"})
    assert res.success, res.error
    names = [s["name"] for s in res.content]
    assert "greet" in names


def test_search_code(coding_server, temp_workspace):
    coding_server.call_tool("coding.workspace_register", {"path": temp_workspace, "name": "code_test"})
    res = coding_server.call_tool("coding.search_code", {"workspace_id": "code_test", "query": "Hello"})
    assert res.success, res.error
    assert len(res.content) >= 2  # In both main.py and app.js


def test_relevant_files(coding_server, temp_workspace):
    coding_server.call_tool("coding.workspace_register", {"path": temp_workspace, "name": "rel_test"})
    res = coding_server.call_tool("coding.relevant_files", {"workspace_id": "rel_test", "query": "greet Hello"})
    assert res.success, res.error
    assert len(res.content) >= 1


def test_track_changes(coding_server, temp_workspace):
    coding_server.call_tool("coding.workspace_register", {"path": temp_workspace, "name": "track_test"})
    coding_server.call_tool("coding.workspace_scan", {"workspace_id": "track_test"})
    res = coding_server.call_tool("coding.track_changes", {"workspace_id": "track_test"})
    assert res.success, res.error
    assert "changed" in res.content
    assert "new" in res.content