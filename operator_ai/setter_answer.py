"""t984u (live): "turn on the appointment setter so it replies to my leads and books them" got a bare model refusal ("I can't turn on or
run an appointment setter here. What would you like me to build instead?"). A member asking to switch on a setter gets the honest state and
what works today instead. Free, no model, nothing sent. A request to WRITE a setter script is left to the normal build path."""
import re

_ON = re.compile(r"\b(?:turn|switch)\s+on\b|\bautomatic(?:ally)?\b|\bon (?:its|their) own\b|\b(?:set\s*up|setup|start|enable|activate|launch|run|deploy|use)\b", re.I)
_SETTER = re.compile(r"\b(?:(?:ai|auto(?:mated|matic)?|virtual)\s+)?(?:appointment\s+)?setter\b|\bauto[- ]?repl(?:y|ies)\b"
                     r"|\brepl(?:y|ies)\s+to\s+(?:my\s+|all\s+|new\s+|every\s+)*(?:new\s+)?(?:leads?|enquir\w+|dms?)\b[^.?!]{0,60}\bbook", re.I)
_WRITE = re.compile(r"\b(?:write|draft|script|scripts|template|role[- ]?play|practi[cs]e|hire|hiring|job|recruit|what (?:is|does)|how (?:do|does|to))\b", re.I)

ANSWER = ("I can't run a live appointment setter for you yet: replying to leads by itself and phoning them are Coming soon, and nothing "
          "goes out from here without your tap. Here's what works today:\n\n"
          "- **Setter script**: your DM and phone script with the opener, qualifying questions and the booking line. Say \"write my setter script\".\n"
          "- **Replies to new leads**: paste a lead's message and say \"draft a reply\". I'll write it for you to send.\n"
          "- **Follow-ups**: say \"write follow-ups for leads who went quiet\" and I'll draft them for you to check.\n\n"
          "Nothing was sent or charged.")


def asks_to_run(text):
    t = str(text or "")
    if len(t) > 400 or not _SETTER.search(t) or not _ON.search(t): return False
    return not _WRITE.search(t)


def reply(text):
    return ANSWER if asks_to_run(text) else None
