# main.py
from rich.console import Console
from brain.llm import LLM
from brain.planner import Planner
from brain.registry import dispatch
from brain import os_context
from brain.voice import VoiceInput, VoiceOutput, WakeWord
import tools.apps
import tools.web
import tools.files
import tools.system
import tools.timers
import tools.music
import tools.clipboard
import tools.screen
import tools.terminal
import tools.messages
import tools.briefing
import tools.tennis
import memory.memory
from brain import helpers
import yaml

console = Console()

def load_config() -> dict:
    from pathlib import Path
    if Path("config.yaml").exists():
        content = yaml.safe_load(Path("config.yaml").read_text())
        return content or {}  # return {} if file is empty or null
    return {}

def main():
    config = load_config()
    voice_config = config.get("voice", {})
    voice_enabled = voice_config.get("enabled", False)

    console.print("[cyan]ALFRED initialized.[/cyan]")
    console.print(f"[cyan]OS: {os_context.OS}[/cyan]")
    console.print(f"[cyan]Voice: {'enabled' if voice_enabled else 'disabled'}[/cyan]")

    host = config.get("ollama_host")
    model = config.get("model", "llama3")
    planner_model = config.get("planner_model") or model
    console.print(f"[cyan]Model: {model} (planner: {planner_model})[/cyan]")

    num_ctx = config.get("num_ctx", 8192)
    keep_alive = config.get("keep_alive", "60m")
    llm = LLM(model, host=host, num_ctx=num_ctx, think=config.get("think", False), keep_alive=keep_alive)
    tools.web.init(llm)
    tools.files.init(llm)
    memory.memory.init(llm)
    for t in (tools.clipboard, tools.screen, tools.terminal, tools.messages):
        t.init(llm)
    tools.briefing.init(llm, config.get("home_location", ""))
    tools.tennis.init(llm, config.get("tennis", {}))

    last_history = memory.memory.load_last_conversation()
    if last_history:
        llm.load_history(last_history)
        console.print(f"[cyan]Restored {len(last_history)} messages from last session.[/cyan]")

    planner = Planner(planner_model, host=host, num_ctx=num_ctx, keep_alive=keep_alive)

    # init voice if enabled
    if voice_enabled:
        voice_in = VoiceInput(model_size=voice_config.get("whisper_model", "base"))
        voice_out = VoiceOutput()
        wake_word = WakeWord(keyword=voice_config.get("wake_word", "alfred"))
        helpers.set_speaker(voice_out.speak)  # timers/alarms speak when they go off
        voice_out.speak("Alfred initialized. Ready.")
    
    while True:
        try:
            if voice_enabled:
                # wait for wake word then listen
                wake_word.wait_for_wake_word()
                voice_out.speak("Yes?")
                user_input = voice_in.listen_until_silence(
                    silence_threshold=voice_config.get("silence_threshold", 500),
                    silence_duration=voice_config.get("silence_duration", 1.5)
                )
                if not user_input:
                    continue
                console.print(f"\n[white]You:[/white] {user_input}")
            else:
                user_input = input("\nYou: ").strip()
                if not user_input:
                    continue

            result = planner.decision(user_input)
            action = result.get("action")

            if action == "exit":
                memory.memory.save_conversation(llm.history)
                response = "Goodbye."
                console.print("[cyan]ALFRED:[/cyan] Goodbye.")
                if voice_enabled:
                    voice_out.speak(response)
                break

            elif action == "chat":
                llm.ask_llm(user_input)
                memory.memory.save_conversation(llm.history)
                response = llm.history[-1]["content"]
                console.print(f"[green]ALFRED:[/green] {response}")
                if voice_enabled:
                    voice_out.speak(response)

            else:
                reply = dispatch(action, result)
                if reply is None:
                    response = f"Unknown action: '{action}'"
                    console.print(f"[yellow]ALFRED:[/yellow] {response}")
                else:
                    llm.history.append({"role": "user", "content": user_input})
                    llm.history.append({"role": "assistant", "content": reply})
                    memory.memory.save_conversation(llm.history)
                    response = reply
                    console.print(f"[green]ALFRED:[/green] {response}")
                if voice_enabled:
                    voice_out.speak(response)

        except KeyboardInterrupt:
            memory.memory.save_conversation(llm.history)
            console.print("\n[cyan]ALFRED:[/cyan] Goodbye.")
            if voice_enabled:
                voice_out.speak("Goodbye.")
            break

if __name__ == "__main__":
    main()