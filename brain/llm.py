# brain/llm.py
import ollama
from pathlib import Path

class LLM:
    def __init__(self, model: str):
        self.model = model
        self.history = []
        self.system_prompt = self._load_system_prompt()

    def _load_system_prompt(self) -> str:
        path = Path("system_prompt.txt")
        if path.exists() and path.read_text().strip():
            return path.read_text().strip()
        return "You are Alfred, a helpful local assistant."

    def load_history(self, history: list):
        """Called by main.py after memory is initialized."""
        self.history = history

    def ask_llm(self, request: str) -> str:
        self.history.append({"role": "user", "content": request})
        try:
            response = ollama.chat(
                model=self.model,
                messages=[{"role": "system", "content": self.system_prompt}] + self.history
            )
            reply = response["message"]["content"]
            self.history.append({"role": "assistant", "content": reply})
            return reply
        except Exception as e:
            return f"{e}"