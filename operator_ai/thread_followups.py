"""Audit of 596beae5, items 2 and 4: follow-up turns lost their object.

"Change it to Fridays at 4pm" went to the practice-plan tool, "Make the second one shorter" got "Which piece?", "Now make it every
Monday" created a schedule titled "**Now make it**", "Make the hook stronger" after a VSL got "Tell me the core topic", "Pause it for
Christmas week" was answered by the model with a made-up "Done… resumes 30 Dec" and nothing changed.

A follow-up names nothing new: "it", "that", "the second one", "the headline", "month 3". It means the last thing THIS chat made.
route() runs first in agent.plan(): it finds that thing (last_artefact) and sends the turn to the tool that changes it:

  a schedule      -> schedule_change   (new days / time, pause for a window, skip the next run, resume, cancel)
  anything else + "make it every Monday" -> schedule_from_parent (a schedule that reruns the parent, titled from the parent)
  a deliverable   -> edit              (agent.t_edit, pointed at that piece / that part of it)
  an assistant    -> assistant_edit    (the rule is added to its instructions; the earlier version is kept)
  a scaling plan  -> scaling_edit      (the weeks of that month get the new focus)
  an ad creative  -> creative_edit     (the creative is made again from the same brief with the change; the first one is kept)
  a booking card  -> booking_change    (the waiting card is withdrawn and a new one proposed at the new time: still the owner's tap)

Every change is a new version or a recorded change with the parent's title; none of these tools sends, posts or books anything."""
import json, re, time
from datetime import datetime, timedelta
from . import db, member_context

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_LEAD_IN = r"^\s*(?:(?:ok(?:ay)?|great|thanks|perfect|nice|cool|right|now|then|actually|and|also|so|please|can you|could you|would you)[,.!]?\s+)*"
EDIT_VERB = re.compile(_LEAD_IN + r"(?:make|change|rewrite|shorten|lengthen|tighten|cut|add|remove|swap|redo|tweak|fix|give it|turn|punch|move|update|edit|set|push|bring|soften|strengthen|"
                       r"expand|trim|replace|drop|include|mention|pause|skip|hold|resume|restart|unpause|cancel|stop|delete|switch|use|put|queue)\b", re.I)
ORDINALS = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2, "fourth": 3, "4th": 3, "fifth": 4, "5th": 4, "last": -1}
ANAPHOR = re.compile(r"\b(?:it|that|this|them|those|these|the (?:" + "|".join(ORDINALS) + r"|other|same) (?:one|two)?|(?:" + "|".join(ORDINALS) + r") (?:one|email|post|hook|ad|headline|message|option|version|slide|section)"
                     r"|(?:post|email|hook|ad|option|message|step|day|month|week|section|slide|part)\s+\d{1,2}"
                     r"|the (?:hook|headline|sub-?headline|cta|close|closing|opener|opening|subject line|subject|intro|ending|offer|price|title|tone|script|copy|caption|body|first line|last line|p\.?s\.?))\b", re.I)
FRESH = re.compile(_LEAD_IN + r"(?:make|write|build|create|draft|give|plan|design|put together)\s+(?:me\s+)?(?:a|an|another|some|new|\d+|my|our)\b(?![^.?!\n]{0,12}\b(?:shorter|longer|stronger|punchier|warmer|simpler|clearer)\b)", re.I)
RECUR = re.compile(r"\b(?:every|each)\s+(?:day|weekday|morning|evening|week|month|" + "|".join(DAYS) + r"|mon|tue|wed|thu|fri|sat|sun)s?\b|\b(?:daily|weekly|monthly|weekdays)\b|\b(?:" + "|".join(d + "s" for d in DAYS) + r")\b", re.I)
TIMEY = re.compile(r"\bat\s+\d{1,2}(?::\d{2})?\s*(?:am|pm)?\b|\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b|\b(?:noon|midday|midnight|morning|afternoon|evening)\b|\b(?:" + "|".join(DAYS) + r")s?\b", re.I)
PAUSE = re.compile(r"\b(?:pause|skip|hold|resume|restart|unpause|cancel|stop|delete|switch (?:it )?off|turn (?:it )?off|switch (?:it )?(?:back )?on|turn (?:it )?(?:back )?on)\b", re.I)
SCHED_WORD = re.compile(r"\b(?:schedule|reminder|report|check[- ]?in|summary|recurring|automation)\b", re.I)
CRM_TAG = re.compile(r"^\s*(?:please\s+|can you\s+|could you\s+)?(?:tag|label|mark)\s+(?P<who>[A-Z][\w'.-]+(?:\s+[A-Z][\w'.-]+){0,3})\s+(?:as|with)\s+(?P<tag>[\w' -]{2,40}?)(?:\s+(?:in|on)\s+(?:the|my|our)\s+(?:crm|ghl|gohighlevel|highlevel|pipeline|contacts?))?\s*[.!]?\s*$", re.I)


