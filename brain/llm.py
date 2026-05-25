# brain/llm.py
import ollama

class LLM:
    def __init__(self, model: str):
        self.model = model
        self.system_prompt = "You are Alfred, a helpful local assistant."
        self.history = []
    def __repr__(self):
        return f"LLM (model={self.model!r}, system_prompt={self.system_prompt})"
    def ask_llm(self, request: str) -> str:
        self.history.append({"role": "user", "content": request})

        response = ollama.chat(
            model=self.model,  # was hardcoded to "llama3"
            messages=[{"role": "system", "content": self.system_prompt}] + self.history
        )

        reply = response["message"]["content"]
        self.history.append({"role": "assistant", "content": reply})
        return reply