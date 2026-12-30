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
import re
import traceback


def early(turn, text, user, tid=None):
    """True = answered here (the caller finishes the turn)."""
    try:
        from . import brand_copy
        from .agent import _member_facing
        a = brand_copy.identity_answer(text, member=_member_facing(user))
        if a:
            turn.emit({"t": "plan", "how": "identity", "tools": []}); turn.say(a); return True
    except Exception: traceback.print_exc()
    try:
        from . import made_today
        if made_today.chat_turn(turn, text, user): return True
    except Exception: traceback.print_exc()
    try:   # B7: "can you make slides in PowerPoint or Canva?" is answered from what this workspace can really do
        from . import can_do
        a = can_do.answer(text)
        if a:
            turn.emit({"t": "plan", "how": "capability", "tools": []}); turn.say(a); return True
    except Exception: traceback.print_exc()
    try:   # QA batch 1: cancel / refund / password / data export get the app's own answer, never business coaching (free, no model)
        from . import account_help
        a = account_help.answer(text)
        if a:
            turn.emit({"t": "plan", "how": "account", "tools": []}); turn.say(a + " This cost nothing."); return True
    except Exception: traceback.print_exc()
    return False


def finish(turn):
    text = getattr(turn, "text", "") or ""
    if not text: return text
    try:
        from . import capability_copy as cc
        text = cc.explain_nothing_sent(cc.true_capability(text))
        from . import can_do, turn_evidence
        text = turn_evidence.switched("can_do", text, can_do.true(text))   # B7: decks do come as PowerPoint and PDF; Canva only when it's connected
        if cc.active_service(): text = cc.service_tone(text)
        from . import voice_style
        text = voice_style.not_a_person(text, turn)
    except Exception: traceback.print_exc()
    try:
        from . import coach_fix
        text = coach_fix.finish(turn, text)
    except Exception: traceback.print_exc()
    try:
        from . import brand_copy
        text = brand_copy.repair(brand_copy.pre(text))   # owner copy: J7 decides the platform name; artefacts never survive
    except Exception: traceback.print_exc()
    try: text = tidy(text)
    except Exception: traceback.print_exc()
    return text


def whole(text, n):
    """text[:n], but ending on the last whole sentence (or, failing that, the last whole word): a review verdict used to stop mid-word
    ("The headline and sub speak to the") where a fixed length cut it."""
    t = str(text or "")
    if len(t) <= n: return t
    cut = t[:n]
    ends = [m.end() for m in re.finditer(r"[.!?][\"'”’)]?(?=\s)|\n", cut)]
    from .quoted_text import opening, balanced
    ends = [e for e in ends if e >= n * 0.4 and opening(cut[:e]) is None]
    if ends: return cut[:ends[-1]].rstrip()
    sp = cut.rfind(" ")
    return balanced((cut[:sp] if sp > n * 0.4 else cut).rstrip(" ,;:-"))


_CUT_OPEN = re.compile(r"[ \t]*_(This was cut short:[^_\n]*?I'll finish it\.)_?")
_ITEM = re.compile(r"(?:(?<=^)|(?<=\s))(\d{1,2})\.(?=\s)", re.M)
_FIG_OPEN = re.compile(r"[ \t]*_(The figures here \([^)\n]*\) are general rules of thumb[^_\n]*?Check them against yours\.)_?")


def tidy(text):
    """QA batch 1: a step removed by an earlier check left "1. 2. Map a simple process" (an empty item), and the figures note lost its
    closing mark and ran on from the paragraph before it. The empty item goes, the items after it are renumbered, the note is closed and
    gets its own paragraph. Code blocks are left alone."""
    if not text or "```" in text: return text
    out, last, shift, expect = [], 0, 0, None
    ms = list(_ITEM.finditer(text))
    for i, m in enumerate(ms):
        n = int(m.group(1)); nxt = ms[i + 1] if i + 1 < len(ms) else None
        if nxt is not None and int(nxt.group(1)) == n + 1 and not text[m.end():nxt.start()].strip() and "\n\n" not in text[m.end():nxt.start()] and text[nxt.end():nxt.end() + 2].strip()[:1].isalpha():
            out.append(text[last:m.start()]); last = nxt.start()      # drop the empty item and the gap after it
            shift += 1; expect = n + 1; continue
        if shift and n == expect:
            out.append(text[last:m.start()] + str(n - shift)); last = m.start() + len(m.group(1)); expect = n + 1
        elif shift: shift, expect = 0, None
    text = "".join(out) + text[last:]
    text = _FIG_OPEN.sub(lambda m: "\n\n_" + m.group(1) + "_", text)
    text = _CUT_OPEN.sub(lambda m: "\n\n_" + m.group(1) + "_", text)   # the cut-short note: same lost closing mark, same repair
    return re.sub(r"\n{3,}", "\n\n", text)
