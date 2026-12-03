"""CORRECTIONS C-02 / B-2 (E-08 / L-04): one chat price, shown before sending and never exceeded.

quote(text) is what the composer and GET /api/credits/chat-quote show; the number is the same cap usage._settle_one applies to a chat turn
(usage.chat_cap), and Credits shows it as chat_max. Free turns (L-01 controls, C-10 identity, C-03 vague goals) quote 0. A Planner run
("set up my whole business") is several builds: it quotes its total and the chat asks for a yes before anything runs."""
import re

PLANNER = re.compile(r"\b(?:set\s+up|build|run|do)\s+(?:my|the)\s+whole\s+business\b|\bget\s+me\s+\d+\s+(?:new\s+)?(?:clients?|students?|members?)\b"
                     r"|\bget\s+my\s+first\s+\d+\s+(?:clients?|students?)\b|\b\d+\s+(?:booked\s+)?(?:sales\s+)?calls?\s+(?:this|next|in)\b", re.I)


def _cap():
    from . import usage
    return float(usage.chat_cap())


def _image():
    try:
        from . import price_book
        return float(price_book.action_credits("image"))
    except Exception:
        return _cap()


def plan_total(plan):
    """The most a Planner run can cost: each build step is one chat-capped build; an image step is the image price. Other steps are free."""
    tot = 0.0
    for s in (plan or {}).get("steps") or []:
        if s.get("tool") == "build": tot += _cap()
        elif s.get("tool") == "creative": tot += _image()
    return round(tot, 2)


# P0-02 / AG-33: a message that asks for a picture or a video starts a render (and its ad copy) inside the same turn, so the quote
# names that cost up front. A script, copy, caption or hook request never renders, so it never quotes one.
RENDER_ASK = re.compile(r"\b(?:make|create|generate|render|design|produce|enhance|edit|turn|build|give\s+me|i\s+want|need)\b[^.?!\n]{0,80}?"
                        r"\b(?:image|images|picture|pic|photo|graphic|visual|video|clip|reel|thumbnail|banner|static|instagram\s+ad|square\s+(?:\w+\s+)?ad)\b"
                        r"|\b(?:yes,?\s+)?(?:make|render)\s+the\s+(?:image|video|picture|ad)\b", re.I)
NOT_RENDER = re.compile(r"\b(?:script|scripts|copy|caption|captions|hook|hooks|headline|headlines|brief|outline|storyboard|text)\b", re.I)


def _render_parts():
    """(render credits, ad-copy cap) for one in-house render this workspace pays for; (0, 0) where renders aren't charged."""
    try:
        from . import credits, usage
        if not (credits._charged() and credits._v2()): return 0.0, 0.0
        return float(credits.cost("media_render", 1)), float(usage.answer_cap())
    except Exception:
        return 0.0, 0.0


BROWSE_ASK = re.compile(r"https?://|\bwww\.\w|\b[\w-]+\.(?:com|co\.uk|uk|io|net|org|ai|app)\b|(?:^|\s)@[A-Za-z0-9_.]{3,}"
                        r"|\b(?:research|look\s+at|open|read|check|review|browse|visit)\b[^.?!\n]{0,60}\b(?:site|website|page|instagram|youtube|channel|profile|tiktok)\b", re.I)
BROWSE_MINUTES = 2   # the browser hold inside a chat turn is capped to what the quote names (browser_meter reads turn_remaining)


def _browse_part():
    try:
        from . import credits
        if not (credits._charged() and credits._v2()): return 0.0
        return float(credits.cost("browser_minute", 1)) * BROWSE_MINUTES
    except Exception:
        return 0.0


EMAIL_ADDR = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.I)
def asks_browse(t):
    # v4 N-5: "email test-lead@example.com" names an address, not a site to open: no browser minutes in the quote
    return bool(BROWSE_ASK.search(EMAIL_ADDR.sub(" ", t or "")))


# NEW-58: "script" in a message means two different asks. Script work (write / draft / tighten ... script): the script is the thing to
# make, nothing renders. A render from a script: the script is supplied or pointed at ("using this script: ...", "turn this script into
# a video ad", "here is the script") and the thing to make is the video or ad.
SCRIPT_SUPPLIED = re.compile(r"\b(?:this|that|the\s+attached|the\s+following|the\s+above|attached)\s+script\b|\bscript\s*:"
                             r"|\bhere(?:'s|\s+is)\s+(?:the|my|a)\s+script\b|\b(?:from|using|out\s+of|based\s+on)\s+(?:the|my|our|a)\s+script\b"
                             r"|\bscript\s+(?:is\s+)?(?:below|above|attached)\b", re.I)