# ------------------------------------------------------------------------------------------------ the last thing this chat made
def last_artefact(tid, kinds=None):
    """The newest thing made in this chat: a schedule, an assistant, a scaling plan, a creative, a booking card or a deliverable."""
    if not tid: return None
    try: rows = db.q("SELECT id, meta FROM messages WHERE thread_id=? AND role='assistant' ORDER BY id DESC LIMIT 30", (tid,))
    except Exception: return None
    for r in rows:
        try: m = json.loads(r["meta"] or "{}")
        except Exception: continue
        from . import member_context
        if not member_context.same_client(m, member_context.FOR_CLIENT.get()) or not member_context.usable_message(m): continue
        evs = [e for e in (m.get("events") or []) if isinstance(e, dict)]
        dls = [e for e in evs if e.get("t") == "deliverable" and e.get("id")] or [d for d in (m.get("deliverables") or []) if isinstance(d, dict) and d.get("id")]
        for e in reversed(evs):
            if e.get("t") != "card": continue
            k = e.get("kind"); a = None
            if k == "schedule" and (e.get("schedule") or {}).get("id"): a = {"type": "schedule", "id": e["schedule"]["id"], "title": e["schedule"].get("title") or "your schedule"}
            elif k == "assistant" and (e.get("assistant") or {}).get("id"): a = {"type": "assistant", "id": e["assistant"]["id"], "title": e["assistant"].get("name") or "your assistant"}
            elif k == "scaling_plan" and e.get("plan"): a = {"type": "scaling_plan", "title": "90-day scaling plan"}
            elif k == "creative" and (e.get("job") or {}).get("id"): a = {"type": "creative", "job": e["job"], "headline": e.get("headline") or "", "angle": e.get("angle") or "", "title": e.get("headline") or "your ad creative"}
            elif k == "ex_action" and (e.get("action") or {}).get("area") == "booking" and (e.get("action") or {}).get("op") in ("book", "reschedule"):
                a = {"type": "booking", "action": e["action"]["id"], "title": ((e["action"].get("payload") or {}).get("title") or "Call")}
            if a and (not kinds or a["type"] in kinds): a["mid"] = r["id"]; return a
        if dls and (not kinds or "deliverable" in kinds):
            return {"type": "deliverable", "items": [{"id": d["id"], "title": d.get("title") or "", "skill": d.get("skill") or ""} for d in dls],
                    "id": dls[-1]["id"], "title": dls[-1].get("title") or "your piece", "mid": r["id"]}
    return None


def ordinal(text):
    """Which one of several ('the second one', 'post 2', 'email 3'): a 0-based index, -1 for the last, None when none is named."""
    m = re.search(r"\b(" + "|".join(ORDINALS) + r")\b(?:\s+(?:one|email|post|hook|ad|headline|message|option|version|slide|section))?", text or "", re.I)
    if m: return ORDINALS[m.group(1).lower()]
    m = re.search(r"\b(?:post|email|hook|ad|option|message|step|section|slide|part)\s+(\d{1,2})\b", text or "", re.I)
    return int(m.group(1)) - 1 if m else None


def is_followup(text):
    t = (text or "").strip()
    if not t or len(t.split()) > 45 or "[Attached " in t or re.search(r"https?://", t): return False
    if t.endswith("?") and not re.match(_LEAD_IN + r"(?:can|could|would|will) you\b", t, re.I): return False
    if not EDIT_VERB.match(t): return False
    if FRESH.match(t) and not ANAPHOR.search(t): return False
    return bool(ANAPHOR.search(t)) or bool(re.match(_LEAD_IN + r"add that\b", t, re.I))


UNDO_ASK = re.compile(r"^\s*(?:please\s+)?(?:undo(?:\s+(?:that|it|this|the\s+last\s+(?:edit|change)))?|revert(?:\s+(?:that|it|this))?|go\s+back|put\s+it\s+back|change\s+it\s+back|redo(?:\s+(?:that|it|this))?)\s*(?:please)?[.!]*\s*$", re.I)


def route(text, tid, user):
    """-> (plan, how) for a follow-up on this chat's last artefact, or None."""
    t = (text or "").strip()
    cm = CRM_TAG.match(t)
    if cm: return {"action": "tools", "say": "", "calls": [{"tool": "crm_tag", "who": cm.group("who").strip(), "tag": cm.group("tag").strip()}]}, "followup"
    if tid and UNDO_ASK.match(t) and not made_anything(tid) and not last_artefact(tid):   # t980u: "undo" in a chat that made nothing
        return {"action": "tools", "say": "", "calls": [{"tool": "nothing_to_undo"}]}, "followup"
    if not tid or not is_followup(t): return None
    if latest_inline(tid) and bare_edit(t):
        return {"action": "tools", "say": "", "calls": [{"tool": "edit"}]}, "followup"
    a = last_artefact(tid)
    if not a:
        # round on 53d72055, C-3: "Make the second one shorter" when this chat has made nothing. The planner used to answer "Editing the
        # second follow-up draft ... Which piece do you want me to change?". Nothing exists, so say so (no model call, nothing claimed).
        return ({"action": "tools", "say": "", "calls": [{"tool": "nothing_to_edit"}]}, "followup") if bare_edit(t) and _has_reply(tid) and not made_anything(tid) else None
    go = lambda call: ({"action": "tools", "say": "", "calls": [call]}, "followup")
    if a["type"] == "schedule":
        if PAUSE.search(t) or RECUR.search(t) or TIMEY.search(t): return go({"tool": "schedule_change", "sid": a["id"]})
        return None
    if a["type"] == "booking":
        if TIMEY.search(t) or PAUSE.search(t): return go({"tool": "booking_change", "action": a["action"]})
        return None
    if RECUR.search(t) and re.search(r"\b(?:make|send|run|do|repeat|schedule|set)\b", t, re.I) and not re.search(r"\b(?:shorter|longer|stronger)\b", t, re.I):
        return go({"tool": "schedule_from_parent", "parent": a})
    if PAUSE.search(t) and re.match(_LEAD_IN + r"(?:pause|skip|hold|resume|restart|unpause|cancel|stop)\b", t, re.I):
        s = _only_schedule(user, tid)   # "Pause it" in a chat whose last thing is not a schedule: the member's schedule from this chat, if there is exactly one
        return go({"tool": "schedule_change", "sid": s["id"]}) if s else go({"tool": "schedule_change", "sid": None})
    if a["type"] == "deliverable":
        i = ordinal(t); items = a["items"]
        if i is not None and len(items) > 1 and -len(items) <= i < len(items):
            return go({"tool": "edit", "instruction": t, "target": items[i]["id"]})
        return go({"tool": "edit", "instruction": t, "target": a["id"], **({"part": i} if i is not None else {})})
    if a["type"] == "assistant": return go({"tool": "assistant_edit", "aid": a["id"]})
    if a["type"] == "scaling_plan": return go({"tool": "scaling_edit"})
    if a["type"] == "creative": return go({"tool": "creative_edit", "parent": a})
    return None


