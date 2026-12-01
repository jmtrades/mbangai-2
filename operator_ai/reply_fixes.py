"""Audit of 596beae5, items 12, 18, 25 and 35: the two places the chat turn (agent.py) calls into.

early(turn, text, user, tid)  - before the planner: questions with one true answer that never needs a model.
    brand_copy.identity_answer   "What is this app called?" / "Is this the <platform> course?" / "Who teaches this?"  (item 12)
    made_today.chat_turn         "What drafts did you make today?"                                                  (item 35)
finish(turn)                  - Turn.finish, on the whole reply text, after the claim guards:
    capability_copy.true_capability   "I can't send emails to your leads" -> the true approval sentence            (item 25)
    capability_copy.service_tone      a patient / customer FAQ assistant never answers in sales-call tone          (item 25)
    coach_fix.finish                  coach answers: course USD figures labelled, sources card only with a marker  (item 18)
    brand_copy                        owner copy follows the J7 setting; scrub artefacts repaired                  (item 12)

Each step is independent: one failing never blocks the others or the reply."""
import traceback


def early(turn, text, user, tid=None):
    """True = answered here (the caller finishes the turn)."""
    try:
        from . import brand_copy
        a = brand_copy.identity_answer(text)
        if a:
            turn.emit({"t": "plan", "how": "identity", "tools": []}); turn.say(a); return True
    except Exception: traceback.print_exc()
    try:
        from . import made_today
        if made_today.chat_turn(turn, text, user): return True
    except Exception: traceback.print_exc()
    return False


def finish(turn):
    text = getattr(turn, "text", "") or ""
    if not text: return text
    try:
        from . import capability_copy as cc
        text = cc.explain_nothing_sent(cc.true_capability(text))
        if cc.active_service(): text = cc.service_tone(text)
    except Exception: traceback.print_exc()
    try:
        from . import coach_fix
        text = coach_fix.finish(turn, text)
    except Exception: traceback.print_exc()
    try:
        from . import brand_copy
        text = brand_copy.repair(brand_copy.pre(text))   # owner copy: J7 decides the platform name; artefacts never survive
    except Exception: traceback.print_exc()
    return text
