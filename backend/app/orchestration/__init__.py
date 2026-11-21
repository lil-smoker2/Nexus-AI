"""Multi-agent orchestration: agent registry, task delegation, result aggregation."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class AgentOrchestrator:
    """Coordinates multiple specialized agents."""

    def __init__(self):
        self.agents: Dict[str, Dict[str, Any]] = {
            "companion": {"name": "Companion", "capabilities": ["conversation", "memory", "emotional_support"], "status": "ready"},
            "coding": {"name": "Coding Agent", "capabilities": ["code_generation", "debugging", "refactoring", "testing"], "status": "ready"},
            "computer": {"name": "Computer Agent", "capabilities": ["gui_automation", "file_ops", "system_control"], "status": "ready"},
            "life_management": {"name": "Life Management Agent", "capabilities": ["tasks", "reminders", "scheduling", "organization"], "status": "ready"},
            "browser": {"name": "Browser Agent", "capabilities": ["web_navigation", "form_filling", "data_extraction"], "status": "ready"},
        }
        self._task_queue: List[Dict[str, Any]] = []
        self._completed_tasks: List[Dict[str, Any]] = []
        # Shared memory access policies: agent -> list of memory categories it may access
        self._memory_policies: Dict[str, List[str]] = {
            "companion": ["personal", "preferences", "conversation", "episodic", "unfinished", "todos", "reminders"],
            "coding": ["project", "architecture", "decisions", "todos"],
            "computer": ["system", "session"],
            "life_management": ["todos", "reminders", "schedule"],
            "browser": ["session"],
        }
        self._conflicts: List[Dict[str, Any]] = []
        self._agent_heartbeats: Dict[str, float] = {}
        self._tool_usage: Dict[str, int] = {}
        self._errors: List[Dict[str, Any]] = []

    def register_agent(self, name: str, capabilities: List[str]) -> Dict[str, Any]:
        self.agents[name] = {"name": name, "capabilities": capabilities, "status": "ready"}
        return self.agents[name]

    def list_agents(self) -> List[Dict[str, Any]]:
        return list(self.agents.values())

    def delegate(self, agent_name: str, task: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Delegate a task to a specific agent."""
        if agent_name not in self.agents:
            return {"ok": False, "error": f"Agent not found: {agent_name}"}
        task_record = {
            "id": f"task-{len(self._task_queue) + len(self._completed_tasks)}",
            "agent": agent_name,
            "task": task,
            "context": context or {},
            "status": "delegated",
            "created_at": _utc_now_iso(),
        }
        self._task_queue.append(task_record)
        return {"ok": True, "task": task_record}

    def complete_task(self, task_id: str, result: Any) -> Dict[str, Any]:
        """Mark a delegated task as complete."""
        for i, task in enumerate(self._task_queue):
            if task["id"] == task_id:
                task["status"] = "completed"
                task["result"] = result
                task["completed_at"] = _utc_now_iso()
                self._completed_tasks.append(self._task_queue.pop(i))
                return {"ok": True, "task": task}
        return {"ok": False, "error": f"Task not found: {task_id}"}

    def get_task_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        for task in self._task_queue + self._completed_tasks:
            if task["id"] == task_id:
                return task
        return None

    def pending_tasks(self) -> List[Dict[str, Any]]:
        return list(self._task_queue)

    def completed_tasks(self) -> List[Dict[str, Any]]:
        return list(self._completed_tasks)

    # ---- Shared memory access (Step 13.3) ----

    def memory_access_allowed(self, agent_name: str, category: str) -> bool:
        """Check whether an agent is allowed to access a memory category."""
        allowed = self._memory_policies.get(agent_name, [])
        return category in allowed

    def set_memory_policy(self, agent_name: str, categories: List[str]) -> Dict[str, Any]:
        """Set memory access categories for an agent."""
        self._memory_policies[agent_name] = list(categories)
        return {"ok": True, "agent": agent_name, "categories": list(categories)}

    def get_memory_policies(self) -> Dict[str, List[str]]:
        """Return all memory access policies."""
        return dict(self._memory_policies)

    # ---- Conflict handling (Step 13.5) ----

    def record_conflict(self, conflict_type: str, description: str, agents: Optional[List[str]] = None,
                        resolution: Optional[str] = None) -> Dict[str, Any]:
        """Record a conflict between agents."""
        conflict = {
            "id": f"conflict-{len(self._conflicts) + 1}",
            "type": conflict_type,
            "description": description,
            "agents": agents or [],
            "resolution": resolution,
            "status": "open" if resolution is None else "resolved",
            "created_at": _utc_now_iso(),
        }
        self._conflicts.append(conflict)
        return conflict

    def resolve_conflict(self, conflict_id: str, resolution: str) -> Dict[str, Any]:
        """Mark a conflict as resolved."""
        for c in self._conflicts:
            if c["id"] == conflict_id:
                c["resolution"] = resolution
                c["status"] = "resolved"
                c["resolved_at"] = _utc_now_iso()
                return {"ok": True, "conflict": c}
        return {"ok": False, "error": f"Conflict not found: {conflict_id}"}

    def list_conflicts(self) -> List[Dict[str, Any]]:
        """List all conflicts."""
        return list(self._conflicts)

    # ---- Agent monitoring (Step 13.6) ----

    def heartbeat(self, agent_name: str) -> Dict[str, Any]:
        """Record an agent heartbeat to mark it as active."""
        import time
        self._agent_heartbeats[agent_name] = time.time()
        if agent_name in self.agents:
            self.agents[agent_name]["status"] = "active"
        return {"ok": True, "agent": agent_name, "status": "active"}

    def record_tool_usage(self, agent_name: str, tool_name: str) -> None:
        """Record tool usage by an agent for monitoring."""
        key = f"{agent_name}:{tool_name}"
        self._tool_usage[key] = self._tool_usage.get(key, 0) + 1

    def record_error(self, agent_name: str, error: str, context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Record an error from an agent."""
        err = {
            "agent": agent_name,
            "error": error,
            "context": context or {},
            "timestamp": _utc_now_iso(),
        }
        self._errors.append(err)
        if len(self._errors) > 500:
            self._errors = self._errors[-500:]
        if agent_name in self.agents:
            self.agents[agent_name]["status"] = "error"
        return err

    def agent_status(self, agent_name: str) -> Optional[Dict[str, Any]]:
        """Get the current status of a specific agent."""
        import time
        info = dict(self.agents.get(agent_name, {}))
        if agent_name in self._agent_heartbeats:
            last = self._agent_heartbeats[agent_name]
            info["last_heartbeat"] = last
            info["seconds_since_heartbeat"] = round(time.time() - last, 1)
        info["tool_usage_count"] = sum(v for k, v in self._tool_usage.items() if k.startswith(agent_name + ":"))
        info["recent_errors"] = [e for e in self._errors if e["agent"] == agent_name][-5:]
        return info

    def all_agent_status(self) -> List[Dict[str, Any]]:
        """Get status of all agents for monitoring."""
        return [self.agent_status(name) for name in self.agents]

    def monitoring_summary(self) -> Dict[str, Any]:
        """Overall orchestration monitoring summary."""
        import time
        now = time.time()
        active = sum(1 for h in self._agent_heartbeats.values() if now - h < 300)
        return {
            "agents": len(self.agents),
            "active_agents": active,
            "pending_tasks": len(self._task_queue),
            "completed_tasks": len(self._completed_tasks),
            "open_conflicts": sum(1 for c in self._conflicts if c["status"] == "open"),
            "recent_errors": len([e for e in self._errors if now - datetime.fromisoformat(e["timestamp"]).timestamp() < 3600]),
            "tool_usage_total": sum(self._tool_usage.values()),
        }


orchestrator = AgentOrchestrator()