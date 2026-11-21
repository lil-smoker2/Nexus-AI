"""Conversational companion engine: natural conversation, memory, follow-up, emotional context."""

from __future__ import annotations

import json
import math
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _app_data_dir() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME", os.path.expanduser("~/.local/share"))) / "nexus-ai"


class CompanionEngine:
    """Human-like conversational companion with memory and follow-up intelligence."""

    def __init__(self):
        self.data_dir = _app_data_dir() / "companion"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._memory_file = self.data_dir / "memory.json"
        self._episodes_file = self.data_dir / "episodes.json"
        self._profile_file = self.data_dir / "profile.json"
        self._load()

    def _load(self):
        """Load memory, episodes, and profile from disk."""
        self.memories: Dict[str, Any] = self._read_json(self._memory_file)
        self.episodes: List[Dict[str, Any]] = self._read_json(self._episodes_file, default=[])
        self.profile: Dict[str, Any] = self._read_json(self._profile_file, default={})

    def _read_json(self, path: Path, default: Any = None) -> Any:
        if path.exists():
            try:
                return json.loads(path.read_text())
            except Exception:
                pass
        return default if default is not None else {}

    def _save(self):
        """Persist all companion state."""
        self._memory_file.write_text(json.dumps(self.memories, indent=2))
        self._episodes_file.write_text(json.dumps(self.episodes, indent=2))
        self._profile_file.write_text(json.dumps(self.profile, indent=2))

    # ---- Conversation management (Step 12.1) ----

    def start_conversation(self, topic: Optional[str] = None) -> Dict[str, Any]:
        """Start a new conversation session."""
        conv_id = f"conv-{int(datetime.now(timezone.utc).timestamp())}"
        return {
            "id": conv_id,
            "topic": topic,
            "started_at": _utc_now_iso(),
            "messages": [],
        }

    def add_message(self, conv_id: str, role: str, content: str) -> Dict[str, Any]:
        """Add a message to a conversation."""
        return {
            "conversation_id": conv_id,
            "role": role,
            "content": content,
            "timestamp": _utc_now_iso(),
        }

    def summarize_conversation(self, messages: List[Dict[str, Any]]) -> str:
        """Create a simple summary of a conversation."""
        if not messages:
            return ""
        topics = []
        for msg in messages:
            if msg.get("role") == "user":
                # Extract key phrases
                words = msg.get("content", "").split()
                if words:
                    topics.append(" ".join(words[:5]))
        return "; ".join(topics[:3]) if topics else "General conversation"

    def detect_emotional_context(self, text: str) -> Dict[str, Any]:
        """Step 12.8: Detect emotional signals in text."""
        text_lower = text.lower()
        emotions = {
            "happiness": ["happy", "great", "awesome", "excited", "love", "wonderful", "amazing", "glad"],
            "sadness": ["sad", "sorry", "unhappy", "depressed", "down", "terrible", "awful", "cry"],
            "frustration": ["frustrated", "annoyed", "angry", "upset", "irritated", "hate", "damn"],
            "excitement": ["excited", "thrilled", "pumped", "can't wait", "eager", "stoked"],
            "boredom": ["bored", "boring", "dull", "nothing to do", "tired"],
            "confusion": ["confused", "don't understand", "what", "how", "why", "unclear"],
            "stress": ["stressed", "overwhelmed", "pressure", "deadline", "worried", "anxious"],
        }
        detected = {}
        for emotion, keywords in emotions.items():
            score = sum(1 for kw in keywords if kw in text_lower)
            if score > 0:
                detected[emotion] = score
        primary = max(detected, key=detected.get) if detected else "neutral"
        return {"primary": primary, "scores": detected, "tone": self._tone_for_emotion(primary)}

    def _tone_for_emotion(self, emotion: str) -> str:
        tones = {
            "happiness": "warm and enthusiastic",
            "sadness": "gentle and supportive",
            "frustration": "calm and helpful",
            "excitement": "energetic and engaged",
            "boredom": "light and engaging",
            "confusion": "clear and patient",
            "stress": "reassuring and focused",
            "neutral": "natural and friendly",
        }
        return tones.get(emotion, "natural and friendly")

    # ---- Memory (Steps 12.2-12.5) ----

    def remember(self, category: str, key: str, value: Any, importance: int = 1) -> Dict[str, Any]:
        """Store a memory."""
        if category not in self.memories:
            self.memories[category] = {}
        self.memories[category][key] = {
            "value": value,
            "importance": importance,
            "timestamp": _utc_now_iso(),
        }
        self._save()
        return {"ok": True, "category": category, "key": key}

    def recall(self, category: Optional[str] = None, query: Optional[str] = None) -> List[Dict[str, Any]]:
        """Retrieve memories, optionally filtered by category or query."""
        results = []
        categories = [category] if category else list(self.memories.keys())
        for cat in categories:
            for key, entry in self.memories.get(cat, {}).items():
                if query is None or query.lower() in str(entry.get("value", "")).lower() or query.lower() in key.lower():
                    results.append({"category": cat, "key": key, **entry})
        return sorted(results, key=lambda x: -x.get("importance", 1))

    # ---- Semantic memory (Step 12.4) ----

    def _tfidf_vector(self, text: str, vocab: List[str]) -> List[float]:
        """Build a simple TF-IDF vector for a text against a given vocabulary."""
        words = re.findall(r"\w+", text.lower())
        total = len(words) or 1
        tf = {w: words.count(w) / total for w in set(words)}
        return [tf.get(w, 0.0) for w in vocab]

    def _cosine_similarity(self, a: List[float], b: List[float]) -> float:
        dot = sum(x * y for x, y in zip(a, b))
        na = math.sqrt(sum(x * x for x in a)) or 1.0
        nb = math.sqrt(sum(x * x for x in b)) or 1.0
        return dot / (na * nb)

    def semantic_recall(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """Step 12.4: Retrieve relevant memories using semantic (TF-IDF cosine) similarity."""
        # Build vocabulary from all memory values + query
        corpus: List[str] = []
        for cat, entries in self.memories.items():
            for key, entry in entries.items():
                corpus.append(f"{key} {entry.get('value', '')}")
        if not corpus:
            return []
        vocab = sorted(set(re.findall(r"\w+", " ".join(corpus + [query]).lower())))
        q_vec = self._tfidf_vector(query, vocab)
        scored = []
        for cat, entries in self.memories.items():
            for key, entry in entries.items():
                text = f"{key} {entry.get('value', '')}"
                v = self._tfidf_vector(text, vocab)
                sim = self._cosine_similarity(q_vec, v)
                if sim > 0:
                    scored.append({"category": cat, "key": key, "similarity": round(sim, 4), **entry})
        scored.sort(key=lambda x: -x["similarity"])
        return scored[:top_k]

    # ---- Life Management Agent integration (Step 12.12) ----

    def create_todo(self, title: str, due: Optional[str] = None, priority: int = 1) -> Dict[str, Any]:
        """Step 12.12: Create a TODO via the Life Management Agent."""
        entry = {
            "id": f"todo-{len(self.memories.get('todos', {})) + 1}",
            "title": title,
            "due": due,
            "priority": priority,
            "status": "open",
            "created_at": _utc_now_iso(),
        }
        if "todos" not in self.memories:
            self.memories["todos"] = {}
        self.memories["todos"][entry["id"]] = entry
        self._save()
        return {"ok": True, "agent": "life_management", "todo": entry}

    def list_todos(self) -> List[Dict[str, Any]]:
        """List all TODOs managed by the Life Management Agent."""
        return list(self.memories.get("todos", {}).values())

    def complete_todo(self, todo_id: str) -> Dict[str, Any]:
        """Mark a TODO as complete."""
        if "todos" in self.memories and todo_id in self.memories["todos"]:
            self.memories["todos"][todo_id]["status"] = "completed"
            self.memories["todos"][todo_id]["completed_at"] = _utc_now_iso()
            self._save()
            return {"ok": True, "todo": self.memories["todos"][todo_id]}
        return {"ok": False, "error": f"TODO not found: {todo_id}"}

    def create_reminder(self, message: str, when: str) -> Dict[str, Any]:
        """Step 12.12: Create a reminder via the Life Management Agent."""
        reminder = {
            "id": f"reminder-{len(self.memories.get('reminders', {})) + 1}",
            "message": message,
            "when": when,
            "status": "scheduled",
            "created_at": _utc_now_iso(),
        }
        if "reminders" not in self.memories:
            self.memories["reminders"] = {}
        self.memories["reminders"][reminder["id"]] = reminder
        self._save()
        return {"ok": True, "agent": "life_management", "reminder": reminder}

    def list_reminders(self) -> List[Dict[str, Any]]:
        """List all reminders managed by the Life Management Agent."""
        return list(self.memories.get("reminders", {}).values())

    def record_episode(self, topic: str, summary: str, outcome: Optional[str] = None,
                       participants: Optional[List[str]] = None) -> Dict[str, Any]:
        """Step 12.5: Record an episodic memory."""
        episode = {
            "date": _utc_now_iso(),
            "topic": topic,
            "summary": summary,
            "outcome": outcome,
            "participants": participants or [],
        }
        self.episodes.append(episode)
        self._save()
        return episode

    # ---- Unfinished conversation detection (Step 12.6) ----

    def track_unfinished(self, item: str, status: str = "open",
                         waiting_for: Optional[str] = None) -> Dict[str, Any]:
        """Track an unfinished conversation item."""
        entry = {
            "item": item,
            "status": status,
            "waiting_for": waiting_for,
            "created_at": _utc_now_iso(),
            "updated_at": _utc_now_iso(),
        }
        if "unfinished" not in self.memories:
            self.memories["unfinished"] = {}
        key = f"item-{len(self.memories['unfinished'])}"
        self.memories["unfinished"][key] = entry
        self._save()
        return entry

    def get_unfinished(self) -> List[Dict[str, Any]]:
        """Get all unfinished conversation items."""
        return list(self.memories.get("unfinished", {}).values())

    def update_unfinished(self, key: str, status: str) -> Dict[str, Any]:
        """Update the status of an unfinished item."""
        if key in self.memories.get("unfinished", {}):
            self.memories["unfinished"][key]["status"] = status
            self.memories["unfinished"][key]["updated_at"] = _utc_now_iso()
            self._save()
            return self.memories["unfinished"][key]
        return {"error": f"Item not found: {key}"}

    # ---- Conversation follow-up intelligence (Step 12.7) ----

    def evaluate_follow_up(self, topic: str) -> Dict[str, Any]:
        """Evaluate whether to bring up a previous topic."""
        unfinished = self.get_unfinished()
        matching = [u for u in unfinished if topic.lower() in u.get("item", "").lower()]
        if not matching:
            return {"should_follow_up": False, "reason": "No matching unfinished topic"}
        item = matching[0]
        return {
            "should_follow_up": item.get("status") == "open",
            "item": item,
            "reason": f"Topic '{topic}' is {item.get('status')}",
        }

    # ---- Proactive conversation (Step 12.9) ----

    def should_proactively_engage(self) -> Dict[str, Any]:
        """Determine if proactive engagement is appropriate."""
        # Check quiet hours
        hour = datetime.now(timezone.utc).hour
        quiet_hours = self.profile.get("quiet_hours", [22, 8])
        if quiet_hours[0] <= hour or hour < quiet_hours[1]:
            return {"engage": False, "reason": "Quiet hours"}
        # Check frequency limits
        last_engagement = self.profile.get("last_proactive_engagement")
        if last_engagement:
            try:
                last = datetime.fromisoformat(last_engagement)
                hours_since = (datetime.now(timezone.utc) - last).total_seconds() / 3600
                min_interval = self.profile.get("min_proactive_interval_hours", 4)
                if hours_since < min_interval:
                    return {"engage": False, "reason": f"Too soon (last: {hours_since:.1f}h ago)"}
            except Exception:
                pass
        return {"engage": True, "reason": "Appropriate time for proactive engagement"}

    # ---- Agent handoff (Step 12.11) ----

    def classify_intent(self, text: str) -> Dict[str, Any]:
        """Classify a conversation item's intent."""
        text_lower = text.lower()
        # Simple heuristic classification
        if any(w in text_lower for w in ["remind", "schedule", "appointment", "deadline", "meeting"]):
            intent = "scheduled_reminder"
            agent = "life_management"
        elif any(w in text_lower for w in ["build", "create", "implement", "code", "develop", "fix", "refactor"]):
            intent = "potential_task"
            agent = "coding"
        elif any(w in text_lower for w in ["goal", "want to", "plan to", "hope to", "aim to"]):
            intent = "personal_goal"
            agent = "companion"
        elif any(w in text_lower for w in ["?", "what", "how", "why", "when", "where", "who"]):
            intent = "information_request"
            agent = "companion"
        elif any(w in text_lower for w in ["hi", "hello", "hey", "how are you", "good morning", "good evening"]):
            intent = "casual_conversation"
            agent = "companion"
        else:
            intent = "casual_conversation"
            agent = "companion"
        return {"intent": intent, "agent": agent, "text": text}

    def handoff_to_agent(self, text: str) -> Dict[str, Any]:
        """Step 12.11: Classify and hand off to the appropriate agent."""
        classification = self.classify_intent(text)
        return {
            "ok": True,
            "intent": classification["intent"],
            "target_agent": classification["agent"],
            "text": text,
            "delegated": classification["intent"] not in ("casual_conversation", "information_request"),
        }

    # ---- Memory controls (Step 12.10) ----

    def list_memories(self) -> List[Dict[str, Any]]:
        """List all memories for user inspection."""
        results = []
        for cat, entries in self.memories.items():
            for key, entry in entries.items():
                results.append({"category": cat, "key": key, **entry})
        return results

    def delete_memory(self, category: str, key: str) -> Dict[str, Any]:
        """Delete a specific memory."""
        if category in self.memories and key in self.memories[category]:
            del self.memories[category][key]
            self._save()
            return {"ok": True, "deleted": f"{category}/{key}"}
        return {"ok": False, "error": f"Memory not found: {category}/{key}"}

    def update_profile(self, key: str, value: Any) -> Dict[str, Any]:
        """Update the personal profile."""
        self.profile[key] = value
        self._save()
        return {"ok": True, "key": key, "value": value}


companion_engine = CompanionEngine()