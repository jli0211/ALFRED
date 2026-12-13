# brain/llm.py
import ollama
from datetime import datetime
from pathlib import Path

# prompts/system_prompt.txt, resolved from this file so it works from any CWD
PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "system_prompt.txt"

class LLM:
    def __init__(self, model: str, host: str | None = None, num_ctx: int = 8192, think: bool = False,
                 keep_alive: str | int = "60m", history_chars: int = 2500):
        self.model = model
        self.client = ollama.Client(host=host) if host else ollama.Client()
        self.options = {"num_ctx": num_ctx}
        self.think = think
        self.keep_alive = keep_alive  # how long Ollama keeps the model in memory after a request
        self.history = []            # everything said this session (saved to memory.json)
        self.history_chars = history_chars  # but only the most recent ~this many characters are SENT to the model
        self.system_prompt = self._load_system_prompt()
        self.last_error = None         # set when the last chat reply failed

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

    def _recent_history(self) -> list:
        """The newest messages that fit in the character budget (~4 characters per token).
        Why: the model re-reads every message it's sent, every time (~0.8s per 100 tokens on an M2),
        so sending all of history makes each reply slower as the conversation grows."""
        kept, used = [], 0
        for msg in reversed(self.history):            # walk from newest to oldest
            used += len(msg["content"])
            if used > self.history_chars and kept:    # always keep at least the newest message
                break
            kept.append(msg)
        kept.reverse()                                # back to oldest-first, the order the model expects
        while kept and kept[0]["role"] != "user":     # start on a user turn, not mid-exchange
            kept.pop(0)
        return kept

    @staticmethod
    def _with_clock(messages: list) -> list:
        """The model has no clock: asked the time, it guesses. So the NEWEST user message is sent with
        the current date and time attached (only in what's sent; history keeps your exact words).
        Why the last message and not the system prompt: the model re-reads only what changed since the
        last request, and the system prompt comes first, so changing it every minute would make it
        re-read the whole conversation each time. Changing the last message costs almost nothing."""
        if not messages or messages[-1]["role"] != "user":
            return messages
        now = datetime.now().strftime("%A, %B %-d, %Y, %-I:%M %p")   # e.g. Sunday, December 13, 2026, 6:14 PM
        last = {**messages[-1], "content": f"{messages[-1]['content']}\n\n[Current local time: {now}]"}
        return messages[:-1] + [last]

    def add_exchange(self, request: str, reply: str, max_reply_chars: int = 300) -> None:
        """Record a tool's result in history. Long tool output (tennis tables, file lists) is shortened:
        you already saw it in full, and the model only needs the gist to follow up."""
        if len(reply) > max_reply_chars:
            kept = reply[:max_reply_chars].rsplit("\n", 1)[0]   # cut at a line break, not mid-line
            reply = kept + f"\n[... {len(reply) - len(kept):,} more characters were shown to the user]"
        self.history.append({"role": "user", "content": request})
        self.history.append({"role": "assistant", "content": reply})

    def ask_llm(self, request: str, on_token=None) -> str:
        """Chat reply. With on_token, the reply is STREAMED: Ollama sends it a few characters at a time
        as the model writes, and on_token(text) is called for each piece, so you can show it right away
        instead of waiting for the whole answer. The full reply is still returned at the end."""
        self.history.append({"role": "user", "content": request})
        self.last_error = None
        try:
            stream = self.client.chat(
                model=self.model,
                messages=[{"role": "system", "content": self.system_prompt}] + self._with_clock(self._recent_history()),
                options=self.options,
                think=self.think,
                keep_alive=self.keep_alive,
                stream=True,          # get a generator of small chunks instead of one final message
            )
            pieces = []
            for chunk in stream:
                text = chunk["message"]["content"]
                if text:
                    pieces.append(text)
                    if on_token:
                        on_token(text)
            reply = "".join(pieces)
            self.history.append({"role": "assistant", "content": reply})
            return reply
        except Exception as e:
            self.history.pop()        # don't leave a question with no answer in history
            self.last_error = str(e)
            return f"Ollama error: {e}"
