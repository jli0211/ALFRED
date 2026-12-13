# tools/music.py
# Controls Spotify if it's running, otherwise Apple Music.
from brain.registry import register, register_category
from brain.helpers import osascript

register_category("music", 'Music playback in Spotify or Apple Music: play, pause, resume, skip, next/previous song, '
                  '"what song is this", play a specific song/artist/playlist.')

def _player() -> str:
    ok, out = osascript('application "Spotify" is running')
    return "Spotify" if ok and out == "true" else "Music"

def _music(command: str) -> str:
    cmd = command.lower().strip()
    verbs = {"play": "play", "resume": "play", "pause": "pause", "stop": "pause",
             "toggle": "playpause", "next": "next track", "skip": "next track",
             "previous": "previous track", "back": "previous track"}
    verb = verbs.get(cmd)
    if not verb:
        return f"Unknown music command '{command}'. Try play, pause, next, or previous."
    app = _player()
    ok, out = osascript(f'tell application "{app}" to {verb}')
    if not ok:
        return f"{app} didn't respond: {out}"
    if verb in ("next track", "previous track"):
        return _now_playing()
    return f"{app}: {cmd}."

def _now_playing() -> str:
    app = _player()
    ok, out = osascript(
        f'tell application "{app}"\n'
        '  if player state is stopped then return "nothing"\n'
        '  return (name of current track) & " by " & (artist of current track)\n'
        'end tell')
    if not ok or out == "nothing":
        return f"Nothing is playing in {app}."
    return f"Now playing in {app}: {out}."

def _play_music(query: str) -> str:
    app = _player()
    if app == "Music":
        # Apple Music can only play from your library via AppleScript
        ok, out = osascript(
            'on run argv\n'
            '  set q to item 1 of argv\n'
            '  tell application "Music"\n'
            '    try\n'
            '      play (first playlist whose name contains q)\n'
            '      return "playlist " & (name of current playlist)\n'
            '    end try\n'
            '    set hits to (every track of library playlist 1 whose name contains q or artist contains q)\n'
            '    if hits is {} then return "none"\n'
            '    play item 1 of hits\n'
            '    return (name of current track) & " by " & (artist of current track)\n'
            '  end tell\n'
            'end run', query)
        if not ok or out == "none":
            return f"I couldn't find '{query}' in your Apple Music library."
        return f"Playing {out}."
    # Spotify's AppleScript can't search, so open its search page for the user
    import subprocess, urllib.parse
    subprocess.run(["open", f"spotify:search:{urllib.parse.quote(query)}"])
    return f"Spotify can't search through scripts, so I opened its search for '{query}'. Pick a result to play it."

register("music",
    'Control playback. Needs: command (str: play, pause, resume, next, skip, previous, toggle). '
    'Examples: "pause the music" → {"action": "music", "command": "pause"}, "skip this song" → {"action": "music", "command": "next"}',
    _music)
register("now_playing",
    'Say what song is playing. Example: "what song is this" → {"action": "now_playing"}',
    _now_playing)
register("play_music",
    'Play a specific song, artist, or playlist. Needs: query (str). '
    'Example: "play some Taylor Swift" → {"action": "play_music", "query": "Taylor Swift"}',
    _play_music)