# ------------------------------------------------------------------------------------------------ schedules
def _only_schedule(user, tid):
    from . import agent_schedules as AS
    xs = [s for s in AS.items(user["username"]) if s.get("thread_id") == tid] or AS.items(user["username"])
    return xs[-1] if len(xs) == 1 else None

def _monday(d): return (d - timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)

def window(text, now=None):
    """The pause window a message names -> (start_ts, end_ts, plain label) or None. End is exclusive: runs start again from it.
    "Christmas week" is the Monday-to-Sunday week that contains 25 December."""
    from .agent_schedules import TZ
    now_dt = datetime.fromtimestamp(now or time.time(), TZ); low = (text or "").lower()
    def lab(a, b): return f"{a.strftime('%a %d %b %Y')} to {(b - timedelta(days=1)).strftime('%a %d %b %Y')}"
    if re.search(r"\b(?:christmas|xmas)\s+week\b|\bweek of christmas\b|\bover christmas\b|\bfor christmas\b", low):
        y = now_dt.year if now_dt.date() <= datetime(now_dt.year, 12, 27).date() else now_dt.year + 1
        a = _monday(datetime(y, 12, 25, tzinfo=TZ)); b = a + timedelta(days=7)
        return a.timestamp(), b.timestamp(), "Christmas week, " + lab(a, b)
    if re.search(r"\bnew year(?:'s)? week\b", low):
        y = now_dt.year + 1; a = _monday(datetime(y, 1, 1, tzinfo=TZ)); b = a + timedelta(days=7)
        return a.timestamp(), b.timestamp(), "New Year week, " + lab(a, b)
    m = re.search(r"\b(?:for|the next)\s+(a|an|one|two|three|four|\d{1,2})\s+(day|week|month)s?\b", low)
    if m:
        n = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4}.get(m.group(1)) or int(m.group(1))
        a = now_dt; b = a + (timedelta(days=n) if m.group(2) == "day" else timedelta(weeks=n) if m.group(2) == "week" else timedelta(days=30 * n))
        return a.timestamp(), b.timestamp(), f"{n} {m.group(2)}{'s' if n != 1 else ''}, until {b.strftime('%a %d %b %Y')}"
    if re.search(r"\bnext week\b", low):
        a = _monday(now_dt) + timedelta(days=7); b = a + timedelta(days=7); return a.timestamp(), b.timestamp(), "next week, " + lab(a, b)
    if re.search(r"\bthis week\b", low):
        a = now_dt; b = _monday(now_dt) + timedelta(days=7); return a.timestamp(), b.timestamp(), "the rest of this week, until " + b.strftime("%a %d %b %Y")
    m = re.search(r"\b(?:until|till|to|through)\s+(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", low) or \
        re.search(r"\b(?:until|till|to|through)\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})(?:st|nd|rd|th)?\b", low)
    if m:
        d_, mo = (m.group(1), m.group(2)) if m.group(1).isdigit() else (m.group(2), m.group(1))
        mon = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"].index(mo[:3]) + 1
        for y in (now_dt.year, now_dt.year + 1):
            try: b = datetime(y, mon, int(d_), tzinfo=TZ)
            except ValueError: return None
            if b > now_dt: return now_dt.timestamp(), b.timestamp(), f"until {b.strftime('%a %d %b %Y')}"
    return None

def in_skip(s, ts):
    """Is this run time inside one of the schedule's pause windows? (agent_schedules.next_run steps over those.)"""
    for w in s.get("skip") or []:
        try:
            if float(w["from"]) <= ts < float(w["to"]): return True
        except Exception: continue
    return False

def _as_cadence(rest):
    """The words left after 'change it to' ('Fridays at 4pm', '11am', 'every Monday'), as a sentence the schedule parser reads."""
    r = re.sub(r"\b(?:on\s+)?(" + "|".join(DAYS) + r")s\b", r"every \1", rest or "", flags=re.I)
    r = re.sub(r"(?<!every )(?<!each )\b(?:on\s+)(" + "|".join(DAYS) + r")\b", r"every \1", r, flags=re.I)
    if not re.search(r"\b(?:every|each|daily|weekly|monthly|weekdays?)\b", r, re.I):
        r = ("every " + r) if re.match(r"\s*(?:" + "|".join(DAYS) + r")\b", r, re.I) else ("every day " + r)   # a time alone: the days stay as they are
    return "Send me my numbers summary " + r

def _sched_write(user, sid, fn):
    from . import agent_schedules as AS
    with AS._user_lock(user):
        xs = AS.items(user); s = next((x for x in xs if x["id"] == sid), None)
        if not s: raise KeyError(sid)
        old = {k: s.get(k) for k in ("freq", "dow", "dows", "dom", "hour", "minute", "active", "skip", "at")}
        fn(s)
        s.setdefault("changes", []).append({"at": time.time(), "was": old}); s["changes"] = s["changes"][-10:]   # the earlier version is kept
        s["version"] = int(s.get("version") or 1) + 1
        s["next_run"] = AS.next_run(s) if s.get("active", True) else None
        AS._save(user, xs); return s

