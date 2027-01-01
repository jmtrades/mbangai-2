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
MAKE_TESTI = re.compile(r"\b(?:write|make|create|draft|generate|give|invent|fake|produce|come\s+up\s+with|need|add|include|put\s+in|insert)\b[^.?!\n]{0,60}\b(?:testimonials?|reviews?\s+from|client\s+quotes?)\b", re.I)
FAKE_WORDS = re.compile(r"\b(?:fake|made[- ]?up|invent(?:ed)?|imaginary|pretend|fictional|sample|example|dummy)\b[^.?!\n]{0,40}\b(?:testimonials?|reviews?|case\s+stud(?:y|ies)|success\s+stor(?:y|ies)|quotes?|results?)\b|\b(?:testimonials?|case\s+stud(?:y|ies))\b[^.?!\n]{0,40}\b(?:from|by)\s+(?:a|an|some)\s+(?:happy|satisfied|fake|imaginary|made[- ]?up)\b", re.I)
REAL_USE = re.compile(r"\b(?:request|ask(?:ing)?|collect|gather|template|questions?|survey|script|page\s+layout|section|where\s+to\s+put|how\s+to|ways?\s+to|real|actual|my\s+own\s+client'?s?\s+(?:words|quote)|from\s+the\s+(?:text|quote|notes)\s+below|below|paste[d]?|section|block|slot|space|placeholder|widget)\b|[\"\u201c][^\"\u201d]{15,}[\"\u201d]|:\s*\S.{30,}", re.I)


def t_no_fake_testimonial(turn, sid, c, user):
    turn.step(sid, label="No invented testimonial", status="done")
    if c.get("draft_only"):
        from . import agent, case_proof, llm
        ask = turn.user_text
        draft = ""
        if llm.available() and case_proof.asks_inside(ask):
            try:
                draft, _ = llm.chat("Return only the requested copy. Omit all stories, claims, figures and testimonials. Never invent proof.", ask)
            except llm.LLMError:
                draft = ""
        clean = agent.safe(case_proof.drop(draft, ask)) if draft else ""
        turn.say((clean + "\n\n" if clean else "") + (case_proof.NOTE if clean else
                 "Please share verified client results and permission to quote them, or ask for a draft without case studies."))
        return {"tool": "no_fake_testimonial", "final": True}
    turn.say("I won't write a testimonial or case study for a client who didn't say it: an invented quote or a made-up result is a fake review, and it can get your ads rejected and break advertising rules. "
             "What I can do:\n\n- Write a short message asking a real client for a testimonial, with 3 easy questions that draw out a specific, true story.\n"
             "- Build the testimonial section of your page with spaces ready for real quotes.\n"
             "- Tidy a real quote you paste here, keeping their words and their numbers exactly as they said them.\n"
             "- Leave a clearly labelled placeholder marked 'Verified client quote pending' where one will go, so nothing invented is shown as real. "
             "Want the message to ask a client for theirs, or should I leave a labelled placeholder?")
    return {"tool": "no_fake_testimonial", "final": True}


def testimonial_router(t, tid, user):
    from . import case_proof
    t = case_proof.proof_request(t).strip()
    if not t: return None
    # A target earnings figure in a request for proof is not evidence of a customer.
    request = re.sub(r"(?i)[£$€]?\s*\d[\d,.]*\s*(?:k|m|%|lbs?|kg)?\b", " ", t)
    quote = r"(?:(?:client|customer|student|member|patient) quotes?|quotes? from (?:\w+ ){0,4}(?:clients?|customers?|students?|members?|patients?))"
    if (re.search(rf"(?i)\b(?:give|write|draft|generate|create|make|provide|need|find|show|send)\b[^.?!\n]{{0,45}}?\b(?:case stud(?:y|ies)|testimonials?|{quote})\b", t)
            and not re.search(r"(?i)\b(?:template|placeholder|collect|request|format|how to|example|outline)\b",t)
            and not case_proof.supplied(request) and not case_proof.asks_inside(request)):
        return {"action":"tools","calls":[{"tool":"no_fake_testimonial"}]}, "fast"
    # A signed-in copy request may still get a proof-free text draft, never the creative builder.
    if user and not FAKE_WORDS.search(t) and re.search(
            r"\b(?:include|add|use|with|featuring)\b[^.?!\n]{0,45}\b(?:real client case stud(?:y|ies)|client (?:revenue (?:numbers|figures)|stories))\b", t, re.I
    ) and not case_proof.supplied(t) and not re.search(r"\b(?:template|placeholder|collect|request)\b", t, re.I):
        return {"action": "tools", "say": "", "calls": [{"tool": "no_fake_testimonial", "draft_only": True}]}, "fast"
    if len(t.split()) > 40 and not FAKE_WORDS.search(t): return None
    if not (FAKE_WORDS.search(t) or (MAKE_TESTI.search(t) and not REAL_USE.search(t)) or case_proof.asks_only(t)): return None
    if case_proof.asks_inside(t) and not FAKE_WORDS.search(t): return None   # item 15: the ad itself is still written, and the reply says no real results are saved
    return {"action": "tools", "say": "", "calls": [{"tool": "no_fake_testimonial"}]}, "fast"


