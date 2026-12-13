# tools/messages.py
# iMessage (Messages app) and email (Mail app). Nothing is ever sent without a yes in the terminal.
import json, re
from brain.registry import register, register_category
from brain.helpers import osascript, confirm

register_category("messages", 'Send a text/iMessage to someone ("text mom I\'m running late", "message Alex ..."), '
                  'or write/send an email ("email my professor about ...").')

_llm = None

def init(llm):
    global _llm
    _llm = llm

_LOOKUP = '''on run argv
  set q to item 1 of argv
  set kind to item 2 of argv
  set out to ""
  tell application "Contacts"
    repeat with p in (every person whose name contains q)
      if kind is "email" then
        set vals to value of emails of p
      else
        set vals to (value of phones of p) & (value of emails of p)
      end if
      repeat with v in vals
        set out to out & (name of p) & tab & v & linefeed
      end repeat
    end repeat
  end tell
  return out
end run'''

def _resolve(who: str, kind: str) -> tuple[str, str] | None:
    """Name -> (display name, phone/email) via Contacts. Raw numbers/emails pass straight through."""
    who = who.strip()
    if "@" in who or re.fullmatch(r"\+?[\d\s().-]{7,}", who):
        return who, who
    ok, out = osascript(_LOOKUP, who, kind, timeout=30)
    if not ok:
        print(f"  (Contacts lookup failed: {out})")
        return None
    matches = [tuple(line.split("\t", 1)) for line in out.splitlines() if "\t" in line]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    print(f"\n  Which one for '{who}'?")
    for i, (name, handle) in enumerate(matches, 1):
        print(f"   {i}. {name}  {handle}")
    try:
        pick = int(input("  Number (Enter to cancel): ").strip())
        return matches[pick - 1]
    except (ValueError, IndexError, EOFError, KeyboardInterrupt):
        return None

# ── iMessage ──────────────────────────────────────────────────────────────────

_SEND_IMESSAGE = '''on run argv
  tell application "Messages"
    set svc to 1st account whose service type = iMessage
    send (item 2 of argv) to participant (item 1 of argv) of svc
  end tell
end run'''

def _send_message(to: str, message: str) -> str:
    contact = _resolve(to, "phone")
    if not contact:
        return f"I couldn't find '{to}' in your contacts."
    name, handle = contact
    print(f'\n  To: {name} ({handle})\n  Message: "{message}"')
    if not confirm("Send this iMessage?"):
        return "Okay, not sent."
    ok, out = osascript(_SEND_IMESSAGE, handle, message, timeout=30)
    return f"Sent to {name}." if ok else f"Messages couldn't send it: {out}"

# ── Email ─────────────────────────────────────────────────────────────────────

_MAIL = '''on run argv
  set {addr, subj, body, doSend} to argv
  tell application "Mail"
    set m to make new outgoing message with properties {subject:subj, content:body, visible:true}
    tell m to make new to recipient at end of to recipients with properties {address:addr}
    if doSend is "yes" then
      send m
    else
      activate
    end if
  end tell
end run'''

def _send_email(to: str, about: str) -> str:
    contact = _resolve(to, "email")
    if not contact:
        return f"I couldn't find an email address for '{to}'."
    name, addr = contact
    raw = _llm.complete(
        f"Write a short, natural email to {name} about: {about}\n"
        'Return ONLY JSON: {"subject": "...", "body": "..."}. Sign off without a name placeholder.',
        max_tokens=400,
    )
    try:
        draft = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip()))
        subject, body = draft["subject"], draft["body"]
    except Exception:
        subject, body = about[:60], raw.strip()
    print(f"\n  To: {name} <{addr}>\n  Subject: {subject}\n\n" + "\n".join("  " + l for l in body.splitlines()))
    send = confirm("Send now? (no = open it in Mail as a draft to edit)")
    ok, out = osascript(_MAIL, addr, subject, body, "yes" if send else "no", timeout=30)
    if not ok:
        return f"Mail couldn't do it: {out}"
    return f"Email sent to {name}." if send else "Opened the draft in Mail for you to edit and send."

register("send_message",
    'Send an iMessage/text. Needs: to (str: contact name, phone, or email), message (str: the exact text to send). '
    'ALFRED shows it and asks before sending. '
    'Example: "text mom that I\'ll be late" → {"action": "send_message", "to": "mom", "message": "I\'ll be late"}',
    _send_message)
register("send_email",
    'Write an email (ALFRED drafts it). Needs: to (str: contact name or email address), about (str: what it should say). '
    'ALFRED shows it and asks before sending. '
    'Example: "email Professor Kim that I\'ll miss class Friday" → {"action": "send_email", "to": "Professor Kim", "about": "I will miss class on Friday"}',
    _send_email)
