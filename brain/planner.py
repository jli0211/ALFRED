# brain/planner.py
import ollama, json, re
from brain.registry import get_all

class Planner:
    def __init__(self, model: str = "llama3", host: str | None = None, num_ctx: int = 8192):
        self.model = model
        self.num_ctx = num_ctx  # match LLM so Ollama doesn't reload the model between calls
        self.client = ollama.Client(host=host) if host else ollama.Client()

    def _build_system_prompt(self) -> str:
        tools = get_all()
        lines = ["You are an intent classifier. Return ONLY a JSON object.\n",
                 "Available actions:"]
        for action, meta in tools.items():
            lines.append(f'  - "{action}": {meta["description"]}')
        lines += [
            '  - "exit": User wants to quit ALFRED.',
            '  - "chat": Everything else, including questions you can answer yourself: '
            'explanations, facts, coding help, advice, writing, conversation. When unsure, choose "chat".',
            "\nReturn format: {\"action\": \"...\", ...extra fields...}",
            "No markdown, no explanation."
        ]
        return "\n".join(lines)

    def decision(self, user_input: str) -> dict:
        try:
            response = self.client.chat(
                model=self.model,
                messages=[
                    {"role": "system", "content": self._build_system_prompt()},
                    {"role": "user",   "content": user_input}
                ],
                format="json",               # Ollama constrains output to valid JSON
                options={"temperature": 0, "num_ctx": self.num_ctx},  # deterministic classification
                think=False,                 # skip reasoning models' slow "thinking" step
            )
            raw = response["message"]["content"].strip()
            # safety net in case a model still wraps output in ``` fences
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.MULTILINE).strip()
            result = json.loads(raw)
            if not isinstance(result, dict) or "action" not in result:
                return {"action": "chat"}
            # models sometimes invent actions (e.g. "explain"); treat those as chat
            if result["action"] not in get_all() and result["action"] not in ("exit", "chat"):
                return {"action": "chat"}
            return result
        except Exception:
            return {"action": "chat"}