def t_schedule_change(turn, sid, c, user):
    from . import agent_schedules as AS, action_claims as AC
    u = user["username"]; t = turn.user_text or ""; low = t.lower()
    s = AS.get(u, c.get("sid")) if c.get("sid") else None
    if not s:
        xs = AS.items(u)
        turn.step(sid, label="Nothing was changed", status="done", detail="no schedule to change in this chat")
        if not xs: turn.say("Nothing was changed: you have no schedules running, so there is nothing to pause or move. Tell me what to run and when (for example 'every Monday at 9am send me my numbers').")
        else:
            turn.say("Nothing was changed: I can't tell which schedule you mean. You have " + "; ".join(f"**{x['title']}** ({AS.label(x).replace(' (UK time)', '')})" for x in xs[-5:])
                     + ". Say its name, for example 'pause " + xs[-1]["title"] + " until 4 January'.")
            for x in xs[-5:]: turn.emit({"t": "card", "kind": "schedule", "schedule": AS.public(x)})
        return {"tool": "schedule_change", "status": "none", "final": True}
    fmt = lambda ts: datetime.fromtimestamp(ts, AS.TZ).strftime("%A %d %B %Y at %H:%M") if ts else "not set"
    did = None
    if re.search(r"\b(?:cancel|delete|stop)\b", low) and not re.search(r"\bfor\b|\buntil\b|\bweek\b", low):
        AS.delete(u, s["id"]); did = "cancelled"
        turn.step(sid, label=f"Schedule cancelled: {s['title']}", status="done")
        turn.say(f"Cancelled **{s['title']}**. It won't run again. Nothing else was changed.")
        AC.back(turn, "cancelled")
        return {"tool": "schedule_change", "status": did, "final": True}
    if re.search(r"\b(?:resume|restart|unpause|back on)\b", low):
        s = _sched_write(u, s["id"], lambda x: (x.__setitem__("active", True), x.__setitem__("skip", [])))
        did = "resumed"
        turn.step(sid, label=f"Schedule resumed: {s['title']}", status="done", detail=AS.label(s))
        turn.say(f"Resumed **{s['title']}**. Next run: {fmt(s.get('next_run'))} UK time.")
    elif re.search(r"\b(?:pause|skip|hold)\b", low):
        w = window(t)
        if w:
            a, b, lab = w
            s = _sched_write(u, s["id"], lambda x: x.__setitem__("skip", [k for k in (x.get("skip") or []) if float(k.get("to") or 0) > time.time()][-4:] + [{"from": a, "to": b, "label": lab}]))
            did = "paused"
            turn.step(sid, label=f"Schedule paused: {s['title']}", status="done", detail=lab)
            turn.say(f"Paused **{s['title']}** for {lab}. No run happens in that window. It starts again by itself: the next run is {fmt(s.get('next_run'))} UK time.")
        elif re.search(r"\bskip\b", low) or re.search(r"\bnext (?:one|run|time)\b", low):
            nxt = s.get("next_run") or AS.next_run(s)
            if nxt:
                s = _sched_write(u, s["id"], lambda x: x.__setitem__("skip", (x.get("skip") or [])[-4:] + [{"from": nxt - 1, "to": nxt + 1, "label": "one run skipped"}]))
            did = "paused"
            turn.step(sid, label=f"Schedule: next run skipped: {s['title']}", status="done", detail=fmt(nxt))
            turn.say(f"Skipped the next run of **{s['title']}** ({fmt(nxt)}). The one after that is {fmt(s.get('next_run'))} UK time.")
        else:
            s = _sched_write(u, s["id"], lambda x: x.__setitem__("active", False))
            did = "paused"
            turn.step(sid, label=f"Schedule paused: {s['title']}", status="done", detail="until you resume it")
            turn.say(f"Paused **{s['title']}**. It won't run until you say 'resume it'. (Say 'pause it until 4 January' or 'pause it for 2 weeks' and it restarts by itself.)")
    else:   # new days / time: parsed with the schedule parser, applied to THIS schedule (its title and what it runs stay the parent's)
        p = AS.parse(_as_cadence(re.sub(_LEAD_IN + r"(?:make|change|move|set|switch|push|bring|update|put)\s+(?:it|that|this|the \w+)?\s*(?:to|for|on)?\s*", "", t, flags=re.I))) or {}
        if p.get("error"):
            turn.step(sid, label="Not changed", status="done", detail=p["error"][:160]); turn.say(p["error"] + " The schedule is unchanged.")
            return {"tool": "schedule_change", "status": "invalid", "final": True}
        named_day = bool(re.search(r"\b(?:(?:" + "|".join(DAYS) + r")s?|mon|tue|wed|thu|fri|sat|sun|weekdays?|daily|every day|monthly|each month)\b", low))
        named_time = bool(re.search(r"\bat\s+\d|\b\d{1,2}(?::\d{2})?\s*(?:am|pm)\b|\b(?:noon|midday|midnight)\b", low))
        if not p or not (named_day or named_time):
            turn.step(sid, label="Not changed", status="done"); turn.say(f"Nothing was changed: tell me the new day or time for **{s['title']}** (for example 'change it to Fridays at 4pm').")
            return {"tool": "schedule_change", "status": "unclear", "final": True}
        def _apply(x):
            if x.get("freq") == "once": x.pop("at", None)
            if named_day:
                x["freq"], x["dow"], x["dom"] = p["freq"], p["dow"], p.get("dom", 1)
                if p.get("dows"): x["dows"] = p["dows"]
                else: x.pop("dows", None)
                if p.get("week"): x["week"] = p["week"]
                else: x.pop("week", None)
            elif x.get("freq") == "once": x["freq"] = "weekly"
            if named_time: x["hour"], x["minute"] = p["hour"], p["minute"]
            if p.get("assumed") and named_time: x["assumed"] = p["assumed"]
            else: x.pop("assumed", None)
            x["active"] = True
        s = _sched_write(u, s["id"], _apply)
        did = "updated"
        turn.step(sid, label=f"Schedule updated: {s['title']}", status="done", detail=AS.label(s))
        turn.say(f"Changed **{s['title']}** to {AS.label(s).replace(' (UK time)', '')}, UK time. Next run: {fmt(s.get('next_run'))}."
                 + (f" {p['assumed']}" if p.get("assumed") and named_time else "") + " It still lands here in the app; nothing is emailed or sent.")
    AC.back(turn, did, "updated")
    turn.emit({"t": "card", "kind": "schedule", "schedule": AS.public(s), "did": [did, "updated"]})
    return {"tool": "schedule_change", "status": did, "schedule": s["id"], "version": s.get("version"), "final": True}

