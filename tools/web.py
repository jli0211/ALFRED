# tools/web.py
import requests
from brain.registry import register

_llm = None

def init(llm):
    global _llm
    _llm = llm

# ── Search ──────────────────────────────────────────────────────────────────

def _search(query: str) -> str:
    try:
        resp = requests.get(
            "https://api.duckduckgo.com/",
            params={"q": query, "format": "json", "no_redirect": 1, "no_html": 1},
            timeout=5
        )
        data = resp.json()

        if data.get("Answer"):
            raw = data["Answer"]
        elif data.get("AbstractText"):
            raw = data["AbstractText"]
        elif data.get("RelatedTopics"):
            topics = [t["Text"] for t in data["RelatedTopics"] if "Text" in t]
            raw = "\n".join(topics[:5])
        else:
            return f"No results found for '{query}'."

        if _llm:
            return _llm.ask_llm(
                f"Summarize this search result for '{query}' in 2-3 clean sentences:\n\n{raw}"
            )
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

def _weather(location: str) -> str:
    try:
        if location == "auto":
            location = ""  # wttr.in geolocates on empty string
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
    'Search the web. Needs: query (str) — extract only search terms. Example: user says "search the web for black holes" → {"action": "search", "query": "black holes"}',
    _search
)
register(
    "browse",
    'Fetch and read a URL. Needs: url (str). Example: "browse https://example.com"',
    _browse
)
register(
    "weather",
    'Get current weather. Needs: location (str). Example: "weather in Dallas"',
    _weather
)