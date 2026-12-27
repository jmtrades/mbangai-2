"""Fix + sweep round, 15 Dec 2026 (seen live): "Give me 3 hook ideas for a fitness coach's Instagram reel" ran the ideas builder and
saved a "Ranked campaign + offer ideas" report.

A request for a short list of ideas, examples, tips or suggestions is answered in the chat: a numbered list, nothing built, nothing
saved, no file card. Only an explicit build / make / create / save / write ask, or a named file (a hook bank, a report, a document),
builds something. A piece asked for by its own name ("5 hooks", "3 headlines") keeps its own tool.

The switch is SHORT_LIST_IN_CHAT below (code only, no environment variable): False puts the old routing back."""
from __future__ import annotations
import re

SHORT_LIST_IN_CHAT = True
MAX = 10          # more than this is a job for a builder (a 50-hook bank), not a chat reply
MAX_CHARS = 320   # a long message is a brief, not a quick ask

_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
          "couple": 2, "few": 3, "handful": 5, "some": 5, "several": 5}
_QTY = r"(?P<n>\d{1,3}|one|two|three|four|five|six|seven|eight|nine|ten|a\s+couple(?:\s+of)?|a\s+few|a\s+handful\s+of|some|several)"
_NOUN = r"(?:ideas?|examples?|tips?|suggestions?|options?)"
_THING = r"(?P<thing>(?:(?!for\b|about\b|on\b|to\b|of\b|and\b)[a-z][\w'/&-]*\s+){0,4}?" + _NOUN + r")\b"
_VERB = (r"(?:give|gimme|suggest|share|list|tell|show|send|name|offer|throw|hit|brainstorm|recommend|think\s+of|come\s+up\s+with|"
         r"get|have)\s+(?:me|us)?\s*(?:with\s+|up\s+with\s+)?")
_ASK = re.compile(
    r"(?:^|[.!?\n]\s*|,\s*(?:so\s+|and\s+)?|\b(?:please|pls|ok(?:ay)?|hey|hi|hello|so)[,\s]+)"
    r"(?:(?:can|could|would|will)\s+(?:you|u|i|we)\s+(?:please\s+|pls\s+|just\s+|quickly\s+)*" + _VERB +
    r"|(?:please\s+|pls\s+|just\s+|quickly\s+)*" + _VERB +
    r"|(?:i|we)\s*(?:need|want|would\s+like|'d\s+like|could\s+use|am\s+after|'m\s+after|am\s+looking\s+for|'m\s+looking\s+for)\s+"
    r"|what\s+(?:are|would\s+be)\s+|what're\s+)"
    + _QTY + r"\s+(?:of\s+)?(?:(?:more|quick|good|great|fresh|new|different|strong|solid|simple|easy)\s+)*" + _THING, re.I)
_BARE = re.compile(r"^\W*" + _QTY + r"\s+(?:(?:more|quick|good|great|fresh|new|different|strong|solid|simple|easy)\s+)*" + _THING + r"\s+(?:for|about|on|to)\b", re.I)
# an explicit ask to make or keep something, or a named file: the builders keep those
_BUILD = re.compile(r"\b(?:build|make|create|save|generate|produce|design|render|draft|write|rewrite|record|film|schedule|post|publish|launch|"
                    r"turn\s+(?:it|them|these|this|those)\s+into|put\s+(?:it|them|these|this|those)\s+(?:in|into)|export|download)\b", re.I)
_FILE = re.compile(r"\b(?:hook\s+bank|swipe\s+file|report|documents?|docs?|pdf|files?|spreadsheet|slides?|deck|ranked|rank\s+(?:them|these|the)|"
                   r"scor(?:e|ed)\s+(?:them|these)|scorecard)\b", re.I)
_LATER = re.compile(r"\b(?:every|each)\s+(?:day|week|month|morning|evening|mon|tues?|wed(?:nes)?|thu(?:rs)?|fri|sat(?:ur)?|sun)\w*|\b(?:daily|weekly|monthly|tomorrow|tonight)\b|"
                    r"\bat\s+\d{1,2}(?::\d\d)?\s*(?:am|pm)\b|\bon\s+(?:mon|tues|wednes|thurs|fri|satur|sun)day\b|\bremind\s+me\b|\bin\s+\d+\s+(?:min|hour|day|week)", re.I)
_SUBJECT = re.compile(r"\b(?:for|about|on|to)\s+(.{3,200}?)[\s.?!]*$", re.I | re.S)
_ADVICE = re.compile(r"\b(?:tips?|suggestions?)$", re.I)
_SHORT_NAME = re.compile(r"\b(?:name|title|tagline|slogan|handle|hashtag)s?\b", re.I)

UNAVAILABLE = ("I couldn't write those just now. Nothing was made and nothing was charged. Ask me again in a minute and I'll list them right here.")


def _count(n):
    n = re.sub(r"\s+", " ", str(n or "").lower()).strip()
    if n.isdigit(): return int(n)
    for w in n.split():
        if w in _WORDS: return _WORDS[w]
    return 3