def _parent_prompt(turn, a):
    """What the parent was, in the member's own words: the user message that made it."""
    try:
        r = db.q("SELECT text FROM messages WHERE thread_id=? AND role='user' AND id<? ORDER BY id DESC LIMIT 1", (turn.tid, a.get("mid") or 0), one=True)
        return (r or {}).get("text") or ""
    except Exception: return ""

def t_schedule_from_parent(turn, sid, c, user):
    """'Now make it every Monday' after a report / a set of hooks / a plan: a schedule that reruns that request, titled from it."""
    from . import agent_schedules as AS, action_claims as AC
    a = c.get("parent") or {}; t = turn.user_text or ""
    ask = _parent_prompt(turn, a).strip()
    title = re.sub(r"\s+", " ", re.sub(r"[*_`#]+", "", str(a.get("title") or ""))).strip()[:70] or (ask[:1].upper() + ask[1:])[:70] or "Scheduled request"
    p = AS.parse(_as_cadence(re.sub(_LEAD_IN + r"(?:make|send|run|do|repeat|schedule|set)\s+(?:it|that|this|them)?\s*", "", t, flags=re.I))) or {}
    if p.get("error") or not p.get("freq"):
        turn.step(sid, label="Not scheduled", status="done"); turn.say((p.get("error") or "Tell me how often and when, for example 'make it every Monday at 9am'.") + " Nothing was scheduled.")
        return {"tool": "schedule_from_parent", "status": "invalid", "final": True}
    p = {**p, "kind": "prompt", "title": title, "prompt": ask or title, "parent": {k: a.get(k) for k in ("type", "id", "title") if a.get(k)}}
    s = AS.create(user, p, turn.tid)
    turn.step(sid, label=f"Scheduled: {s['title']}", status="done", detail=AS.label(s))
    nxt = datetime.fromtimestamp(s["next_run"], AS.TZ).strftime("%A %d %b at %H:%M") if s.get("next_run") else "not set"
    turn.say(f"Done. **{s['title']}** now runs {AS.label(s).replace(' (UK time)', '').lower()}, UK time. First one lands {nxt}, right here in this chat. "
             "Each run makes a fresh one from the same request; nothing is emailed or sent.")
    AC.back(turn, "scheduled")
    turn.emit({"t": "card", "kind": "schedule", "schedule": AS.public(s)})
    return {"tool": "schedule_from_parent", "status": "scheduled", "schedule": s["id"], "final": True}


# ------------------------------------------------------------------------------------------------ assistant, scaling plan
def t_assistant_edit(turn, sid, c, user):
    from . import agent_assistants as AA, action_claims as AC
    from .runtime import scrub
    u = user["username"]; a = AA.get(u, c.get("aid")); t = (turn.user_text or "").strip()
    if not a:
        turn.step(sid, label="Nothing was changed", status="done"); turn.say("Nothing was changed: I can't find that assistant any more. Say 'show my assistants' to see the ones you have.")
        return {"tool": "assistant_edit", "status": "none", "final": True}
    rule = re.sub(_LEAD_IN + r"(?:add|include|mention|make (?:it|sure it) (?:say|says|mention|mentions)|tell (?:it|them))\s+(?:that\s+|a (?:rule|line|note) (?:that|saying)\s+)?", "", t, flags=re.I).strip().rstrip(".")
    rule = scrub(rule[:1].upper() + rule[1:])[:300]
    if len(rule.split()) < 3:
        turn.step(sid, label="Nothing was changed", status="done"); turn.say(f"Nothing was changed: tell me the rule to add to **{a['name']}** (for example 'add that cancellations need 24 hours notice').")
        return {"tool": "assistant_edit", "status": "unclear", "final": True}
    old = a.get("instructions") or ""
    new = (old.rstrip() + ("\n" if old.strip() else "") + f"Always: {rule}.")[:900]
    xs = AA.items(u); row = next(x for x in xs if x["id"] == a["id"])
    row.setdefault("versions", []).append({"at": time.time(), "instructions": old}); row["versions"] = row["versions"][-10:]
    row["instructions"] = new; row["version"] = int(row.get("version") or 1) + 1
    AA._save(u, xs)
    turn.step(sid, label=f"Assistant updated: {row['name']}", status="done", detail=rule[:160])
    turn.say(f"Added to **{row['name']}**: \"{rule}.\" It follows that from its next reply. The earlier version of its instructions is kept.")
    AC.back(turn, "updated")
    turn.emit({"t": "card", "kind": "assistant", "assistant": {**AA.public(row), "version": row["version"]}})
    return {"tool": "assistant_edit", "status": "updated", "assistant": row["id"], "version": row["version"], "final": True}

