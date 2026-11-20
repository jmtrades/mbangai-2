"""P9 #12: objection and script practice for EVERY member (the landing page promises it).

The owner's /api/beyond/* screens read the owner's own funnel (tracker, Skool, strategy folder) and stay owner-only. These routes expose
only the member-safe parts, scoped to the bound workspace AND the signed-in member:
  * drills    : the spaced objection / sales-line deck (beyond.drill_cards is keyed tenant + member already)
  * roast     : rules-only critique of the member's OWN pasted document; versions/history are per member
  * rehearsal : a typed transcript scored by rules (audio would need a paid transcription call, so members paste text)
  * openers   : the member's own drafted openers in this workspace, checked against the house rules
No owner data, no AI call, nothing sent.
"""
from __future__ import annotations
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
    return _b(beyond.rehearsal, _text(p, "transcript"), None, "rehearsal.txt", str(p.get("title") or "Rehearsal")[:120], p.get("minutes"), _mk(u))


@router.get("/api/practice/rehearsal")
def rehearsals(u=Depends(R("practice"))):
    beyond.init()
    return {"history": db.q("SELECT id, title, minutes, wpm, score, created FROM rehearsals WHERE by=? ORDER BY id DESC LIMIT 20", (_mk(u),))}


@router.get("/api/practice/openers")
def openers(u=Depends(R("practice"))):
    """Your own drafted openers in this workspace, each checked against the house rules (one statement, no question, no figure)."""
    try:
        rows = db.q("SELECT id, text AS body, status, created FROM channel_messages WHERE direction='out' ORDER BY id DESC LIMIT 20")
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
