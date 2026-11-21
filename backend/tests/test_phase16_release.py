"""Phase 16 release tests: production config, update system, installer components."""

import json
import os
import tempfile
from pathlib import Path

import pytest

from app.mcp.base import McpServerConfig
from app.mcp.servers.release import ReleaseMcpServer


@pytest.fixture(scope="module")
def release_server():
    server = ReleaseMcpServer(McpServerConfig(id="test-release", name="release"))
    server.initialize()
    yield server
    server.close()


def test_production_info(release_server):
    res = release_server.call_tool("release.production_info", {})
    assert res.success, res.error
    assert "version" in res.content
    assert "database_file" in res.content
    assert "config_file" in res.content


def test_version(release_server):
    res = release_server.call_tool("release.version", {})
    assert res.success, res.error
    assert "version" in res.content


def test_check_update(release_server):
    res = release_server.call_tool("release.check_update", {})
    assert res.success, res.error
    assert "current_version" in res.content
    assert "update_available" in res.content


def test_create_and_list_backups(release_server):
    # Create a backup
    res = release_server.call_tool("release.create_backup", {"label": "test"})
    assert res.success, res.error
    assert "backup" in res.content

    # List backups
    listing = release_server.call_tool("release.list_backups", {})
    assert listing.success, listing.error
    assert isinstance(listing.content, list)


def test_verify_update_nonexistent(release_server):
    res = release_server.call_tool("release.verify_update", {"update_path": "/nonexistent/path"})
    assert res.success is False


def test_setup_logging(release_server):
    res = release_server.call_tool("release.setup_logging", {"level": "DEBUG"})
    assert res.success, res.error
    assert res.content["level"] == "DEBUG"


def test_system_requirements():
    """Test the installer's system requirement checker."""
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))
    from install import check_system_requirements

    ok, errors = check_system_requirements()
    # Should pass on this system (has Python 3.10+, git)
    assert ok or len(errors) == 0


def test_create_directories():
    """Test the installer's directory creation."""
    import sys
    sys.path.insert(0, str(Path(__file__).parent.parent.parent / "scripts"))
    from install import create_directories

    ok, messages = create_directories()
    assert ok, messages
    assert len(messages) > 0