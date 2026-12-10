"""Shared result helpers for tool actions."""
from typing import Any, Dict

def _ok(**kw: Any) -> Dict[str, Any]:
    return {"ok": True, **kw}

def _err(msg: str) -> Dict[str, Any]:
    return {"ok": False, "error": msg}
