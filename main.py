from rich.console import Console
from brain.llm import LLM
from brain.planner import Planner
from tools.apps import AppTools
import platform
console = Console()
os_name = platform.system()  
def main():
    console.print("[cyan]ALFRED initialized.[/cyan]")
    planner = Planner()
    llm = LLM("llama3")
    appControl = AppTools()
    console.print(f"OS: {os_name}")
    while True:
        user_input = input("\nYou: ").strip()
        if not user_input:
            continue
        
        planner_result = planner.decision(user_input=user_input)
        action = planner_result.get("action")

        if action == "open":
            appControl.open_app(planner_result["target"])
            console.print(f"[green]ALFRED:[/green] Opening {planner_result['target']}...")

        elif action == "chat":
            response = llm.ask_llm(user_input)
            console.print(f"[green]ALFRED:[/green] {response}")
        
        elif action == "close":
            appControl.close_app(planner_result["target"])
            console.print(f"[green]ALFRED:[/green] Closing {planner_result['target']}...")

        elif action == "exit":
            console.print("[cyan]ALFRED:[/cyan] Goodbye.")
            break

        else:
            console.print(f"[yellow]ALFRED:[/yellow] I'm not sure how to handle that.")

if __name__ == "__main__":
    main()