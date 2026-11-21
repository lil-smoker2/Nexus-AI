"""Phase 12 companion tests: conversation, memory, semantic recall, life management."""

from app.companion import companion_engine


def test_conversation_and_messages():
    conv = companion_engine.start_conversation("test topic")
    assert conv["id"].startswith("conv-")
    assert conv["topic"] == "test topic"
    msg = companion_engine.add_message(conv["id"], "user", "Hello")
    assert msg["role"] == "user"
    assert msg["content"] == "Hello"


def test_emotion_detection():
    res = companion_engine.detect_emotional_context("I am so happy and excited!")
    assert res["primary"] in ("happiness", "excitement")
    assert "scores" in res


def test_memory_remember_recall():
    companion_engine.remember("preferences", "theme", "dark", importance=3)
    res = companion_engine.recall(category="preferences")
    assert any(r["key"] == "theme" for r in res)


def test_semantic_recall():
    companion_engine.remember("goals", "learn_python", "Learn Python programming language", importance=2)
    companion_engine.remember("preferences", "editor", "vim text editor", importance=1)
    res = companion_engine.semantic_recall("programming language", top_k=5)
    assert len(res) >= 1
    assert "similarity" in res[0]


def test_episodes():
    ep = companion_engine.record_episode("Meeting", "Discussed project plan", outcome="approved")
    assert ep["topic"] == "Meeting"
    assert ep["outcome"] == "approved"


def test_unfinished_items():
    item = companion_engine.track_unfinished("Review PR", status="open", waiting_for="author")
    assert item["item"] == "Review PR"
    assert item["status"] == "open"
    unfinished = companion_engine.get_unfinished()
    assert len(unfinished) >= 1


def test_follow_up_evaluation():
    companion_engine.track_unfinished("Fix bug", status="open")
    res = companion_engine.evaluate_follow_up("Fix bug")
    assert res["should_follow_up"] is True


def test_life_management_todos():
    todo = companion_engine.create_todo("Write tests", due="2026-12-01", priority=2)
    assert todo["ok"] is True
    assert todo["todo"]["title"] == "Write tests"
    todos = companion_engine.list_todos()
    assert len(todos) >= 1
    comp = companion_engine.complete_todo(todos[0]["id"])
    assert comp["ok"] is True


def test_life_management_reminders():
    rem = companion_engine.create_reminder("Call mom", "2026-12-01T10:00")
    assert rem["ok"] is True
    reminders = companion_engine.list_reminders()
    assert len(reminders) >= 1


def test_memory_controls():
    companion_engine.remember("temp", "key1", "val1")
    memories = companion_engine.list_memories()
    assert len(memories) >= 1
    deleted = companion_engine.delete_memory("temp", "key1")
    assert deleted["ok"] is True


def test_intent_classification_and_handoff():
    res = companion_engine.classify_intent("remind me to call the doctor tomorrow")
    assert res["agent"] == "life_management"
    handoff = companion_engine.handoff_to_agent("build a web app")
    assert handoff["target_agent"] == "coding"
    assert handoff["delegated"] is True


def test_profile_update():
    res = companion_engine.update_profile("quiet_hours", [22, 8])
    assert res["ok"] is True
    assert res["value"] == [22, 8]