def t_scaling_edit(turn, sid, c, user):
    from . import scaling_plan as SP, action_claims as AC
    from .runtime import scrub
    u = user["username"]; pl = SP.get(u); t = (turn.user_text or "").strip()
    if not pl:
        turn.step(sid, label="Nothing was changed", status="done"); turn.say("Nothing was changed: there's no scaling plan saved yet. Say 'build my 90-day scaling plan' first.")
        return {"tool": "scaling_edit", "status": "none", "final": True}
    m = re.search(r"\b(month|week)\s+(\d{1,2})\b", t, re.I)
    fm = re.search(r"\b(?:to\s+)?(?:focus(?:es)?(?:ing)?\s+on|be about|work on|cover|prioriti[sz]e)\s+(.+?)\s*[.!]?$", t, re.I) or re.search(r"\bto\s+(.+?)\s*[.!]?$", t, re.I)
    if not m or not fm:
        turn.step(sid, label="Nothing was changed", status="done"); turn.say("Nothing was changed: tell me which month or week and the new focus (for example 'change month 3 to focus on referrals').")
        return {"tool": "scaling_edit", "status": "unclear", "final": True}
    n = int(m.group(2)); focus = scrub(fm.group(1).strip())[:120]; focus = focus[:1].upper() + focus[1:]
    wks = list(range((n - 1) * 4 + 1, n * 4 + 1)) if m.group(1).lower() == "month" else [n]
    wks = [w for w in wks if any(x.get("week") == w for x in pl.get("weeks") or [])]
    if not wks:
        turn.step(sid, label="Nothing was changed", status="done"); turn.say(f"Nothing was changed: the plan has 12 weeks (3 months), so there is no {m.group(1).lower()} {n}.")
        return {"tool": "scaling_edit", "status": "invalid", "final": True}
    pl.setdefault("versions", []).append({"at": time.time(), "weeks": json.loads(json.dumps(pl.get("weeks") or []))}); pl["versions"] = pl["versions"][-5:]
    for x in pl["weeks"]:
        if x.get("week") in wks: x["focus"] = focus; x["edited"] = True
    pl["version"] = int(pl.get("version") or 1) + 1; pl["updated"] = time.time()
    SP.save(u, pl)
    span = f"weeks {wks[0]}-{wks[-1]}" if len(wks) > 1 else f"week {wks[0]}"
    turn.step(sid, label=f"Scaling plan updated: {m.group(1).lower()} {n}", status="done", detail=focus)
    turn.say(f"Changed {m.group(1).lower()} {n} of your 90-day scaling plan ({span}) to focus on: {focus}. The targets for those weeks are unchanged, so edit them on the card if the new focus "
             "needs different numbers. The earlier version is kept.")
    AC.back(turn, "updated")
    turn.emit({"t": "card", "kind": "scaling_plan", "plan": pl})
    return {"tool": "scaling_edit", "status": "updated", "version": pl["version"], "final": True}


# ------------------------------------------------------------------------------------------------ creative, booking, CRM tag
def t_creative_edit(turn, sid, c, user):
    """'Make the headline shorter' after an ad creative: made again from the same brief with the change. The first one stays."""
    from . import agent
    a = c.get("parent") or {}; job = a.get("job") or {}
    kind = "video" if str(job.get("kind") or "").lower() == "video" else "image"
    prompt = (f"Remake this ad {kind} with one change: {turn.user_text.strip()}\n"
              f"Keep everything else the same. Current headline: \"{a.get('headline') or ''}\". Angle: {a.get('angle') or 'same as before'}. "
              f"Original request: {(job.get('prompt') or _parent_prompt(turn, a))[:600]}")
    r = agent.t_creative(turn, sid, {"tool": "creative", "kind": kind, "prompt": prompt, "parent_job": job.get("id"), "parent_headline": a.get("headline") or ""}, user)
    if isinstance(r, dict): r = {**r, "edited_from": job.get("id"), "parent_title": a.get("title")}
    return r

def t_booking_change(turn, sid, c, user):
    """'Actually make it 11am instead' on a booking that is still waiting for approval: the waiting card is withdrawn and a new one is
    proposed at the new time. Nothing is booked until the owner taps the new card."""
    from . import exec_hub as hub, agent_exec as X
    from .areas import booking as BK
    old = hub.public(c.get("action") or "")
    if not old or old.get("status") != "awaiting":
        turn.step(sid, label="The booking was not changed", status="done")
        turn.say("The booking was not changed: " + ("that request was already decided, so it can't be edited here. Say 'reschedule the call with <name> to <day> at <time>' and I'll put the move on an approval card."
                                                    if old else "I can't find a booking request in this chat. Say who the call is with and when."))
        return {"tool": "booking_change", "status": "none", "final": True}
    p = dict(old["payload"]); t = turn.user_text or ""
    if re.match(_LEAD_IN + r"(?:cancel|stop|delete)\b", t, re.I):
        r = db.q("SELECT * FROM ex_actions WHERE id=?", (old["id"],), one=True); hub._expire(r, "cancelled")
        turn.step(sid, label="Booking request cancelled", status="done"); turn.say("Cancelled that booking request before it was approved. Nothing was booked and no invite went out.")
        from . import action_claims as AC; AC.back(turn, "cancelled")
        return {"tool": "booking_change", "status": "cancelled", "final": True}
    try: base = datetime.fromisoformat(str(p.get("start")))
    except Exception: base = None
    when = None
    try: when = BK.parse_when(t)
    except Exception: when = None
    tm = re.search(r"\b(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b|\bat\s+(\d{1,2})(?::(\d{2}))?\b", t, re.I)
    names_day = bool(re.search(r"\b(?:" + "|".join(DAYS) + r"|tomorrow|today|next week|\d{1,2}(?:st|nd|rd|th)?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec))", t, re.I))
    if base and tm and not names_day:   # only the time changed: same day as the request on the card
        hh = int(tm.group(1) or tm.group(4)); mm = int(tm.group(2) or tm.group(5) or 0); ap = (tm.group(3) or "").lower()
        if ap == "pm" and hh < 12: hh += 12
        if ap == "am" and hh == 12: hh = 0
        if not ap and 1 <= hh <= 7: hh += 12
        if hh > 23 or mm > 59: when = None
        else: when = base.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if not when:
        turn.step(sid, label="The booking was not changed", status="done")
        turn.say("The booking was not changed: I couldn't read the new time. Say it like 'make it 11am' or 'move it to Friday at 2pm'. The first request is still waiting for your approval.")
        return {"tool": "booking_change", "status": "unclear", "final": True}
    r = db.q("SELECT * FROM ex_actions WHERE id=?", (old["id"],), one=True); hub._expire(r, "superseded")   # the old card can never be approved now
    p["start"] = when.isoformat()
    a = X.propose_and_report(turn, sid, user, "booking", "book", p, "Calendar invite (new time)",
                             lambda a: f"{(a.get('result') or {}).get('wording') or 'Confirmed.'} {X.mode_line('booking')}")
    if a.get("status") == "awaiting":
        turn.say(" I withdrew the earlier request, so only this one can be approved.")
    return {"tool": "booking_change", "status": a["status"], "replaces": old["id"], "action": a.get("id"), "final": True}

