# brain/planner.py
#
# Decides what to do with a message, as cheaply as possible:
#   0. keyword shortcuts ("search X", tennis questions)           -> no model at all
#   1. embedding router (brain/router.py) finds the likely tools   -> ~40ms
#      - confident, and the tool needs no details (battery...)     -> done, no LLM
#      - otherwise ONE short LLM call that chooses among only the router's top candidates
#        (plus "chat") and fills in the details
#   2. if the router isn't available: the old two-stage LLM planner (category, then tool)
import ollama, inspect, json, re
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
                 keep_alive: str | int = "60m", router=None):
        self.model = model
        self.router = router    # brain.router.Router, or None to use the LLM-only planner
        self.last_via = ""      # how the last decision was made, for the turn log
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

    # ── Router path: one LLM call at most ────────────────────────────────────

    def _pick_among(self, candidates: list[str], user_input: str) -> dict:
        """One short LLM call: choose among a few likely tools (or chat) and fill in their fields."""
        tools = get_all()
        options = [a for a in candidates if a in tools]
        lines = ["You turn a request into a tool call for ALFRED, a personal assistant on the user's computer.",
                 "Pick the ONE action that fits. If none of the tools fits, use chat. Return ONLY a JSON object.\n",
                 "Available actions:"]
        lines += [f'  - "{a}": {tools[a]["description"]}' for a in options]
        lines += [f"  - {_CHAT}"] + ([f"  - {_EXIT}"] if "exit" in candidates else [])
        lines += ["\nReturn format: {\"action\": \"...\", ...extra fields...}",
                  "Only include the fields the action needs. No markdown, no explanation."]
        result = self._ask("\n".join(lines), user_input, "json")
        action = result.get("action") if isinstance(result, dict) else None
        if action in ("chat", "exit"):
            return {"action": action}
        if action not in options:
            return {"action": "chat"}  # invented or missing action
        if tools[action].get("raw_input"):
            result["request"] = user_input  # the user's exact words, not a paraphrase
        return result

    @staticmethod
    def _needs_details(action: str) -> bool:
        """True if the tool takes arguments (a timer needs a duration; battery needs nothing)."""
        handler = get_all()[action]["handler"]
        return bool(inspect.signature(handler).parameters)

    def _route(self, user_input: str) -> dict:
        r = self.router.route(user_input)
        action = r["action"]
        if action in ("chat", "exit"):
            self.last_via = f"router ({r['score']}, margin {r['margin']})"
            return {"action": action}
        if action and not self._needs_details(action):
            self.last_via = f"router ({r['score']}, margin {r['margin']})"
            return {"action": action}
        # confident but needs details -> check + fill just that tool; unsure -> choose among the top candidates
        candidates = [action] if action else [a for a in r["candidates"] if a != "chat"]
        self.last_via = ("router+LLM details" if action else "router shortlist+LLM") + f" {candidates}"
        return self._pick_among(candidates, user_input)

    def decision(self, user_input: str) -> dict:
        m = _SEARCH_RE.match(user_input)
        if m and "search" in get_all():
            self.last_via = "search shortcut"
            return {"action": "search", "query": m.group(1).strip()}
        for action, meta in get_all().items():  # tool-provided keyword shortcuts skip the model
            try:
                if meta.get("shortcut") and meta["shortcut"](user_input):
                    self.last_via = f"{action} shortcut"
                    return {"action": action, "request": user_input}
            except Exception:
                pass
        if self.router:
            try:
                return self._route(user_input)
            except Exception as e:  # e.g. the embedding model isn't installed: fall back below
                print(f"  (router unavailable: {e}; using the LLM planner)")
                self.router = None
        try:
            self.last_via = "LLM planner (2 calls)"
            category = self._pick_category(user_input)
            if category in ("chat", "exit"):
                return {"action": category}
            return self._pick_tool(category, user_input)
        except Exception:
            return {"action": "chat"}
