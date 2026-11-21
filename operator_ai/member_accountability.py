"""B14 (CLAUDE_MASTER_FINAL): the AI accountability reply to a member's own weekly check-in.

POST /api/journey/reply builds one question from the member's latest check-in (member_journey.reply_question: their numbers, last
week's, their own targets with the assumptions named, what's in the way) and hands it to the SAME route a member's coach question
goes through (app.api_coach): credits checked first (402 at 0), one ledger row per answer (usage.one_charge in coach.run), the member
context read every turn, output_guard on the answer, a labelled 0-credit fallback when the AI is off. No model is called here.
"""
from __future__ import annotations
from fastapi import APIRouter, Depends, HTTPException
from . import auth, member_journey as MJ, tenancy

router = APIRouter()
R = auth.require


@router.post("/api/journey/reply")
def checkin_reply(u=Depends(R("checkin"))):
    if not tenancy.is_client() or (u["role"] == "student" and u.get("student_id")):
        raise HTTPException(400, "The AI reply is for your own weekly check-in in your workspace.")
    q = MJ.reply_question(u["username"])
    if not q: raise HTTPException(400, "Log this week's check-in first, then ask for a reply.")
    from . import app as _app   # the coach route itself: same credit check, slot, one charge and guards as any coach question
    out = _app.api_coach({"question": q, "history": []}, u=u)
    return {**out, "question": q}
