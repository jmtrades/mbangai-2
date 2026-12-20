"""t984u (live): "turn on the appointment setter so it replies to my leads and books them" got a bare model refusal ("I can't turn on or
run an appointment setter here. What would you like me to build instead?"). A member asking to switch on a setter gets the honest state and
what works today instead. Free, no model, nothing sent. A request to WRITE a setter script is left to the normal build path."""
import re

_ON = re.compile(r"\b(?:turn|switch)\s+on\b|\bautomatic(?:ally)?\b|\bon (?:its|their) own\b|\b(?:set\s*up|setup|start|enable|activate|launch|run|deploy|use)\b", re.I)
_SETTER = re.compile(r"\b(?:(?:ai|auto(?:mated|matic)?|virtual)\s+)?(?:appointment\s+)?setter\b|\bauto[- ]?repl(?:y|ies)\b"
                     r"|\brepl(?:y|ies)\s+to\s+(?:my\s+|all\s+|new\s+|every\s+)*(?:new\s+)?(?:leads?|enquir\w+|dms?)\b[^.?!]{0,60}\bbook", re.I)
_WRITE = re.compile(r"\b(?:write|draft|script|scripts|template|role[- ]?play|practi[cs]e|hire|hiring|job|recruit|what (?:is|does)|how (?:do|does|to))\b", re.I)

ANSWER = ("Open **Autopilot** to start monitoring new Instagram and Messenger enquiries after connecting your Page. "
          "I prepare qualifying questions or share your booking link in a draft. You review each reply in Approvals. "
          "Use Take over to handle a conversation yourself.\n\n"
          "**Daily lead recovery** prepares follow-ups for quiet workspace leads or open CRM opportunities. "
          "Add a guide or training link to your profile first.\n\n"
          "**AI calls** need a configured voice workflow, recorded consent and your approval for each call. "
          "For webinar callbacks, enable rejoin drafts and calls in Attendance. The attendee must also request a call from the live room.\n\n"
          "Nothing was sent, scheduled or charged by this message.")


def asks_to_run(text):
    t = str(text or "")
    if len(t) > 400 or not _SETTER.search(t) or not _ON.search(t): return False
    return not _WRITE.search(t)


def reply(text):
    return ANSWER if asks_to_run(text) else None
