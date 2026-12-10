"""Compatibility entry point for Aura's capability-grouped tool dispatcher."""
from __future__ import annotations
from typing import Any, Dict

if __package__:
    from .tools.dispatcher import run_action
else:
    from tools.dispatcher import run_action

__all__ = ["run_action"]
