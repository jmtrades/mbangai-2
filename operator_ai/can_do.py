"""B7: what the product can do, in one place. "I cannot create slides in PowerPoint or Canva" was false for slides: decks are built here and
come as browser slides, a PowerPoint file and a PDF. Canva works only when this workspace has connected it.

view()        {thing: True / False} for this workspace, read from the code that does the work
answer(text)  the true answer to "can you make slides in PowerPoint / Canva?", or None (free, no model)
true(text)    a reply that denies something in the registry, or claims Canva when it isn't connected, says the true thing instead"""
import re

_FORMAT = r"(?:power\s?points?|pptx?|canva|pdfs?|keynote|google\s+slides)"
_THING = rf"(?:slides?|slide\s?decks?|decks?|presentations?|{_FORMAT})"
_MAKE = r"(?:create|make|build|design|export|generate|produce|do|give\s+me|put\s+(?:it|this|them)|work|save|turn\s+(?:it|this)|use)"
_ASK = re.compile(rf"^\W*(?:(?:hi|hey|hello|ok|so|and|also|quick\s+question)\W+)*(?:can|could|do|are|will)\s+(?:you|u|it|mbang(?:\s+ai)?)\s+(?:able\s+to\s+)?(?:also\s+|actually\s+|even\s+)?{_MAKE}\b"
                  rf"(?=[^?\n]*\b{_FORMAT}\b)(?:[\s,/]+(?:me|a|an|the|my|as|in|into|to|with|on|inside|or|and|both|for|files?|format|directly|too|also|please|editable|proper|real|{_THING}))+\W*$", re.I)
_DENY = re.compile(rf"\bI(?:\s+(?:can(?:['’]?t|not|\s+not)|am\s+(?:not\s+able|unable)\s+to|don['’]?t\s+(?:have\s+(?:a|the|any)\s+(?:way|tools?|ability)\s+to\s+)?|do\s+not\s+(?:have\s+(?:a|the|any)\s+(?:way|tools?|ability)\s+to\s+)?)|['’]m\s+(?:not\s+able|unable)\s+to)"
                   rf"\s*(?:actually\s+|directly\s+|currently\s+|physically\s+)?(?:create|make|build|design|export|generate|produce)\b[^.!?\n]{{0,60}}?\b(?P<what>{_THING})\b[^.!?\n]*", re.I)
_REASON = re.compile(r"\b(?:until|unless|without|because|yet|before|so\s+far|from\s+that|that\s+file|you\s+uploaded|you\s+sent|credits?)\b", re.I)
_CANVA_CLAIM = re.compile(r"\bI(?:['’]ll|['’]ve|\s+will|\s+can|\s+have|\s+could)?\s+(?:also\s+|now\s+|then\s+|just\s+)?(?:create|created|make|made|build|built|design|designed|put|set\s+up|export|exported|save|saved)\b[^.!?\n]{0,60}\b(?:in|into|to|inside|on)\s+(?:your\s+)?canva\b", re.I)
_SENTENCE = re.compile(r"(?:[^.!?\n]|[.!?](?=\S))+[.!?]*[ \t]*|\n")


def canva():
    """(connected, can be connected) for this workspace."""
    from . import connections
    try: have = bool(connections.has("canva"))
    except Exception: have = False
    if have: return True, True
    try: return False, bool((connections.connect_info("canva", connections._wiring_map().get("canva"), True) or {}).get("available"))
    except Exception: return False, False


def view():
    return {"slides": True, "powerpoint": True, "pdf": True, "canva": canva()[0]}


def line():
    have, could = canva()
    tail = ("Canva is connected, so I can start a design there too." if have else
            "Canva isn't connected, so I can't build inside it. You can import the PowerPoint file there" + (", or connect Canva in Connections." if could else "."))
    return "I can make slides. They come as browser slides, a PowerPoint file and a PDF. " + tail


def answer(text):
    t = (text or "").strip()
    if len(t) > 160 or not _ASK.match(t): return None
    return "Yes. " + line() + " Tell me what the deck is for and I'll build it."


def true(text):
    if not isinstance(text, str) or not re.search(rf"\b{_THING}\b", text, re.I) or not re.search(r"\bI\b", text): return text
    out, said = [], False
    for m in _SENTENCE.finditer(text):
        s = m[0]; d = _DENY.search(s)
        if d and not _REASON.search(s) and not re.fullmatch(r"canva|keynote|google\s+slides", d["what"], re.I):
            if not said: out.append(line() + (" " if s != s.rstrip() else "")); said = True
            continue
        if _CANVA_CLAIM.search(s) and not re.search(r"\bconnect", s, re.I) and not canva()[0]:
            if not said: out.append(line() + (" " if s != s.rstrip() else "")); said = True
            continue
        out.append(s)
    return "".join(out) if said else text
