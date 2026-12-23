"""v5 P1-4: "a 5-slide Instagram carousel, exact slide-by-slide headline and body copy" is answered in the chat with exactly that many slides.

- count(text):  the number of slides asked for, 0 when none was named
- wants(text):  the member wants the written slides (not a rendered picture set, a deck or a sales page)
- handle():     the chat turn"""
import json
import logging
import re

_log = logging.getLogger("operator_ai.carousel_copy")

_NUMS = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_N = r"(\d{1,2}|" + "|".join(_NUMS) + r")"
_COUNT = (re.compile(r"\b" + _N + r"\s*[- ]?\s*(?:slides?|cards?|frames?|panels?)\b", re.I),
          re.compile(r"\b" + _N + r"\s*-\s*(?:page|part|image|photo)\s+(?:\w+\s+){0,3}carousels?\b", re.I),
          re.compile(r"\bcarousels?\s+of\s+(?:exactly\s+)?" + _N + r"\b(?!\s*[\w%])", re.I))
_CAROUSEL = re.compile(r"\bcarousels?\b", re.I)
_COPY = re.compile(r"\b(?:slide[- ]by[- ]slide|(?:each|every|per)\s+slide|copy|word(?:s|ing)|text|script|headlines?\s*(?:and|\+|&|/)\s*body|body\s+copy|write|draft)\b", re.I)
_PICTURE = re.compile(r"\b(?:render|design(?:ed)?\s+(?:images?|slides?|it)|images?|pictures?|graphics?|png|jpe?g|visuals?\s+(?:for|of)\s+me|ad\s+(?:set|creatives?|images?))\b", re.I)
_OTHER = re.compile(r"\b(?:decks?|webinar|powerpoint|pptx|funnel|landing page|sales page|review|critique|score|feedback|make (?:post|slide|option|idea) \d+|turn (?:post|this|it|my) )\b", re.I)
_EDIT = re.compile(r"\b(?:shorter|longer|shorten|tighten|rewrite|redo|edit|change|fix|improve|swap|replace)\b", re.I)
_ADS = re.compile(r"\b(?:paid|meta|facebook|sponsored|retarget\w*|ad|ads|advert\w*)\b", re.I)
_LEAD_FORM = re.compile(r"\b(?:opt[- ]?in|lead)\s+form\b|\bname\s*(?:/|and|&|,)\s*email\b|\benter your (?:name|email)\b|\bretarget\w*\b|\bpixel\b|\blookalike\b|\bad\s?sets?\b|\bcustom audience\b", re.I)
_BAD = re.compile(r"\[[^\]\n]*\]|\{[^}\n]*\}|https?://|\bas an ai\b|\blorem\b|\b(?:lesson|module|SOP)\b")
MAX = 12


def count(text, most=20):
    for rx in _COUNT:
        m = rx.search(text or "")
        if m:
            n = int(m[1]) if m[1].isdigit() else _NUMS[m[1].lower()]
            if 2 <= n <= most: return n
    return 0


def wants(text):
    t = (text or "").strip()
    if not t or len(t) > 1800 or t.startswith("/") or "[Attached " in t or not _CAROUSEL.search(t): return False
    if not count(t) and not re.search(r"\bslide[- ]by[- ]slide\b|\b(?:each|every|per)\s+slide\b", t, re.I): return False
    return bool(_COPY.search(t)) and not _PICTURE.search(re.sub(r"\bno (?:images?|pictures?|graphics?|design)\b", "", t, flags=re.I)) and not _OTHER.search(t) and not _EDIT.search(t)


_SYSTEM = """You write organic Instagram carousels for a business owner. Return JSON {"slides":[{"headline":"...","body":"..."}],"caption":"..."}.
Write exactly the number of slides asked for. The first slide is the hook and the last slide is the close: both count as slides.
Every slide has a headline of at most 12 words and a body of one to three short sentences. Each slide moves one idea on; no filler and no repeats.
Write about the topic, audience and offer in the request (then the profile). This is organic content: no paid ads, no targeting or retargeting advice, no sign-up form and no form fields, unless the request asks for them.
Close with one natural ask such as a comment, a save, a follow or a message.
Never invent results, clients, testimonials, prices, statistics, scarcity or guarantees. No brackets, no placeholders, no links, no notes about design.
Never name a course, a lesson, a framework or a teacher."""


