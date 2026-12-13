# tools/timers.py
# Timers, alarms, and "remind me in/at ..." reminders. They run in background threads,
# so they only fire while ALFRED is running.
import re, threading
from datetime import datetime, timedelta
from brain.registry import register, register_category
from brain.helpers import announce

register_category("timers", 'Timers, alarms, and timed reminders: "set a 10 minute timer", "wake me at 7am", '
                  '"remind me in 20 minutes to stretch", "remind me at 5pm to call mom"; list or cancel them.')

_timers = []  # dicts: label, due (datetime), timer (threading.Timer)
_lock = threading.Lock()

_UNITS = {"h": 3600, "hr": 3600, "hour": 3600, "m": 60, "min": 60, "minute": 60, "s": 1, "sec": 1, "second": 1}

def _parse_duration(text: str) -> int | None:
    """'10 minutes', '1h30m', '1 hour 15 min', '90 seconds', '2.5 hours', bare '10' (= minutes)."""
    text = str(text).lower().strip()
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return int(float(text) * 60)
    if text in ("half an hour", "half hour"):
        return 1800
    total = 0
    for num, unit in re.findall(r"(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)(?![a-z])", text):
        total += float(num) * _UNITS[unit.rstrip("s") if unit not in ("s",) else "s"]
    return int(total) or None

def _parse_clock(text: str) -> datetime | None:
    """'7am', '7:30 pm', '19:00', 'noon' -> next occurrence of that time."""
    text = str(text).lower().strip().replace(".", "")
    if text == "noon":
        text = "12pm"
    if text == "midnight":
        text = "12am"
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", text)
    if not m:
        return None
    hour, minute, ampm = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ampm == "pm" and hour != 12:
        hour += 12
    if ampm == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    now = datetime.now()
    due = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return due if due > now else due + timedelta(days=1)

def _start(label: str, due: datetime) -> None:
    entry = {"label": label, "due": due}
    def fire():
        with _lock:
            if entry in _timers:
                _timers.remove(entry)
        announce(label)
    t = threading.Timer((due - datetime.now()).total_seconds(), fire)
    t.daemon = True
    entry["timer"] = t
    with _lock:
        _timers.append(entry)
    t.start()

def _fmt_left(due: datetime) -> str:
    secs = max(0, int((due - datetime.now()).total_seconds()))
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    return " ".join(p for p in (f"{h}h" if h else "", f"{m}m" if m else "", f"{s}s" if s and not h else "") if p) or "0s"

# ── Tools ─────────────────────────────────────────────────────────────────────

def _set_timer(duration: str, label: str = "") -> str:
    secs = _parse_duration(duration)
    if not secs:
        return f"I couldn't understand the duration '{duration}'."
    label = label or f"Your {duration} timer is done."
    _start(label, datetime.now() + timedelta(seconds=secs))
    h, rem = divmod(secs, 3600)
    m, s = divmod(rem, 60)
    nice = " ".join(p for p in (f"{h}h" if h else "", f"{m}m" if m else "", f"{s}s" if s else "") if p)
    return f"Timer set for {nice}."

def _set_alarm(time: str, label: str = "") -> str:
    due = _parse_clock(time)
    if not due:
        return f"I couldn't understand the time '{time}'."
    label = label or f"Alarm: it's {due.strftime('%-I:%M %p')}."
    _start(label, due)
    day = "tomorrow" if due.date() > datetime.now().date() else "today"
    return f"Alarm set for {due.strftime('%-I:%M %p')} {day}."

def _list_timers() -> str:
    with _lock:
        items = sorted(_timers, key=lambda e: e["due"])
    if not items:
        return "No timers or alarms running."
    return "\n".join(f"{i}. {e['label']} ({e['due'].strftime('%-I:%M %p')}, in {_fmt_left(e['due'])})"
                     for i, e in enumerate(items, 1))

def _cancel_timer(which: str = "all") -> str:
    with _lock:
        items = sorted(_timers, key=lambda e: e["due"])
        if str(which).lower() in ("all", "everything", ""):
            targets = items
        elif str(which).isdigit() and 1 <= int(which) <= len(items):
            targets = [items[int(which) - 1]]
        else:
            targets = [e for e in items if str(which).lower() in e["label"].lower()]
        for e in targets:
            e["timer"].cancel()
            _timers.remove(e)
    if not targets:
        return f"No timer matching '{which}'."
    return f"Cancelled {len(targets)} timer{'s' if len(targets) != 1 else ''}."

def active_summary() -> str:
    """Used by the daily briefing."""
    return _list_timers()

register("set_timer",
    'Countdown timer or "remind me IN <duration>". Needs: duration (str, e.g. "10 minutes", "1h30m"). '
    'Optional: label (str, the reminder text). Examples: "set a 10 minute timer" → {"action": "set_timer", "duration": "10 minutes"}, '
    '"remind me in 20 minutes to stretch" → {"action": "set_timer", "duration": "20 minutes", "label": "Time to stretch"}',
    _set_timer)
register("set_alarm",
    'Alarm or "remind me AT <clock time>". Needs: time (str, e.g. "7am", "5:30 pm"). Optional: label (str). '
    'Examples: "wake me up at 7am" → {"action": "set_alarm", "time": "7am"}, '
    '"remind me at 5pm to call mom" → {"action": "set_alarm", "time": "5pm", "label": "Call mom"}',
    _set_alarm)
register("list_timers",
    'Show running timers and alarms. Example: "what timers do I have" → {"action": "list_timers"}',
    _list_timers)
register("cancel_timer",
    'Cancel timers/alarms. Optional: which (str: "all", a number from the list, or words from its label). '
    'Example: "cancel the stretch reminder" → {"action": "cancel_timer", "which": "stretch"}',
    _cancel_timer)
