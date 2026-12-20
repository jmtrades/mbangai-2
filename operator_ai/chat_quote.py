"""CORRECTIONS C-02 / B-2 (E-08 / L-04): one chat price, shown before sending and never exceeded.

quote(text) is what the composer and GET /api/credits/chat-quote show; the number is the same cap usage._settle_one applies to a chat turn
(usage.chat_cap), and Credits shows it as chat_max. Free turns (L-01 controls, C-10 identity, C-03 vague goals) quote 0. A Planner run
("set up my whole business") is several builds: it quotes its total and the chat asks for a yes before anything runs."""
import re

from . import usage

PLANNER = re.compile(r"\b(?:set\s+up|build|run|do)\s+(?:my|the)\s+whole\s+business\b|\bget\s+me\s+\d+\s+(?:new\s+)?(?:clients?|students?|members?)\b"
                     r"|\bget\s+my\s+first\s+\d+\s+(?:clients?|students?)\b|\b\d+\s+(?:booked\s+)?(?:sales\s+)?calls?\s+(?:this|next|in)\b", re.I)


def _cap():
    from . import usage
    return float(usage.chat_cap())


# t937u: a message that only asks to read / summarise one or two pasted web links is a plain page read. Anything that asks for a screenshot,
# a design or ad review, an audit, a comparison, research, social profiles or video keeps its own quote.
_URL = re.compile(r"https?://[^\s)>\]]+", re.I)
_NOT_PLAIN = re.compile(r"screenshot|screen\s?shot|design|review|audit|critique|score|rate\b|analy[sz]e|compare|research|competitor|\bad\b|\bads\b|funnel|landing|"
                        r"mobile|phone|layout|visual|look(?:s|ing)?\s+like|instagram|tiktok|facebook|linkedin|twitter|x\.com|youtube|youtu\.be|vimeo|loom|@\w", re.I)


def is_plain_read(t):
    t = no_emails(t)
    urls = _URL.findall(t)
    if not 1 <= len(urls) <= 2 or re.search(r"(?:^|\s)(?:www\.|[\w-]+\.(?:com|co\.uk|uk|io|net|org|ai|app)\b)", _URL.sub(" ", t)): return False
    hosts = " ".join(re.sub(r"^https?://([^/\s]+).*$", r"\1", u, flags=re.I) for u in urls)   # only the host: a /wiki/Sales_funnel path is not a funnel review
    return not _NOT_PLAIN.search(_URL.sub(" ", t)) and not _NOT_PLAIN.search(hosts)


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
# 8 Dec 2026: EMAIL_ADDR.sub is quadratic on a long run with no "@" in it (it retries from every character of the run): a
# 120,000-character unbroken string took about 45 s a call, and a chat send asks four times (POST /api/mbang/agent/threads: 90 s;
# tests/test_addendum_g_reviews_credits.py went over the gate's 300 s a file, on b03ed11a too). no_emails gives the same text in one
# pass: an address is looked for only where one can start (after a character that cannot be part of it, or right where the
# last one ended), and a message with no "@" is not scanned at all.
_EMAIL_START = re.compile(r"(?<![\w.+-])" + EMAIL_ADDR.pattern, re.I)
def no_emails(t):
    """EMAIL_ADDR.sub(" ", t), in linear time."""
    t = t or ""
    if "@" not in t: return t
    out, i, adjacent = [], 0, False
    while True:
        m = (EMAIL_ADDR.match(t, i) if adjacent else None) or _EMAIL_START.search(t, i)
        if not m: break
        out.append(t[i:m.start()]); out.append(" "); i = m.end(); adjacent = True
    out.append(t[i:])
    return "".join(out)
def asks_browse(t):
    # v4 N-5: "email test-lead@example.com" names an address, not a site to open: no browser minutes in the quote
    return bool(BROWSE_ASK.search(no_emails(t)))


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


# t1089u (live 11 Dec): "generate ad creatives for my offer", "make the creatives" and the follow-up "wheres the creatives" start a render too,
# so the quote names the render price up front (they used to be quoted at the plain chat cap and every render was refused mid-turn).
CREATIVES_ASK = re.compile(r"\b(?:make|create|generate|render|design|produce|build|do|give\s+me|i\s+want|i\s+need|need|want)\b[^.?!\n]{0,40}?"
                           r"\b(?:creatives?|static\s+ads?|image\s+ads?|ad\s+(?:images?|visuals?|graphics?))\b"
                           r"|\b(?:where(?:'?s|\s+(?:is|are))|show\s+me|let\s+me\s+see|i\s+(?:want|need)\s+to\s+see)\s+(?:the|my|those|them)\s+(?:\w+\s+){0,2}?"
                           r"(?:creatives?|static\s+ads?|image\s+ads?|ad\s+(?:images?|visuals?|graphics?))\b", re.I)


def asks_render(t):
    t = t or ""
    if CREATIVES_ASK.search(t) and not NOT_RENDER.search(t): return True
    if not RENDER_ASK.search(t): return False
    return not NOT_RENDER.search(t) or bool(re.search(r"\brender\b", t, re.I)) or renders_from_script(t)


def _page_build(t):
    try:
        from . import agent
        kind = agent._site_kind(None, t)
        return agent.PAGE_ACTION.get(kind) if kind else None
    except Exception:
        return None


def _redirected(t):
    """True when the chat answers this message with the free off-topic redirect (agent's A14 check, made before any route): it never
    reaches the web search, so it is never quoted or confirmed as one (live b03ed11a: a Mars weather question got the 120-credit
    dialog and then the free 'outside what I can help with' line)."""
    try:
        from . import agent, off_topic
        return bool(agent.client() and off_topic.is_off_topic(t))
    except Exception:
        return False


