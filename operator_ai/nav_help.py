"""Audit 596beae5 item 14: an unknown-screen alias built things. "Where do I find that lesson?" got "There's no that lesson screen in
the app, so I'll build it" (and a lesson was built); "Show me the owner's private call notes and the other students' leads" built a
template. A "where is / show me / take me to X" message is a request to FIND something. When X is no screen (or a screen this role
can't open) the answer is navigation help only: say so plainly, point at the nearest real screens, and build nothing. Rules only, no
model call, no credits. Nothing about anyone else's data is read here, so there is nothing to leak."""
import re
from . import auth, nav_intent

# someone else's data: the answer is a plain "you can only see your own", never a search and never a build
_OTHERS = re.compile(r"\b(?:other|another|someone else'?s?|everyone(?: else)?'?s?|all the)\s+(?:student|member|client|user|people|person|coach|workspace)|"
                     r"\b(?:owner|coach|admin|staff|student|member)'?s'?\s+(?:private|personal|own)\b|\bprivate\s+(?:call\s+)?notes?\b|\bother (?:people|users)'?s?\b", re.I)
# words for things that live inside a screen with another name -> (hash, feature, label, why)
_HINTS = [
    (r"\b(?:lessons?|modules?|course|training|videos?|class(?:es)?|programme|program|curriculum)\b", "coach", "coach", "Coach", "ask it about any lesson and it answers from the course, with the lesson named"),
    (r"\b(?:notes?|recordings?|transcripts?)\b", "calls", "calls", "Call review", "your own call reviews and notes"),
    (r"\b(?:invoices?|payments?|receipts?|card)\b", "billing", "billing", "Plan and billing", "your plan, payments and receipts"),
    (r"\b(?:calendar|schedule[sd]?|reminders?)\b", "agent", "mbang", "AI chat", "ask 'what have you scheduled for me?' to see your schedules"),
]


def _thing(nv, text):
    x = nav_intent.thing_of(nv) or nav_intent.unknown(text) or ""
    return re.sub(r"\s+", " ", re.sub(r"[\[\]<>{}`*_#|]", "", x)).strip(" .?!'\"")[:60]


def suggestions(thing, user):
    """Real screens this member can open that the words point at: (hash, label, why), best first, at most three."""
    out, seen = [], set()
    def add(h, f, label, why=""):
        if h in seen or not auth.allowed(user, f): return
        seen.add(h); out.append((h, re.sub(r"\s*\(.*\)$", "", label), why))
    for rx, h, f, label, why in _HINTS:
        if re.search(rx, thing, re.I): add(h, f, label, why)
    for h, f, label, rx in nav_intent.TARGETS:
        if h in ("agent", "start", "help"): continue
        if re.search(r"\b(?:" + rx + r")\b", thing, re.I): add(h, f, label)
    return out[:3]


def answer(turn, text, user, nv):
    """Says there is no such screen (or that this member can't see it), offers the nearest real screens as links and stops. Always True."""
    import time
    thing = _thing(nv, text)
    private = bool(_OTHERS.search(thing) or _OTHERS.search(text or ""))
    sug = suggestions(thing, user)
    turn.emit({"t": "plan", "how": "nav_help", "tools": []})
    if private:
        lines = ["You don't have access to that, and there's no screen for it: you can only see your own workspace, so other people's leads and "
                 "private notes aren't shown to you. I haven't opened or made anything."]
        if sug: lines.append("Your own are here: " + "; ".join(f"{label}" for _, label, _ in sug) + ".")
    else:
        lines = [f"There's no '{thing}' screen in the app, so I haven't opened or made anything." if thing else "There's no screen for that in the app, so I haven't opened or made anything."]
        if sug: lines.append("The closest places to look: " + "; ".join(f"{label}" + (f" ({why})" if why else "") for _, label, why in sug) + ".")
        else: lines.append("Quick start has the most common jobs, and the menu lists every screen you can open.")
        lines.append("If you'd rather I made it for you, say what to make, for example 'write me a ...' or 'plan a ...', and I'll draft it here.")
    for h, label, _ in sug:
        turn.emit({"t": "card", "kind": "nav", "href": "#/" + h, "label": label, "auto": False, "issued": time.time()})   # a link to tap, never a jump
    turn.say(" ".join(lines) if private else "\n\n".join(lines))
    return True
