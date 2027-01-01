"""P9 #12: objection and script practice for EVERY member (the landing page promises it).

The owner's /api/beyond/* screens read the owner's own funnel (tracker, Skool, strategy folder) and stay owner-only. These routes expose
only the member-safe parts, scoped to the bound workspace AND the signed-in member:
  * drills    : the spaced objection / sales-line deck (beyond.drill_cards is keyed tenant + member already)
  * roast     : rules-only critique of the member's OWN pasted document; versions/history are per member
  * rehearsal : a typed transcript scored by rules (audio would need a paid transcription call, so members paste text)
  * openers   : the member's own drafted openers in this workspace, checked against the house rules
  * roleplay  : B9: the member's offer and objections (their profile, their objection tracker, their reviewed calls, then common
                ones, each labelled) and the opening brief for an objection role-play. The role-play itself runs in the member's own
                AI chat thread (/api/mbang/agent/threads): the same chat path, one charge per turn, the same guards; agent_roleplay
                keeps the AI in the prospect's role in that thread. No model call here.
No owner data, no AI call, nothing sent.
"""
from __future__ import annotations
import re
from fastapi import APIRouter, Body, Depends, HTTPException
from . import auth, beyond, db, guardrails

router = APIRouter()
auth.ACCESS["practice"] = set(auth.ROLES)
R = auth.require
SEP = " ::: "


def _mk(u): return beyond.member_key(u)
def _b(fn, *a, **k):
    try: return fn(*a, **k)
    except ValueError as e: raise HTTPException(400, str(e))


def _text(p, k):
    """A wrong-shaped body (text: 5 or [1]) is the caller's mistake: a 400, never a 500."""
    v = p.get(k)
    if v is not None and not isinstance(v, str): raise HTTPException(400, f"'{k}' must be plain text.")
    return v


@router.get("/api/practice/drills")
def drills(u=Depends(R("practice"))): return beyond.drills_for(u)


@router.post("/api/practice/drills/{cid}")
def drill_grade(cid: int, p: dict = Body(...), u=Depends(R("practice"))): return _b(beyond.grade_for, u, cid, p.get("grade"), p.get("answer") or "")


@router.post("/api/practice/roast")
def roast(p: dict = Body(...), u=Depends(R("practice"))):
    """Roast the member's own pasted document. Titles are namespaced per member so versions never mix across members."""
    title = str(p.get("title") or "Untitled")[:120]
    beyond.init()
    out = _b(beyond.roast, _text(p, "text") or "", f"{_mk(u)}{SEP}{title}", p.get("kind", "auto"), _mk(u))
    out["title"] = title
    return out


@router.get("/api/practice/roast/docs")
def roast_docs(u=Depends(R("practice"))):
    beyond.init()
    rows = db.q("SELECT title, MAX(version) v, MAX(created) t FROM roast_docs WHERE by=? GROUP BY title ORDER BY t DESC LIMIT 30", (_mk(u),))
    return {"history": [{**r, "title": r["title"].split(SEP, 1)[-1]} for r in rows], "note": "Only your own documents."}


@router.post("/api/practice/rehearsal")
def rehearsal(p: dict = Body(...), u=Depends(R("practice"))):
    if p.get("audio_b64"): raise HTTPException(400, "Paste the transcript of your run-through. Audio upload isn't available for practice yet.")
    beyond.init()
    out = _b(beyond.rehearsal, _text(p, "transcript"), None, "rehearsal.txt", str(p.get("title") or "Rehearsal")[:120], p.get("minutes"), _mk(u))
    out["history"] = db.q("SELECT id, title, minutes, wpm, score, created FROM rehearsals WHERE by=? ORDER BY id DESC LIMIT 10", (_mk(u),))   # B9: own runs only
    return out


@router.get("/api/practice/rehearsal")
def rehearsals(u=Depends(R("practice"))):
    beyond.init()
    return {"history": db.q("SELECT id, title, minutes, wpm, score, created FROM rehearsals WHERE by=? ORDER BY id DESC LIMIT 20", (_mk(u),))}


