# tools/screen.py
# "What's on my screen?" — screenshot + the model's image understanding (qwen3.5 supports vision).
import subprocess, tempfile, os
from brain.registry import register, register_category

register_category("screen", 'Look at and understand what is on the user\'s screen right now: "what\'s on my screen", '
                  '"explain this error", "read this to me", "help me with what I\'m looking at".')

_llm = None
MAX_SIDE = 1280  # downscale Retina screenshots: far fewer image tokens, much faster

def init(llm):
    global _llm
    _llm = llm

def _look_at_screen(question: str = "Describe what's on my screen.") -> str:
    path = os.path.join(tempfile.gettempdir(), "alfred_screen.jpg")
    try:
        # -x: no shutter sound, -m: main display only, -t jpg: smaller file
        r = subprocess.run(["screencapture", "-x", "-m", "-t", "jpg", path], capture_output=True, text=True)
        if r.returncode != 0 or not os.path.exists(path):
            return ("I couldn't take a screenshot. Give your terminal app Screen Recording permission in "
                    "System Settings → Privacy & Security → Screen Recording, then restart it.")
        subprocess.run(["sips", "-Z", str(MAX_SIDE), path], capture_output=True)
        return _llm.complete(
            f"This is a screenshot of my screen. {question} Be concise and specific.",
            images=[path], max_tokens=400,
        ).strip()
    finally:
        if os.path.exists(path):
            os.remove(path)

register("look_at_screen",
    'Look at the screen and answer about it. Optional: question (str). '
    'Examples: "what\'s on my screen" → {"action": "look_at_screen"}, '
    '"explain this error" → {"action": "look_at_screen", "question": "Explain the error shown and how to fix it."}',
    _look_at_screen)