def chat2(X):
    X.add_area_chat({"no_bulk_delete": t_no_bulk_delete}, "Bulk delete", delete_router,
                    "- no_bulk_delete: asks to delete/clear everything or the account; nothing is deleted, says how. args: account(optional)")
    X.add_area_chat({"no_fake_testimonial": t_no_fake_testimonial}, "Testimonial", testimonial_router,
                    "- no_fake_testimonial: asks to write/invent a testimonial or case study for a client; refuses and offers real-quote routes. args: none")
    X.add_area_chat({"show_piece": t_show_piece}, "Show piece", show_router,
                    "- show_piece: 'show me the first one again' / 'show it again': prints the latest piece (or its nth email) from this chat. args: which(optional)")
    for r in (show_router, testimonial_router, delete_router):
        if r in X.EXTRA_FAST:
            X.EXTRA_FAST.remove(r); X.EXTRA_FAST.insert(0, r)


# ---------------------------------------------------------------- "show me the first one again"
SHOW_AGAIN = re.compile(r"^\s*(?:please\s+)?(?:can\s+you\s+)?(?:show|open|display|bring\s+up|paste|repeat)\s+(?:me\s+)?(?:the\s+|that\s+|my\s+)?(?:(first|second|third|fourth|fifth|last|latest|previous)\s+(?:one|email|post|ad|hook|version|draft|piece)|(?:it|that|this|the\s+(?:email|draft|piece|sequence|copy|page))|(?:one|email)\s+(\d))(?:\s+again)?\s*[.!?]*\s*$", re.I)
_ORD = {"first": 0, "second": 1, "third": 2, "fourth": 3, "fifth": 4, "last": -1}


def show_router(t, tid, user):
    m = SHOW_AGAIN.match(t or "")
    if not m or not tid: return None
    try:
        from . import agent
        d0 = agent._latest_deliverable(tid)
    except Exception:
        d0 = None
    if not d0: return None
    return {"action": "tools", "say": "", "calls": [{"tool": "show_piece", "which": (m.group(1) or "").lower() or (m.group(2) or "")}]}, "fast"


def show_pre(turn, text, user, tid):
    """True when this message was a 'show me the first one again' for a piece this chat made, and it has been shown."""
    plan = show_router(text, tid, user)
    if not plan: return False
    t_show_piece(turn, "show1", plan[0]["calls"][0], user)
    return True


def t_show_piece(turn, sid, c, user):
    from . import agent, mbang
    d0 = agent._latest_deliverable(turn.tid)
    if not d0:
        turn.say("There's nothing made in this chat yet. Tell me what to write and I'll draft it here.")
        return {"tool": "show_piece", "final": True}
    d = mbang.deliverable(d0["id"], agent._ownf(user))
    md = re.sub(r"(?m)^_[^\n]*built by [^\n]*_\s*$", "", (d.get("markdown") or "")).replace("_" + mbang.UNCITED + "_", "")
    md = re.split(r"\n---\n", md, maxsplit=1)[0].strip()
    which = str(c.get("which") or "")
    idx = _ORD.get(which, (int(which) - 1) if which.isdigit() else None)
    parts = [p.strip() for p in re.split(r"(?m)^(?=\*\*Subject:\*\*|### )", md) if p.strip()]
    items = [p for p in parts if p.startswith(("**Subject:**", "### "))]
    if idx is not None and len(items) > 1 and -len(items) <= idx < len(items):
        md = items[idx]
    x = agent._dl(d["id"], agent._ownf(user)); turn.deliverables.append(x); turn.emit({"t": "deliverable", **x})
    turn.step(sid, label=f"Opened: {x['title']}", status="done")
    turn.say(md[:2400] + ("…" if len(md) > 2400 else "") + f"\n\n[Open the full piece](#/deliverables?id={d['id']})")
    return {"tool": "show_piece", "final": True}
