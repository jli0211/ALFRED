# brain/registry.py
_tools = {}

def register(action: str, description: str, handler):
    """Tools call this to announce themselves."""
    _tools[action] = {
        "description": description,
        "handler": handler,
    }

def get_all() -> dict:
    return _tools

def dispatch(action: str, result: dict) -> str | None:
    tool = _tools.get(action)
    if not tool:
        return None
    # Pass only the fields the handler needs (minus 'action')
    kwargs = {k: v for k, v in result.items() if k != "action"}
    return tool["handler"](**kwargs)