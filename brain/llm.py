# brain/llm.py
import ollama
from pathlib import Path

# prompts/system_prompt.txt, resolved from this file so it works from any CWD
PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "system_prompt.txt"

class LLM:
    def __init__(self, model: str, host: str | None = None, num_ctx: int = 8192, think: bool = False,
                 keep_alive: str | int = "60m"):
        self.model = model
        self.client = ollama.Client(host=host) if host else ollama.Client()
        self.options = {"num_ctx": num_ctx}
        self.think = think
        self.keep_alive = keep_alive  # how long Ollama keeps the model in memory after a request
        self.history = []
        self.system_prompt = self._load_system_prompt()

    def _load_system_prompt(self) -> str:
        if PROMPT_PATH.exists() and PROMPT_PATH.read_text().strip():
            return PROMPT_PATH.read_text().strip()
        return "You are Alfred, a helpful local assistant."

    def load_history(self, history: list):
        """Called by main.py after memory is initialized."""
        self.history = history

    def complete(self, prompt: str, max_tokens: int | None = None, images: list[str] | None = None,
                 format: str | dict | None = None, temperature: float | None = None) -> str:
        """One-off call that doesn't touch conversation history (for summaries etc.).
        images: file paths, for vision models like qwen3.5.
        format: "json" or a JSON schema to force structured output; temperature 0 = same answer every time."""
        try:
            user_msg = {"role": "user", "content": prompt}
            if images:
                user_msg["images"] = images
            response = self.client.chat(
                model=self.model,
                messages=[{"role": "system", "content": self.system_prompt}, user_msg],
                options={**self.options, **({"num_predict": max_tokens} if max_tokens else {}),
                         **({"temperature": temperature} if temperature is not None else {})},
                **({"format": format} if format else {}),
                think=self.think,
                keep_alive=self.keep_alive,
            )
            return response["message"]["content"]
        except Exception as e:
            return f"{e}"

    def ask_llm(self, request: str) -> str:
        self.history.append({"role": "user", "content": request})
        try:
            response = self.client.chat(
                model=self.model,
                messages=[{"role": "system", "content": self.system_prompt}] + self.history,
                options=self.options,
                think=self.think,
                keep_alive=self.keep_alive,
            )
            reply = response["message"]["content"]
            self.history.append({"role": "assistant", "content": reply})
            return reply
        except Exception as e:
            return f"{e}"
