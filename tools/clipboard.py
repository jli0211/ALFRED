# tools/clipboard.py
import subprocess
from brain.registry import register, register_category

register_category("clipboard", 'Work with what the user copied: read it, or summarize/rewrite/translate/fix/explain '
                  'the copied text ("what I copied", "my clipboard", "this text I copied"); copy text to the clipboard.')

_llm = None
MAX_CHARS = 6000  # keep the prompt small enough to stay fast

def init(llm):
    global _llm
    _llm = llm

def _paste() -> str:
    return subprocess.run(["pbpaste"], capture_output=True, text=True).stdout

def _copy(text: str):
    subprocess.run(["pbcopy"], input=text, text=True)

def _clipboard(task: str = "") -> str:
    text = _paste().strip()
    if not text:
        return "Your clipboard is empty (or holds an image/file, which I can't read yet)."
    if not task or task.lower() in ("read", "show", "what is it"):
        return f"Your clipboard says:\n{text[:1500]}{'...' if len(text) > 1500 else ''}"
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS]
    result = _llm.complete(
        f"Task: {task}\n\nApply the task to the text below. Reply with ONLY the result, "
        f"no intro or explanation unless the task asks for one.\n\n---\n{text}"
    ).strip()
    _copy(result)
    return f"{result}\n\n(Copied to your clipboard.)"

def _copy_text(text: str) -> str:
    _copy(text)
    return "Copied to your clipboard."

register("clipboard",
    'Read or transform the copied text. Optional: task (str: what to do with it). '
    'Examples: "what\'s on my clipboard" → {"action": "clipboard"}, '
    '"summarize what I copied" → {"action": "clipboard", "task": "summarize"}, '
    '"translate my clipboard to Spanish" → {"action": "clipboard", "task": "translate to Spanish"}, '
    '"make the copied email more polite" → {"action": "clipboard", "task": "rewrite to be more polite"}',
    _clipboard)
register("copy_text",
    'Put given text on the clipboard. Needs: text (str). Example: "copy my address 12 Main St" → {"action": "copy_text", "text": "12 Main St"}',
    _copy_text)
