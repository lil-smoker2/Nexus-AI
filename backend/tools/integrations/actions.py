"""Adapters for existing Aura services exposed as tools."""
from __future__ import annotations
import importlib
from typing import Any, Dict

def _service(name: str):
    if __package__ and __package__.startswith("backend."):
        return importlib.import_module("backend.tools." + name + ".actions")
    return importlib.import_module("tools." + name + ".actions")

def calendar(a: Dict[str, Any]) -> Dict[str, Any]:
    return _service("calendar").run(a)

def voice_tts(a: Dict[str, Any]) -> Dict[str, Any]:
    return _service("voice").tts(a.get("text", ""))

def voice_stt(a: Dict[str, Any]) -> Dict[str, Any]:
    return _service("voice").stt(duration=int(a.get("duration") or 5))

def lab(a: Dict[str, Any]) -> Dict[str, Any]:
    return _service("simulation").dispatch(a)

def task(a: Dict[str, Any]) -> Dict[str, Any]:
    return _service("tasks").run(a)
