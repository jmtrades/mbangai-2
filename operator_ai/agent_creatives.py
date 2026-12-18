"""Creative sets in chat (upgrade round, phase C). The engine is creative_sets.py.

What reaches this tool:
  - "make me ad creatives" / "3 ad variations" / "a creative set" / "my ad in all sizes": several ad designs, each in three sizes,
    plus two mockups;
  - "make a mockup of my offer" / "a workbook cover" / "a webinar registration page mockup" / "a thumbnail": the set, led by that.
What does NOT (the paths that were already there keep them): one ad ("make me an image ad"), video ads, carousels on their own, ad
copy or scripts, questions about ads or mockups, anything with a link or an attached file.

The pictures are drawn in-house from the member's own ad copy; nothing is posted, sent or uploaded and no ad account is touched."""
from __future__ import annotations
import re

from . import creative_sets as CS

_VERB = r"(?:make|create|design|build|generate|produce|draw|mock\s?up|give\s+me|get\s+me|do\s+me|i\s+need|i\s+want|i'?d\s+like|can\s+you\s+(?:make|create|design|do)|could\s+you\s+(?:make|create|design|do)|let'?s\s+(?:make|do))"
_SET = (r"(?:\b(?:ad|static|image|social)\s+creatives\b|\bcreatives\s+for\s+my\b|\bcreative\s+(?:set|pack)\b|\bad\s+(?:pack|variations?|designs)\b"
        r"|\b(?:\d|three|four|five|a\s+few|several|multiple)\s+(?:different\s+)?(?:ad\s+|static\s+|image\s+)?(?:creatives|variations|ad\s+designs|ad\s+versions|ad\s+options)\b"
        r"|\bads?\s+in\s+(?:all|every|three|3|different|multiple)\s+(?:the\s+)?sizes\b|\bvariations\s+of\s+(?:my|the|an?)\s+ad\b)")
_MOCK = r"(?:\bmock-?ups?\b|\b(?:e-?book|book|workbook|guide|lead\s+magnet)\s+cover\b|\b(?:youtube\s+|video\s+)?thumbnails?\b)"
ASK = re.compile(rf"\b{_VERB}\b[^.?!\n]{{0,80}}(?:{_SET}|{_MOCK})|^\s*(?:{_SET}|{_MOCK})", re.I)
NOT = re.compile(r"\bvideo\s+ads?\b|\breels?\b(?!\s+cover)|\bscripts?\b|\bcopy\b|\bcaptions?\b|\bwhat\s+(?:is|are|makes|should)\b|\bhow\s+(?:do|does|should|can|to|many|much)\b|\bwhy\b|\bshould\s+i\b|\bexplain\b|\bcheck\b|\breview\b"
                 r"|\bscore\b|\bcritique\b|\bidea(?:s)?\b|\bbrief\b|\bplan\b|\bstrategy\b|\bwrite\b|\bwireframe\b|\bapp\s+mock|\bwebsite\s+mock|\bui\s+mock|\blogo\b", re.I)
URL = re.compile(r"https?://|www\.", re.I)


def _uname(user): return (user or {}).get("username") if isinstance(user, dict) else str(user or "")


def fast(text, tid, user):
    """The plan for a creative-set ask, or None. Called from agent.plan."""
    if not CS.enabled(): return None
    t = (text or "").strip()
    if not t or len(t) > 320 or "[Attached " in t or URL.search(t) or not _uname(user): return None
    if not ASK.search(t) or NOT.search(t): return None
    return {"action": "tools", "say": "", "calls": [{"tool": "creative_set", "prompt": t}]}, "fast"


def _copy(username, ask):
    """The words for the set: the member's own ad copy, written the same way and under the same rules as a single ad."""
    from . import inhouse_ad as I, member_context
    prof, ctx = {}, ""
    try: prof = dict(member_context.profile(username or "-") or {})
    except Exception: prof = {}
    try:
        from . import mbang; ctx = mbang._context(username or "-")
    except Exception: ctx = ""
    try:
        from . import business_fit; niche = str(prof.get("niche") or business_fit.audience(prof, default="business owners"))
    except Exception: niche = str(prof.get("niche") or "business owners")
    offer = str(prof.get("offer") or "the programme")
    from . import ad_direction
    confirmed = ad_direction.facts(username or "-")
    from . import market_patterns
    structure = market_patterns.direction(market_patterns.collect(username, confirmed, ask or ""))
    if structure:
        confirmed["structure_guidance"] = structure
    c, ai = I.write_copy("image", ask, ctx, offer, niche, profile=confirmed)
    if not ai and not member_context.FOR_CLIENT.get() and not (confirmed.get("mechanism") or confirmed.get("deliverables")):
        try: c = _own_words(c, prof)
        except Exception: pass
    return c, ai, niche


