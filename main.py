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
from brain import line_input
from brain import hud
import sys
import yaml
import re
import time
from brain.turnlog import log_turn, mark_last_bad
from brain.router import Router
from brain.registry import get_all
import ollama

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

    hud_config = config.get("hud", {})
    if hud_config.get("enabled", True):
        url = hud.start(port=hud_config.get("port", 8765), open_window=hud_config.get("open", True))
        console.print(f"[cyan]Orb: {url}[/cyan]" if url else "[yellow]Orb off (port in use?)[/yellow]")
        hud.emit("info", model=model)

    num_ctx = config.get("num_ctx", 8192)
    keep_alive = config.get("keep_alive", "60m")
    llm = LLM(model, host=host, num_ctx=num_ctx, think=config.get("think", False), keep_alive=keep_alive,
              history_chars=config.get("history_chars", 2500))
    tools.web.init(llm, config.get("home_location", ""))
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

    router = None
    if config.get("router", True):
        try:
            router = Router(ollama.Client(host=host) if host else ollama.Client(),
                            model=config.get("embed_model", "nomic-embed-text"), keep_alive=keep_alive)
            router.load(get_all())
            console.print(f"[cyan]Router: {len(router.examples)} examples[/cyan]")
            hud.emit("info", learned=len(router._learned()))   # the orb's shell grows with this
        except Exception as e:
            console.print(f"[yellow]Router off ({e}). Run: ollama pull nomic-embed-text[/yellow]")
            router = None
    planner = Planner(planner_model, host=host, num_ctx=num_ctx, keep_alive=keep_alive, router=router)

    # init voice if enabled
    if voice_enabled:
        voice_in = VoiceInput(model_size=voice_config.get("whisper_model", "base"))
        voice_out = VoiceOutput()
        wake_word = WakeWord(keyword=voice_config.get("wake_word", "alfred"))
        helpers.set_speaker(voice_out.speak)  # timers/alarms speak when they go off
        voice_out.speak("Alfred initialized. Ready.")
    
    line_input.setup()  # ↑/↓ history, Ctrl-R search, Ctrl-A/E... like a terminal

    while True:
        try:
            if voice_enabled:
                # wait for wake word then listen
                hud.state("idle")
                wake_word.wait_for_wake_word()
                voice_out.speak("Yes?")
                hud.state("listening")
                user_input = voice_in.listen_until_silence(
                    silence_threshold=voice_config.get("silence_threshold", 500),
                    silence_duration=voice_config.get("silence_duration", 1.5)
                )
                if not user_input:
                    continue
                console.print(f"\n[white]You:[/white] {user_input}")
            else:
                print()  # blank line kept out of the prompt, so line editing redraws cleanly
                user_input = input("You: ").strip()
                if not user_input:
                    continue

            # /bad [what you meant]: flag ALFRED's last answer as wrong. Handled here, before the planner,
            # because it's a message *about* ALFRED, not a request for him to act on.
            if user_input == "/bad" or user_input.startswith("/bad "):
                correction = user_input[len("/bad"):].strip()
                flagged = mark_last_bad(correction)
                if flagged is None:
                    console.print("[yellow]ALFRED:[/yellow] Nothing to flag yet.")
                else:
                    meant = f" (you meant: {correction})" if correction else ""
                    console.print(f'[yellow]Flagged:[/yellow] "{flagged["input"]}" → {flagged["action"]}{meant}')
                    # Learn from it: work out which action the correction describes, then remember
                    # "this phrase means that action" as a new router example.
                    if correction and router:
                        wanted = re.sub(r"^(i\s+)?(meant|wanted)\s+(to\s+)?", "", correction, flags=re.IGNORECASE)
                        intended = wanted if wanted in get_all() or wanted in ("chat", "exit") \
                            else planner.decision(wanted).get("action")
                        if intended and intended != flagged["action"]:
                            router.learn(flagged["input"], intended)
                            hud.emit("learned", text=flagged["input"], action=intended,
                                     total=len(router._learned()))   # orb: a new fragment flies in
                            console.print(f'[yellow]Learned:[/yellow] "{flagged["input"]}" → {intended}  '
                                          f'(undo: delete that line in logs/learned_examples.jsonl)')
                        else:
                            console.print("[yellow]Couldn't tell which tool you meant, so I only flagged it. "
                                          "Tip: /bad <action name>, e.g. /bad play_music[/yellow]")
                continue  # skip planning and logging for this message

            hud.emit("heard", text=user_input)
            hud.state("thinking")
            t0 = time.perf_counter()
            result = planner.decision(user_input)
            plan_s = time.perf_counter() - t0
            action = result.get("action")

            t1 = time.perf_counter()
            if action == "exit":
                memory.memory.save_conversation(llm.history)
                response = "Goodbye."
                console.print("[cyan]ALFRED:[/cyan] Goodbye.")
                if voice_enabled:
                    voice_out.speak(response)
                break

            elif action == "chat":
                # Streaming: print each piece as the model writes it. The orb stays "thinking" while
                # the model reads the prompt, then switches to "speaking" at the first word.
                console.print("[green]ALFRED:[/green] ", end="")
                started = False
                def on_token(text):
                    nonlocal started
                    if not started:
                        started = True
                        hud.state("speaking")
                    sys.stdout.write(text)
                    sys.stdout.flush()
                    hud.emit("token", text=text)
                response = llm.ask_llm(user_input, on_token=on_token)
                if llm.last_error:
                    console.print(f"[red]{response}[/red]")
                    hud.state("error")
                else:
                    print()
                    memory.memory.save_conversation(llm.history)
                if voice_enabled:
                    hud.state("speaking")
                    voice_out.speak(response)

            else:
                hud.state("working", label=action.replace("_", " "))
                reply = dispatch(action, result)
                if reply is None:
                    response = f"Unknown action: '{action}'"
                    console.print(f"[yellow]ALFRED:[/yellow] {response}")
                    hud.state("error")
                else:
                    llm.add_exchange(user_input, reply)  # long tool output is stored shortened
                    memory.memory.save_conversation(llm.history)
                    response = reply
                    console.print(f"[green]ALFRED:[/green] {response}")
                    hud.emit("say", text=response)
                if voice_enabled:
                    hud.state("speaking")
                    voice_out.speak(response)

            act_s = time.perf_counter() - t1
            log_turn(user_input, result, response, {"plan": plan_s, "act": act_s}, via=planner.last_via)
            hud.emit("turn", action=action, via=planner.last_via, plan_s=plan_s, total_s=plan_s + act_s)
            if hud._state.get("state") != "error":
                hud.state("idle")

        except (KeyboardInterrupt, EOFError):  # Ctrl-C, or Ctrl-D like in a shell
            memory.memory.save_conversation(llm.history)
            console.print("\n[cyan]ALFRED:[/cyan] Goodbye.")
            if voice_enabled:
                voice_out.speak("Goodbye.")
            break

        except Exception as e:
            # A bug in one tool shouldn't kill ALFRED: report it, flash the orb red, keep going.
            # The full traceback goes to logs/errors.log for debugging.
            import traceback
            from pathlib import Path
            Path("logs").mkdir(exist_ok=True)
            with open("logs/errors.log", "a") as f:
                f.write(f"\n--- {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n{traceback.format_exc()}")
            console.print(f"[red]ALFRED: Something broke ({type(e).__name__}: {e}). "
                          f"Details in logs/errors.log. I'm still here.[/red]")
            hud.state("error")

if __name__ == "__main__":
    main()