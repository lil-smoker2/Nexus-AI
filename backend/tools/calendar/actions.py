"""Aura local calendar — no API keys, fully offline.

Stores events in a single iCalendar (.ics) file at
~/.local/share/aura/calendar.ics so they survive restarts.

Actions dispatched from automation.run_action:
- calendar_list      {limit?}          -> upcoming events
- calendar_add       {title, when?, duration_min?, description?}  -> create event
- calendar_delete    {title?}          -> delete matching event(s)
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from icalendar import Calendar, Event
import icalendar

ICAL_DIR = os.path.join(os.path.expanduser("~"), ".local", "share", "aura")
ICAL_PATH = os.path.join(ICAL_DIR, "calendar.ics")


def _load_cal() -> Calendar:
    os.makedirs(ICAL_DIR, exist_ok=True)
    cal = Calendar()
    cal.add("prodid", "-//Aura Personal AI//calendar//")
    cal.add("version", "2.0")
    if os.path.exists(ICAL_PATH):
        try:
            with open(ICAL_PATH, "rb") as f:
                cal = Calendar.from_ical(f.read())
        except Exception:
            pass
    return cal


def _save_cal(cal: Calendar) -> None:
    os.makedirs(ICAL_DIR, exist_ok=True)
    with open(ICAL_PATH, "wb") as f:
        f.write(cal.to_ical())


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M")


def list_events(limit: int = 10) -> Dict[str, Any]:
    """Return upcoming events sorted by start time."""
    cal = _load_cal()
    now = _now()
    events: List[Dict[str, Any]] = []
    for comp in cal.walk():
        if comp.name != "VEVENT":
            continue
        start = comp.get("dtstart")
        if start is None:
            continue
        dt = start.dt
        if hasattr(dt, "tzinfo") and dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        if dt < now:
            continue
        events.append({
            "uid": str(comp.get("uid", "")),
            "title": str(comp.get("summary", "(no title)")),
            "start": _fmt(dt),
            "description": str(comp.get("description", "")),
        })
    events.sort(key=lambda e: e["start"])
    return {"ok": True, "events": events[:limit], "count": len(events)}


def add_event(title: str, when: Optional[str] = None,
              duration_min: int = 60, description: str = "") -> Dict[str, Any]:
    """Add an event. `when` is ISO-8601 or 'YYYY-MM-DD HH:MM'; defaults to now."""
    cal = _load_cal()
    if when:
        try:
            start = datetime.fromisoformat(when)
        except Exception:
            try:
                start = datetime.strptime(when, "%Y-%m-%d %H:%M")
            except Exception:
                return {"ok": False, "error": "calendar_add: couldn't parse 'when' (use YYYY-MM-DD HH:MM)"}
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
    else:
        start = _now()

    end = start + timedelta(minutes=duration_min)

    ev = Event()
    ev.add("uid", str(uuid.uuid4()))
    ev.add("summary", title)
    ev.add("dtstart", start)
    ev.add("dtend", end)
    ev.add("dtstamp", _now())
    if description:
        ev.add("description", description)
    cal.add_component(ev)
    _save_cal(cal)
    return {"ok": True, "uid": str(ev.get("uid")), "title": title, "start": _fmt(start)}


def delete_event(title: Optional[str] = None, uid: Optional[str] = None) -> Dict[str, Any]:
    """Delete event(s) by exact UID or by title substring (case-insensitive)."""
    cal = _load_cal()
    removed = []
    for comp in list(cal.walk()):
        if comp.name != "VEVENT":
            continue
        match = False
        if uid and str(comp.get("uid", "")) == uid:
            match = True
        elif title and title.lower() in str(comp.get("summary", "")).lower():
            match = True
        if match:
            cal.subcomponent(comp)  # mark for removal via walk replacement below
            removed.append({"uid": str(comp.get("uid", "")), "title": str(comp.get("summary", ""))})
    # icalendar doesn't support remove during walk cleanly; rebuild.
    if removed:
        new_cal = Calendar()
        new_cal.add("prodid", "-//Aura Personal AI//calendar//")
        new_cal.add("version", "2.0")
        for comp in cal.walk():
            if comp.name == "VEVENT":
                keep = True
                for r in removed:
                    if str(comp.get("uid", "")) == r["uid"]:
                        keep = False
                        break
                if keep:
                    new_cal.add_component(comp)
            else:
                new_cal.add_component(comp)
        _save_cal(new_cal)
    return {"ok": True, "deleted": removed, "count": len(removed)}


def run(a: Dict[str, Any]) -> Dict[str, Any]:
    kind = (a.get("action") or "").lower()
    try:
        if kind in ("calendar_list", "calendar", "list_events"):
            return list_events(int(a.get("limit") or 10))
        if kind in ("calendar_add", "add_event"):
            return add_event(
                title=a.get("title", ""),
                when=a.get("when"),
                duration_min=int(a.get("duration_min") or 60),
                description=a.get("description", ""),
            )
        if kind in ("calendar_delete", "delete_event"):
            return delete_event(title=a.get("title"), uid=a.get("uid"))
        return {"ok": False, "error": f"unknown calendar action: {kind}"}
    except Exception as e:
        return {"ok": False, "error": str(e)}
