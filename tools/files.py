# tools/files.py
import os
from pathlib import Path
from brain.registry import register, register_category

register_category("files", 'Read, create, write, append to, summarize, list, copy, move, or delete files and folders; add text to the file being written.')
import memory.memory as mem
_llm = None

def init(llm):
    global _llm
    _llm = llm

# ── Read ─────────────────────────────────────────────────────────────────────

def _read(path: str) -> str:
    try:
        p = Path(path).expanduser()
        if not p.exists():
            return f"File not found: {path}"
        if not p.is_file():
            return f"Not a file: {path}"

        if p.suffix.lower() == ".docx":
            from docx import Document
            doc = Document(p)
            return "\n".join(para.text for para in doc.paragraphs if para.text.strip())

        return p.read_text()
    except Exception as e:
        return f"Read failed: {e}"

# ── Write ────────────────────────────────────────────────────────────────────

def _write(path: str, content: str = "") -> str:
    try:
        p = Path(path).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        mem.set_active_file(str(p))  # set as active file
        return f"Created {path}"
    except Exception as e:
        return f"Write failed: {e}"

def _append(path: str = None, content: str = "") -> str:
    try:
        # use active file if no path given
        if not path:
            path = mem.get_active_file()
            if not path:
                return "No active file — please specify a path."
        
        p = Path(path).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a") as f:
            f.write(content + "\n")
        mem.set_active_file(str(p))  # keep it as active file
        return f"Added to {path}"
    except Exception as e:
        return f"Append failed: {e}"

# ── Delete ───────────────────────────────────────────────────────────────────

def _delete(path: str) -> str:
    try:
        p = Path(path).expanduser()
        if not p.exists():
            p = Path(f"~/Desktop/{path}").expanduser()
        if not p.exists():
            return f"File not found: {path}"
        # clear active file if it's the one being deleted
        if str(p) == mem.get_active_file():
            mem.clear_active_file()
        p.unlink()
        return f"Deleted {path}"
    except Exception as e:
        return f"Delete failed: {e}"

# ── List ─────────────────────────────────────────────────────────────────────

def _list(path: str = ".") -> str:
    try:
        p = Path(path).expanduser()
        if not p.exists():
            return f"Path not found: {path}"
        if not p.is_dir():
            return f"Not a directory: {path}"
        items = sorted(p.iterdir(), key=lambda x: (x.is_file(), x.name))
        if not items:
            return f"Empty directory: {path}"
        lines = []
        for item in items:
            prefix = "📄" if item.is_file() else "📁"
            size = f"  {item.stat().st_size:,} bytes" if item.is_file() else ""
            lines.append(f"{prefix} {item.name}{size}")
        return "\n".join(lines)
    except Exception as e:
        return f"List failed: {e}"

# ── Summarize ────────────────────────────────────────────────────────────────

def _summarize(path: str) -> str:
    content = _read(path)
    if content.startswith("File not found") or content.startswith("Read failed"):
        return content
    if not _llm:
        return content  # fallback: just return raw content
    return _llm.ask_llm(
        f"Summarize the following file '{path}' concisely:\n\n{content[:4000]}"
    )
# ── Copy ─────────────────────────────────────────────────────────────────────

def _copy(path: str, destination: str) -> str:
    try:
        import shutil
        src = Path(path).expanduser()
        dst = Path(destination).expanduser()
        if not src.exists():
            # try active file
            active = mem.get_active_file()
            if active:
                src = Path(active)
            else:
                return f"File not found: {path}"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        return f"Copied to {destination}"
    except Exception as e:
        return f"Copy failed: {e}"
# ── Move ─────────────────────────────────────────────────────────────────────

def _move(path: str, destination: str) -> str:
    try:
        import shutil
        src = Path(path).expanduser()
        dst = Path(destination).expanduser()

        if not src.exists():
            # try prepending ~/Desktop if no full path given
            src = Path(f"~/Desktop/{path}").expanduser()
        if not src.exists():
            return f"File not found: {path}"

        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dst))
        mem.set_active_file(str(dst))  # update active file to new location
        return f"Moved to {destination}"
    except Exception as e:
        return f"Move failed: {e}"
# ── Register ─────────────────────────────────────────────────────────────────

register(
    "read_file",
    'Read the contents of a file. Needs: path (str). Example: user says "read ~/notes.txt" → {"action": "read_file", "path": "~/notes.txt"}',
    _read
)
register(
    "write_file",
    'Create a NEW file at a specific path. Only use when user explicitly names a new file to create. Example: "create story.txt on desktop" → {"action": "write_file", "path": "~/Desktop/story.txt", "content": ""}. Do NOT use this to add content to an existing file.',
    _write
)
register(
    "append_file",
    'Add content to the currently active file. Path is optional. Use this for ANY of these: adding sentences, writing to a file, continuing a story, "add this", "write this", "append this", text in quotes meant for a document. NEVER use search or remember for this. Examples: "add another sentence: she walked in" → {"action": "append_file", "content": "she walked in"}, "write this to file: hello" → {"action": "append_file", "content": "hello"}, \'\"She gets accepted\"\' → {"action": "append_file", "content": "She gets accepted"}',
    _append
)
register(
    "delete_file",
    'Delete a file. Needs: path (str). Example: user says "delete ~/old.txt" → {"action": "delete_file", "path": "~/old.txt"}',
    _delete
)
register(
    "list_files",
    'List files in a directory. Needs: path (str). Example: user says "list files in ~/Documents" → {"action": "list_files", "path": "~/Documents"}',
    _list
)
register(
    "summarize_file",
    'Summarize the contents of a file using AI. Needs: path (str). Example: user says "summarize ~/report.txt" → {"action": "summarize_file", "path": "~/report.txt"}',
    _summarize
)
register(
    "copy_file",
    'Copy a file to a new location or name. Needs: path (str, optional if active file set), destination (str). Example: "make a copy of Reality.txt called manifestation.txt" → {"action": "copy_file", "path": "~/Desktop/Reality.txt", "destination": "~/Desktop/manifestation.txt"}',
    _copy
)
register(
    "move_file",
    'Move or rename a file. Needs: path (str), destination (str). Example: "move manifestation.txt to Desktop/StudyHUD" → {"action": "move_file", "path": "~/Desktop/manifestation.txt", "destination": "~/Desktop/StudyHUD/manifestation.txt"}',
    _move
)