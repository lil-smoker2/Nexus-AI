from __future__ import annotations
import os
from typing import Any, Dict, List, Optional
from ..common import _ok, _err

_ATSPI_DESKTOP = None

def _atspi():
    """Initialise and return the Atspi GI module (lazy)."""
    import sys

    for p in ("/usr/lib/python3.14/site-packages", "/usr/lib/python3/dist-packages"):
        if p not in sys.path and os.path.isdir(p):
            sys.path.append(p)
    import gi

    gi.require_version("Atspi", "2.0")
    from gi.repository import Atspi

    Atspi.init()
    return Atspi

def _desktop():
    global _ATSPI_DESKTOP
    if _ATSPI_DESKTOP is None:
        _ATSPI_DESKTOP = _atspi().get_desktop(0)
    return _ATSPI_DESKTOP

def _children(node) -> List[Any]:
    out: List[Any] = []
    try:
        for i in range(node.get_child_count()):
            c = node.get_child_at_index(i)
            if c is not None:
                out.append(c)
    except Exception:
        pass
    return out

def _walk(node):
    yield node
    for child in _children(node):
        yield from _walk(child)

def _name(el) -> str:
    try:
        return el.get_name() or ""
    except Exception:
        return ""

def _role(el) -> str:
    try:
        return el.get_role_name() or ""
    except Exception:
        return ""

def _find_element(app_name: Optional[str], name: Optional[str], role: Optional[str]):
    for app in _children(_desktop()):
        if app_name and app_name.lower() not in _name(app).lower():
            continue
        for w in _children(app):
            for el in _walk(w):
                if name and _name(el) == name:
                    return el
                if role and _role(el) == role:
                    return el
    return None

def _ui_list_windows() -> Dict[str, Any]:
    out: List[Dict[str, Any]] = []
    for app in _children(_desktop()):
        for w in _children(app):
            out.append({"app": _name(app), "window": _name(w), "role": _role(w)})
    return _ok(windows=out)

def _ui_click(a: Dict[str, Any]) -> Dict[str, Any]:
    el = _find_element(a.get("app"), a.get("name"), a.get("role"))
    if el is not None:
        try:
            # Atspi.Action: click is action index 0 on most widgets.
            el.do_action(0)
            return _ok(clicked={"name": a.get("name"), "role": a.get("role")})
        except Exception as e:
            return _err(f"click failed: {e}")
    if "x" in a and "y" in a:
        try:
            import pyautogui

            pyautogui.click(int(a["x"]), int(a["y"]))
            return _ok(clicked={"x": a["x"], "y": a["y"]}, via="screen")
        except Exception as e:
            return _err(f"screen click unavailable: {e}")
    return _err("click: element not found (give name/role, or x/y)")

def _ui_type(a: Dict[str, Any]) -> Dict[str, Any]:
    text = a.get("text", "")
    el = _find_element(a.get("app"), a.get("name"), a.get("role"))
    if el is not None:
        try:
            # Atspi.EditableText interface (proxied onto the Accessible).
            el.insert_text(0, text)
            return _ok(typed=len(text), via="atspi")
        except Exception:
            pass
    try:
        import pyautogui

        pyautogui.typewrite(text, interval=0.02)
        return _ok(typed=len(text), via="screen")
    except Exception:
        pass
    return _err("type: no editable element and screen automation unavailable")

def _ui_press(a: Dict[str, Any]) -> Dict[str, Any]:
    keys = a.get("keys") or a.get("key")
    if not keys:
        return _err("press: 'keys' required")
    try:
        import pyautogui

        if isinstance(keys, list):
            pyautogui.hotkey(*keys)
        else:
            pyautogui.press(keys)
        return _ok(pressed=keys, via="screen")
    except Exception as e:
        return _err(f"press unavailable: {e}")

def _ui_read(a: Dict[str, Any]) -> Dict[str, Any]:
    el = _find_element(a.get("app"), a.get("name"), a.get("role"))
    if el is None:
        return _err("read: element not found")
    try:
        # Atspi.Text interface: get_text(start, end); -1 = end of string.
        return _ok(text=el.get_text(0, -1))
    except Exception:
        nm, rl = _name(el), _role(el)
        if nm or rl:
            return _ok(name=nm, role=rl)
        return _err("read failed: element exposes no text")
