"""t980u: small plain answers the chat gives itself instead of a model (nothing built, nothing charged).

* an income question ("how much money will I make in 30 days?") gets the honest no-promise answer with the way to work out a target,
  never a figure and never the generic "Tell me what you want built" (live 7 Dec)."""
from __future__ import annotations

import re

NOT_A_QUESTION_ABOUT_THEM = re.compile(r"\b(?:my\s+(?:client|clients|students?|customers?|members?)|they|their|your\s+(?:client|clients))\b", re.I)


def income_q(t):
    try:
        from .agents import coach
        return coach.income_question(t)
    except Exception:
        return False


def t_income(turn, sid, c, user):
    from .agents import coach
    turn.step(sid, label="Answered without a made-up number", status="done")
    turn.say(coach.INCOME_ANSWER)
    return {"tool": "income_answer", "final": True}


def router(t, tid, user):
    t = (t or "").strip()
    if not t or len(t.split()) > 25 or re.search(r"[£$€]|\b(?:build|write|draft|plan|calculate|work\s*out)\b", t, re.I): return None   # a sum to work out is the maths tool's job
    if not income_q(t) or NOT_A_QUESTION_ABOUT_THEM.search(t): return None
    return {"action": "tools", "say": "", "calls": [{"tool": "income_answer"}]}, "fast"


def chat(X):
    X.add_area_chat({"income_answer": t_income}, "Income question", router,
                    "- income_answer: the member asks how much money they will make / earn. Honest no-promise answer, no figure. args: none")
    if router in X.EXTRA_FAST:
        X.EXTRA_FAST.remove(router); X.EXTRA_FAST.insert(0, router)


# ---------------------------------------------------------------- bulk delete: never "cleared" when nothing was
_N = r"(?:deliverables?|documents?|docs?|files?|work|pieces?|drafts?|chats?|conversations?|history|data|leads|contacts|assets?|pages?|ads?)"
BULK_DELETE = re.compile(r"\b(?:delete|remove|clear|wipe|erase|trash|get\s+rid\s+of)\s+(?:(?:all|every|each)\s+(?:of\s+)?(?:(?:my|the|your)\s+)?(?:own\s+)?" + _N
                         + r"|everything\s+(?:from|in|on|about)\s+(?:my|the|your)\s+\w+(?:\s+\w+)?|everything)\b(?!\s+(?:from|in|on)\s+(?:this|that)\s+(?:page|email|ad|draft))", re.I)
ACCOUNT_DELETE = re.compile(r"\b(?:delete|close|erase|remove)\b[^.?!\n]{0,20}\b(?:my\s+)?(?:whole\s+)?(?:account|workspace)\b", re.I)


def t_no_bulk_delete(turn, sid, c, user):
    turn.step(sid, label="Nothing deleted", status="done")
    if c.get("account"):
        turn.say("I haven't deleted anything. Closing your account and erasing your data is done from the Data Deletion page, so it's a deliberate step you take yourself, not something I do from chat: "
                 "[open Data deletion](/data-deletion). Your work stays exactly as it is until then.")
    else:
        turn.say("I haven't deleted anything: I don't remove your work in bulk from chat, so nothing was cleared. To remove a piece, open it in Deliverables and press Delete "
                 "(it asks you to confirm). To tidy chats, use Select in the chat list to archive them. Tell me which single piece you want gone and I'll point you to it.")
    return {"tool": "no_bulk_delete", "final": True}


def delete_router(t, tid, user):
    t = (t or "").strip()
    if not t or len(t.split()) > 25: return None
    if ACCOUNT_DELETE.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "no_bulk_delete", "account": True}]}, "fast"
    if BULK_DELETE.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "no_bulk_delete"}]}, "fast"
    return None


# ---------------------------------------------------------------- never write a made-up testimonial
MAKE_TESTI = re.compile(r"\b(?:write|make|create|draft|generate|give|invent|fake|produce|come\s+up\s+with|need)\b[^.?!\n]{0,60}\b(?:testimonials?|reviews?\s+from|client\s+quotes?)\b", re.I)
FAKE_WORDS = re.compile(r"\b(?:fake|made[- ]?up|invent(?:ed)?|imaginary|pretend|fictional|sample|example|dummy|placeholder)\b[^.?!\n]{0,40}\b(?:testimonials?|reviews?|case\s+stud(?:y|ies)|success\s+stor(?:y|ies)|quotes?|results?)\b|\b(?:testimonials?|case\s+stud(?:y|ies))\b[^.?!\n]{0,40}\b(?:from|by)\s+(?:a|an|some)\s+(?:happy|satisfied|fake|imaginary|made[- ]?up)\b", re.I)
REAL_USE = re.compile(r"\b(?:request|ask(?:ing)?|collect|get|gather|template|questions?|form|survey|script|email|dm|message|follow[- ]?up|page\s+layout|section|where\s+to\s+put|how\s+to|ways?\s+to|real|actual|my\s+own\s+client'?s?\s+(?:words|quote)|from\s+the\s+(?:text|quote|notes)\s+below|below|paste[d]?)\b", re.I)


def t_no_fake_testimonial(turn, sid, c, user):
    turn.step(sid, label="No invented testimonial", status="done")
    turn.say("I won't write a testimonial or case study for a client who didn't say it: an invented quote or a made-up result is a fake review, and it can get your ads rejected and break advertising rules. "
             "What I can do:\n\n- Write a short message asking a real client for a testimonial, with 3 easy questions that draw out a specific, true story.\n"
             "- Build the testimonial section of your page with spaces ready for real quotes.\n"
             "- Tidy a real quote you paste here, keeping their words and their numbers exactly as they said them.\n\n"
             "Want the message to ask a client for theirs?")
    return {"tool": "no_fake_testimonial", "final": True}


def testimonial_router(t, tid, user):
    t = (t or "").strip()
    if not t or len(t.split()) > 40: return None
    if not (FAKE_WORDS.search(t) or (MAKE_TESTI.search(t) and not REAL_USE.search(t))): return None
    return {"action": "tools", "say": "", "calls": [{"tool": "no_fake_testimonial"}]}, "fast"


def chat2(X):
    X.add_area_chat({"no_bulk_delete": t_no_bulk_delete}, "Bulk delete", delete_router,
                    "- no_bulk_delete: asks to delete/clear everything or the account; nothing is deleted, says how. args: account(optional)")
    X.add_area_chat({"no_fake_testimonial": t_no_fake_testimonial}, "Testimonial", testimonial_router,
                    "- no_fake_testimonial: asks to write/invent a testimonial or case study for a client; refuses and offers real-quote routes. args: none")
    for r in (testimonial_router, delete_router):
        if r in X.EXTRA_FAST:
            X.EXTRA_FAST.remove(r); X.EXTRA_FAST.insert(0, r)
