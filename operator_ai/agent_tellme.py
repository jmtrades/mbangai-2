"""Upgrade round, phase G (found by the random-ask hunt): three things a member tells or asks that used to get a blank "what do you
want me to build?" reply.

  "I hate emojis" / "Never say hustle"       a writing rule: say what was understood and that it is kept (member_style reads it back)
  "My 90-day goal is: 20 new members"        the goal: saved to their profile, shown on the home page
  "plan my week towards my 90-day goal"      only when AI writing is unavailable: the home page's own next steps, in words

Narrow on purpose: a message that asks for anything else keeps the path it had."""
import re

RULE_FRAME = re.compile(r"\b(?:i\s+(?:really\s+)?(?:hate|love|like|prefer|dislike|don'?t\s+like|can'?t\s+stand|want)|always|never|from\s+now\s+on|no\s+emojis?|don'?t\s+(?:use|say|write)|stop\s+(?:using|saying))\b", re.I)
ASKS = re.compile(r"\b(?:write|build|make|create|draft|rewrite|redo|shorten|design|give\s+me|show\s+me|send|post|research|compare|review|fix|plan|can\s+you|could\s+you|please\s+\w+\s+(?:my|the|a))\b|\?", re.I)
GOAL = re.compile(r"^\s*my\s+(?:90[\s-]?day\s+|ninety[\s-]day\s+|main\s+|big\s+|new\s+)?goal\s*(?:is|:|=)\s*:?\s*(?:to\s+)?(\S.{3,200}?)\s*[.!]?\s*$", re.I)
GOAL_WEEK = re.compile(r"^\s*(?:please\s+)?(?:plan\s+my\s+week(?:\s+towards\s+my\s+(?:90[\s-]?day\s+)?goal)?|how\s+am\s+i\s+doing\s+(?:on|with|against)\s+my\s+(?:90[\s-]?day\s+)?goal|what\s+should\s+i\s+do\s+this\s+week(?:\s+(?:for|towards)\s+my\s+goal)?)\s*[.?!]?\s*$", re.I)


def _agent():
    from . import agent as A
    return A

def _uname(user): return (user or {}).get("username") if isinstance(user, dict) else str(user or "")

def _call(tool, **kw): return {"action": "tools", "say": "", "calls": [{"tool": tool, **kw}]}, "fast"


def fast(text, tid, user):
    t = (text or "").strip(); un = _uname(user)
    if not t or not un or len(t) > 240 or "[Attached " in t: return None
    from . import member_context, chat_capture
    if _client(tid,user) or member_context.PRIVATE_TURN.get() or not chat_capture.eligible(t): return None
    try:
        from . import member_style as MS
        if MS.enabled() and len(t) <= 160 and RULE_FRAME.search(t) and not ASKS.search(t):
            parts = [s for s in re.split(r"(?i)(?<=[.!])\s+|,?\s+(?:and|but)\s+", t) if s.strip()]
            if parts and not set(chat_capture.facts(t)).intersection(chat_capture.CORE) and all(MS.is_rule(s) for s in parts): return _call("style_ack", target=t)
    except Exception: pass
    try:
        from . import member_momentum as MM
        if MM.enabled():
            m = GOAL.match(re.sub(r"^set my goal to ", "My goal is ", t, flags=re.I))
            if m and not t.endswith("?") and not re.search(r"\b(?:unclear|not\s+sure|what|help)\b", m.group(1), re.I): return _call("goal_set", goal=m.group(1).strip())
            if GOAL_WEEK.match(t):
                from . import llm
                if not (llm.available() or llm._proxied()): return _call("goal_week", target=t)      # with AI writing on, the fuller answer path keeps this
    except Exception: pass
    return None


def _client(tid, user):
    from . import member_context
    return member_context.FOR_CLIENT.get() or (tid and _agent().for_client(tid, user))


def _client_note(turn,user,cid,note,tool):
    from . import client_memory
    client_memory.add_note(user,cid,note)
    turn.say("Saved in this client's notes.")
    return {"tool":tool,"final":True}