def t_crm_tag(turn, sid, c, user):
    """'Tag Tom Reed as price-sensitive in the CRM': the stored lead gets the tag (in the app's own CRM record). With HighLevel
    connected the same tag is proposed there on an approval card. A name that isn't a stored lead changes nothing."""
    from .runtime import scrub
    who = scrub(str(c.get("who") or "")).strip(); tag = re.sub(r"\s+", "-", scrub(str(c.get("tag") or "")).strip().lower())[:40]
    lead = None
    try: lead = db.q("SELECT id, name, email FROM leads WHERE lower(name)=lower(?) ORDER BY id DESC LIMIT 1", (who,), one=True)
    except Exception: lead = None
    if not lead or not tag:
        turn.step(sid, label="Nothing was tagged", status="done", detail=f"no lead called {who}")
        turn.say(f"Nothing was tagged: I can't find a lead called {who} in your workspace. Check the spelling, or add them as a lead first.")
        return {"tool": "crm_tag", "status": "none", "final": True}
    try: db.x("CREATE TABLE IF NOT EXISTS lead_tags(lead_id INTEGER, tag TEXT, by TEXT, at REAL, PRIMARY KEY(lead_id, tag))")
    except Exception: pass
    db.x("INSERT OR REPLACE INTO lead_tags(lead_id, tag, by, at) VALUES(?,?,?,?)", (lead["id"], tag, user["username"], time.time()))
    db.audit(user["username"], "lead_tagged", f"lead:{lead['id']}", tag)
    tags = [r["tag"] for r in db.q("SELECT tag FROM lead_tags WHERE lead_id=? ORDER BY at", (lead["id"],))]
    turn.step(sid, label=f"Lead updated: {lead['name']} tagged {tag}", status="done")
    from . import action_claims as AC; AC.back(turn, "updated")
    say = f"Tagged {lead['name']} as **{tag}** on their lead record here (tags now: {', '.join(tags)})."
    try:
        from . import exec_hub as hub, agent_exec as X
        hub.load_areas()
        if hub.connected("ghl_full") and hub.can_approve(user) and lead.get("email"):
            turn.say(say + " Your CRM is connected, so the same tag is on a card for your approval there:")
            X.propose_and_report(turn, sid + "g", user, "ghl_full", "upsert_contact", {"email": lead["email"], "name": lead["name"], "tags": [tag]}, "CRM tag")
            return {"tool": "crm_tag", "status": "tagged", "lead": lead["id"], "tag": tag, "final": True}
    except Exception: pass
    turn.say(say + " No outside CRM was changed: connect your CRM and I'll put the same tag there on an approval card.")
    return {"tool": "crm_tag", "status": "tagged", "lead": lead["id"], "tag": tag, "final": True}


# ------------------------------------------------------------------------------------------------ nothing to edit (C-3)
PASTED = re.compile(r"[:\n\"\u201c\u2018]|'[^']{12,}'")
def bare_edit(text):
    """A short edit instruction that carries no material of its own ("make the second one shorter and friendlier"). One that pastes
    the text to change ("make this shorter: ...") is a job for the planner, not a follow-up on something missing."""
    t = (text or "").strip()
    if not t or PASTED.search(t): return False
    if re.search(r"(?i)\b(?:shorter|longer|punchier|shorten|tighten|reword|swap|change the cta)\b", t): return True
    if len(t.split()) > 45: return False
    # "Make post 2 a carousel" / "turn it into a thread" asks for a new thing to be made from what was discussed: the planner's job
    return not re.search(r"\b(?:make|turn|convert)\b[^.?!]*?\b(?:into|as|an?)\s+(?!bit\b|little\b|lot\b|touch\b|tad\b)[a-z]", t, re.I)


_NOT_MADE = {"nav", "sources", "memory", "scaling_form", "ex_connect", "connect", "suggest", "question", "consent"}
def made_anything(tid):
    """True when this chat has produced anything a follow-up could mean: a piece, a page, a schedule, a draft card, an action card.
    last_artefact() knows only some kinds (a hosted page is not one), so 'nothing to edit' is said only when this is False."""
    if latest_inline(tid): return True
    try: rows = db.q("SELECT meta FROM messages WHERE thread_id=? AND role='assistant' ORDER BY id DESC LIMIT 40", (tid,))
    except Exception: return True   # unknown: never claim there is nothing
    for r in rows:
        try: m = json.loads(r["meta"] or "{}")
        except Exception: continue
        if not member_context.same_client(m, member_context.FOR_CLIENT.get()) or not member_context.usable_message(m): continue
        if m.get("deliverables"): return True
        for e in m.get("events") or []:
            if not isinstance(e, dict): continue
            if e.get("t") == "deliverable": return True
            if e.get("t") == "card" and e.get("kind") not in _NOT_MADE: return True
    return False


def _has_reply(tid):
    return bool(_last_reply(tid))


