# tools/web.py
import requests
from brain.registry import register, register_category

register_category("web", 'Web search when the user says search/look up/google or asks for recent news; open/read a URL; current weather for a place.')

_llm = None
_home = ""   # config.yaml home_location: used when you don't name a place

def init(llm, home_location: str = ""):
    global _llm, _home
    _llm, _home = llm, home_location or ""

# ── Search ──────────────────────────────────────────────────────────────────

MAX_RESULTS = 4     # fewer results = less text for the model to read
MAX_BODY = 300      # chars kept per result snippet
_NEWS_WORDS = ("news", "latest", "recent", "today", "this week", "update", "announced")

def _search(query: str) -> str:
    try:
        from ddgs import DDGS
        ddgs = DDGS()
        results = []
        # news-style questions go to DuckDuckGo News first (dated, recent articles)
        if any(w in query.lower() for w in _NEWS_WORDS):
            try:
                for r in ddgs.news(query, max_results=MAX_RESULTS):
                    date = (r.get("date") or "")[:10]
                    results.append((r["title"], r.get("body", ""), r.get("url", ""), date))
            except Exception:
                pass  # ddgs raises when news has no hits; fall back to regular search
        if not results:
            for r in ddgs.text(query, max_results=MAX_RESULTS):
                results.append((r["title"], r.get("body", ""), r.get("href", ""), ""))
        if not results:
            return f"No results found for '{query}'."

        raw = "\n\n".join(
            f"[{i}] {title}{f' ({date})' if date else ''}\n{body[:MAX_BODY]}"
            for i, (title, body, url, date) in enumerate(results, 1)
        )
        sources = "\n".join(f"  - {url}" for _, _, url, _ in results[:3] if url)

        if _llm:
            summary = _llm.complete(
                f"Using only these search results, answer '{query}' in 2-3 short sentences. "
                f"If the results don't actually answer it, say so.\n\n{raw}",
                max_tokens=150,
            )
            return f"{summary}\n\nSources:\n{sources}"
        return raw

    except Exception as e:
        return f"Search failed: {e}"

# ── Browse ───────────────────────────────────────────────────────────────────

def _browse(url: str) -> str:
    try:
        if not url.startswith("http"):
            url = "https://" + url
        resp = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        resp.raise_for_status()

        import re
        text = re.sub(r"<style[^>]*>.*?</style>", "", resp.text, flags=re.DOTALL)
        text = re.sub(r"<script[^>]*>.*?</script>", "", text, flags=re.DOTALL)
        text = re.sub(r"<[^>]+>", " ", text)
        text = re.sub(r"\s+", " ", text).strip()

        return text[:2000] + "..." if len(text) > 2000 else text
    except Exception as e:
        return f"Browse failed: {e}"

# ── Weather ──────────────────────────────────────────────────────────────────

def _weather(location: str = "") -> str:
    """location is optional: "what's the weather" with no place means here."""
    try:
        if location.strip().lower() in ("", "auto", "here", "today", "current", "my location", "local"):
            location = _home  # blank = wttr.in guesses from your IP
        resp = requests.get(
            f"https://wttr.in/{requests.utils.quote(location)}",
            params={"format": 3},
            timeout=5
        )
        return resp.text.strip()
    except Exception as e:
        return f"Weather failed: {e}"

# ── Register ─────────────────────────────────────────────────────────────────

register(
    "search",
    'Search the web. ONLY use when the user explicitly says "search"/"look up"/"google", or asks about recent news, live prices, or events you could not know. Do NOT use for general knowledge, explanations, coding, facts, or advice; those are "chat". Needs: query (str) — extract only search terms. Example: user says "search the web for black holes" → {"action": "search", "query": "black holes"}',
    _search
)
register(
    "browse",
    'Fetch and read a URL. Needs: url (str). Example: "browse https://example.com"',
    _browse
)
register(
    "weather",
    'Get current weather. Optional: location (str); leave it out for the user\'s own location. '
    'Examples: "weather in Dallas" → location "Dallas"; "what\'s the weather today" → no location',
    _weather
)