# brain/registry.py
import inspect
_tools = {}
_categories = {}

def register_category(name: str, description: str):
    """Describe a group of tools. The planner picks a category first, then a tool inside it."""
    _categories[name] = description

def register(action: str, description: str, handler, category: str | None = None, raw_input: bool = False,
             shortcut=None):
    """Tools call this to announce themselves.
    category defaults to the last part of the handler's module name (tools.files -> "files").
    raw_input=True: the handler's `request` argument is the user's exact words, not the planner's paraphrase.
    shortcut: optional fn(user_input) -> bool. When it returns True the planner skips the model entirely
    and calls this tool with request=user_input (saves several seconds per message)."""
    _tools[action] = {
        "description": description,
        "handler": handler,
        "category": category or handler.__module__.split(".")[-1],
        "raw_input": raw_input,
        "shortcut": shortcut,
    }

def get_all() -> dict:
    return _tools

def get_categories() -> dict:
    """Categories that actually have tools registered."""
    used = {t["category"] for t in _tools.values()}
    return {name: desc for name, desc in _categories.items() if name in used}

def get_in_category(category: str) -> dict:
    return {a: m for a, m in _tools.items() if m["category"] == category}

def dispatch(action: str, result: dict) -> str | None:
    tool = _tools.get(action)
    if not tool:
        return None
    handler = tool["handler"]
    params = inspect.signature(handler).parameters
    kwargs = {k: v for k, v in result.items() if k != "action"}
    # Pass only the fields the handler actually takes: the model sometimes adds extras
    if not any(p.kind == p.VAR_KEYWORD for p in params.values()):
        kwargs = {k: v for k, v in kwargs.items() if k in params}
    # If a required field is missing, ask for it instead of crashing
    missing = [name for name, p in params.items()
               if p.default is p.empty and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY)
               and kwargs.get(name) in (None, "")]
    if missing:
        return f"I need the {' and '.join(m.replace('_', ' ') for m in missing)} for that. Try again with it included."
    return handler(**kwargs)