def t_style_ack(turn, sid, c, user):
    from . import member_style as MS
    cid = _client(getattr(turn,"tid",None),user)
    if cid: return _client_note(turn,user,cid,c.get("target"),"style_ack")
    said = MS.describe(MS.read([(0, str(c.get("target") or ""))]))
    what = "; ".join(d["text"][0].lower() + d["text"][1:] if not d["text"].startswith(("Tone", "British", "American")) else d["text"] for d in said) or "that"
    turn.say(f"Got it: {what}. I'll follow that in everything I write and design for you from now on. You can see it, change it or remove it on the Memory page.")
    return {"tool": "style_ack", "rules": [d["rule"] for d in said], "final": True}


def t_goal_set(turn, sid, c, user):
    from . import member_context, chat_capture
    raw = getattr(turn, "raw_text", None) or getattr(turn, "user_text", "")
    if member_context.PRIVATE_TURN.get() or (raw and not chat_capture.eligible(raw)):
        turn.say("I’ll keep this goal in this chat only.")
        return {"tool": "goal_set", "final": True}
    un = _uname(user); goal = re.sub(r"\s+", " ", str(c.get("goal") or "")).strip()[:160]
    cid = _client(getattr(turn,"tid",None),user)
    if cid: return _client_note(turn,user,cid,"90-day goal: "+goal,"goal_set")
    from . import whose_fact
    if not whose_fact.typed(un, getattr(turn, "tid", None), goal, getattr(turn, "raw_text", None) or getattr(turn, "user_text", "")):   # A6.1: only figures the member typed, about their own business
        turn.say("I haven't saved that as your goal, because the figure didn't come from you or belongs to a client. What's your own 90-day goal, in clients or revenue?"); return {"tool": "goal_set", "final": True}
    try:
        from . import workers
        workers.put_profile(un, {"goal_90d": goal}, un)
    except Exception:
        import traceback; traceback.print_exc()
        turn.say("I couldn't save that goal just now. Nothing else changed. Try once more, or add it under Settings."); return {"tool": "goal_set", "final": True}
    try:
        from . import member_memory
        member_memory.save(un, "goal", f"90-day goal: {goal}", "chat", getattr(turn, "tid", None), key="goal")
    except Exception: pass
    turn.say(f"Saved. Your 90-day goal: **{goal}**.\n\nIt now shows on your home page, and the next steps there are picked to move you towards it. Say \"plan my week\" when you want this week's steps.")
    return {"tool": "goal_set", "final": True}


def t_goal_week(turn, sid, c, user):
    un = _uname(user)
    from . import member_momentum as MM
    h = MM.home(un); goal = h["progress"]["goal"]; out = []
    out.append(f"Your 90-day goal: **{goal}**." if goal else "You haven't saved a 90-day goal yet. Say \"My 90-day goal is: ...\" and I'll keep it.")
    made = h["progress"]["made_total"]
    out.append(f"So far you have made {made} thing{'s' if made != 1 else ''} here" + (f", {h['progress']['made_this_week']} of them this week" if h["progress"]["made_this_week"] else "") + f". {h['momentum']['line'][0].upper() + h['momentum']['line'][1:]}"
               if made else h["momentum"]["line"][0].upper() + h["momentum"]["line"][1:])
    steps = [a for a in h["next"] if a["id"] != "goal_week"][:3]
    if steps: out.append("Here is what to do next, in order.\n\n" + "\n".join(f"{i}. **{a['title']}.** {a['why']}" for i, a in enumerate(steps, 1)))
    out.append("I only count what is recorded here, so I can't tell you how close you are to the goal itself. Tell me a number (for example \"I signed 3 this week\") and I'll keep track of it.")
    turn.say("\n\n".join(out))
    return {"tool": "goal_week", "final": True}


def register():
    A = _agent()
    A.TOOLS.update({"style_ack": t_style_ack, "goal_set": t_goal_set, "goal_week": t_goal_week})
    A.LABELS.update({"style_ack": "Noting how you like things written", "goal_set": "Saving your goal", "goal_week": "Looking at your week"})
