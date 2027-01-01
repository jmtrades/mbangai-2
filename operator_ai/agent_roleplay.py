"""B9 (CLAUDE_MASTER_FINAL): objection role-play inside the member's own AI chat.

The Practice calls page starts a role-play by posting member_practice.start_text() ("Role-play practice: play a prospect ...") as the
first message of a new chat thread. Every turn in that thread then comes here instead of the planner, so the AI stays in the
prospect's role until the member types "score me" (or asks for something else entirely, which goes back to the normal routes).

It is the ordinary chat turn: agent.run's one_charge("AI chat") is the ONE ledger row per turn, the member context is the member's
own profile, the stream goes through the meaning guard plus output_guard (claims, stories, hygiene) and the deceptive-claim redaction.
With the AI off it says so and nothing is charged (no tokens). Nothing is sent to anyone; the prospect is never a real person.
"""
from __future__ import annotations
import re
from . import agent

START = re.compile(r"^\s*role-?play practice\s*:", re.I)
SCORE = re.compile(r"^\s*(?:score me|how did i do|grade me|score it)\b", re.I)
LEAVE = re.compile(r"\b(?:stop|end|finish|quit)\s+(?:the\s+)?role-?play\b|^\s*(?:build|make|write|create|draft)\s+(?:me\s+)?(?:a|an|my)\b", re.I)

SYS = ("\n\nOBJECTION ROLE-PLAY. The member is practising a sales call. You play the PROSPECT described in the first message of this chat, "
       "with the objection given there, and you stay in that role. Speak only as the prospect: one or two short, natural lines, plain British "
       "English, no stage directions, no coaching, no lists. React to what the member actually said: if they acknowledge you and ask a good "
       "question, open up a little and reveal the real concern behind the objection; if they push, pitch or promise results, resist. Never "
       "agree to buy just because they asked. Use only facts from the member's offer and profile; never invent a price, a result, a client "
       "or a testimonial. When the member types 'score me', step out of the role and score their handling out of 10 against: acknowledged "
       "without agreeing, one question that found the real concern, no guarantee or income promise, a clear next step. Quote their own "
       "words for each point, give the one line to change, and offer to run it again.")
FALLBACK = "I couldn't carry on the role-play just now. Type your line again and I'll pick it back up."


def in_roleplay(tid):
    """True when this chat was started as a role-play (its first member message is the role-play brief)."""
    if not tid: return False
    try:
        r = agent.db.q("SELECT text FROM messages WHERE thread_id=? AND role='user' ORDER BY id LIMIT 1", (tid,), one=True)
    except Exception: return False
    return bool(r and START.search(r.get("text") or ""))


def fast(text, tid, user):
    t = (text or "").strip()
    if not t or "[Attached " in t or len(t) > 2000: return None
    if START.search(t) or (in_roleplay(tid) and not LEAVE.search(t)):
        return {"action": "tools", "say": "", "calls": [{"tool": "roleplay", "score": bool(SCORE.search(t))}]}, "roleplay"
    return None


def _history(tid, current="", n=14):
    """The role-play so far, without this turn's empty reply placeholder and without the line being answered now."""
    try: rows = agent._hist(tid, n + 2)
    except Exception: rows = []
    while rows and rows[-1]["role"] == "assistant" and not (rows[-1].get("text") or "").strip(): rows = rows[:-1]
    if rows and rows[-1]["role"] == "user" and (rows[-1].get("text") or "").strip() == (current or "").strip(): rows = rows[:-1]
    who = {"user": "MEMBER (the salesperson)", "assistant": "PROSPECT (you)"}
    return "\n".join(f"{who.get(h['role'], h['role'])}: {(h.get('text') or '')[:600]}" for h in rows[-n:] if (h.get("text") or "").strip())


def t_roleplay(turn, sid, c, user):
    from . import llm, tools, guardrails, voice_style, member_context, output_guard
    q = agent.scrub(turn.user_text)[:2000]
    scoring = bool(c.get("score"))
    turn.step(sid, label="Scoring your handling" if scoring else "Playing the prospect", tool="roleplay", status="running")
    if not (llm.available() or llm._proxied()):
        turn.step(sid, status="done")
        turn.say("The role-play needs the AI switched on, and it's off right now. Meanwhile, your objection drills on the Practice calls page work without it.")
        return {"tool": "roleplay", "final": True, "ai": False}
    try: prof = member_context.profile(user["username"]) or {}
    except Exception: prof = {}
    facts = "; ".join(f"{k}: {str(prof.get(k))[:200]}" for k in ("business_name", "offer", "avatar", "niche", "price", "currency", "result", "pain") if str(prof.get(k) or "").strip())
    hist = _history(turn.tid, turn.user_text)
    def _post(x):
        x = re.sub(r"\ba offer\b", "an offer", x, flags=re.I)
        x, _red = guardrails.redact_deceptive(x)
        x = output_guard.guard(voice_style.depersonalise(x), prof, member_text=q)[0]
        return agent.unbacked_claims(x, [{"tool": "roleplay"}])
    system = tools.persona() + SYS
    prompt = ((f"MEMBER'S OWN BUSINESS (facts only): {facts}\n\n" if facts else "")
              + (f"THE ROLE-PLAY SO FAR:\n{hist}\n\n" if hist else "") + f"MEMBER NOW SAYS: {q}")
    if not scoring:
        turn.stream(system, prompt, FALLBACK, max_tokens=220, post=_post)
    else:
        # Don't stream a partial score that may have to be replaced.
        from .quoted_text import opening, balanced
        turn.roleplay_score = True
        score = ""
        for cap in (1000, 1600):
            llm._ended(None)
            try:
                chunks = []
                for piece in llm.stream(system, prompt, max_tokens=cap):
                    if getattr(turn, "halt", False):
                        raise agent.Stopped()
                    chunks.append(piece)
                raw = "".join(chunks)
                truncated = llm.cut_off()
            except llm.LLMError:
                break
            score = _post(raw)
            if not truncated and opening(raw) is None and opening(score) is None:
                break
        turn.say(balanced(score) or FALLBACK, pace=False)
    turn.step(sid, status="done", detail="Score" if scoring else "Prospect's reply")
    return {"tool": "roleplay", "answered": True, "final": True}


def register():
    agent.TOOLS["roleplay"] = t_roleplay; agent.LABELS["roleplay"] = "Role-play"


if "roleplay" not in agent.TOOLS: register()