@router.get("/api/practice/openers")
def openers(u=Depends(R("practice"))):
    """Your own drafted openers in this workspace, each checked against the house rules (one statement, no question, no figure)."""
    try:
        rows = db.q("SELECT id, text AS body, status, created FROM channel_messages WHERE direction='out' AND username=? ORDER BY id DESC LIMIT 20", (u["username"],))   # B9: this member's own
    except Exception:
        rows = []
    out = []
    for r in rows:
        first = (r.get("body") or "").splitlines()[0] if r.get("body") else ""
        g = guardrails.check(first, prospect=True, opener=True)
        out.append({"id": r["id"], "line": first, "status": r.get("status"), "flags": [f["rule"] for f in g["flags"]]})
    return {"openers": out, "rules": ["One plain statement about what you do and for whom", "No question, no pleasantry, no link on a cold opener",
                                      "No price or income figure"],
            "note": "Draft openers on the Outreach screen; they show here with any rule they break." if not out else "Your own drafts only."}


# ------------------------------------------------------------------------------------------------------------------- B9 role-play
COMMON_SOURCE = "a common objection (not from your data)"


def _price(p):
    """The member's price as they gave it; a currency symbol only when it is in the price or the profile (never assumed)."""
    raw = str(p.get("price") or "").strip()
    if not raw or re.search(r"[£$€]", raw): return raw
    sym = {"GBP": "£", "USD": "$", "EUR": "€"}.get(str(p.get("currency") or "").upper()[:3], "")
    return f"{sym}{raw}" if sym and re.fullmatch(r"[\d,]+(?:\.\d+)?", raw) else raw


def objections_for(user, limit=8):
    """The member's own objections first (profile, objection tracker, reviewed calls), then common ones, each with its source."""
    from . import member_context, content_engine
    p = dict(member_context.profile(user["username"]) or {})
    if not member_context.FOR_CLIENT.get() and not p.get("offer"):
        from . import chat_capture
        recorded = chat_capture.current(user["username"])
        p["offer"] = re.sub(r"(?i)^offer: *", "", recorded.get("offer", ""))
        if not p.get("price"):
            p["price"] = re.sub(r"(?i)^price: *", "", recorded.get("price",""))
    own = [x.strip(" -*•\"'") for x in re.split(r"[\n;]|,(?=\s*[A-Z\"'])", str(p.get("objections") or "")) if len(x.strip(" -*•\"'")) > 3]
    # The workspace tracker and call history are not scoped by client.
    rec = [{"text": o, "source": "your profile"} for o in own][:limit]
    if not member_context.FOR_CLIENT.get():
        try: rec = content_engine.collect_objections(user, extra=rec, limit=limit)
        except Exception: pass
    seen = {r["text"].lower() for r in rec}
    from .workers import OBJECTIONS
    for _, o in OBJECTIONS:
        if len(rec) >= limit: break
        if o.lower() not in seen: rec.append({"text": o, "source": COMMON_SOURCE}); seen.add(o.lower())
    return p, rec


def start_text(p, objection):
    offer = str(p.get("offer") or "").strip(); who = str(p.get("avatar") or p.get("niche") or "").strip(); price = _price(p)
    return (f"Role-play practice: play a prospect{f' ({who})' if who else ''} on a sales call about my offer"
            + (f": {offer}" if offer else "") + (f", priced at {price}" if price else "") + f". Your objection is: \"{objection}\". "
            "Stay in character as the prospect, answer in one or two short lines, and wait for my reply. Don't coach me until I type "
            "'score me'; then step out of character and score how I handled it: acknowledged it without agreeing, asked one question that "
            "found the real concern, no guarantee or income promise, and ended with a clear next step.")


@router.get("/api/practice/roleplay")
def roleplay(u=Depends(R("practice")), for_client: str = ""):
    """B9: what the role-play page needs. Starting one posts start_text to the member's own AI chat thread (same chat path and price)."""
    from . import member_context
    try:
        with member_context.for_saved_client(u, for_client or None):
            p, objs = objections_for(u)
    except LookupError: raise HTTPException(404, "Choose an active client.") from None
    missing = [k for k in ("offer", "avatar", "price") if not str(p.get(k) or "").strip()]
    return {"offer": str(p.get("offer") or ""), "who": str(p.get("avatar") or p.get("niche") or ""), "price": _price(p),
            "objections": [{**o, "start": start_text(p, o["text"])} for o in objs], "missing": missing,
            "note": ("Add your " + ", ".join(m if m != "avatar" else "ideal client" for m in missing) + " on your Business profile so the prospect sounds like yours.") if missing else None,
            "rules": ["Acknowledge without agreeing", "Ask one question that finds the real concern", "No guarantee, no income promise", "End with a clear next step"],
            "how": "The prospect is played by the AI in your own chat. Each reply is priced like any chat message. Nothing is sent to anyone."}
