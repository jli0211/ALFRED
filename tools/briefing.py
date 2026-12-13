# tools/briefing.py
# "Good morning": weather, your notes, running timers, and headlines in one short briefing.
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
import requests
from brain.registry import register, register_category

register_category("briefing", 'A daily briefing / catch-up: "good morning", "brief me", "what\'s my day look like", '
                  '"catch me up" (weather + notes + timers + headlines together).')

_llm = None
_location = ""  # from config.yaml home_location; blank = guess from your IP

def init(llm, location: str = ""):
    global _llm, _location
    _llm, _location = llm, location or ""

def _weather() -> str:
    try:
        r = requests.get(f"https://wttr.in/{requests.utils.quote(_location)}",
                         params={"format": "%l: %C, %t (feels like %f), wind %w, humidity %h"}, timeout=6)
        return r.text.strip()
    except Exception:
        return "unavailable"

def _headlines() -> str:
    try:
        import re
        from ddgs import DDGS
        results = DDGS().news("world news", max_results=10, timelimit="d")
        # drop news-section landing pages like "Tucson Nation & World News | tucson.com"
        stories = [r for r in results
                   if not re.search(r"\||\bheadlines\b|news\s*$", r["title"], re.IGNORECASE)]
        return "\n".join(f"- {r['title']} ({r.get('source', '')})" for r in stories[:4]) or "unavailable"
    except Exception:
        return "unavailable"

NOTE_DAYS = 30  # only notes saved in the last month; older ones are usually stale

def _notes() -> str:
    try:
        import memory.memory as mem
        cutoff = datetime.now() - timedelta(days=NOTE_DAYS)
        recent = [n for n in mem._load().get("notes", [])
                  if datetime.fromisoformat(n["created"]) >= cutoff]
        return "\n".join(f"- [saved {n['created'][:10]}] {n['content']}" for n in recent) or "none"
    except Exception:
        return "unavailable"

def _timers() -> str:
    try:
        import tools.timers as t
        return t.active_summary()
    except Exception:
        return "none"

def _tennis() -> str:
    try:
        import tools.tennis as tn
        return tn.briefing_facts()
    except Exception:
        return ""

def _briefing() -> str:
    # fetch the slow parts at the same time
    with ThreadPoolExecutor() as pool:
        weather, headlines, tennis = pool.submit(_weather), pool.submit(_headlines), pool.submit(_tennis)
        weather, headlines, tennis = weather.result(), headlines.result(), tennis.result()
    now = datetime.now()
    facts = (f"Now: {now.strftime('%A, %B %-d, %-I:%M %p')}\n"
             f"Weather: {weather}\n"
             f"Saved notes/appointments (with the date each was saved):\n{_notes()}\n"
             f"Running timers/alarms: {_timers()}\n"
             f"Headlines:\n{headlines}"
             + (f"\nTennis paper trading (exact figures):\n{tennis}" if tennis else ""))
    return _llm.complete(
        "Give me a short spoken-style daily briefing, like a sharp personal butler, from these facts. "
        "Greet me for the time of day, then the weather, then anything in my notes that looks relevant for today or "
        "upcoming (skip old or irrelevant ones), timers if any, then 2-3 headlines in one line each. "
        + ("Then one or two sentences on my tennis paper trading: copy dollar amounts and names exactly as given, "
           "mention any ALERT line, and if it says there have been no updates, say plainly it has been stopped since that date. "
           "Under 120 words. " if tennis else "Under 90 words. ")
        + "No markdown headers.\n\n" + facts,
        max_tokens=300,
    ).strip()

register("briefing",
    'Daily briefing. No extra fields. Examples: "good morning" → {"action": "briefing"}, '
    '"brief me" → {"action": "briefing"}, "what\'s going on today" → {"action": "briefing"}',
    _briefing)