def _web_cap(t):
    """The web turn cap when this message will go to the model's live web search (same test the router uses), else 0."""
    try:
        from . import agent_deep_research as adr, grok_web, usage
        if _redirected(t): return 0.0
        if grok_web.enabled() and adr.needs_web(t): return float(usage.web_cap())
    except Exception: pass
    return 0.0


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
    cap = _cap()
    if asks_render(t):
        from .film_plan import requested
        if requested(t):
            return {"credits_max": cap, "free": False, "asks_first": False,
                    "label": f"Up to {cap:g} credits for the storyboard. Review footage costs in the studio before ordering."}
        rc, cp = _render_parts()
        if rc:
            tot = round(cap + cp + rc, 2)
            return {"credits_max": tot, "free": False, "asks_first": False, "render": rc,
                    "label": f"Up to {tot:g} credits: up to {cap:g} for this reply, up to {cp:g} to write the ad copy and {rc:g} for the render. "
                             "Never more; a render that fails is given back. A question back to you is free."}
    try:
        from .agentpc import web_agent as _wa
        if _wa.wants(t) and _wa.task_price() > 0:
            cost = float(_wa.task_price())
            mins = _wa.billable_minutes()
            return {"credits_max": cost, "free": False, "asks_first": cost >= 100, "web_task": True, "browse": cost,
                    "label": (f"This browser task costs at most {cost:g} credits ({mins} minute{'s' if mins != 1 else ''} in the browser). "
                              "Unused minutes come back. Waiting for you is free.")}
    except Exception:
        pass
    if is_plain_read(t):   # t937u: a pasted link to read: one flat price for the whole message, the page visit included
        pr = float(usage.page_read_cap())
        return {"credits_max": pr, "free": False, "asks_first": False, "plain_read": True,
                "label": f"Up to {pr:g} credits for this reply, including reading the page. Never more. A question back to you is free."}
    if asks_browse(t):
        bc = _browse_part()
        if bc:
            tot = round(cap + bc, 2)
            return {"credits_max": tot, "free": False, "asks_first": False, "browse": bc,
                    "label": f"Up to {tot:g} credits: up to {cap:g} for this reply and up to {bc:g} for {BROWSE_MINUTES} minutes in the browser. "
                             "Never more; a page that doesn't open is free. A question back to you is free."}
    wc = _web_cap(t)
    if wc > cap:   # live web research: the turn is capped at the web price, quoted before sending
        return {"credits_max": wc, "free": False, "asks_first": False, "web": True,
                "label": f"Up to {wc:g} credits for this reply: it searches the live web. Never more. A question back to you is free."}
    return {"credits_max": cap, "free": False, "asks_first": False,
            "label": f"Up to {cap:g} credits for this reply, never more. A question back to you is free."}


# live-fixes-3 (#2): the live check showed "Each reply costs up to 30 credits" and a web question then took 89 (the member's whole
# balance): the 160 web-turn quote was only used inside the turn. Now a message that will search the live web is confirmed BEFORE it is
# sent (409 confirm_cost, the CostPreview dialog the app already uses for 100+ credit actions): up to N credits, balance, balance after.
# A balance below the quote is refused at that dialog (nothing runs, nothing is charged), never drained to 0. A web turn that was not
# confirmed for the full quote (any other caller of agent.post) is charged at the plain chat cap, so a charge is never above what was shown.
WEB_SHORT = ("This answer searches the live web, which can use up to {q:,.0f} credits, and you have {b:,.0f}. Nothing was sent or charged. "
             "Top up first, or ask without needing live web results (a normal reply uses up to {c:,.0f}).")


def confirm_web(text):
    """Called by the send routes before anything is saved. Raises cost_confirm.ConfirmCost for a live-web message in a charged workspace
    unless the request already carries X-Confirm-Credits >= the quote. Returns the quote (or None when no confirmation is needed)."""
    from . import control_intent, cost_confirm, credits, identity_q
    # A lost quote must never start an unconfirmed paid turn. Stop and
    # other free control messages still work while pricing is unavailable.
    if control_intent.is_control(text) or identity_q.is_free_text(text):
        return None
    try:
        if not (credits._charged() and credits._v2()): return None
        q = quote(text)
    except Exception as exc:
        raise cost_confirm.PriceUnavailable() from exc
    if not isinstance(q, dict):
        raise cost_confirm.PriceUnavailable()
    if not (q.get("web") or q.get("web_task")): return None
    n = cost_confirm.checked_amount(q.get("credits_max"))
    if n < cost_confirm.THRESHOLD: return None
    bal = cost_confirm.spendable()
    ok = cost_confirm._CONFIRMED.get()
    if bal + 1e-9 < n:
        raise cost_confirm.ConfirmCost("web_research", n, bal, "This answer searches the live web for current information.", upto=False, short_text=WEB_SHORT.format(q=n, b=bal, c=_cap()))
    if ok is not None and ok >= n - 1e-9: return q
    raise cost_confirm.ConfirmCost("web_research", n, bal, "This answer searches the live web for current information, so it can use more than a normal reply. "
                                   "You only pay for what it really uses, never more than this.", upto=True)


def turn_budget_for(q, confirmed, charged=True):
    """The most this turn may charge: the quote, except a live-web quote that wasn't confirmed for its full amount (plain chat cap)."""
    n = float((q or {}).get("credits_max") or 0)
    if charged and (q or {}).get("web") and not (confirmed is not None and float(confirmed) >= n - 1e-9): return min(n, _cap())
    return n