SCRIPT_WORK = re.compile(r"\b(?:write|rewrite|draft|edit|improve|shorten|tighten|review|critique|fix|polish|punch\s+up|score|rate|check|translate|simplify)\b"
                         r"[^.?!\n]{0,25}\bscripts?\b", re.I)
def renders_from_script(t):
    """True when the message supplies or points at a script as the SOURCE (so a video / ad asked for beside it is a render), and the
    words before it are not script work. Only the words up to the script reference are read: a pasted script may say anything."""
    t = t or ""
    m = SCRIPT_SUPPLIED.search(t)
    return bool(m) and not SCRIPT_WORK.search(t[:m.end()])


def asks_render(t):
    t = t or ""
    if not RENDER_ASK.search(t): return False
    return not NOT_RENDER.search(t) or bool(re.search(r"\brender\b", t, re.I)) or renders_from_script(t)


def _page_build(t):
    try:
        from . import agent
        kind = agent._site_kind(None, t)
        return agent.PAGE_ACTION.get(kind) if kind else None
    except Exception:
        return None


# LB-05: "build / write / plan my webinar" is the script-and-slides build the Webinars page prices as estimates.webinar_script. The chat
# names that same figure before the message is sent, and the build is held to it (usage.build_cap). A question about webinars is not a build.
WEBINAR_BUILD = re.compile(r"\b(?:build|write|make|create|draft|plan|prepare|outline|put\s+together|give\s+me|do)\b[^.?!\n]{0,60}?\bwebinars?\b"
                           r"|\bwebinar\s+(?:script|slides|outline|deck)\b", re.I)


def _webinar_script(t):
    if not WEBINAR_BUILD.search(t or ""): return None
    try:
        from . import webinarrun
        if webinarrun.wants_hosting(t): return None   # the hosted webinar is its own priced card (webinar_build)
    except Exception:
        pass
    try:
        from . import usage
        return float(usage.webinar_cap())
    except Exception:
        return None


def quote(text):
    t = (text or "").strip()
    from . import control_intent, identity_q
    if control_intent.parse(t) or identity_q.is_free_text(t):
        return {"credits_max": 0, "free": True, "asks_first": False, "label": "Free: this costs nothing."}
    if PLANNER.search(t):
        try:
            from . import agent_ops
            total = plan_total(agent_ops.build_plan(t, {"username": ""}))
        except Exception:
            total = _cap() * 6
        return {"credits_max": total, "free": False, "asks_first": True,
                "label": f"This is a multi-step plan: up to {total:g} credits. I'll show the plan and ask before anything runs."}
    act = _page_build(t)
    if act:   # C-12: a hosted page/funnel/webinar build is priced from the book, not the chat cap
        from . import price_book
        c = float(price_book.action_credits(act))
        what = "hosted webinar" if act == "webinar_build" else "hosted funnel"
        return {"credits_max": c, "free": False, "asks_first": True, "action": act,
                "label": f"A {what} build is {c:,.0f} credits. I'll show the cost on a card and ask before anything runs."}
    w = _webinar_script(t)
    if w:
        return {"credits_max": w, "free": False, "asks_first": False, "action": "webinar_script",
                "label": f"A webinar script and slides build is about {w:g} credits, charged by the AI work it takes and never more than {w:g}. "
                         "A question back to you is free."}
    cap = _cap()
    if asks_render(t):
        rc, cp = _render_parts()
        if rc:
            tot = round(cap + cp + rc, 2)
            return {"credits_max": tot, "free": False, "asks_first": False, "render": rc,
                    "label": f"Up to {tot:g} credits: up to {cap:g} for this reply, up to {cp:g} to write the ad copy and {rc:g} for the render. "
                             "Never more; a render that fails is given back. A question back to you is free."}
    if asks_browse(t):
        bc = _browse_part()
        if bc:
            tot = round(cap + bc, 2)
            return {"credits_max": tot, "free": False, "asks_first": False, "browse": bc,
                    "label": f"Up to {tot:g} credits: up to {cap:g} for this reply and up to {bc:g} for {BROWSE_MINUTES} minutes in the browser. "
                             "Never more; a page that doesn't open is free. A question back to you is free."}
    return {"credits_max": cap, "free": False, "asks_first": False,
            "label": f"Up to {cap:g} credits for this reply, never more. A question back to you is free."}
