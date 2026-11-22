"""Production configuration for NEXUS AI.

Handles production backend settings, logging, credentials, and database.
"""

from __future__ import annotations

import json
import logging
import os
import secrets
from pathlib import Path
from typing import Any, Dict, Optional


def _app_data_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))) / "nexus-ai"


def _app_config_dir() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))) / "nexus-ai"


PRODUCTION_CONFIG_FILE = _app_config_dir() / "production.json"
PRODUCTION_DB_FILE = _app_data_dir() / "nexus.db"
PRODUCTION_LOG_DIR = _app_data_dir() / "logs"


def setup_logging(level: str = "INFO") -> logging.Logger:
    """Configure production logging."""
    PRODUCTION_LOG_DIR.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("nexus-ai")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    # File handler with rotation
    from logging.handlers import RotatingFileHandler
    fh = RotatingFileHandler(
        PRODUCTION_LOG_DIR / "nexus-ai.log",
        maxBytes=10 * 1024 * 1024,  # 10MB
        backupCount=5,
    )
    fh.setLevel(logging.DEBUG)
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    fh.setFormatter(formatter)
    logger.addHandler(fh)

    # Console handler
    ch = logging.StreamHandler()
    ch.setLevel(getattr(logging, level.upper(), logging.INFO))
    ch.setFormatter(formatter)
    logger.addHandler(ch)

    return logger


def load_production_config() -> Dict[str, Any]:
    """Load or create production configuration."""
    defaults = {
        "version": "0.1.0",
        "database_url": f"sqlite:///{PRODUCTION_DB_FILE}",
        "secret_key": secrets.token_hex(32),
        "log_level": "INFO",
        "host": "127.0.0.1",
        "port": 8767,
        "cors_origins": [
            "http://localhost:5173",
            "tauri://localhost",
            "http://tauri.localhost",
            "https://tauri.localhost",
        ],
        "model_provider": "auto",
        "max_model_tokens": 4096,
        "temperature": 0.7,
    }

    if PRODUCTION_CONFIG_FILE.exists():
        try:
            saved = json.loads(PRODUCTION_CONFIG_FILE.read_text())
            defaults.update(saved)
        except Exception:
            pass
    else:
        PRODUCTION_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        PRODUCTION_CONFIG_FILE.write_text(json.dumps(defaults, indent=2))
        # Secure the file
        try:
            os.chmod(PRODUCTION_CONFIG_FILE, 0o600)
        except Exception:
            pass

    return defaults


def init_production_database() -> bool:
    """Initialize the production database."""
    try:
        PRODUCTION_DB_FILE.parent.mkdir(parents=True, exist_ok=True)
        # The actual DB init happens in app.database.session
        from app.database.session import init_db
        init_db()
        return True
    except Exception:
        return False


def get_production_info() -> Dict[str, Any]:
    """Get production environment info."""
    config = load_production_config()
    return {
        "version": config.get("version", "0.1.0"),
        "config_file": str(PRODUCTION_CONFIG_FILE),
        "database_file": str(PRODUCTION_DB_FILE),
        "log_dir": str(PRODUCTION_LOG_DIR),
        "database_exists": PRODUCTION_DB_FILE.exists(),
        "config_exists": PRODUCTION_CONFIG_FILE.exists(),
    }


production_config = load_production_config()