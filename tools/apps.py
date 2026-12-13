# tools/apps.py
import subprocess
from brain.registry import register, register_category

register_category("apps", 'Open or close/quit an application (Safari, Spotify, Notes, Chrome...).')
from brain import os_context

def _open(target: str) -> str:
    try:
        if os_context.is_mac():
            result = subprocess.run(["open", "-a", target], capture_output=True, text=True)
        elif os_context.is_windows():
            result = subprocess.run(["start", target], shell=True, capture_output=True, text=True)
        elif os_context.is_linux():
            result = subprocess.run([target.lower()], capture_output=True, text=True)
        
        return f"Opened {target}" if result.returncode == 0 else f"Couldn't open {target}: {result.stderr.strip()}"
    except Exception as e:
        return f"Open failed: {e}"

def _close(target: str) -> str:
    try:
        if os_context.is_mac():
            result = subprocess.run(
                ["osascript", "-e", f'quit app "{target}"'],
                capture_output=True, text=True
            )
        elif os_context.is_windows():
            result = subprocess.run(
                ["taskkill", "/IM", f"{target}.exe", "/F"],
                capture_output=True, text=True
            )
        elif os_context.is_linux():
            result = subprocess.run(
                ["pkill", "-f", target],
                capture_output=True, text=True
            )

        return f"Closed {target}" if result.returncode == 0 else f"Couldn't close {target}: {result.stderr.strip()}"
    except Exception as e:
        return f"Close failed: {e}"

register(
    "open",
    'Open an app. Needs: target (app name). Example: "open Spotify" → {"action": "open", "target": "Spotify"}',
    _open
)
register(
    "close",
    'Close an app. Needs: target (app name). Example: "close Chrome" → {"action": "close", "target": "Chrome"}',
    _close
)