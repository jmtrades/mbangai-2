"""v5 P1-5: a bare "make ads" gets one short question (what for, and which kind) with one-tap answers. Nothing is rendered or charged on a guess."""
import re

_BARE = re.compile(r"^\W*(?:(?:hey|hi|ok(?:ay)?|please|pls|can you|could you|i want you to|i need you to|just|now|go|and)[\s,]+)*(?:make|create|build|generate|do|give|produce|design)"
                   r"(?:\s+(?:me|us))?(?:\s+(?:some|a few|a couple of|more|new|an?|my|the))*(?:\s+(?:good|great|better|winning|facebook|fb|meta|instagram|ig|social))*\s+"
                   r"(?:ads?|adverts?|ad campaign)(?:\s+(?:please|pls|now|today|for me|for us|for my business))*\W*$", re.I)


def bare(text): return bool(_BARE.match((text or "").strip()))


def _offer(user):
    try:
        from . import member_context, offer_scope
        if offer_scope.CURRENT.get(): return ""
        o = re.sub(r"\s+", " ", str((member_context.profile(user.get("username")) or {}).get("offer") or "")).strip(" .")
    except Exception: return ""
    return o if 2 < len(o) <= 70 else ""


def question(user):
    """-> (the one question, its one-tap answers). The answers are whole requests, so a tap goes straight to the right builder."""
    o = _offer(user)
    if o: return (f"Is this for {o}, and which kind do you want: image ads, a video ad or just the written copy?",
                  [f"Make image ads for {o}", f"Make a video ad for {o}", f"Write ad copy for {o}"])
    return ("What are you advertising, and which kind do you want: image ads, a video ad or just the written copy?",
            ["Make image ads for my main offer", "Make a video ad for my main offer", "Write ad copy for my main offer"])


def handle(turn, user):
    raw = (getattr(turn, "raw_text", "") or getattr(turn, "user_text", "") or "").strip()
    if getattr(turn, "att_kinds", None) or getattr(turn, "edit_job", None) or not bare(raw): return False
    q, opts = question(user)
    turn.emit({"t": "plan", "how": "ask", "tools": []})
    turn.question(q, opts)
    return True
