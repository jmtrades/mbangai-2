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


def _page_build(t):
    try:
        from . import agent
        kind = agent._site_kind(None, t)
        return agent.PAGE_ACTION.get(kind) if kind else None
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
    cap = _cap()
    return {"credits_max": cap, "free": False, "asks_first": False,
            "label": f"Up to {cap:g} credits for this reply, never more. A question back to you is free."}
