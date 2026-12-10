from __future__ import annotations
import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List
from urllib.parse import quote as _url_quote
from ..common import _ok, _err
from ..browser.actions import _web_navigate

TODO_DIR = os.path.join(os.path.expanduser("~"), ".local", "share", "aura")

TODO_PATH = os.path.join(TODO_DIR, "todos.json")

def _get_current_time(a: Dict[str, Any]) -> Dict[str, Any]:
    """Return the current local system date/time, timezone, and UTC.

    No arguments required. Reads the machine's own clock so Aura can answer
    "what time is it?" without needing an API key or internet access.
    """
    from datetime import datetime, timezone

    now_local = datetime.now().astimezone()
    now_utc = datetime.now(timezone.utc)
    return _ok(
        local=now_local.strftime("%Y-%m-%d %H:%M:%S"),
        local_iso=now_local.isoformat(),
        timezone=now_local.tzname() or "local",
        utc_offset=now_local.strftime("%z") or "0000",
        utc=now_utc.strftime("%Y-%m-%d %H:%M:%S"),
        utc_iso=now_utc.isoformat(),
    )

def _map_open(a: Dict[str, Any]) -> Dict[str, Any]:
    """Open a map in a new tab in the connected Chrome session."""
    from urllib.parse import quote as _url_quote

    query = a.get("query") or a.get("location") or a.get("address", "")
    if not query:
        return _err("map_open: provide 'query' (place or address)")
    url = "https://www.openstreetmap.org/search?query=" + _url_quote(query)
    result = _web_navigate({"url": url})
    if not result.get("ok"):
        return result
    return _ok(opened=result["url"], title=result["title"], query=query)

def _load_todos() -> List[Dict[str, Any]]:
    if os.path.exists(TODO_PATH):
        try:
            with open(TODO_PATH) as f:
                return json.load(f)
        except Exception:
            return []
    return []

def _save_todos(todos: List[Dict[str, Any]]) -> None:
    os.makedirs(TODO_DIR, exist_ok=True)
    with open(TODO_PATH, "w") as f:
        json.dump(todos, f, indent=2)

def _todo_add(a: Dict[str, Any]) -> Dict[str, Any]:
    text = a.get("text") or a.get("task") or ""
    if not text:
        return _err("todo_add: provide 'text'")
    todos = _load_todos()
    todo = {
        "id": str(uuid.uuid4()),
        "text": text,
        "done": False,
        "created": datetime.now(timezone.utc).isoformat(),
    }
    todos.append(todo)
    _save_todos(todos)
    return _ok(todo=todo)

def _todo_list(a: Dict[str, Any]) -> Dict[str, Any]:
    todos = _load_todos()
    return _ok(todos=todos, count=len(todos))

def _todo_complete(a: Dict[str, Any]) -> Dict[str, Any]:
    tid = a.get("id") or a.get("todo_id")
    todos = _load_todos()
    for t in todos:
        if t.get("id") == tid:
            t["done"] = True
            _save_todos(todos)
            return _ok(todo=t)
    return _err("todo_complete: task not found")

def _todo_delete(a: Dict[str, Any]) -> Dict[str, Any]:
    tid = a.get("id") or a.get("todo_id")
    todos = _load_todos()
    new = [t for t in todos if t.get("id") != tid]
    if len(new) == len(todos):
        return _err("todo_delete: task not found")
    _save_todos(new)
    return _ok(deleted=tid)
