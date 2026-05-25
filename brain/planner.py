# brain/planner.py
class Planner:
    def __init__(self):
        pass
    def __repr__(self):
        return f"Planner Started"

    def decision(self, user_input: str) -> dict:
        text = user_input.lower().strip()
        words = text.split()

        if words[0] == "open" and len(words) > 1:
            return {
                "action": "open",
                "target": " ".join(words[1:])
            }

        elif words[0] == "close" and len(words) > 1:
            return {
                "action": "close",
                "target": " ".join(words[1:])
            }

        elif text in ("exit", "quit", "bye"):
            return {"action": "exit"}

        return {"action": "chat"}