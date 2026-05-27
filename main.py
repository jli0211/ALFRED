# main.py
from rich.console import Console
from brain.llm import LLM
from brain.planner import Planner
from brain.registry import dispatch
from brain import os_context
import tools.apps
import tools.web
import tools.files
import memory.memory
import tools.system  # no init needed
console = Console()

def main():
    console.print("[cyan]ALFRED initialized.[/cyan]")
    console.print(f"[cyan]OS: {os_context.OS}[/cyan]")
    llm = LLM("llama3")
    tools.web.init(llm)
    tools.files.init(llm)
    memory.memory.init(llm)

    last_history = memory.memory.load_last_conversation()
    if last_history:
        llm.load_history(last_history)
        console.print(f"[cyan]Restored {len(last_history)} messages from last session.[/cyan]")

    planner = Planner()

    while True:
        user_input = input("\nYou: ").strip()
        if not user_input:
            continue

        result = planner.decision(user_input)
        action = result.get("action")

        if action == "exit":
            memory.memory.save_conversation(llm.history)
            console.print("[cyan]ALFRED:[/cyan] Goodbye.")
            break
        elif action == "chat":
            llm.ask_llm(user_input)
            memory.memory.save_conversation(llm.history)
            console.print(f"[green]ALFRED:[/green] {llm.history[-1]['content']}")
        else:
            reply = dispatch(action, result)
            if reply is None:
                console.print(f"[yellow]ALFRED:[/yellow] Unknown action: '{action}'")
            else:
                llm.history.append({"role": "user", "content": user_input})
                llm.history.append({"role": "assistant", "content": reply})
                memory.memory.save_conversation(llm.history)
                console.print(f"[green]ALFRED:[/green] {reply}")

if __name__ == "__main__":
    main()