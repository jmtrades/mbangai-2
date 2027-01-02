"""The ready-made cold DM or cold email, for when the writer can't answer (PR 61, section D).

request_scope.answer() writes these with the model. With the model off, or its reply unusable, the member used to get "I couldn't complete
this answer". Now they get an opener plus follow-ups built from their own words and profile. Anything neither of those gives is a [bracket]
to fill in, never a guess, and a figure they typed is kept exactly as they typed it."""
import re

_NUM = {w: i for i, w in enumerate("one two three four five six seven eight nine ten".split(), 1)}
_N = r"(\d{1,2}|" + "|".join(_NUM) + r")"
_MONEY = re.compile(r"(?:(?:[A-Z]{1,3})?[£$€]\s?|\b(?:AED|AUD|CAD|EUR|GBP|USD|NZD|SGD|ZAR|INR)\s?)\d[\d,]*(?:\.\d+)?\s?(?:k|m)?\b"
                    r"(?:\s*(?:per|an?|each|every)\s+(?!and\b|or\b)[a-z]+|\s*/\s*[a-z]+)?", re.I)
_END = (r"(?=\s*(?:[.?!;,:\n]|$|\b(?:who\s+(?:charge|sell|offer)s?|charging|offering|selling|priced|costing|about|saying|telling|asking|mentioning|using|via|on\s+(?:instagram|linkedin|facebook)|"
        r"with\s+(?:an?\s+|the\s+)?(?:opener|" + "|".join(_NUM) + r"|\d|follow)|and\s+(?:include|add|mention|keep|make)|in\s+(?:a|an|my)\s+\w+\s+(?:tone|voice|style))\b))")
_WHO = re.compile(r"\b(?:for|targeting|aimed\s+at)\s+(?!my\b|our\b|me\b|us\b|this\b|it\b)(.{2,90}?)" + _END, re.I)
_WHO_TO = re.compile(r"\bto\s+(?!my\b|our\b|me\b|us\b|send\b|get\b|book\b|sell\b|offer\b|help\b|grow\b|use\b|win\b|start\b|see\b|the\s+point\b|a\s+call\b)(.{2,90}?)" + _END, re.I)
_GIVES = re.compile(r"\b(offering|selling|to\s+offer|to\s+sell)\s+(?:them\s+)?(.{3,90}?)(?=\s+(?:to|for)\s+(?!free\b)|\s+(?:and|with)\s+(?:an?\s+)?(?:opener|follow)|\s*(?:[.?!;,:\n]|$))", re.I)
_MINE = re.compile(r"\b(?:for|about|promoting)\s+(?:my|our)\s+(.{3,70}?)(?=\s+(?:to|for|at|priced|costing|which|that)\s+|\s*(?:[.?!;,:\n]|$))", re.I)
_CHARGES = re.compile(r"\b(?:charg(?:ing|es?)|who\s+sells?|selling)\s+(?:about\s+|around\s+|roughly\s+)?$", re.I)
_OWN_PRICE = re.compile(r"\b(?:my|our|the)\s+(?:\w+\s+){0,3}(?:price|fee|rate|offer|program(?:me)?|package|service|course)\s+(?:is|costs?|starts\s+(?:at|from))\s+$|\b(?:priced\s+at|costing|it\s+costs|i\s+charge|we\s+charge)\s+$", re.I)
_COLD = re.compile(r"\b(?:cold|outreach|prospect\w*|opener)\b", re.I)


def fits(purpose, raw):
    """A first message to someone new. A DM sequence for people already in touch is not this."""
    return purpose in {"cold email", "spoken video script"} or (purpose == "direct messages" and bool(_COLD.search(raw or "")))


def _count(pattern, raw, default):
    m = re.search(r"\b" + _N + r"\s+" + pattern, raw, re.I)
    if not m: return default
    return max(1, int(m[1]) if m[1].isdigit() else _NUM[m[1].lower()])


def _group(who):
    """"a UK dental implant clinic" -> "UK dental implant clinics"; a group stays as it was typed."""
    m = re.match(r"(?:an?|one)\s+(.+)$", who, re.I)
    if not m: return re.sub(r"^the\s+", "", who, flags=re.I)
    one = m[1].strip()
    if re.search(r"\b(?:who|that|which|in|with|from|near)\b", one, re.I): return "businesses like yours"
    if re.search(r"(?:s|x|ch|sh)$", one, re.I): return one + ("" if one.lower().endswith("s") else "es")
    return re.sub(r"y$", "ies", one) if re.search(r"[^aeiou]y$", one, re.I) else one + "s"


