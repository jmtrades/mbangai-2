"""t980u: the member's reply to a "missing fact" question (audience, offer, result, price ...) is the ANSWER, even when it is a full sentence
("I sell a 12 week programme that helps gym owners get 20 more members, for $3k"). It is a new request only when it clearly names a
different deliverable: a build verb followed by a thing (write ... script, make ... page). The relevant fact is pulled out of the sentence
instead of saving the whole sentence into the field. No model call."""
import re

MAX_ANSWER = 900
_VERB = r"(?:build|make|write|create|draft|design|generate|plan|review|show|give|set\s+up|put\s+together|redo|rewrite|produce|prepare)"
_THING = (r"(?:scripts?|e-?mails?|sequences?|ads?|hooks?|pages?|funnels?|vsl|webinars?|plans?|reports?|calendars?|deliverables?|offer\s+docs?|documents?|"
          r"proposals?|landing|dms?|posts?|captions?|challenges?|checklists?|sheets?|outlines?|copy|videos?|images?|creatives?|brief|decks?|invoices?)")
_NEW = re.compile(rf"^\W*(?:please\s+|can\s+you\s+|could\s+you\s+|i\s+need\s+you\s+to\s+)?{_VERB}\b(?:\W+\w+){{0,8}}?\W+{_THING}\b", re.I)
_QUESTION = re.compile(r"^\W*(?:how|why|what|when|where|who|which|can\s+you|could\s+you|do\s+you|does|is|are|will)\b[^\n]*\?\s*$", re.I)


def is_new_request(text):
    t = str(text or "").strip()
    from . import question_gate
    return bool(_NEW.match(t) or _QUESTION.match(t) or question_gate.interrupts_intake(t))


_LEAD = re.compile(r"^\s*(?:it'?s|it is|they(?:'re| are)|this is|mostly|mainly|my (?:ideal client|audience|avatar|niche|target(?: market)?) (?:is|are)|(?:it'?s )?for|i (?:sell|offer|help|work with|serve)|we (?:sell|offer|help|work with|serve))\s+", re.I)
_AUD = re.compile(r"\b(?:helps?|helping|for|to|serve|serving|targeting|aimed at|works? with)\s+((?!\d|[£$€])(?:[\w'’-]+\s+){0,4}?[\w'’-]+)\s*(?=who\b|that\b|which\b|get\b|to\b|looking\b|trying\b|wanting\b|want\b|with\b|so\b|,|\.|;|$)", re.I)
_STOP_AUD = {"a", "an", "the", "my", "our", "your", "you", "me", "them", "us", "it", "this", "that", "free", "less", "more", "weeks", "months", "days"}


def audience(text):
    t = str(text or "").strip()
    try:
        from .roles import core
        a = core.from_request(t).get("audience")
        if a: return a.strip()[:120]
    except Exception: pass
    for m in _AUD.finditer(t):
        g = re.sub(r"^(?:a|an|the|my|our)\s+", "", m.group(1).strip(), flags=re.I)
        if g and g.split()[0].lower() not in _STOP_AUD and not re.search(r"\d", g): return g[:120]
    return None


def extract(field, text):
    """-> (value for `field`, {other fact: value} found in the same sentence)."""
    t = re.sub(r"\s+", " ", str(text or "").strip())
    try:
        from .roles import core
        fr = core.from_request(t)
    except Exception: fr = {}
    short = len(t.split()) <= 14
    aud = audience(t)
    extras = {}
    if fr.get("offer") and field != "offer": extras["offer"] = fr["offer"]
    if fr.get("price") and field != "price": extras["price"] = fr["price"]
    if aud and field != "avatar":   # "a programme for breeders, the Growth Sprint": the audience ends at the comma
        aud = re.split(r"\s*(?:,(?!\d{3}(?!\d))|[;:(])\s*", aud)[0].strip()
        if aud: extras["avatar"] = aud
    if field == "avatar": val = aud or (_LEAD.sub("", t) if short else t)
    elif field == "offer": val = fr.get("offer") or (_LEAD.sub("", t) if short else t)
    elif field == "price": val = fr.get("price") or t
    elif field == "result": val = result(t, fr.get("promise"))
    else: val = t
    return re.sub(r"\s+", " ", str(val)).strip(" .,;")[:400] or t[:400], extras


_RES_VERB = re.compile(r"\b(?:adding|add|getting|get|gaining|gain|reaching|reach|booking|book|signing|sign|landing|land|losing|lose|growing|grow|hitting|hit|winning|win|making|make)\s+(.+?)(?=\s*[,.;]|\s+(?:mostly|mainly|through|using|by|via|thanks|because|so)\b|$)", re.I)


def result(text, promise=None):
    """The outcome in a sentence as a short phrase that reads after "get" / "adding": "...go from stuck at 150 members to adding 20 new
    members within 12 weeks, mostly from referrals" -> "20 new members within 12 weeks"."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    for src in ([promise] if promise else []) + [t]:
        m = _RES_VERB.search(str(src or ""))
        if m and len(m.group(1).split()) >= 2: return m.group(1).strip()[:160]
    short = re.split(r"(?:,(?!\d{3}(?!\d))|\.(?!\d)|;)", t, maxsplit=1)[0].strip()
    return (short if 2 <= len(short.split()) <= 24 else t)[:160]
