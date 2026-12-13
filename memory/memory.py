# tools/memory.py
import json
from datetime import datetime
from pathlib import Path
from brain.registry import register, register_category

register_category("memory", 'Remember or recall personal facts/preferences; save, list, or delete notes and appointments ("note that...", "what do I have tomorrow"); what ALFRED knows about the user; set/clear the active file.')

_llm = None
_MEMORY_FILE = Path("memory.json")

def init(llm):
    global _llm
    _llm = llm

# ── Core load/save ────────────────────────────────────────────────────────────

def _load() -> dict:
    if not _MEMORY_FILE.exists():
        return {"facts": {}, "notes": [], "conversations": []}
    try:
        return json.loads(_MEMORY_FILE.read_text())
    except Exception:
        return {"facts": {}, "notes": [], "conversations": []}

def _save(data: dict):
    _MEMORY_FILE.write_text(json.dumps(data, indent=2))

def load_last_conversation(limit: int = 20) -> list:
    try:
        data = _load()
        conversations = data.get("conversations", [])
        if not conversations:
            return []
        return conversations[-1]["messages"][-limit:]
    except Exception:
        return []
# ── Remember (store a fact or knowledge) ─────────────────────────────────────

def _remember(key: str, value: str) -> str:
    try:
        data = _load()
        data["facts"][key] = value
        _save(data)
        return f"Got it, I'll remember that {key} is {value}."
    except Exception as e:
        return f"Remember failed: {e}"

# ── Recall (retrieve a fact) ──────────────────────────────────────────────────

def _recall(key: str) -> str:
    try:
        data = _load()
        facts = data.get("facts", {})
        if key in facts:
            return f"{key}: {facts[key]}"
        # fuzzy fallback — search for partial key match
        matches = {k: v for k, v in facts.items() if key.lower() in k.lower()}
        if matches:
            return "\n".join(f"{k}: {v}" for k, v in matches.items())
        return f"I don't have anything stored for '{key}'."
    except Exception as e:
        return f"Recall failed: {e}"

# ── Note (store a reminder or note) ──────────────────────────────────────────

def _add_note(content: str) -> str:
    try:
        data = _load()
        note = {
            "content": content,
            "created": datetime.now().isoformat()
        }
        data["notes"].append(note)
        _save(data)
        return f"Note saved: {content}"
    except Exception as e:
        return f"Note failed: {e}"

# ── List notes ────────────────────────────────────────────────────────────────

def _list_notes() -> str:
    try:
        data = _load()
        notes = data.get("notes", [])
        if not notes:
            return "No notes saved."
        lines = []
        for i, note in enumerate(notes, 1):
            date = note["created"][:10]
            lines.append(f"{i}. [{date}] {note['content']}")
        return "\n".join(lines)
    except Exception as e:
        return f"List notes failed: {e}"

# ── Delete note ───────────────────────────────────────────────────────────────

def _delete_note(index: int) -> str:
    try:
        data = _load()
        notes = data.get("notes", [])
        i = int(index) - 1
        if i < 0 or i >= len(notes):
            return f"No note at index {index}."
        removed = notes.pop(i)
        _save(data)
        return f"Deleted note: {removed['content']}"
    except Exception as e:
        return f"Delete note failed: {e}"

# ── Save conversation ─────────────────────────────────────────────────────────

# in memory.py
def save_conversation(history: list):
    try:
        data = _load()
        if not history:
            return
        # overwrite the last conversation instead of appending
        if data["conversations"] and _is_same_session(data["conversations"][-1]):
            data["conversations"][-1]["messages"] = history
        else:
            data["conversations"].append({
                "date": datetime.now().isoformat(),
                "messages": history
            })
        data["conversations"] = data["conversations"][-20:]
        _save(data)
    except Exception:
        pass

def _is_same_session(conversation: dict) -> bool:
    # same session if last save was within 2 hours
    try:
        last = datetime.fromisoformat(conversation["date"])
        return (datetime.now() - last).seconds < 7200
    except Exception:
        return False

# ── Summarize memory (what does ALFRED know about you) ───────────────────────

def _summarize_memory() -> str:
    try:
        data = _load()
        facts = data.get("facts", {})
        notes = data.get("notes", [])
        conversations = data.get("conversations", [])

        if not facts and not notes and not conversations:
            return "I don't have anything stored about you yet."

        parts = []
        if facts:
            parts.append("Facts I know:\n" + "\n".join(f"  {k}: {v}" for k, v in facts.items()))
        if notes:
            parts.append("Notes:\n" + "\n".join(f"  {i+1}. {n['content']}" for i, n in enumerate(notes)))
        if conversations:
            parts.append(f"Conversations stored: {len(conversations)}")

        raw = "\n\n".join(parts)

        if _llm:
            return _llm.ask_llm(f"Summarize what you know about the user based on this:\n\n{raw}")
        return raw
    except Exception as e:
        return f"Summarize memory failed: {e}"
# ── Active file ───────────────────────────────────────────────────────────────

def set_active_file(path: str) -> str:
    try:
        data = _load()
        data["active_file"] = path
        _save(data)
        return f"Active file set to {path}"
    except Exception as e:
        return f"Set active file failed: {e}"

def get_active_file() -> str | None:
    try:
        data = _load()
        return data.get("active_file")
    except Exception:
        return None

def clear_active_file() -> str:
    try:
        data = _load()
        data.pop("active_file", None)
        _save(data)
        return "Active file cleared."
    except Exception as e:
        return f"Clear active file failed: {e}"
# ── Register ──────────────────────────────────────────────────────────────────

register(
    "remember",
    'Store a fact or piece of knowledge. Needs: key (str), value (str). Example: "remember that my name is Jackie" → {"action": "remember", "key": "name", "value": "Jackie"}',
    _remember
)
register(
    "recall",
    'Retrieve a stored fact or preference. Use only for personal attributes like name, age, preferences. Do NOT use for appointments, schedules, or time-based queries. Example: "what is my name" → {"action": "recall", "key": "name"}',
    _recall
)
register(
    "add_note",
    'Save a note or reminder. Needs: content (str). Example: "note that I have a meeting at 3pm" → {"action": "add_note", "content": "meeting at 3pm"}',
    _add_note
)
register(
    "list_notes",
    'List all saved notes and appointments. Use when user asks what they have scheduled, coming up, tomorrow, today, this week, or wants to see their reminders. Example: "what do i have tomorrow" → {"action": "list_notes"}, "show my notes" → {"action": "list_notes"}, "any reminders?" → {"action": "list_notes"}',
    _list_notes
)
register(
    "delete_note",
    'Delete a note by its number. Needs: index (int). Example: "delete note 2" → {"action": "delete_note", "index": 2}',
    _delete_note
)
register(
    "summarize_memory",
    'Summarize everything ALFRED knows about the user. No extra fields needed. Example: "what do you know about me" → {"action": "summarize_memory"}',
    _summarize_memory
)

register(
    "set_active_file",
    'Set the active file ALFRED is working on. Needs: path (str). Example: "work on ~/Desktop/story.txt" → {"action": "set_active_file", "path": "~/Desktop/story.txt"}',
    set_active_file
)
register(
    "clear_active_file",
    'Stop working on the current active file. No extra fields. Example: "stop editing the file" → {"action": "clear_active_file"}',
    clear_active_file
)