def _own_words(c, prof):
    """Upgrade round G (the 12-member hunt): with AI writing unavailable every member got the same three hooks. The built-in set now
    leads with the member's own offer and the people it is for, taken from their saved profile word for word. Nothing is promised and
    nothing is invented: a line that reads as a health or outcome claim keeps the neutral wording."""
    from . import inhouse_ad as I
    off = I.clean(prof.get("offer"), 64); who = I.clean(prof.get("avatar"), 40)
    if not off or CS._GENERIC.match(off): return c
    cap = lambda s: s[:1].upper() + s[1:]
    ok = lambda s: bool(s) and not I._health_flag(s)
    c = dict(c); hl = [str(x) for x in (c.get("hook_lines") or [])]
    while len(hl) < 3: hl.append("")
    head = cap(off) + "."
    if ok(head): c["headline"] = head; c["highlight"] = ""
    if who and ok(who):
        c["pain"] = f"{cap(who)}: this one is for you."
        hl[2] = f"Made for {who}."
        if who.lower() not in off.lower(): c["sub"] = f"{cap(off)}, made for {who}. One clear plan, step by step."
    how = f"How {off} works"
    if ok(how) and len(how) <= 70: hl[1] = how
    c["hook_lines"] = hl
    return c


def t_creative_set(turn, sid, c, user):
    A = _agent(); un = _uname(user); ask = str(c.get("prompt") or "")
    turn.step(sid, label="Writing the hooks", status="running")
    try: copy, ai, niche = _copy(un, ask)
    except Exception as e:
        from . import inhouse_ad as I, member_context
        if member_context.FOR_CLIENT.get():
            turn.step(sid, label="Check the client brief", status="done")
            turn.say(e.text if isinstance(e, I.RenderFailed) else "I couldn't load this client's brief. Check My clients and try again.")
            return {"tool": "creative_set", "status": "failed", "final": True}
        copy, ai, niche = I.default_copy(), False, "business owners"
    turn.step(sid, label="Drawing and checking each design", status="running", detail="feed, story and square")
    want = CS.plan(ask)
    try:   # upgrade round D: the member's own writing rules hold on every picture (no emojis, words they never use, short when they asked for short)
        from . import member_style as MS
        _r = MS.rules(un)
        if MS.any_rule(_r):
            copy = MS.apply_all(copy, _r)
            if isinstance(copy.get("bullets"), list): copy["bullets"] = MS.trim(copy["bullets"], _r)
    except Exception: pass
    title = "Ad creatives" + ("" if CS._GENERIC.match(str(copy.get("offer") or "")) else f": {copy.get('offer')}")
    try: rec = CS.make(un, copy, title=title, request=ask, want=want, topic=niche)
    except CS.CreativeError as e:
        turn.step(sid, label="The designs didn't pass the check", status="done")
        turn.say(str(e)); return {"tool": "creative_set", "status": "failed", "final": True}
    except Exception as e:   # the new path failed: the single in-house ad that was here before still works
        try:
            from . import swallowed; swallowed.note("creative_set.make", e)
        except Exception: pass
        old = A.TOOLS.get("creative")
        if old:
            turn.step(sid, label="Making one ad instead", status="running")
            return old(turn, sid, {"tool": "creative", "kind": "image", "prompt": ask}, user)
        turn.say("I couldn't draw the set just now. Nothing was charged for it. Ask again in a moment."); return {"tool": "creative_set", "status": "failed", "final": True}
    if rec.get("reused"):
        turn.step(sid, label="Found the existing designs", status="done")
        turn.emit({"t": "card", "kind": "creative_set", "id": rec["id"], "title": rec["title"]})
        turn.say("I've opened your saved designs for this brief. "
                 "For a new angle, add a customer question, a different step in the method or a new photo.")
        return {"tool": "creative_set", "id": rec["id"], "reused": True, "final": True}
    n = rec["counts"]
    summary = f"{n['ads']} ad designs in {n['sizes']} sizes"
    if n["previews"]:
        summary += f", {n['previews']} mockups"
    turn.step(sid, label=summary, status="done")
    turn.emit({"t": "card", "kind": "creative_set", "id": rec["id"], "title": rec["title"]})
    names = [it["name"].lower() for it in rec["items"] if it["kind"] == "mockup"]
    lines = [f"Your creative set is ready for review. **{n['ads']} ad designs** in three sizes "
             "(feed 4:5, story 9:16, square 1:1)."]
    if names:
        lines.append(f"**{n['previews']} mockups** showing {A.safe(', '.join(names))}.")
    if n["carousel"]:
        lines.append(f"A {n['carousel']}-slide carousel is included.")
    if n["thumbnail"]:
        lines.append("A thumbnail is included.")
    if rec.get("review"):
        lines.append(rec["review"])
    lines.append("Download the PNGs, editable PowerPoint files and PDFs separately or together in one ZIP. "
                 "Nothing has been posted or sent.")
    lines.append("To revise a design, tell me which hook, image or offer to change.")
    turn.say("\n\n".join(lines))
    return {"tool": "creative_set", "id": rec["id"], "ads": n["ads"], "previews": n["previews"], "ai": bool(ai), "final": True}


def _agent():
    from . import agent
    return agent


def register():
    A = _agent()
    A.TOOLS["creative_set"] = t_creative_set
    A.LABELS["creative_set"] = "Ad creatives"


try: register()
except Exception: pass
