# tools/terminal.py
# Turns a request into ONE shell command, shows it, and runs it only after you say yes.
import re, subprocess
from pathlib import Path
from brain.registry import register, register_category
from brain.helpers import confirm

register_category("terminal", 'Do something by running a shell/terminal command: "run ls", "how big is my Downloads folder", '
                  '"find all PDFs on my desktop", "what\'s my IP address", "git status in ~/GitHub/ALFRED", '
                  '"kill whatever is using port 3000", "install X with brew".')

_llm = None
TIMEOUT = 120
MAX_OUTPUT = 2000

# Patterns that get an extra warning before the yes/no question.
_RISKY = [r"\brm\b", r"\bsudo\b", r"\bmv\b", r"\bdd\b", r"\bmkfs", r"\bchmod\b", r"\bchown\b",
          r"\bkill(all)?\b", r"\bpkill\b", r">\s*[^&]", r"\bgit\s+(push|reset|clean)", r"\bshutdown\b", r"\breboot\b"]

def init(llm):
    global _llm
    _llm = llm

def _to_command(request: str) -> str:
    out = _llm.complete(
        "Convert this request into ONE macOS zsh command line. Reply with ONLY the command: "
        "no explanation, no markdown, no backticks. Prefer safe, read-only commands when possible. "
        f"Use ~ for the home folder.\n\nRequest: {request}",
        max_tokens=120,
    ).strip()
    out = re.sub(r"^```\w*\s*|\s*```$", "", out).strip()   # strip stray code fences
    return out.splitlines()[0].strip() if out else ""

def _run_command(request: str) -> str:
    cmd = _to_command(request)
    if not cmd:
        return "I couldn't work out a command for that."
    print(f"\n  $ {cmd}")
    if any(re.search(p, cmd) for p in _RISKY):
        print("  ⚠️  This command can change or delete things.")
    if not confirm("Run it?"):
        return "Okay, I didn't run it."
    try:
        r = subprocess.run(cmd, shell=True, executable="/bin/zsh", cwd=Path.home(),
                           capture_output=True, text=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return f"Stopped after {TIMEOUT}s: the command took too long."
    output = (r.stdout + ("\n" + r.stderr if r.stderr else "")).strip() or "(no output)"
    if len(output) > MAX_OUTPUT:
        output = output[:MAX_OUTPUT] + f"\n... ({len(output) - MAX_OUTPUT} more characters)"
    status = "" if r.returncode == 0 else f" (exit code {r.returncode})"
    return f"Ran `{cmd}`{status}:\n{output}"

register("run_command",
    'Run a terminal command. Needs: request (str: what the user wants done, in their words, or the literal command). '
    'ALFRED shows the command and asks before running it. '
    'Examples: "how big is my downloads folder" → {"action": "run_command", "request": "size of ~/Downloads"}, '
    '"run git status in ~/GitHub/ALFRED" → {"action": "run_command", "request": "git status in ~/GitHub/ALFRED"}',
    _run_command, raw_input=True)
