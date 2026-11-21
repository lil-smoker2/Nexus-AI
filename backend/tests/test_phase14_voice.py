"""Phase 14 voice/proactive tests: voice sessions, turn detection, proactive intelligence."""

from app.voice import voice_engine


def test_voice_capabilities():
    caps = voice_engine.capabilities()
    assert "tts" in caps
    assert "stt" in caps
    assert "proactive" in caps


def test_voice_session_start_stop():
    assert voice_engine.start_voice_session(continuous=True)["ok"] is True
    assert voice_engine.voice_session_status()["listening"] is True
    assert voice_engine.stop_voice_session()["ok"] is True
    assert voice_engine.voice_session_status()["listening"] is False


def test_voice_session_already_active():
    voice_engine.start_voice_session()
    res = voice_engine.start_voice_session()
    assert res["ok"] is False
    voice_engine.stop_voice_session()


def test_stop_no_session():
    res = voice_engine.stop_voice_session()
    assert res["ok"] is False


def test_turn_detection():
    res = voice_engine.detect_turn_end("Hello, how are you?", silence_seconds=1.0)
    assert res["turn_end"] is True
    res2 = voice_engine.detect_turn_end("This is a longer sentence without punctuation", silence_seconds=1.0)
    assert res2["turn_end"] is False


def test_tts_no_backend():
    # No TTS backend expected in this environment; should degrade gracefully
    res = voice_engine.text_to_speech("Hello")
    assert "ok" in res


def test_schedule_and_list_reminders():
    rem = voice_engine.schedule_reminder("Test reminder", "2026-12-01T10:00")
    assert rem["status"] == "scheduled"
    reminders = voice_engine.list_reminders()
    assert len(reminders) >= 1


def test_proactive_check():
    res = voice_engine.proactive_check()
    assert "due" in res
    assert "count" in res


def test_add_and_list_proactive_rules():
    rule = voice_engine.add_proactive_rule("test_rule", "idle timeout", "suggest break", True)
    assert rule["ok"] is True
    rules = voice_engine.list_proactive_rules()
    assert len(rules) >= 1


def test_evaluate_proactive():
    voice_engine.add_proactive_rule("reminder_due", "reminder due", "notify user", True)
    res = voice_engine.evaluate_proactive({"reminder due": True})
    assert "suggestions" in res
    assert res["silent_execution_disabled"] is True
    # No suggestions when context doesn't match
    res2 = voice_engine.evaluate_proactive({})
    assert res2["count"] == 0
