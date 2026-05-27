# brain/planner.py
import ollama, json, re
from brain.registry import get_all

class Planner:
    def __init__(self, model: str = "llama3"):
        self.model = model

    def _build_system_prompt(self) -> str:
        tools = get_all()
        lines = ["You are an intent classifier. Return ONLY a JSON object.\n",
                 "Available actions:"]
        for action, meta in tools.items():
            lines.append(f'  - "{action}": {meta["description"]}')
        lines += [
            '  - "exit": User wants to quit ALFRED.',
            '  - "chat": Everything else.',
            "\nReturn format: {\"action\": \"...\", ...extra fields...}",
            "No markdown, no explanation."
        ]
        return "\n".join(lines)

    def decision(self, user_input: str) -> dict:
        try:
            response = ollama.chat(
                model=self.model,
                messages=[
                    {"role": "system", "content": self._build_system_prompt()},
                    {"role": "user",   "content": user_input}
                ]
            )
            raw = response["message"]["content"].strip()
            raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.MULTILINE).strip()
            return json.loads(raw)
        except Exception:
            return {"action": "chat"}