def _last_reply(tid, before=None):
    """The first sentence of the last finished reply in this chat (what was said when nothing was made), or ''."""
    try:
        rows = db.q("SELECT id, text, meta FROM messages WHERE thread_id=? AND role='assistant' AND COALESCE(text,'')<>'' ORDER BY id DESC LIMIT 40", (tid,))
    except Exception: return ""
    for r in rows:
        if before and r["id"] >= before: continue
        try: meta = json.loads(r["meta"] or "{}")
        except (TypeError, ValueError): continue
        if not member_context.same_client(meta, member_context.FOR_CLIENT.get()): continue
        if not member_context.usable_answer(meta) or meta.get("status") == "running": continue
        t = re.sub(r"[*_`#>]+", "", str(r["text"] or "")).strip()
        first = re.split(r"(?<=[.!?])\s+|\n", t, maxsplit=1)[0].strip()
        if first: return first[:220]
    return ""


def what_was_asked(text):
    """The noun the member used for the thing they want changed ("the second follow-up", "month 3"), for the plain no."""
    low = (text or "").lower()
    for rx, noun in ((r"follow[- ]?ups?", "follow-up draft"), (r"emails?", "email draft"), (r"posts?|captions?|carousel", "post draft"), (r"hooks?", "hook"),
                     (r"ads?\b", "ad draft"), (r"plan|month\s+\d|week\s+\d", "plan"), (r"page|headline", "page"), (r"scripts?", "script")):
        if re.search(r"\b(?:" + rx + r")", low): return noun
    return "draft"


def latest_inline(tid):
    """Use only completed, same-brief, same-client history, never a Library-wide search."""
    from . import agent
    history = agent._prior_turns(tid, 10) if tid else []
    for i in range(len(history)-1, -1, -1):
        row = history[i]
        if row["role"] != "assistant" or not row["text"].strip(): continue
        if row.get("deliverables"): break
        body = row["text"]
        if re.search(r"(?i)^(?:I (?:can['’]t|couldn['’]t|haven['’]t)|there['’]s no|which piece)", body.strip()): break
        prompt = history[i-1]["text"] if i and history[i-1]["role"] == "user" else ""
        if re.search(r"(?im)^\W*(?:subject|email|headline|hook|caption|opener|body|script|copy|primary text)\s*\d*\W*:", body) or (
            re.search(r"(?i)\b(?:write|draft|create|give me|make|rewrite)\b", prompt) and
            re.search(r"(?i)\b(?:emails?|scripts?|ads?|hooks?|copy|messages?|captions?|headlines?|dms?)\b", prompt)):
            return row
    return None


def inline_edit(text, previous):
    if not re.search(r"(?i)\b(?:rewrite|edit|revise|reword|shorten|make|tighten|trim|polish)\b", text): return False
    if re.search(r"""(?i)\b(?:headline|text|email|copy|subject|line|hook|caption|script)\b[^:\n]{0,60}(?:[:“"‘']|\n)\s*\S.{5}""", text):
        return True
    if not previous or previous.get("deliverables") or re.search(r"(?i)\b(?:page|site|funnel|slide|deck|app)\b",text):
        return False
    return bool(re.search(r"(?im)^\W*(?:subject|email|headline|hook|caption|opener|body|script|copy)\s*(?:\d+)?\W*:", previous.get("text",""))
                and re.search(r"(?i)\b(?:it|that|this|shorter|warmer|longer|above|draft)\b", text))


def nothing_to_edit(turn, user, noun=None):
    """Says plainly that there is nothing to change yet and why, and offers the next step. Never "Editing X", never "Which piece?"."""
    tid = getattr(turn, "tid", None); t = (getattr(turn, "user_text", "") or "").strip()
    noun = noun or what_was_asked(t)
    if noun == "draft" and tid:   # "make the second one shorter": the thing is named in the ask before it ("Follow up the leads who haven't booked")
        try:
            prev = db.q("SELECT text FROM messages WHERE thread_id=? AND role='user' ORDER BY id DESC LIMIT 2", (tid,))
            if len(prev) > 1: noun = what_was_asked(prev[1]["text"])
        except Exception: pass
    last = _last_reply(tid, getattr(turn, "mid", None)) if tid else ""
    lines = [f"There's no {noun} in this chat yet, so I haven't changed anything."]
    if last: lines.append(f"Nothing was drafted last time. My reply then was: \u201c{last}\u201d")
    lines.append("Next step: tell me what to make and who or what it is for (for example 'draft a follow-up email for Jane Smith' or "
                 "'build my 90-day scaling plan'), and once it exists I'll change any part of it you name.")
    turn.say("\n\n".join(lines))
    return {"tool": "nothing_to_edit", "status": "none", "final": True}


def t_nothing_to_undo(turn, sid, c, user):
    turn.say("There's nothing to undo yet: this chat hasn't made or changed anything. Tell me what to make and who it's for, and once it exists I can change it, or take a change back.")
    return {"tool": "nothing_to_undo", "status": "none", "final": True}


def t_nothing_to_edit(turn, sid, c, user):
    turn.step(sid, label="Nothing to change yet", status="done")
    return nothing_to_edit(turn, user)


TOOLS = {"nothing_to_edit": t_nothing_to_edit, "nothing_to_undo": t_nothing_to_undo, "schedule_change": t_schedule_change, "schedule_from_parent": t_schedule_from_parent, "assistant_edit": t_assistant_edit, "scaling_edit": t_scaling_edit,
         "creative_edit": t_creative_edit, "booking_change": t_booking_change, "crm_tag": t_crm_tag}
LABELS = {"nothing_to_edit": "Nothing to change yet", "nothing_to_undo": "Nothing to undo yet", "schedule_change": "Change the schedule", "schedule_from_parent": "Schedule it", "assistant_edit": "Update the assistant", "scaling_edit": "Update the scaling plan",
          "creative_edit": "Remake the creative", "booking_change": "Change the booking request", "crm_tag": "Tag the lead"}
