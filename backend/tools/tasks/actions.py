"""Aura task execution — AI produces its own to-dos, runs them, tracks pass/fail.

Each task has a status: pending | done (green dot) | failed (red dot).
Tasks are grouped under a goal. They live in memory only: nothing is written to
disk, so a plan exists for the current backend process and then disappears. The
model can create, complete, and fail tasks through JSON actions.

Actions (dispatched from automation.run_action):
- task_add        {goal, text}                 -> create a pending task
- task_list       {goal?}                      -> list tasks (optionally by goal)
- task_complete   {task_id, result?}           -> mark done (green dot)
- task_fail       {task_id, error?}            -> mark failed (red dot)
- task_delete     {task_id}                    -> delete a task
- task_plan       {goal, steps, display_style}  -> AI creates a styled plan of tasks
- task_goals      {}                           -> list all goals with their tasks
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List

# Session-only store. Deliberately not backed by a file: tasks must not outlive
# the process, otherwise old plans resurface as if the assistant remembered them.
_TASKS: List[Dict[str, Any]] = []
TASK_DISPLAY_STYLES = (
    "cards", "minimal", "checklist", "numbered", "timeline", "kanban", "table",
    "pills", "progress", "terminal", "bento", "editorial", "outline", "bands",
    "icon", "glass", "stepper", "chips", "focus", "stripes", "compact", "magazine",
)


def _ok(**kw) -> Dict[str, Any]:
    return {"ok": True, **kw}


def _err(msg: str) -> Dict[str, Any]:
    return {"ok": False, "error": msg}


def _load() -> List[Dict[str, Any]]:
    """Return the live in-memory task list (never reads from disk)."""
    return _TASKS


def _dump(data: List[Dict[str, Any]]) -> None:
    """No-op. Callers mutate the list they got from _load() in place."""
    return None


def reset_tasks() -> Dict[str, Any]:
    """Clear tasks from the previous agent run."""
    cleared = len(_TASKS)
    _TASKS.clear()
    return _ok(cleared=cleared)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def add_task(a: Dict[str, Any]) -> Dict[str, Any]:
    # Accept "task" as an alias for "text" (the local model often sends that).
    text = ((a.get("text") or a.get("task") or a.get("title") or "") or "").strip()
    goal = (a.get("goal") or "").strip() or None
    if not text:
        return _err("task_add: 'text' required")
    tasks = _load()
    task = {
        "id": str(uuid.uuid4()),
        "goal": goal,
        "text": text,
        "status": "pending",
        "result": None,
        "error": None,
        "created": _now_iso(),
        "updated": _now_iso(),
    }
    tasks.append(task)
    _dump(tasks)
    return _ok(task=task)


def list_tasks(a: Dict[str, Any]) -> Dict[str, Any]:
    goal = a.get("goal")
    tasks = _load()
    if goal:
        tasks = [t for t in tasks if t.get("goal") == goal]
    order = {"pending": 0, "done": 1, "failed": 2}
    tasks.sort(key=lambda t: (order.get(t.get("status", "pending"), 9), t.get("created", "")))
    return _ok(tasks=tasks, count=len(tasks))


def complete_task(a: Dict[str, Any]) -> Dict[str, Any]:
    tid = a.get("task_id") or a.get("id")
    result = a.get("result")
    if not tid:
        return _err("task_complete: 'task_id' required")
    tasks = _load()
    for t in tasks:
        if t.get("id") == tid:
            t["status"] = "done"
            t["result"] = result
            t["error"] = None
            t["updated"] = _now_iso()
            _dump(tasks)
            return _ok(task=t)
    return _err("task_complete: task not found")


def fail_task(a: Dict[str, Any]) -> Dict[str, Any]:
    tid = a.get("task_id") or a.get("id")
    error = a.get("error") or "task failed"
    if not tid:
        return _err("task_fail: 'task_id' required")
    tasks = _load()
    for t in tasks:
        if t.get("id") == tid:
            t["status"] = "failed"
            t["error"] = error
            t["result"] = None
            t["updated"] = _now_iso()
            _dump(tasks)
            return _ok(task=t)
    return _err("task_fail: task not found")


def delete_task(a: Dict[str, Any]) -> Dict[str, Any]:
    tid = a.get("task_id") or a.get("id")
    if not tid:
        return _err("task_delete: 'task_id' required")
    tasks = _load()
    new = [t for t in tasks if t.get("id") != tid]
    if len(new) == len(tasks):
        return _err("task_delete: task not found")
    tasks[:] = new
    return _ok(deleted=tid)


def list_goals(a: Dict[str, Any] = None) -> Dict[str, Any]:
    tasks = _load()
    goals: Dict[str, List[Dict[str, Any]]] = {}
    for t in tasks:
        g = t.get("goal") or "__ungrouped__"
        goals.setdefault(g, []).append(t)
    out = [{
        "goal": g,
        "tasks": ts,
        "count": len(ts),
        "display_style": next((t.get("display_style") for t in ts if t.get("display_style")), None),
    } for g, ts in goals.items()]
    return _ok(goals=out, count=len(out))


def plan_tasks(a: Dict[str, Any]) -> Dict[str, Any]:
    goal = (a.get("goal") or "").strip()
    steps = a.get("steps") or []
    display_style = a.get("display_style")
    if not goal:
        return _err("task_plan: 'goal' required")
    if not isinstance(steps, list) or not steps:
        return _err("task_plan: 'steps' must be a non-empty list of task descriptions")
    if display_style is not None and display_style not in TASK_DISPLAY_STYLES:
        return _err("task_plan: 'display_style' must be one of " + ", ".join(TASK_DISPLAY_STYLES))
    tasks = _load()
    created = []
    for step in steps:
        if isinstance(step, dict):
            text = (step.get("text") or step.get("task") or step.get("title") or "").strip()
        else:
            text = (step or "").strip()
        if not text:
            continue
        task = {
            "id": str(uuid.uuid4()),
            "goal": goal,
            "text": text,
            "status": "pending",
            "result": None,
            "error": None,
            "display_style": display_style,
            "created": _now_iso(),
            "updated": _now_iso(),
        }
        tasks.append(task)
        created.append(task)
    _dump(tasks)
    return _ok(goal=goal, tasks=created, count=len(created))


def run(a: Dict[str, Any]) -> Dict[str, Any]:
    kind = (a.get("action") or "").lower()
    try:
        if kind in ("task_add", "add_task", "create_task"):
            return add_task(a)
        if kind in ("task_list", "list_tasks"):
            return list_tasks(a)
        if kind in ("task_complete", "complete_task", "mark_done"):
            return complete_task(a)
        if kind in ("task_fail", "fail_task", "mark_failed"):
            return fail_task(a)
        if kind in ("task_delete", "delete_task", "remove_task"):
            return delete_task(a)
        if kind in ("task_plan", "plan_tasks", "create_plan"):
            return plan_tasks(a)
        if kind in ("task_goals", "list_goals"):
            return list_goals(a)
        return _err(f"unknown task action: {kind}")
    except Exception as e:
        return _err(str(e))