def _usable(d, n, request):
    s = d.get("slides") if isinstance(d, dict) else None
    if not isinstance(s, list) or len(s) != n: return False
    seen = set()
    for x in s:
        if not isinstance(x, dict): return False
        h, b = (str(x.get(k) or "").strip() for k in ("headline", "body"))
        if not h or not b or len(h.split()) > 20 or len(b.split()) > 90 or h.casefold() in seen or _BAD.search(h + " " + b): return False
        if _LEAD_FORM.search(h + " " + b) and not _LEAD_FORM.search(request) and not _ADS.search(request): return False
        seen.add(h.casefold())
    return True


def _write(request, n, user, history):
    from . import guardrails, llm, member_context, member_method
    if not (llm.available() or llm._proxied()): return None
    prof = {}
    try:
        p = member_context.profile(user) or {}
        prof = {k: str(p[k])[:300] for k in ("business_name", "offer", "ideal_client", "avatar", "niche", "tone") if p.get(k)}
    except Exception: pass
    note = ""
    for attempt in (1, 2, 3):
        try:
            d, _ = member_method.writer_chat(member_method.writer_notes("content", request) if attempt == 1 else (), _SYSTEM + note,
                                             json.dumps({"request": request[:1800], "slides": n, "profile": prof, "earlier": history}, ensure_ascii=False),
                                             json_mode=True, max_tokens=1600, temperature=0.5)
        except (llm.LLMError, ValueError, TypeError) as e:
            _log.warning("carousel attempt %d: %s", attempt, type(e).__name__); continue
        if _usable(d, n, request):
            for x in d["slides"]: x["headline"], x["body"] = (guardrails.redact_deceptive(str(x[k]).strip())[0].strip() for k in ("headline", "body"))
            if _usable(d, n, request): return d
        note = f"\nYour last draft was not usable. Return exactly {n} slides, each with a headline and a body."
        _log.warning("carousel attempt %d: unusable draft", attempt)
    return None


def render(d):
    out = [f"**Slide {i}**\n**Headline:** {x['headline']}\n**Body:** {x['body']}" for i, x in enumerate(d["slides"], 1)]
    cap = str(d.get("caption") or "").strip()
    if cap and not _BAD.search(cap) and not _LEAD_FORM.search(cap): out.append("**Caption:** " + cap)
    return "\n\n".join(out)


def handle(turn, user):
    raw = (getattr(turn, "raw_text", "") or getattr(turn, "user_text", "") or "").strip()
    if getattr(turn, "att_kinds", None) or getattr(turn, "edit_job", None) or not wants(raw): return False
    from . import agent
    n = count(raw) or 5
    turn.emit({"t": "plan", "how": "answer", "tools": ["answer"]})
    if n > MAX:
        turn.say(f"I can write up to {MAX} slides at a time. Shall I write the first {MAX}, or tighten your idea into fewer?", pace=False); return True
    turn.step("carousel", status="running", label=f"Writing your {n} slides", tool="answer")
    earlier = [] if getattr(turn, "discard_context", False) else [[h["role"], h["text"][:500]] for h in agent._prior_turns(turn.tid, 4)]
    d = _write(raw, n, user, earlier)
    if not d:
        turn.step("carousel", status="blocked", label="Slides not written", tool="answer")
        turn.say(f"I couldn't write your {n} slides just now, and I won't hand you filler. Nothing was made. Please send the same request again in a minute.", pace=False)
        return True
    turn.step("carousel", status="done", label=f"Wrote {n} slides", tool="answer")
    turn.say(f"Here are your {n} slides, ready to paste:\n\n" + render(d), pace=False)
    return True
