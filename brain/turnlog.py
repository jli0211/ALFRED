# brain/turnlog.py
# One line per message in logs/turns.jsonl: what you said, what ALFRED did, how long each stage took,
# and whether you flagged it as wrong with /bad. This file is the raw material for teaching ALFRED.
import json
from datetime import datetime
from pathlib import Path

LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "turns.jsonl"


def log_turn(user_input: str, result: dict, reply: str, timings: dict, via: str = "") -> None:
    """Append one turn.
    result:  the planner's decision, e.g. {"action": "set_timer", "seconds": 600}
    timings: seconds per stage, e.g. {"plan": 0.8, "act": 2.1}; the total is added for you."""
    entry = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "input": user_input,
        "action": result.get("action"),
        "via": via,                                # how it was decided: shortcut, router, LLM...
        "args": {k: v for k, v in result.items() if k != "action"},
        "reply": (reply or "")[:500],              # keep the log small; long tennis tables get cut
        "timings": {k: round(v, 2) for k, v in timings.items()},
        "total_s": round(sum(timings.values()), 2),
        "bad": False,
        "correction": None,
    }
    LOG_PATH.parent.mkdir(exist_ok=True)
    with LOG_PATH.open("a") as f:                  # "a" = append: add to the end, never rewrite
        f.write(json.dumps(entry) + "\n")


def mark_last_bad(correction: str | None = None) -> dict | None:
    """Flag the most recent turn as wrong (optionally with what you meant). Returns that turn, or None."""
    if not LOG_PATH.exists():
        return None
    lines = LOG_PATH.read_text().splitlines()
    if not lines:
        return None
    last = json.loads(lines[-1])
    last["bad"] = True
    last["correction"] = correction or None
    lines[-1] = json.dumps(last)
    LOG_PATH.write_text("\n".join(lines) + "\n")
    return last
