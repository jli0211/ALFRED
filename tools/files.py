# tools/files.py
import os
from pathlib import Path
from brain.registry import register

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

def _write(path: str, content: str) -> str:
    try:
        p = Path(path).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return f"Written to {path}"
    except Exception as e:
        return f"Write failed: {e}"

# ── Append ───────────────────────────────────────────────────────────────────

def _append(path: str, content: str) -> str:
    try:
        p = Path(path).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a") as f:
            f.write(content + "\n")
        return f"Appended to {path}"
    except Exception as e:
        return f"Append failed: {e}"

# ── Delete ───────────────────────────────────────────────────────────────────

def _delete(path: str) -> str:
    try:
        p = Path(path).expanduser()
        if not p.exists():
            return f"File not found: {path}"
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

# ── Register ─────────────────────────────────────────────────────────────────

register(
    "read_file",
    'Read the contents of a file. Needs: path (str). Example: user says "read ~/notes.txt" → {"action": "read_file", "path": "~/notes.txt"}',
    _read
)
register(
    "write_file",
    'Write content to a file, creating it if needed. Needs: path (str), content (str). Example: {"action": "write_file", "path": "~/note.txt", "content": "hello"}',
    _write
)
register(
    "append_file",
    'Append content to an existing file. Needs: path (str), content (str). Example: {"action": "append_file", "path": "~/log.txt", "content": "new entry"}',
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