def _brief(raw, profile):
    """What the ask itself says: who it is for, what is offered, and any price, word for word."""
    m = _WHO.search(raw) or _WHO_TO.search(raw)
    who = _group(re.sub(r"\s+", " ", m[1]).strip(" \"'")) if m else (profile.get("buyer") or "")
    if not who or len(who) > 90: who = "[who you help]"
    line = ""
    give, mine = _GIVES.search(raw), _MINE.search(raw)
    if give and not _MONEY.match(give[2].strip()):
        line = f"I'm offering {who} {give[2].strip()}." if "offer" in give[1].lower() else f"I help {who} with {give[2].strip()}."
    elif mine: line = f"I help {who} with my {mine[1].strip()}."
    elif profile.get("offer") and len(profile["offer"]) <= 90 and "\n" not in profile["offer"]: line = f"I help {who} with {profile['offer'].strip(' .')}."
    line = line or f"I help {who} with [what you do for them]."
    price, left = "", []
    for x in _MONEY.finditer(raw):
        typed = x[0].strip()
        if typed in line: continue
        if not price and _CHARGES.search(raw[:x.start()]): price = f" At {typed}, every booking counts."
        elif not price and _OWN_PRICE.search(raw[:x.start()]): price = f" It's {typed}."
        else: left.append(typed)
    return line + price, left


_FOLLOW = ("One useful place to start is the point where enquiries stop turning into conversations.",
           "I know you're busy, so I'll keep this short. If this is on your list, reply \"yes\" and I'll send you the details. If it isn't, just say and I'll leave it there.",
           "Here's a real example of how I work: [one true example, in a line]. Would it help if I showed you how that would look for you?",
           "What's the main thing holding this back for you right now? A one-line answer is fine.",
           "This is my last message, so I don't fill up your inbox. If the timing is better later on, reply any time and we'll pick it up.")
_DAYS = (3, 7, 14, 21, 30)
_ASKS = ("Is that something you're working on right now?", "Would it be useful if I sent you the first thing I'd look at?", "Who looks after that for you at the moment?",
         "Are you happy with how that's going today?", "Is it worth a quick chat this week?")


def write(purpose, raw, user):
    """-> the finished template, in markdown."""
    from . import copy_desk
    raw = re.sub(r"\s+", " ", raw or "").strip()
    f = copy_desk.facts(user, raw)
    if purpose == "spoken video script":
        audience = re.search(r"(?i)\b(?:targeting|aimed at|for)\s+([^,.?!\n]{3,65})", raw)
        who = audience[1] if audience else f.get("buyer")
        opening = f"Think about what matters to {who}." if who and "[" not in who else "Start with the first question a visitor might ask."
        return (opening + " If someone has just found you, can they see what you do and how to get started? "
                "Try looking at the first screen on your phone. Read the headline, then find the next step without scrolling. "
                "If you have to search for it, try moving one clear invitation up beside the headline. "
                "Tell people what happens after they click so they can decide whether it’s right for them. "
                "Would you like to walk through that together?")
    line, left = _brief(raw, f)
    email = purpose == "cold email"
    several = min(5, _count(r"(?:(?:cold|short|different|instagram|outreach)\s+){0,3}(?:dms?|direct\s+messages?|e-?mails?|openers?)\b", raw, 1))
    follow = min(5, _count(r"(?:short\s+)?follow[- ]?ups?\b", raw, 0 if several > 1 else 2))
    out = []
    for i in range(several):
        head = f"**{'Email' if email else 'Message'} {i + 1}**" if several > 1 else "**Opener**"
        if email:
            out.append(f"{head}\n\n**Subject:** An idea for your business\n\n{line}\n\n{copy_desk._sign(f)}")
        else: out.append(f"{head}\n\n{line}")
    for i in range(follow):
        out.append(f"**Follow-up {i + 1} (day {_DAYS[i]})**\n\n{_FOLLOW[i if i < follow - 1 or follow < 3 else 4]}" + (f"\n\n{copy_desk._sign(f)}" if email else ""))
    tail = "Nothing has been sent or built. Review before sending."
    if left: tail += f" You mentioned {' and '.join(dict.fromkeys(left))}: add it where it fits."
    return "\n\n".join(out) + "\n\n" + tail + " This is a ready-made draft, so it cost no credits."
