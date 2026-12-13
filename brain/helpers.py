# brain/helpers.py
# Small shared helpers for tools: AppleScript, notifications, yes/no confirmation.
import subprocess
from brain import hud

_speaker = None  # set by main.py when voice is on, so background alerts are spoken

def set_speaker(fn):
    global _speaker
    _speaker = fn

def osascript(script: str, *args: str, timeout: int = 15) -> tuple[bool, str]:
    """Run AppleScript. Pass user text as args (read with `on run argv`), never by
    pasting it into the script, so quotes in a message can't break or inject code."""
    r = subprocess.run(["osascript", "-e", script, *args],
                       capture_output=True, text=True, timeout=timeout)
    return r.returncode == 0, (r.stdout if r.returncode == 0 else r.stderr).strip()

def notify(title: str, message: str, sound: str = "Glass"):
    osascript(
        'on run argv\n'
        '  display notification (item 2 of argv) with title (item 1 of argv) sound name (item 3 of argv)\n'
        'end run', title, message, sound)

def announce(message: str):
    """Alert from a background thread (timers): terminal line + notification + voice."""
    print(f"\n\a⏰ ALFRED: {message}\nYou: ", end="", flush=True)
    hud.emit("alert", text=message)
    notify("ALFRED", message)
    if _speaker:
        try:
            _speaker(message)
        except Exception:
            pass

def confirm(question: str) -> bool:
    """Ask yes/no in the terminal. Anything but y/yes means no."""
    try:
        return input(f"\n{question} [y/N] ").strip().lower() in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        return False
