#!/usr/bin/env python3
"""NEXUS AI installer: system requirements, dependencies, directories, DB, settings, start."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple


def check_system_requirements() -> Tuple[bool, List[str]]:
    """Check system requirements."""
    errors = []

    # Python version
    if sys.version_info < (3, 10):
        errors.append(f"Python 3.10+ required, found {sys.version}")

    # Required commands
    required_commands = ["git", "python3"]
    for cmd in required_commands:
        if not shutil.which(cmd):
            errors.append(f"Required command not found: {cmd}")

    # Disk space check (need at least 500MB)
    data_dir = Path(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))) / "nexus-ai"
    try:
        stat = os.statvfs(str(data_dir.parent) if data_dir.parent.exists() else os.path.expanduser("~"))
        free_mb = (stat.f_bavail * stat.f_frsize) / (1024 * 1024)
        if free_mb < 500:
            errors.append(f"Insufficient disk space: {free_mb:.0f}MB available, 500MB required")
    except Exception:
        pass

    return len(errors) == 0, errors


def install_dependencies() -> Tuple[bool, List[str]]:
    """Install Python dependencies."""
    messages = []
    venv_path = Path(__file__).parent.parent / ".venv"

    if not venv_path.exists():
        messages.append("Creating virtual environment...")
        result = subprocess.run([sys.executable, "-m", "venv", str(venv_path)], capture_output=True, text=True)
        if result.returncode != 0:
            return False, [f"Failed to create venv: {result.stderr}"]

    pip = str(venv_path / "bin" / "pip")
    if not os.path.exists(pip):
        pip = str(venv_path / "Scripts" / "pip.exe")  # Windows

    requirements = Path(__file__).parent.parent / "backend" / "requirements.txt"
    if requirements.exists():
        messages.append("Installing Python dependencies...")
        result = subprocess.run([pip, "install", "-r", str(requirements), "--quiet"], capture_output=True, text=True)
        if result.returncode != 0:
            return False, [f"Failed to install dependencies: {result.stderr}"]

    return True, messages


def create_directories() -> Tuple[bool, List[str]]:
    """Create application directories."""
    messages = []
    data_dir = Path(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))) / "nexus-ai"
    config_dir = Path(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))) / "nexus-ai"

    dirs = [
        data_dir,
        data_dir / "logs",
        data_dir / "screenshots",
        data_dir / "gui_templates",
        data_dir / "workspaces",
        data_dir / "companion",
        config_dir,
    ]

    for d in dirs:
        try:
            d.mkdir(parents=True, exist_ok=True)
            messages.append(f"Created: {d}")
        except Exception as e:
            return False, [f"Failed to create {d}: {e}"]

    return True, messages


def configure_database() -> Tuple[bool, List[str]]:
    """Initialize the database."""
    messages = []
    backend_dir = Path(__file__).parent.parent / "backend"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(backend_dir)

    try:
        result = subprocess.run(
            [sys.executable, "-c", "from app.database.session import init_db; init_db(); print('DB initialized')"],
            capture_output=True, text=True, env=env, cwd=str(backend_dir),
        )
        if result.returncode != 0:
            return False, [f"Database init failed: {result.stderr}"]
        messages.append(result.stdout.strip())
    except Exception as e:
        return False, [f"Database init error: {e}"]

    return True, messages


def initialize_settings() -> Tuple[bool, List[str]]:
    """Initialize application settings."""
    messages = []
    backend_dir = Path(__file__).parent.parent / "backend"
    env = os.environ.copy()
    env["PYTHONPATH"] = str(backend_dir)

    try:
        result = subprocess.run(
            [sys.executable, "-c", "from app.production import load_production_config; import json; print(json.dumps(load_production_config()))"],
            capture_output=True, text=True, env=env, cwd=str(backend_dir),
        )
        if result.returncode == 0:
            messages.append("Production settings initialized")
        else:
            messages.append(f"Settings warning: {result.stderr}")
    except Exception as e:
        messages.append(f"Settings warning: {e}")

    return True, messages


def create_initial_workspace() -> Tuple[bool, List[str]]:
    """Create the initial workspace."""
    messages = []
    data_dir = Path(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))) / "nexus-ai"
    workspace_dir = data_dir / "workspaces" / "default"

    try:
        workspace_dir.mkdir(parents=True, exist_ok=True)
        readme = workspace_dir / "README.md"
        if not readme.exists():
            readme.write_text("# NEXUS AI Default Workspace\n\nThis is your default workspace. Add your projects here.\n")
        messages.append(f"Created workspace: {workspace_dir}")
    except Exception as e:
        return False, [f"Workspace creation failed: {e}"]

    return True, messages


def create_desktop_entry() -> Tuple[bool, List[str]]:
    """Create a desktop entry for the application."""
    messages = []
    desktop_dir = Path(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))) / "applications"
    desktop_file = desktop_dir / "nexus-ai.desktop"
    project_root = Path(__file__).parent.parent
    release_app = project_root / "desktop" / "src-tauri" / "target" / "release" / "nexus-ai"
    debug_app = project_root / "desktop" / "src-tauri" / "target" / "debug" / "nexus-ai"
    app_executable = release_app if release_app.exists() else debug_app

    entry = f"""[Desktop Entry]
Name=NEXUS AI
Comment=Personal AI assistant and automation platform
Exec={app_executable}
Icon={Path(__file__).parent.parent}/desktop/src-tauri/icons/icon.png
Terminal=false
Type=Application
Categories=Utility;Development;
StartupWMClass=NEXUS AI
"""

    try:
        desktop_dir.mkdir(parents=True, exist_ok=True)
        desktop_file.write_text(entry)
        os.chmod(desktop_file, 0o755)
        messages.append(f"Created desktop entry: {desktop_file}")
    except Exception as e:
        messages.append(f"Desktop entry warning: {e}")

    return True, messages


def run_installer() -> int:
    """Run the full installation process."""
    print("=" * 50)
    print("NEXUS AI Installer")
    print("=" * 50)

    steps = [
        ("Checking system requirements", check_system_requirements),
        ("Installing dependencies", install_dependencies),
        ("Creating directories", create_directories),
        ("Configuring database", configure_database),
        ("Initializing settings", initialize_settings),
        ("Creating initial workspace", create_initial_workspace),
        ("Creating desktop entry", create_desktop_entry),
    ]

    all_ok = True
    for name, func in steps:
        print(f"\n[{name}]")
        ok, messages = func()
        for msg in messages:
            print(f"  {msg}")
        if not ok:
            print(f"  FAILED: {name}")
            all_ok = False
            break

    print("\n" + "=" * 50)
    if all_ok:
        print("Installation complete!")
        print("Run 'python backend/run_backend.py' to start NEXUS AI.")
    else:
        print("Installation failed. Please check the errors above.")
    print("=" * 50)

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(run_installer())