def wants(text):
    """{'n', 'thing', 'subject'} when the message asks for a short list to read in the chat, else None."""
    if not SHORT_LIST_IN_CHAT: return None
    t = str(text or "").strip()
    if not t or len(t) > MAX_CHARS or "[Attached " in t or re.search(r"https?://|www\.", t) or t.count("\n") > 2: return None
    m = _ASK.search(t) or _BARE.search(t)
    if not m: return None
    n = _count(m.group("n"))
    if n < 1 or n > MAX: return None
    head, tail = t[:m.start("n")], t[m.end():]   # the words before the count: "post ideas" and "launch ideas" are things, not orders
    if _BUILD.search(head) or _FILE.search(t) or _LATER.search(t): return None
    if re.search(r"(?:\band\b|\bthen\b|[,;.])\s*(?:please\s+)?" + _BUILD.pattern, tail, re.I): return None   # "... and save them", "... then build the page"
    thing = re.sub(r"\s+", " ", m.group("thing")).strip().lower()
    if n == 1: thing = re.sub(r"s$", "", thing)
    elif not thing.endswith("s"): thing += "s"
    s = _SUBJECT.search(tail)
    return {"n": n, "thing": thing, "subject": (s.group(1).strip() if s else "")[:160]}


def route(text, tid, user):
    """The plan for a short-list ask, or None. A piece asked for by its own name ("5 hooks for my offer") is left to its own tool."""
    w = wants(text)
    if not w: return None
    try:
        from . import agent_methodlab as _ml
        if _ml.strong(text, tid, user): return None
    except Exception: pass
    try:   # a question ("what are some content ideas for a yoga studio?") already gets the coach's answer and never builds
        from . import question_gate as _qg
        if _qg.coach_question(text): return None
    except Exception: pass
    if _ADVICE.search(w["thing"]):   # tips and suggestions are coaching: the coach answers from what it knows about their business
        return {"action": "tools", "say": "", "calls": [{"tool": "coach", "question": str(text or "").strip()}]}, "short_list"
    return {"action": "tools", "say": "", "calls": [{"tool": "short_list"}]}, "short_list"


def clean(raw, n, thing=""):
    """Whole, different lines only: numbering and quotes off, claims and banned wording out, repeats and cut-off lines dropped."""
    from .roles import core, ideation as ID
    out, seen = [], set()
    short = bool(_SHORT_NAME.search(thing or ""))
    for x in raw if isinstance(raw, list) else []:
        if isinstance(x, dict): x = x.get("text") or x.get("item") or x.get("idea") or x.get("hook") or ""
        if not isinstance(x, str): continue
        line = re.sub(r"^\s*(?:[-*•]+|\(?\d{1,2}[.):]|#+)\s*", "", x.strip()).strip()
        line = re.sub(r"\s+", " ", line.replace("**", "")).strip()
        if core.tainted(line): continue
        try:
            from . import agent, provider_scrub
            line = agent.safe(provider_scrub.scrub(core.scrub(line))).strip()
        except Exception:
            line = core.scrub(line).strip()
        if not line or "[PROOF" in line or "placeholder" in line.lower(): continue
        line = ID.whole(ID.short(line, 220), min_words=1 if short else 3)
        k = ID.same_key(line)
        if not line or not k or k in seen: continue
        seen.add(k); out.append(line)
        if len(out) >= n: break
    return out


_SYS = ("You answer inside a chat for a business owner. Reply JSON {\"items\": [str]} with exactly %d %s for what the message asks. "
        "Each item is one finished line of at most 160 characters, specific to the subject of the message, clearly different from the others and ready to use as written. "
        "No numbering, no headings, no preamble, no explanation after an item. No income, weight or result promises, no invented statistics or testimonials, "
        "no names of real people, brands or software.")


def write(text, n, thing, user):
    """Up to n lines from the model. [] when the model is unavailable: the caller says so plainly and never fills in a template."""
    from . import llm
    from .roles import core
    if not (llm.available() or llm._proxied()): return []
    own = ""
    if re.search(r"\b(?:my|our|me|we|i)\b", text or "", re.I):
        try:
            f = core.facts(user["username"], text)
            own = f"\nTHEIR BUSINESS (use only if the message is about their own business): offer: {f['offer']}; audience: {f['niche']}"
        except Exception: own = ""
    got = clean((core.ai_json(_SYS % (n, thing), f"MESSAGE: {str(text)[:400]}{own}", max_tokens=700) or {}).get("items"), n, thing)
    if 0 < len(got) < n:   # one top-up for the lines that were dropped; never a repeat of what is already there
        more = (core.ai_json(_SYS % (n - len(got), thing), f"MESSAGE: {str(text)[:400]}{own}\nALREADY WRITTEN (do not repeat or reword these):\n" + "\n".join("- " + g for g in got),
                             max_tokens=500) or {}).get("items")
        got = clean(got + (more if isinstance(more, list) else []), n, thing)
    return got[:n]


def reply(items, w):
    n = len(items); thing = w["thing"] if n != 1 else re.sub(r"s$", "", w["thing"])
    head = f"Here {'are' if n != 1 else 'is'} {n} {thing}:" if n == w["n"] else f"Here {'are' if n != 1 else 'is'} {n} {thing} (the others didn't pass my checks, so I left them out):"
    return head + "\n\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(items, 1))


def t_short_list(turn, sid, c, user):
    text = turn.user_text or ""
    w = wants(text) or {"n": 3, "thing": "ideas", "subject": ""}
    turn.step(sid, label=f"Writing {w['n']} {w['thing']}", tool="short_list", status="running")
    items = write(text, w["n"], w["thing"], user)
    if not items:
        turn.step(sid, status="done", detail="nothing written")
        turn.say(UNAVAILABLE)
        return {"tool": "short_list", "final": True, "count": 0, "ai": False}
    turn.step(sid, status="done", detail=f"{len(items)} in chat, nothing saved")
    turn.say(reply(items, w))
    return {"tool": "short_list", "final": True, "count": len(items)}


def register():
    from . import agent
    agent.TOOLS["short_list"] = t_short_list; agent.LABELS["short_list"] = "Quick list"
