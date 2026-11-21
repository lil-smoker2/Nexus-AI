"""Phase 13 orchestration tests: memory access, conflict handling, agent monitoring."""

from app.orchestration import orchestrator


def test_agent_list_and_register():
    agents = orchestrator.list_agents()
    assert len(agents) >= 5
    names = {a["name"] for a in agents}
    assert "Companion" in names
    assert "Coding Agent" in names


def test_delegate_and_complete_task():
    res = orchestrator.delegate("coding", "Create a function", {"context": "test"})
    assert res["ok"] is True
    task_id = res["task"]["id"]
    status = orchestrator.get_task_status(task_id)
    assert status["status"] == "delegated"
    completed = orchestrator.complete_task(task_id, {"result": "done"})
    assert completed["ok"] is True


def test_pending_and_completed_tasks():
    orchestrator.delegate("companion", "Send greeting")
    pending = orchestrator.pending_tasks()
    assert len(pending) >= 1
    completed = orchestrator.completed_tasks()
    assert isinstance(completed, list)


def test_memory_access_policies():
    assert orchestrator.memory_access_allowed("coding", "project") is True
    assert orchestrator.memory_access_allowed("coding", "personal") is False
    policies = orchestrator.get_memory_policies()
    assert "coding" in policies
    assert "companion" in policies


def test_conflict_handling():
    c = orchestrator.record_conflict("duplicate_op", "Two agents edited same file", ["coding", "computer"])
    assert c["status"] == "open"
    conflicts = orchestrator.list_conflicts()
    assert len(conflicts) >= 1
    resolved = orchestrator.resolve_conflict(c["id"], "First agent wins")
    assert resolved["conflict"]["status"] == "resolved"


def test_agent_heartbeat_and_status():
    orchestrator.heartbeat("coding")
    status = orchestrator.agent_status("coding")
    assert status["status"] == "active"
    assert "last_heartbeat" in status


def test_record_error_and_monitoring():
    orchestrator.record_error("computer", "timeout", {"tool": "screenshot"})
    summary = orchestrator.monitoring_summary()
    assert "agents" in summary
    assert "active_agents" in summary
    assert "pending_tasks" in summary
    assert "open_conflicts" in summary
    all_status = orchestrator.all_agent_status()
    assert len(all_status) >= 5
