"""Dispatch model actions to the capability-specific tool packages."""
from __future__ import annotations

import importlib
from typing import Any, Dict

from .common import _err

_FILESYSTEM_ACTIONS = {
    "read_file": "_read_file",
    "read": "_read_file",
    "write_file": "_write_file",
    "write": "_write_file",
    "list_dir": "_list_dir",
    "ls": "_list_dir",
    "list": "_list_dir",
    "search": "_search",
    "find_files": "_search",
    "move": "_move",
    "rename": "_move",
    "image_read": "_image_read",
    "read_image": "_image_read",
    "image_info": "_image_read",
    "pdf_read": "_pdf_read",
    "read_pdf": "_pdf_read",
}
_COMMAND_ACTIONS = {
    "open": "_open",
    "launch": "_open",
    "run_python": "_run_python",
    "python": "_run_python",
    "exec": "_run_python",
}
_DESKTOP_ACTIONS = {
    "list_windows": "_ui_list_windows",
    "windows": "_ui_list_windows",
    "click": "_ui_click",
    "type": "_ui_type",
    "type_text": "_ui_type",
    "press": "_ui_press",
    "read_element": "_ui_read",
    "read_ui": "_ui_read",
}
_BROWSER_ACTIONS = {
    "web_search": "_web_search",
    "search_web": "_web_search",
    "web_navigate": "_web_navigate",
    "web_open": "_web_navigate",
    "web_buttons": "_web_buttons",
    "web_list": "_web_buttons",
    "web_click": "_web_click",
    "web_type": "_web_type",
    "web_text": "_web_text",
    "web_read": "_web_text",
}
_EMAIL_ACTIONS = {
    "email_send": "_email_send",
    "send_email": "_email_send",
    "email_list": "_email_list",
    "list_email": "_email_list",
    "email_read": "_email_read",
    "open_email": "_email_read",
}
_PRODUCTIVITY_ACTIONS = {
    "todo_add": "_todo_add",
    "add_todo": "_todo_add",
    "create_todo": "_todo_add",
    "todo_list": "_todo_list",
    "list_todos": "_todo_list",
    "todo_complete": "_todo_complete",
    "complete_todo": "_todo_complete",
    "todo_delete": "_todo_delete",
    "delete_todo": "_todo_delete",
}
_SHELL_ACTIONS = {
    "hack_list": "_hack_list",
    "list_hack_scripts": "_hack_list",
    "hack_request_permission": "_hack_request_permission",
    "request_permission": "_hack_request_permission",
    "hack_approve": "_hack_approve",
    "approve_permission": "_hack_approve",
    "hack_check_permission": "_hack_check_permission",
    "check_permission": "_hack_check_permission",
}
_TIME_ACTIONS = {"get_current_time", "time", "current_time", "what_time"}
_MAP_ACTIONS = {"map_open", "map", "open_map"}
_CICARD_ACTIONS = {
    "cicard_health": "_cicard_health",
    "pcb_design": "_pcb_design",
    "electronic_system": "_electronic_system",
    "building_model": "_building_model",
    "compound_model": "_compound_model",
    "cicard_components": "_cicard_components",
    "cicard_arch_components": "_cicard_arch_components",
    "cicard_studio": "_cicard_studio",
}
_VIDEO_ACTIONS = {
    "video_templates": "_video_templates",
    "video_template": "_video_template",
}


def _call(group: str, action: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    module = importlib.import_module(f".{group}.actions", package=__package__)
    handler = getattr(module, action)
    return handler(arguments)


def run_action(a: Dict[str, Any]) -> Dict[str, Any]:
    kind = (a.get("action") or "").lower()
    try:
        for group, actions in (
            ("filesystem", _FILESYSTEM_ACTIONS),
            ("commands", _COMMAND_ACTIONS),
            ("desktop", _DESKTOP_ACTIONS),
            ("browser", _BROWSER_ACTIONS),
            ("email", _EMAIL_ACTIONS),
            ("productivity", _PRODUCTIVITY_ACTIONS),
            ("shell", _SHELL_ACTIONS),
            ("cicard", _CICARD_ACTIONS),
            ("video", _VIDEO_ACTIONS),
        ):
            handler = actions.get(kind)
            if handler:
                return _call(group, handler, a)

        if kind == "web_close":
            from .browser.actions import _web_close

            return _web_close()
        if kind in _TIME_ACTIONS:
            return _call("productivity", "_get_current_time", a)
        if kind in _MAP_ACTIONS:
            return _call("productivity", "_map_open", a)
        if kind in ("calendar_list", "calendar_add", "calendar_delete"):
            return _call("integrations", "calendar", a)
        if kind in ("voice_tts", "speak", "tts"):
            return _call("integrations", "voice_tts", a)
        if kind in ("voice_stt", "listen", "stt"):
            return _call("integrations", "voice_stt", a)
        if kind in ("lab_run", "simulate", "montecarlo"):
            return _call("integrations", "lab", a)
        if kind.startswith("task_") or kind in {
            "add_task", "create_task", "list_tasks", "complete_task", "mark_done",
            "fail_task", "mark_failed", "delete_task", "remove_task", "plan_tasks",
            "create_plan", "list_goals",
        }:
            return _call("integrations", "task", a)
        return _err(f"unknown action: {kind}")
    except Exception as e:
        if kind.startswith("web_") or kind in {
            "email_list", "list_email", "email_read", "open_email",
            "email_send", "send_email",
        }:
            try:
                from selenium.common.exceptions import InvalidSessionIdException
            except ImportError:
                pass
            else:
                if isinstance(e, InvalidSessionIdException):
                    from .browser.actions import _discard_web_driver

                    _discard_web_driver()
                    return _err(
                        "Chrome disconnected and the stale browser session was cleared. "
                        "Retry the browser action; Aura will start or reconnect to Chrome. "
                        f"Details: {e}"
                    )
        return _err(str(e))
