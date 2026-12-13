# brain/hud.py
# The orb's "nervous system": a tiny local web server that tells the orb page what ALFRED is doing.
#
# How it works (Server-Sent Events, SSE):
#   - The orb page (hud/index.html) opens http://127.0.0.1:<port>/events and keeps that connection open.
#   - Whenever ALFRED does something, main.py calls hud.emit(...). Each event is pushed down every open
#     connection as one line of JSON, and the page reacts (spin faster, pulse, show a caption...).
#   - It's one-way (ALFRED -> page), which is all the orb needs, and it's built into Python and every
#     browser, so there's nothing to install.
# The orb only listens: if the window is closed or the server can't start, ALFRED works exactly the same.
import json
import queue
import shutil
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PAGE = Path(__file__).resolve().parent.parent / "hud" / "index.html"

_clients: list[queue.Queue] = []      # one queue per open orb window
_lock = threading.Lock()
_state = {"type": "state", "state": "idle", "label": ""}   # replayed to windows that connect later
_info: dict = {"type": "info"}                              # model name etc., also replayed
_server = None


def emit(type_: str, **data) -> None:
    """Send an event to every open orb window. Safe to call even if the HUD is off (does nothing)."""
    global _state
    if _server is None:
        return
    event = {"type": type_, **data}
    if type_ == "state":
        _state = event
    elif type_ == "info":
        _info.update(event)
    with _lock:
        for q in _clients:
            q.put(event)


def state(name: str, label: str = "") -> None:
    """Shorthand: idle | listening | thinking | working | speaking | error."""
    emit("state", state=name, label=label)


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):    # keep the terminal clean: no line per request
        pass

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            body = PAGE.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/events":
            self._stream()
        else:
            self.send_error(404)

    def _stream(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")   # the SSE content type
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        q: queue.Queue = queue.Queue()
        with _lock:
            _clients.append(q)
        try:
            for event in (_info, _state):          # bring a fresh window up to date
                self._send(event)
            while True:
                try:
                    self._send(q.get(timeout=15))
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")   # comment line keeps the connection alive
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass                                    # window closed
        finally:
            with _lock:
                _clients.remove(q)

    def _send(self, event: dict):
        # SSE format: "data: <text>" then a blank line ends the event
        self.wfile.write(f"data: {json.dumps(event)}\n\n".encode())
        self.wfile.flush()


def start(port: int = 8765, open_window: bool = True) -> str | None:
    """Start the server in a background thread. Returns the URL, or None if it couldn't start."""
    global _server
    try:
        _server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)   # 127.0.0.1 = this Mac only
    except OSError:
        return None                                 # port taken (another ALFRED running?)
    _server.daemon_threads = True
    threading.Thread(target=_server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/"
    if open_window:
        # An orb window left open from last time reconnects by itself within ~3s (EventSource retries).
        # Only open a new window if none shows up, so restarting ALFRED doesn't pile up windows.
        def open_if_needed():
            time.sleep(3.5)
            if not _clients:
                open_orb(url)
        threading.Thread(target=open_if_needed, daemon=True).start()
    return url


def open_orb(url: str) -> None:
    """Open the orb in a bare window (Chrome's --app mode: no tabs or address bar), else a normal tab."""
    chrome = "/Applications/Google Chrome.app"
    if Path(chrome).exists() and shutil.which("open"):
        subprocess.Popen(["open", "-na", chrome, "--args", f"--app={url}", "--window-size=760,820"],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        webbrowser.open(url)
