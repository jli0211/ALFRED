# brain/line_input.py
# Terminal-style editing for ALFRED's "You:" prompt: ↑/↓ history (kept between sessions), Ctrl-R search,
# Ctrl-A/E, Option+←/→ word jumps, and the other shortcuts your shell has.
#
# How: Python's built-in `readline` module. Just importing it upgrades input() with line editing.
# On macOS Python it's backed by libedit (Apple's version), which takes "bind ..." commands
# (the same syntax as an ~/.editrc file) instead of GNU readline's "set ..." syntax.
import atexit
from pathlib import Path

try:
    import readline
except ImportError:  # e.g. Windows without pyreadline: plain input() still works
    readline = None

HISTORY_PATH = Path(__file__).resolve().parent.parent / "logs" / ".input_history"
HISTORY_LENGTH = 1000

_LIBEDIT = readline is not None and "libedit" in (readline.__doc__ or "")

# (key sequence, editor command) for libedit. Emacs mode gives the standard shell keys; these fill the gaps.
# Write Escape as ^[ (NOT \e: Apple's libedit reads "\e" as a plain "e" and would bind the letter e itself).
_LIBEDIT_BINDINGS = [
    ("^R", "em-inc-search-prev"),      # Ctrl-R: search history as you type (Ctrl-R again = older match)
    ("^S", "em-inc-search-next"),      # Ctrl-S: search forward
    ("^W", "ed-delete-prev-word"),     # Ctrl-W: delete the word before the cursor
    ("^U", "em-kill-line"),            # Ctrl-U: delete the whole line
    ("^[[1;3D", "ed-prev-word"),       # Option+← (sent as ESC [1;3D by many terminals)
    ("^[[1;3C", "em-next-word"),       # Option+→
    ("^[b", "ed-prev-word"),           # Option+← (terminals that send ESC b)
    ("^[f", "em-next-word"),           # Option+→ (terminals that send ESC f)
    ("^[[3;3~", "em-delete-next-word"),  # Option+Delete (forward)
    ("^[^?", "ed-delete-prev-word"),   # Option+Backspace
]


def setup() -> None:
    """Turn on editing + history. Call once at startup."""
    if readline is None:
        return
    if _LIBEDIT:
        readline.parse_and_bind("bind -e")  # emacs-style keys, like zsh/bash by default
        for keys, command in _LIBEDIT_BINDINGS:
            readline.parse_and_bind(f"bind {keys} {command}")
    else:  # GNU readline (Linux, Homebrew Python): most shortcuts are already on by default
        readline.parse_and_bind("set editing-mode emacs")
        readline.parse_and_bind(r'"\e[1;3D": backward-word')
        readline.parse_and_bind(r'"\e[1;3C": forward-word')
    readline.set_history_length(HISTORY_LENGTH)
    try:
        readline.read_history_file(HISTORY_PATH)
    except (FileNotFoundError, OSError):
        pass
    atexit.register(_save)  # write history when ALFRED exits, however he exits


def _save() -> None:
    try:
        HISTORY_PATH.parent.mkdir(exist_ok=True)
        readline.write_history_file(HISTORY_PATH)
    except OSError:
        pass
