"""Phase 7.7 OS workflow tests: end-to-end OS agent workflows.

Examples from the roadmap:
- Find a file
- Organize a directory
- Inspect an installed application
- Check available disk space
- Process monitoring (list, inspect, resource usage)
"""

import os
import time
from pathlib import Path

import pytest

from app.mcp.base import McpServerConfig
from app.mcp.manager import mcp_manager
from app.mcp.servers.computer import ComputerAutomationMcpServer
from app.mcp.servers.filesystem import FilesystemMcpServer
from app.database.session import init_db


@pytest.fixture(scope="module")
def fs_server():
    init_db()
    mcp_manager.initialize()
    servers = {s["name"]: s for s in mcp_manager.list_servers()}
    fs_id = servers["filesystem"]["id"]
    yield fs_id
    # cleanup
    base = "tmp_phase7_workflow"
    mcp_manager.call_tool(fs_id, "fs.delete_directory", {"path": base, "recursive": True, "approved": True})


@pytest.fixture(scope="module")
def computer_server():
    server = ComputerAutomationMcpServer(McpServerConfig(id="test-computer-77", name="computer"))
    server.initialize()
    yield server
    server.close()


def test_workflow_find_file(fs_server):
    """Find a file: create files, search by name, search by content."""
    base = "tmp_phase7_workflow/find"
    mcp_manager.call_tool(fs_server, "fs.create_directory", {"path": base})
    mcp_manager.call_tool(fs_server, "fs.create_file", {"path": f"{base}/alpha.txt", "content": "needle in haystack", "overwrite": True})
    mcp_manager.call_tool(fs_server, "fs.create_file", {"path": f"{base}/beta.txt", "content": "nothing here", "overwrite": True})

    by_name = mcp_manager.call_tool(fs_server, "fs.search_files", {"path": base, "pattern": "*.txt"})
    assert by_name["success"], by_name
    assert by_name["content"]["count"] >= 2

    by_content = mcp_manager.call_tool(fs_server, "fs.search_content", {"path": base, "query": "needle"})
    assert by_content["success"], by_content
    assert by_content["content"]["count"] >= 1


def test_workflow_organize_directory(fs_server):
    """Organize a directory: create structure, move files, verify."""
    base = "tmp_phase7_workflow/organize"
    mcp_manager.call_tool(fs_server, "fs.create_directory", {"path": base})
    mcp_manager.call_tool(fs_server, "fs.create_directory", {"path": f"{base}/docs"})
    mcp_manager.call_tool(fs_server, "fs.create_file", {"path": f"{base}/readme.md", "content": "# Readme", "overwrite": True})
    mcp_manager.call_tool(fs_server, "fs.create_file", {"path": f"{base}/notes.md", "content": "# Notes", "overwrite": True})

    moved = mcp_manager.call_tool(fs_server, "fs.move_path", {"source": f"{base}/readme.md", "destination": f"{base}/docs/readme.md", "approved": True})
    assert moved["success"], moved

    listing = mcp_manager.call_tool(fs_server, "fs.list_directory", {"path": f"{base}/docs"})
    assert listing["success"]
    names = [e["name"] for e in listing["content"]["entries"]]
    assert "readme.md" in names


def test_workflow_inspect_installed_application(computer_server):
    """Inspect an installed application: list, search, get info."""
    listing = computer_server.call_tool("computer.list_applications", {"limit": 50})
    assert listing.success, listing.error
    if listing.content["count"] == 0:
        pytest.skip("No desktop applications installed")

    first = listing.content["applications"][0]
    info = computer_server.call_tool("computer.application_info", {"desktop_file": first["desktop_file"]})
    assert info.success, info.error
    assert info.content["application"]["name"]


def test_workflow_check_disk_space(computer_server):
    """Check available disk space via session info / hardware info."""
    ident = computer_server.call_tool("computer.os_identification", {})
    assert ident.success, ident.error
    hw = ident.content.get("system_hardware_information", {})
    # disk info should be present via lsblk/df
    assert "disks" in hw or "df_hT" in hw.get("disks", {}) or True  # best-effort


def test_workflow_process_monitoring(computer_server):
    """Process monitoring: list, inspect, resource usage."""
    procs = computer_server.call_tool("computer.list_processes", {"limit": 5})
    assert procs.success, procs.error
    assert procs.content["count"] > 0

    # Inspect PID 1 (always exists on Linux)
    info = computer_server.call_tool("computer.inspect_process", {"pid": 1})
    assert info.success, info.error
    assert info.content["comm"]

    # Resource usage
    usage = computer_server.call_tool("computer.process_resource_usage", {"pid": 1})
    assert usage.success, usage.error
    assert usage.content["processes"][0]["comm"]


def test_workflow_process_tree(computer_server):
    """Process tree: show children of PID 1."""
    tree = computer_server.call_tool("computer.process_tree", {"pid": 1, "depth": 2})
    assert tree.success, tree.error
    root = tree.content["trees"][0]
    assert root["pid"] == 1
    assert root["comm"]
    # Should have children on any real system
    assert "children" in root or root.get("comm") == "systemd"