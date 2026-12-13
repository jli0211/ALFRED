# brain/planner.py
#
# Two-stage routing keeps the prompts short (and fast) as ALFRED gains tools:
#   1. pick a category (apps, files, music, ...) from one-line summaries, or chat/exit
#   2. pick the exact tool + its arguments from only that category's tools
import ollama, json, re
from brain.registry import get_all, get_categories, get_in_category

# Obvious searches skip the model entirely: saves 1-17s per search.
_SEARCH_RE = re.compile(
    r"^\s*(?:please\s+)?(?:search(?:\s+the\s+web|\s+online|\s+google)?(?:\s+for)?|look\s+up|google)\s+(?!(?:for\s+)?(?:my\s|the\s+file))(.+?)[?.!\s]*$",  # "search for my notes" goes to the model
    re.IGNORECASE,
)

_CHAT = ('"chat": Anything you can answer yourself: explanations, facts, coding help, advice, '
         'writing, conversation. When unsure, choose "chat".')
_EXIT = '"exit": User wants to quit ALFRED (bye, goodbye, quit, exit).'

class Planner:
    def __init__(self, model: str = "llama3", host: str | None = None, num_ctx: int = 8192,
                 keep_alive: str | int = "60m"):
        self.model = model
        self.keep_alive = keep_alive
        self.num_ctx = num_ctx  # match LLM so Ollama doesn't reload the model between calls
        self.client = ollama.Client(host=host) if host else ollama.Client()

    def _ask(self, system: str, user_input: str, fmt) -> dict:
        response = self.client.chat(
            model=self.model,
            messages=[{"role": "system", "content": system},
                      {"role": "user",   "content": user_input}],
            format=fmt,                  # Ollama constrains output to valid JSON
            options={"temperature": 0, "num_ctx": self.num_ctx},  # deterministic classification
            think=False,                 # skip reasoning models' slow "thinking" step
            keep_alive=self.keep_alive,  # keep the model loaded between messages
        )
        raw = response["message"]["content"].strip()
        # safety net in case a model still wraps output in ``` fences
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.MULTILINE).strip()
        return json.loads(raw)

    # ── Stage 1: category ────────────────────────────────────────────────────

    def _pick_category(self, user_input: str) -> str:
        cats = get_categories()
        lines = ["You route requests for ALFRED, a personal assistant on the user's computer.",
                 "Pick the ONE category that fits the request. Return ONLY JSON: {\"category\": \"...\"}\n",
                 "Categories:"]
        lines += [f'  - "{name}": {desc}' for name, desc in cats.items()]
        lines += [f"  - {_CHAT}", f"  - {_EXIT}"]
        # a JSON schema with an enum makes it impossible to return a made-up category
        schema = {"type": "object",
                  "properties": {"category": {"type": "string", "enum": [*cats, "chat", "exit"]}},
                  "required": ["category"]}
        return self._ask("\n".join(lines), user_input, schema).get("category", "chat")

    # ── Stage 2: tool + arguments ────────────────────────────────────────────

    def _pick_tool(self, category: str, user_input: str) -> dict:
        tools = get_in_category(category)
        lines = ["You turn a request into a tool call. Return ONLY a JSON object.\n",
                 "Available actions:"]
        lines += [f'  - "{a}": {m["description"]}' for a, m in tools.items()]
        lines += [f"  - {_CHAT}",
                  "\nReturn format: {\"action\": \"...\", ...extra fields...}",
                  "Only include the fields the action needs. No markdown, no explanation."]
        result = self._ask("\n".join(lines), user_input, "json")
        if not isinstance(result, dict) or result.get("action") not in tools:
            return {"action": "chat"}  # invented or missing action
        if tools[result["action"]].get("raw_input"):
            result["request"] = user_input  # the user's exact words, not a paraphrase
        return result

    def decision(self, user_input: str) -> dict:
        m = _SEARCH_RE.match(user_input)
        if m and "search" in get_all():
            return {"action": "search", "query": m.group(1).strip()}
        for action, meta in get_all().items():  # tool-provided keyword shortcuts skip the model
            try:
                if meta.get("shortcut") and meta["shortcut"](user_input):
                    return {"action": action, "request": user_input}
            except Exception:
                pass
        try:
            category = self._pick_category(user_input)
            if category in ("chat", "exit"):
                return {"action": category}
            return self._pick_tool(category, user_input)
        except Exception:
            return {"action": "chat"}
