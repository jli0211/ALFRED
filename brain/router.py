# brain/router.py
# Fast routing by similarity instead of by asking the LLM.
#
# How it works:
#   1. Every example phrase ("play some Taylor Swift" -> play_music) is turned into an embedding:
#      a list of 768 numbers that captures its meaning. Similar meanings -> similar numbers.
#   2. A new message is embedded the same way (~40ms) and compared with every example.
#   3. If the best-matching action clearly beats the runner-up, we use it. Otherwise we say
#      "not sure" and the planner falls back to the (slower, smarter) LLM.
#   4. Corrections you make with /bad become new examples, so ALFRED improves as you use him.
import hashlib, json, math, re, time
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES_PATH = ROOT / "brain" / "router_examples.yaml"
LEARNED_PATH = ROOT / "logs" / "learned_examples.jsonl"
CACHE_PATH = ROOT / "logs" / ".router_cache.json"
PREFIX = "classification: "  # nomic-embed-text works best when told what the embedding is for


def _cosine(a: list, b: list) -> float:
    """Similarity of two embeddings: 1 = same meaning, ~0 = unrelated."""
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)))


class Router:
    def __init__(self, client, model: str = "nomic-embed-text", min_score: float = 0.60,
                 min_margin: float = 0.06, keep_alive="60m"):
        self.client, self.model, self.keep_alive = client, model, keep_alive
        self.min_score = min_score    # best match must be at least this similar...
        self.min_margin = min_margin  # ...and beat the best *other* action by at least this much
        self.examples: list[tuple[str, str]] = []   # (phrase, action)
        self.vectors: list[list[float]] = []

    # ── building the example set ─────────────────────────────────────────────

    def _embed(self, texts: list[str]) -> list[list[float]]:
        r = self.client.embed(model=self.model, input=[PREFIX + t for t in texts], keep_alive=self.keep_alive)
        return r["embeddings"]

    def load(self, actions: dict) -> None:
        """actions: the registry (action -> meta). Examples come from three places:
        router_examples.yaml, the quoted examples in each tool's description, and your /bad corrections."""
        valid = set(actions) | {"chat", "exit"}
        examples = []
        seed = yaml.safe_load(EXAMPLES_PATH.read_text()) or {}
        for action, phrases in seed.items():
            examples += [(p, action) for p in phrases or []]
        for action, meta in actions.items():   # e.g. '"open Spotify" → {"action": "open", ...}'
            examples += [(p, action) for p in re.findall(r'"([^"]{3,})"\s*→', meta.get("description", ""))]
        examples += self._learned()
        # de-duplicate, drop actions that no longer exist; learned examples come last so they win ties
        seen = {}
        for phrase, action in examples:
            if action in valid:
                seen[phrase.lower().strip()] = (phrase, action)
        self.examples = list(seen.values())
        self.vectors = self._cached_embeddings([p for p, _ in self.examples])

    def _cached_embeddings(self, phrases: list[str]) -> list[list[float]]:
        """Embedding ~250 phrases takes a second or two; skip it at startup when nothing changed."""
        key = hashlib.sha256(json.dumps([self.model, PREFIX, phrases]).encode()).hexdigest()
        try:
            cache = json.loads(CACHE_PATH.read_text())
            if cache["key"] == key:
                return cache["vectors"]
        except (OSError, ValueError, KeyError):
            pass
        vectors = self._embed(phrases)
        CACHE_PATH.parent.mkdir(exist_ok=True)
        CACHE_PATH.write_text(json.dumps({"key": key, "vectors": vectors}))
        return vectors

    def _learned(self) -> list[tuple[str, str]]:
        if not LEARNED_PATH.exists():
            return []
        rows = [json.loads(line) for line in LEARNED_PATH.read_text().splitlines() if line.strip()]
        return [(r["text"], r["action"]) for r in rows]

    def learn(self, text: str, action: str) -> None:
        """Add a corrected example now (no restart needed) and save it for next time."""
        self.examples.append((text, action))
        self.vectors.append(self._embed([text])[0])
        LEARNED_PATH.parent.mkdir(exist_ok=True)
        with LEARNED_PATH.open("a") as f:
            f.write(json.dumps({"text": text, "action": action,
                                "time": time.strftime("%Y-%m-%dT%H:%M:%S")}) + "\n")

    # ── routing ──────────────────────────────────────────────────────────────

    def scores(self, text: str) -> dict[str, tuple[float, str]]:
        """Score per action = average similarity of its 2 closest examples (one lucky match isn't enough),
        plus the single closest example, for explaining the choice."""
        v = self._embed([text])[0]
        per: dict[str, list[tuple[float, str]]] = {}
        for (phrase, action), ev in zip(self.examples, self.vectors):
            per.setdefault(action, []).append((_cosine(v, ev), phrase))
        out = {}
        for action, sims in per.items():
            top = sorted(sims, reverse=True)[:2]
            out[action] = (sum(s for s, _ in top) / len(top), top[0][1])
        return out

    def route(self, text: str, k: int = 4) -> dict:
        """{"action": the action if confident else None, "candidates": top-k actions, best first, ...}"""
        ranked = sorted(self.scores(text).items(), key=lambda kv: kv[1][0], reverse=True)
        (a1, (s1, p1)), (a2, (s2, _)) = ranked[0], ranked[1]
        confident = s1 >= self.min_score and (s1 - s2) >= self.min_margin
        return {"action": a1 if confident else None, "guess": a1, "score": round(s1, 3),
                "margin": round(s1 - s2, 3), "runner_up": a2, "nearest": p1,
                "candidates": [a for a, _ in ranked[:k]]}
