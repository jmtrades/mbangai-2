"""Agent extensions (31 Oct): the 90-day scaling plan, chat-made schedules and one-sentence assistants, plus their fast routing.
Registered into agent.TOOLS at import time (bottom of agent.py). Nothing here sends anything anywhere."""
from . import mbang_method as _mm
from . import member_context   # P9 #13: the one member-context contract
import re, time, threading, traceback
from collections import OrderedDict
from . import agent, agent_memory, scaling_plan as SP

SCALING = re.compile(r"\b(?:90|ninety)[- ]?day (?:scaling |growth )?plan\b|\bscaling plan\b|\bplan (?:to|for) scal|\bhow do i scale\b|\bscale (?:my|the) (?:business|offer|coaching)\b|^my scaling numbers\b|\bgrowth plan\b", re.I)

@_mm.applies(kind='planning', text=0)
def fast_plan(text, tid, user):
    t = text or ""
    if "[Attached " in t: return None
    if CHECKIN_Q.search(t) and len(t) <= 800:   # t214: "Check-in: I posted twice and called 3 leads…" is progress against this week's commitments
        from . import tenancy as _tn
        if _tn.is_client(): return {"action": "tools", "say": "", "calls": [{"tool": "accountability", "mode": "checkin"}]}, "fast"
    if ACCOUNT_Q.search(t) and len(t) <= 600:   # fix4 hunt: "hold me accountable: ... launch one ad" is a commitment to save, not an ad launch
        from . import tenancy as _tn
        if _tn.is_client(): return {"action": "tools", "say": "", "calls": [{"tool": "accountability"}]}, "fast"
    from . import funnel_math as _fm      # fix5: exact cost-per-client maths, never the LLM
    try: fm = _fm.route(t, user)
    except Exception: fm = None
    if fm: return fm
    from . import goals as _goals
    _h, _, _rest = t.partition("\n")
    g = _goals.route(_h if len(_rest.split()) >= 15 else t, tid, user)   # t988u: only the member's own ask, never a pasted ad ("…on autopilot"); autonomous goal runs / swarms: explicit asks only ("... on autopilot", "get me 10 booked calls")
    if g: return g
    from . import agent_ops, agent_meta
    from .areas import clients as _cl                     # "add client Acme", "remove client Acme": per-user client memory
    cl = _cl.route(t, tid, user)
    if cl: return cl
    from .areas import ads_fix as _af                     # "analyse my ads": pull the account itself, never ask for numbers
    af = _af.route(t, tid, user)
    if af:
        from . import agent_schedules as _AS
        if not _AS.parse(t): return af
    if CONTENT_Q.search(t) and not agent.URL.search(t) and len(t) <= 300:   # "what should I post on Instagram this week?" is advice, not a publish or a lead search
        return {"action": "tools", "say": "", "calls": [{"tool": "coach", "question": t}]}, "fast"
    from . import agent_integrations as _ai   # K-8: a named integration with a card ("my Notion", "Square payment link") is that area's
    ai = _ai.fast(t, tid, user)
    if ai: return ai
    from . import agent_exec
    if agent_exec.area_from_text(t) not in (None, "social_meta"):     # "pause the google losers" is Google's, not Meta's
        ex = agent_exec.fast(t, tid, user)
        if ex: return ex
    from .areas import publish_site as _ps
    fp = _ps.first(t, tid, user) if len(t) <= 600 else None
    if fp: return fp
    # "build me a vsl funnel then publish it": a funnel build (it publishes itself), not an ad launch
    building_site = re.search(r"\b(?:build|make|create)\b", t, re.I) and re.search(r"\b(?:funnel|landing page|vsl|website|site)\b", t, re.I) and not re.search(r"\b(?:ads?|campaign)\b", t, re.I)
    from . import agent_video
    vf = agent_video.fast(t, tid, user)
    if vf: return vf
    from . import agent_research_ads as _ara            # w3: "research winning ads in my niche" / "make ads based on what's working"
    ar = None if building_site else _ara.fast(t, tid, user)
    if ar: return ar
    mt = None if building_site else agent_meta.fast(t, tid, user)
    if mt: return mt
    ex = agent_exec.fast(t, tid, user)
    if ex: return ex
    ops = agent_ops.fast(t, tid, user)
    if ops: return ops
    from . import agent_schedules as AS, agent_assistants as AA
    if AA.LIST.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "assistants"}]}, "fast"
    if AA.wants(t): return {"action": "tools", "say": "", "calls": [{"tool": "assistant_create"}]}, "fast"
    if AS.LIST.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "schedules"}]}, "fast"
    if NUMBERS.match(t): return {"action": "tools", "say": "", "calls": [{"tool": "numbers_summary"}]}, "fast"   # one-off ("write my weekly numbers report") before schedules
    if len(t) < 400 and AS.parse(t): return {"action": "tools", "say": "", "calls": [{"tool": "schedule"}]}, "fast"
    if NUMBERS.match(t): return {"action": "tools", "say": "", "calls": [{"tool": "numbers_summary"}]}, "fast"
    if SCALING.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "scaling_plan"}]}, "fast"
    if quick_question(t, tid): return {"action": "tools", "say": "", "calls": [{"tool": "quick_answer"}]}, "quick"
    return None

CONTENT_Q = re.compile(r"^\s*(?:so\s+)?(?:what|which)\b[^?\n]{0,25}\b(?:should|could|can|do)\s+(?:i|we)\s+(?:post|share|put out|talk about)\b|"
                       r"^\s*(?:give me |any )?(?:some )?(?:content|post|posting|reel|story) ideas\b", re.I)

NUMBERS = re.compile(r"^\s*(?:(?:send|show|give|write|make|build|draft|pull|do) me\s+|(?:write|make|build|draft|pull|do|run|create)\s+)?(?:up\s+)?(?:my\s+|the\s+|a\s+)?(?:weekly\s+|daily\s+|monthly\s+)?(?:numbers|kpis?|metrics|stats|scorecard)(?:\s+(?:summary|report|update))?\s*[.!]?\s*$", re.I)

# ---------------- accountability (fix4 hunt) ----------------
ACCOUNT_Q = re.compile(r"\b(?:hold|keep) me accountable\b|\baccountability (?:partner|check|for this week)\b|\bmy commitments? (?:this|for the|for this) week\b|\bcheck (?:up )?on me\b", re.I)

def commitments(text):
    t = re.sub(r"(?is)^.*?\b(?:accountable|commitments?|check (?:up )?on me)\b\W*", "", text or "").strip() or (text or "")
    t = re.sub(r"(?i)\b(?:please\s+)?check(?:\s|-)?in (?:with|on) me\b[^.!?\n]*[.!]?", "", t)   # fix5: the check-in request is not a commitment
    t = re.sub(r"(?i)^[\s:,.\-]*(?:for|to|on)?\s*(?:(?:this|next) week)?[\s:,.\-]*(?:i'?(?:ll| will| am going to| want to)|i commit to|i'?m going to)?\s*", "", t)
    parts = re.split(r"\s*(?:\n|;|,(?!\d{3}(?!\d))|\band then\b|\band\b|\+)\s*(?:i'?ll |i will )?", t)
    return [re.sub(r"[.!]+$", "", x.strip()).strip()[:120] for x in parts if len(x.strip()) > 2][:8]

CHECKIN_Q = re.compile(r"^\s*(?:weekly\s+|friday\s+)?check[\s-]?in\s*[:\-]|^\s*(?:here'?s\s+|this is\s+)?my\s+(?:weekly\s+)?check[\s-]?in\b|^\s*(?:weekly\s+)?(?:update|progress)\s*:\s*(?:this week,?\s+)?i\b", re.I)

def _checkin(turn, sid, user):
    import datetime as _dt
    from . import member_memory as MM, db as _db
    y, w, _ = _dt.date.today().isocalendar()
    rows = _db.q("SELECT text, key FROM member_memory WHERE username=? AND key LIKE 'commitment:%' ORDER BY updated DESC LIMIT 2", (user["username"],)) or []
    this = next((r["text"] for r in rows if r["key"] == f"commitment:{y}-W{w:02d}"), None)
    last = None if this else (rows[0]["text"] if rows else None)
    report = re.sub(r"(?i)^\s*(?:weekly\s+|friday\s+)?check[\s-]?in\s*[:\-]\s*", "", turn.user_text or "").strip()
    try: MM.save(user["username"], "goal", f"Check-in week {w}: {report}", source="chat", tid=turn.tid, key=f"checkin:{y}-W{w:02d}")
    except Exception: pass
    try:   # B14: the numbers typed here ("made 20 calls, 2 booked") land in the weekly check-in, so Accountability shows them
        from . import member_journey as _mj
        logged = _mj.from_chat(user["username"], report)
    except Exception: logged = None
    turn.step(sid, label="Check-in saved", status="done", detail=("against: " + (this or last))[:200] if (this or last) else "no commitments on file for this week")
    return {"tool": "accountability", "mode": "checkin", "reported": report[:600], "commitments_this_week": this, "latest_commitments_on_file": last,
            "numbers_logged": (logged or {}).get("saved"),
            "note": "This is the member's weekly check-in. Reply short and direct: a tick list of each commitment as done / partly / missed using ONLY what they reported "
                    "(never invent numbers), one line of credit for what got done, the single reason the miss most likely happened and the one fix, then propose next week's "
                    "commitments (same targets or adjusted) and ask them to confirm. If no commitments are on file, say so in one line, score what they did, and ask what they commit to next week. "
                    "This is not a report; don't build a document."}

def t_accountability(turn, sid, c, user):
    import datetime as _dt
    from . import member_memory as MM, advice_math as AM
    if c.get("mode") == "checkin" or CHECKIN_Q.search(turn.user_text or ""): return _checkin(turn, sid, user)
    items = commitments(turn.user_text)
    y, w, _ = _dt.date.today().isocalendar()
    if not items:
        turn.step(sid, label="Your commitments", status="done")
        turn.question("What are you committing to this week? List them, e.g. 'post 3 times, send 20 DMs, launch one ad'.", ["Post 3 times, send 20 DMs, launch one ad"])
        return {"tool": "accountability", "final": True}
    try: MM.save(user["username"], "goal", f"Commitments for week {w}: " + "; ".join(items), source="chat", tid=turn.tid, key=f"commitment:{y}-W{w:02d}")
    except Exception: pass
    turn.step(sid, label=f"Saved {len(items)} commitment{'s' if len(items) != 1 else ''} for this week", status="done")
    L = [f"Locked in for this week (week {w}):"] + [f"- [ ] {x[0].upper() + x[1:]}" for x in items]
    if any(re.search(r"(?i)\bads?\b|campaign|facebook|meta", x) for x in items):
        rec = AM._recall(user["username"], "ad_budget")
        if rec: L.append(f"\nFor the ad, stick to what we set: {rec['text'].split(' Why:')[0].strip()} I haven't launched anything; you'll set it live yourself.")
        else:
            try: p = AM.ad_budget(AM.figures(user["username"], ""))
            except Exception: p = None
            L.append(f"\nFor the ad: start at {AM._gbp(p['daily'])} a day and cut it if it spends {AM._gbp(p['kill_after'])} without a booking. " if p else "\nFor the ad: ")
            L[-1] += "I haven't launched anything; you'll set it live yourself."
    ci = re.search(r"(?i)\bcheck(?:\s|-)?in (?:with|on) me\b[^.!?\n]*?\b(?:on\s+)?(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b", turn.user_text or "")
    day = ci.group(1).capitalize() if ci else "Friday"
    L.append(f"\nTell me as you tick each one off. Tap below and I'll check in with you on {day} at 5pm, right here in this chat." if ci else
             "\nTell me as you tick each one off. Want a check-in to make sure it happens?")
    turn.question("\n".join(L), [f"Check in with me every {day} at 5pm", "No reminder, thanks"])
    return {"tool": "accountability", "final": True}

# ---------------- schedules (in-app only) + numbers summary ----------------
def t_schedule(turn, sid, c, user):
    from . import agent_schedules as AS
    p = AS.parse(turn.user_text)
    if p and p.get("error"):   # audit 596 item 20: a time that doesn't exist ("daily at 25:00") is refused with the reason; nothing is stored
        turn.step(sid, label="Not scheduled", status="done", detail=p["error"][:160])
        turn.say(p["error"])
        return {"tool": "schedule", "final": True}
    if not isinstance(p, dict):   # 15 Dec: the planner picked "schedule" for a message with no day or time in it
        turn.step(sid, label="Need the time first", status="done")
        turn.say("Tell me what to do and when, for example: \"every Monday at 9am, summarise my numbers\". I'll set it up from there.")
        return {"tool": "schedule", "final": True}
    s = AS.create(user, p, turn.tid)
    from . import db
    try: db.x("UPDATE threads SET title=? WHERE id=?", (f"Scheduled: {s['title']}"[:80], turn.tid))
    except Exception: pass
    turn.step(sid, label=f"Scheduled: {s['title']}", status="done", detail=AS.label(s))
    nxt = AS.datetime.fromtimestamp(s["next_run"], AS.TZ).strftime("%A %d %b at %H:%M") if s.get("next_run") else "not set"
    turn.say((f"Done. **{s['title']}**, {nxt} UK time. It lands right here in this chat." if s.get("freq") == "once" else
              f"Done. **{s['title']}**, {AS.label(s).replace(' (UK time)', '')}, UK time. First one lands {nxt}, right here in this chat.")
             + (" I only deliver inside the app; I don't email, text or message anyone, so you'll find it here." if p.get("outside_asked") else "")
             + " Press Run now on the card to see one straight away.")
    turn.emit({"t": "card", "kind": "schedule", "schedule": AS.public(s)})
    from . import lead_followups as LF
    if s["kind"] != "lead_followups" and LF.days(turn.user_text) is not None:   # '…and follow up with my leads who haven't replied in 3 days': its own job
        s2 = AS.create(user, LF.parsed(turn.user_text), turn.tid)
        turn.step(sid, label=f"Scheduled: {s2['title']}", status="done", detail=AS.label(s2))
        turn.emit({"t": "card", "kind": "schedule", "schedule": AS.public(s2)})
        turn.say(f"\n\nAlso set up **{s2['title']}**, every day at 09:00 UK time.")
    if s["kind"] == "lead_followups" or LF.days(turn.user_text) is not None:
        turn.say(" Each run drafts the next follow-up for every open lead that hasn't replied in that time into your approval queue. Nothing is sent until you approve it.")
    turn.emit({"t": "suggest", "items": ["Show my schedules", "Every Friday at 4pm give me 3 hook ideas", "My numbers summary"]})
    return {"tool": "schedule", "final": True}

def t_schedules(turn, sid, c, user):
    from . import agent_schedules as AS
    xs = AS.items(user["username"])
    turn.step(sid, label=f"{len(xs)} schedule{'s' if len(xs) != 1 else ''}", status="done")
    if not xs:
        turn.say("No schedules yet. Try \"Every Monday send me my numbers summary\" or \"Weekdays at 8am remind me to send my DMs\". They arrive here in the app, never by email.")
        return {"tool": "schedules", "final": True}
    turn.say(f"You have {len(xs)} schedule{'s' if len(xs) != 1 else ''}. Each shows its next run and the last few runs; pause, run now or delete from the card.")
    for s in xs[-8:]: turn.emit({"t": "card", "kind": "schedule", "schedule": AS.public(s)})
    return {"tool": "schedules", "final": True}

def numbers(user):
    import json as _j, time as _t
    from . import db
    since = _t.time() - 7 * 86400
    from . import threads as _th
    _th.init()
    # real work only: test/sweep chats (threads.test=1) and automated scheduled runs are left out
    REAL = " AND COALESCE(t.test,0)=0 AND COALESCE(t.title,'') NOT LIKE 'Scheduled:%'"
    rows = db.q("SELECT m.meta FROM messages m JOIN threads t ON t.id=m.thread_id WHERE t.username=? AND t.source=? AND m.role='assistant' AND m.created>=?" + REAL, (user["username"], agent.SOURCE, since))
    built = creatives = answered = 0
    for r in rows:
        try: m = _j.loads(r["meta"] or "{}")
        except Exception: continue
        built += len(m.get("deliverables") or [])
        evs = m.get("events") or []
        creatives += sum(1 for e in evs if e.get("t") == "card" and e.get("kind") in ("creative", "cut_plan"))
        answered += 1 if any(e.get("t") == "card" and e.get("kind") == "sources" for e in evs) else 0
    chats = (db.q("SELECT COUNT(*) n FROM threads t WHERE t.username=? AND t.source=? AND t.updated>=?" + REAL, (user["username"], agent.SOURCE, since), one=True) or {"n": 0})["n"]
    try: auto = (db.q("SELECT COUNT(*) n FROM threads t WHERE t.username=? AND t.source=? AND t.updated>=? AND (COALESCE(t.test,0)=1 OR COALESCE(t.title,'') LIKE 'Scheduled:%')", (user["username"], agent.SOURCE, since), one=True) or {"n": 0})["n"]
    except Exception: auto = 0
    try: pending = (db.q("SELECT COUNT(*) n FROM queue WHERE status='pending'", one=True) or {"n": 0})["n"]
    except Exception: pending = 0
    plan = SP.get(user["username"]); wk = SP.current_week(plan) if plan else None
    w = next((x for x in plan["weeks"] if x["week"] == wk), None) if plan else None
    return {"demo": bool(db.is_demo_db()), "excluded": auto, "chats": chats, "built": built, "creatives": creatives, "answered": answered, "pending": pending, "week": wk, "kpi": w, "constraint": plan["constraint"]["label"] if plan else None}

def t_numbers_summary(turn, sid, c, user):
    n = numbers(user)
    turn.step(sid, label="Pulled this week's numbers", status="done", detail="Last 7 days in this workspace" + (" (DEMO data)" if n["demo"] else "") + (f", {n['excluded']} test or scheduled chat{'s' if n['excluded'] != 1 else ''} left out" if n["excluded"] else ""))
    tiles = [{"label": "Built", "value": n["built"], "hint": "documents"}, {"label": "Creatives", "value": n["creatives"], "hint": "ad cuts and renders"},
             {"label": "Answers", "value": n["answered"], "hint": "from your programme material"}, {"label": "Waiting for you", "value": n["pending"], "hint": "in the approval queue"}]
    kp = n["kpi"]
    if kp:
        fmt = (lambda v: f"£{v:,.0f}") if kp["unit"] == "£" else (lambda v: f"{v:g}%") if kp["unit"] == "%" else (lambda v: f"{v:g}")
        tiles.insert(0, {"label": f"Week {n['week']} · {kp['kpi']}", "value": fmt(kp["actual"]) if kp.get("actual") is not None else "not logged", "hint": f"target {fmt(kp['target'])}"})
    lines = [("DEMO data, fictional workspace. " if n["demo"] else "") + f"Last 7 days: {n['built']} thing{'s' if n['built'] != 1 else ''} built, {n['creatives']} creative{'s' if n['creatives'] != 1 else ''}, {n['answered']} sourced answer{'s' if n['answered'] != 1 else ''}, across {n['chats']} chat{'s' if n['chats'] != 1 else ''}." + (f" That's your real work only; {n['excluded']} test or scheduled chat{'s are' if n['excluded'] != 1 else ' is'} left out." if n["excluded"] else "")]
    if kp: lines.append(f"Scaling plan week {n['week']} of 12: {kp['focus'].lower()}. " + (f"You logged {kp['actual']:g} against a target of {kp['target']:g}." if kp.get("actual") is not None else "This week's actual isn't logged yet; add it on the plan card."))
    else: lines.append("No scaling plan yet, so there's no weekly target to track. Say \"build my 90-day scaling plan\" and this summary starts tracking it.")
    if n["pending"]: lines.append(f"{n['pending']} draft{'s are' if n['pending'] != 1 else ' is'} waiting in your approval queue. Nothing goes out until you approve it.")
    try:   # K-8: one line per connected integration (payments, list size, deals), read only
        from . import agent_integrations as _ai
        tools = [x["line"] for x in _ai.weekly_lines(user)]
    except Exception: tools = []
    turn.say(" ".join(lines) + ("\n\nYour connected tools:\n" + "\n".join(f"- {x}" for x in tools) if tools else ""))
    turn.emit({"t": "card", "kind": "numbers", "tiles": tiles, "constraint": n["constraint"], "demo": n["demo"], "excluded": n["excluded"]})
    turn.emit({"t": "suggest", "items": (["Show my 90-day scaling plan"] if kp else ["Build my 90-day scaling plan"]) + ["Every Monday send me my numbers summary"]})
    return {"tool": "numbers_summary", "final": True}

# ---------------- speed: short questions skip the planner and stream a grounded answer ----------------
QWORD = re.compile(r"^\s*(?:what|what's|whats|how|how's|why|when|where|which|who|should|is|are|do|does|can|could|would|will|any tips|tips? (?:on|for)|best way)\b", re.I)
NOT_QUICK = re.compile(r"\b(?:build|write|make|create|draft|generate|design|render|review|critique|score|roleplay|role-play|find (?:me )?(?:leads|prospects)|"
                       r"latest|news|this week|today|search the web|google|look up|competitor|remember|forget|schedule|every (?:day|week|monday|tuesday|wednesday|thursday|friday|morning)|"
                       r"assistant|bottleneck|send|email (?:it|them)|launch)\b", re.I)
DEICTIC = re.compile(r"\b(?:it|this|that|these|those|above|the (?:script|deck|ad|ads|webinar|vsl|offer|email|draft|card|hook|headline))\b", re.I)

def quick_question(t, tid=None):
    t = (t or "").strip()
    try:   # t988u fresh 300: "hiya what makes a good vsl for me" missed the question check on its greeting and went to a build
        if "\n" not in t: t = (agent.route_norm(t) or t).strip()
    except Exception: pass
    if not t or len(t.split()) > 24 or len(t) > 220 or agent.URL.search(t) or "\n" in t: return False
    if not (QWORD.search(t) or t.endswith("?")) or NOT_QUICK.search(t): return False
    if len(re.findall(r"\d+", t)) >= 3 or agent.creative_intent(t) or agent.LAUNCH_INTENT.search(t) or agent.LEADS_INTENT.search(t): return False
    if tid and DEICTIC.search(t):
        try:
            if agent._latest_deliverable(tid): return False   # "what does this hook mean?" needs the thread's work: full planner
        except Exception: pass
    return True

_CACHE, _CL, CACHE_TTL, CACHE_MAX = OrderedDict(), threading.Lock(), 3600, 256
def _norm(q): return re.sub(r"\s+", " ", re.sub(r"[^\w\s%£']", " ", q.lower())).strip()
def programme_retrieve(q):
    """ui-search-fixes (2 Dec live check): a programme member's quick answer is grounded in the programme's licensed training.
    Before this, retrieve() searched only the member's own workspace index, which is empty for a new member, so every course question
    ("what is the first step to land a client?") was judged not covered here and again in the coach, and the training was only reached
    through the coach's last-resort writer. Evidence = member_method.notes_meta() (licensed sources only, names scrubbed); coverage =
    the same BM25 gate the owner path uses, measured over licensed hits only. Returns None when this is not a programme member."""
    from . import member_method, index, library_licences as _LL
    from .agents import coach
    if not member_method.cites_on() or not member_method.is_business(q): return None
    nm = member_method.notes_meta(q)
    try:
        roots = _LL.roots()
        bm = [h for h in index.course_index().search(member_method.retrieval_query(q), k=12) if _LL.allowed(getattr(h["chunk"], "path", ""), roots)][:3]
    except Exception:
        traceback.print_exc(); bm = []
    top = max([x["score"] for x in bm] or [0]); cov = max([x.get("coverage", 1) for x in bm] or [0])
    ev = [{"ref": f"S{i}", "title": member_method.neutral_title(n.get("title")) or "Programme lesson", "quote": n["text"], "kind": n.get("kind"),
           "method": "MBang's programme", "_note": n} for i, n in enumerate(nm, 1)]
    return {"ev": ev, "covered": bool(ev) and top >= coach.WEAK_SCORE * 0.6 and cov >= 0.34, "programme": True}

def retrieve(q):
    """Hybrid recall (no LLM decompose/rerank) + a coverage signal, cached per tenant + normalised question for an hour."""
    from . import tenancy, retrieval, tools, index
    from .agents import coach
    ten = (tenancy.current() or {}).get("id", "owner") if tenancy.is_client() else "owner"
    key = (ten, _norm(q))
    with _CL:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < CACHE_TTL: _CACHE.move_to_end(key); return hit[1], True
    pr = programme_retrieve(q) if tenancy.is_client() else None
    if pr is not None and pr["covered"]:
        with _CL:
            _CACHE[key] = (time.time(), pr)
            while len(_CACHE) > CACHE_MAX: _CACHE.popitem(last=False)
        return pr, False
    pool = retrieval.recall(q, [q])
    from . import guardrails
    res, _ex = guardrails.screen_results(pool[:8])
    ev = [e for e in tools.evidence_from(res[:6], query=[q]) if e.get("quality") != "garbled"][:5]
    bm = index.get_index().search(q, k=3)
    top = max([x["score"] for x in bm] or [0]); cov = max([x.get("coverage", 1) for x in bm] or [0])
    ok = bool(ev) and top >= coach.WEAK_SCORE * 0.6 and cov >= 0.34
    out = {"ev": ev, "covered": ok}
    with _CL:
        _CACHE[key] = (time.time(), out)
        while len(_CACHE) > CACHE_MAX: _CACHE.popitem(last=False)
    return out, False

QUICK_SYS = ("Speak to the operator as 'you'; when a source talks about a prospect as 'him/her', say 'the prospect'. \nAnswer the user's short question in the chat, ONLY from the numbered SOURCES. "
             "The member never sees source tags: do not write [S#], lesson names, module numbers or SOP titles. Keep every distinct point in plain words. "
             "A quick how-to is 3-6 short lines. A diagnosis, a bottleneck or a strategy can run to 220 words: the number, the one leak, the fix, the test. "
             "Copy numbers exactly as the source states them and treat them as the speaker's claims. "
             "If the sources only partly answer it, say which part you can't see in one sentence. Never speak as the course owner, never claim results, never invent examples, "
             "Never invent a deadline, enrolment window, cohort, day count, discount or date for their offer: if a deadline helps, say to set a real one they will keep. "
             "No headings. One natural opener is fine (Listen. / Look. / Here's the thing.) and one short closer. Don't repeat either. Never open with Certainly, I'd be happy to help, or Here's a comprehensive breakdown. "
             "Answer the exact question that was asked before anything else: asked what to charge, the first line is a concrete price or range with the working behind it; asked which one, the first line names one. Never open on a different problem of theirs. "
             "If they ask what to say (an objection, a reply, a DM), give one suggested line to say, introduced with 'Say something like:' (it's your suggestion, not a quote). "
             "End with one short line starting 'Your move today:' naming one concrete action. "
             "If SAVED BUSINESS INFO is given and it bears on the question, use it to make the answer specific to them and flag it once as 'from your saved business info'.")

PROG_QUICK = ("\nThe SOURCES are lessons from the member's own training programme. Explain the method in your own words as plain practical steps: "
              "never quote a sentence, never name any person, brand or platform owner, never write 'the course says', 'the programme teaches' or 'the lesson'. "
              "If the member asks for a set length (\"in two sentences\"), keep to it, then the 'Your move today:' line.")

def t_quick_answer(turn, sid, c, user):
    from . import llm, config, tools, guardrails, voice_style
    q = agent.scrub(turn.user_text)[:20000]
    from . import tenancy as _ten
    turn.step(sid, label="Searching your knowledge" if _ten.is_client() else "Searching the lessons", tool="quick_answer", status="running")
    from . import advice_math as _AM
    from .agents import coach as _co
    if _ten.is_client() and (_AM.topic(q) or (_co.CLAIM_Q.search(q) and _co.RISKY_CLAIM.search(q))):   # fix4 hunt 4: claim checks too, so they open on the verdict   # fix4: money/metric questions get the worked figures (coach path), not a quick free-hand answer
        turn.step(sid, label="Working out your numbers", status="running")
        return agent.t_coach(turn, sid, {"question": q}, user)
    try: r, cached = retrieve(q)
    except Exception:
        traceback.print_exc(); r, cached = {"ev": [], "covered": False}, False
    ev = r["ev"]
    if not r["covered"] or not llm.available():   # thin material or no AI: the full coach pipeline gives the honest not-covered / extractive answer
        turn.step(sid, label="Thinking it through" if _ten.is_client() else "Checking the programme's lessons more deeply", status="running")
        return agent.t_coach(turn, sid, {"question": q}, user)
    prog = bool(r.get("programme"))
    turn.step(sid, label=("Found what's relevant" if _ten.is_client() else f"Found {len(ev)} {'lessons' if prog else 'passages'}") + (" (cached)" if cached else ""), status="done",
              detail="Writing your answer")   # live-fixes-4: a member's step never counts or names lessons
    from . import turn_evidence, member_context
    n_course = len(ev) if prog else 0
    if prog and _ten.is_client() and not member_context.FOR_CLIENT.get():
        try:
            from . import index
            matches = [h for h in index.get_index().search(q, k=4) if h.get("coverage", 0) >= 0.34]
            matches, _ = guardrails.screen_results(matches)
            extra = [item for item in tools.evidence_from(matches, query=[q]) if item.get("quality") != "garbled"]
            if extra:
                # The full coach handles conflicts, licensing and attribution across both pools.
                return agent.t_coach(turn, sid, {"question": q}, user)
        except Exception: turn_evidence.record("member_docs", "fail")
    turn_evidence.retrieval(n_course, len(ev)-n_course, "ok")
    src = "\n\n".join(f"[{e['ref']}] {e['title']}\n{(e.get('quote') or '')[:4096]}" for e in ev)
    start = len(turn.text)
    mem = agent_memory.block(user["username"], q)
    cited = set()
    from . import member_method as _mmf
    _nsent = _mmf.sentence_ask(q); _said = [0]
    def _fit_seg(x):   # live-fixes-2 (#1): "in two sentences" = two sentences, the 'Your move today' line included
        if not x.strip(): return x
        left = _nsent - _said[0]
        if left <= 0: return ""
        lead = " " if _said[0] else ""
        out = _mmf.fit_sentences(x, left)
        _said[0] += len(_mmf._split_sents(out))
        return lead + out.strip()
    def _post(x):   # runs on each segment BEFORE it is shown, so nothing already on screen is ever rewritten
        x, _red = guardrails.redact_deceptive(x)
        x = voice_style.depersonalise(x)
        try:
            x, _used, _bad = tools.verify_citations(x, ev); cited.update(_used or [])
        except Exception: cited.update(e["ref"] for e in ev)
        if prog: x = _co.deattribute(x)   # a programme member's answer never says "the course teaches" or names a person
        x = agent._no_invented_deadline(x, q)   # fix7: no made-up day-count window or past close date here either
        return _fit_seg(x) if _nsent else x
    got = turn.stream(tools.persona() + (_co.GROUNDING if _ten.is_client() else "") + QUICK_SYS + (PROG_QUICK if prog else "") + "\nAnswer the current question directly, in the requested format. Do not turn advice into a script or repeat a previous task.", f"QUESTION: {q}\n\n" + (mem + "\n\n" if mem else "") + f"SOURCES:\n{src}", "", max_tokens=340, model=config.FAST_MODEL, post=_post)
    if not (got or "").strip():
        turn.text = turn.text[:start]
        return agent.t_coach(turn, sid, {"question": q}, user)
    if ev and not any(f"[{e['ref']}]" in got for e in ev) and not agent._member_facing(user):   # model skipped inline markers (a member never sees markers: live-fixes-4)
        # round on 53d72055, C-11: 1 coach answer in 20 had citations and no inline [S#], only a "Sources: [S1] [S2]" line under it.
        # Each sentence a cited passage supports now gets that passage's marker inline (coach.mark_claims: word overlap, no AI, a
        # marker is never invented). Only when no sentence is supported does the line under the answer name the passages it was given.
        marked = got
        try: marked = _co.mark_claims(got, ev)
        except Exception: traceback.print_exc()
        if marked != got and any(f"[{e['ref']}]" in marked for e in ev) and turn.text[start:].strip() == got.strip():
            turn.text = turn.text[:start] + marked; got = marked
            cited.update(e["ref"] for e in ev if f"[{e['ref']}]" in marked)
        else:
            turn.say("Sources: " + " ".join(f"[{e['ref']}]" for e in ev[:2]), pace=False)
    used = cited or {e["ref"] for e in ev}
    if prog:   # programme member: lesson names only (neutral titles), never the passage, a path or a person
        from . import member_method as _mmx
        nm = [e["_note"] for e in ev]
        cites = _mmx.public_cites(nm, sorted(used, key=lambda x: int(x[1:]) if x[1:].isdigit() else 99), turn.text[start:])[:6]
        # live-fixes-4: no "_From your playbook: <lesson>_" line for a member (the sources are logged for the owner by public_cites)
    else:
        cites = [{k: e.get(k) for k in ("ref", "title", "file", "lines", "quote", "method", "kind")} for e in ev if e["ref"] in used][:6]
    agent.append_build_offer(turn, q)   # capmap: "how do I set up X?" ends with an offer to build X now
    if cites: turn.emit({"t": "card", "kind": "sources", "items": [{**x, "title": agent.safe(x.get("title") or ""), "quote": agent.safe((x.get("quote") or "")[:400])} for x in cites], "covered": "yes"})
    if mem and "saved business info" in (got or "").lower():   # P0-6: was the undefined name ans (NameError after the answer streamed)
        turn.emit({"t": "card", "kind": "memory", "title": "Used from your saved business info", "items": [r["fact"] for r in agent_memory.relevant(user["username"], q)]})
    return {"tool": "quick_answer", "answered": True, "sources": len(cites), "final": True}

def _cites(query, k=3):
    try:
        if agent.client():
            from . import chain
            return [{"ref": f"S{i + 1}", "title": agent.safe(h["title"]), "lines": h["lines"], "quote": agent.safe(h["snippet"]), "kind": "lesson", "method": h.get("method")}
                    for i, h in enumerate(chain.kb_search(query, k=k))]
        from . import tools
        out = []
        for i, r in enumerate(tools.search([query], k=k, per_doc=1)):
            c = r["chunk"]
            out.append({"ref": f"S{i + 1}", "title": agent.safe(getattr(c, "title", "") or "Lesson"), "file": getattr(c, "doc_id", ""),
                        "lines": f"L{getattr(c, 'line_start', '')}-L{getattr(c, 'line_end', '')}", "quote": agent.safe(c.text[:260]), "kind": getattr(c, "kind", "lesson"),
                        "method": getattr(c, "method_label", "")})
        return out
    except Exception:
        traceback.print_exc(); return []

def t_scaling_plan(turn, sid, c, user):
    try: prof = member_context.profile(user["username"])
    except Exception: prof = {}
    turn.step(sid, label="Reading your numbers", status="running")
    prev = SP.get(user["username"])
    said = SP.parse(turn.user_text)
    if prev and not said and not re.search(r"\b(?:new|redo|rebuild|again|update|fresh)\b", turn.user_text, re.I):
        wk = SP.current_week(prev)
        turn.step(sid, label=f"Your plan: week {wk} of 12", status="done")
        w = next((x for x in prev["weeks"] if x["week"] == wk), prev["weeks"][0])
        turn.say(f"You're in week {wk} of 12. The constraint is still **{prev['constraint']['label'].lower()}**. This week: {w['focus'].lower()}, "
                 f"target {w['target']:g}{'%' if w['unit'] == '%' else ''} {w['kpi'].lower()}. Log the actual on the card when you have it, or send me new numbers to redo the maths.")
        turn.emit({"t": "card", "kind": "scaling_plan", "plan": prev})
        return {"tool": "scaling_plan", "constraint": prev["constraint"]["key"], "final": True}
    base = {k: v for k, v in ((prev or {}).get("inputs") or {}).items() if v}
    carry = {k: v for k, v in (c.get("carry") or {}).items() if v}   # t980u: numbers already given in the form conversation
    if c.get("answered"):   # a typed reply to the numbers form: read the numbers from it (a bare amount fills the one field still missing)
        try:
            from . import agent as _ag
            said = {**said, **_ag._plan_numbers(turn.user_text, carry, c.get("miss"))}
        except Exception: traceback.print_exc()
    from . import memory_facts
    target = memory_facts.find(user["username"], turn.user_text)
    facts = agent_memory.context(user["username"], 1200, subject=target[0] if target else None)
    nums = {**({} if target else base), **SP.parse(facts, {} if target else prof), **carry, **said}
    if said.get("sales") and nums.get("price") and not said.get("revenue"):   # "12 clients a month" + the price on file
        nums["revenue"] = said["sales"] * nums["price"]
        if not said.get("goal"): nums["goal"] = nums["revenue"] * 2; nums["goal_assumed"] = True
    miss = SP.missing(nums)
    if miss:
        turn.step(sid, label="Need a few numbers first", status="done", detail=f"{len(miss)} to fill")
        _got = ", ".join(f"{lab.lower().split(' (')[0]} {'£' if u == '£' else ''}{nums[k]:,.0f}{'%' if u == '%' else ''}" for k, lab, u, _r in SP.FIELDS if nums.get(k) and k in (said or {}))
        _need = ", ".join(lab.lower().split(" (")[0] for k, lab, u, _r in SP.FIELDS if k in miss)
        turn.say((f"Got it: {nums['sales']:g} clients a month. I just need your offer price to turn that into revenue. " if nums.get("sales") and "price" in miss else
                  (f"Got it: {_got}. Still missing: {_need}. " if c.get("answered") and _got else ""))
                 + "Let's build your 90-day scaling plan. I need a few numbers first: fill in what you know below (rough is fine) and I'll do the maths, "
                 "find the one constraint and lay out the 12 weeks.")
        try:   # t980u: remember the open form for this thread, so a typed sentence is taken as its answer (not routed as a new goal)
            from . import agent as _ag
            if turn.tid: _ag._ask_set(turn.tid, {"field": "_plan", "skill": "scaling_plan", "tool": "scaling_plan", "request": (turn.user_text or "")[:400],
                                                 "at": time.time(), "client_id": None, "nums": {k: v for k, v in nums.items() if isinstance(v, (int, float)) and v}, "miss": miss})
        except Exception: traceback.print_exc()
        turn.emit({"t": "card", "kind": "scaling_form", "fields": [{"key": k, "label": l, "unit": u, "required": r, "value": nums.get(k)} for k, l, u, r in SP.FIELDS]})
        return {"tool": "scaling_plan", "needs": miss, "final": True}
    pl = SP.compute(nums)
    turn.step(sid, label=f"Constraint found: {pl['constraint']['label'].lower()}", status="running")
    cites = _cites(pl["constraint"]["query"])
    pl = SP.create(user["username"], nums, cites)
    turn.step(sid, label="Your 90-day plan is ready", status="done", detail=f"{len(cites)} sources from the method")
    con = pl["constraint"]; gap = pl["gap"]
    turn.say(f"Here's the maths. You're at about {pl['sales_now']:g} sales a month; the goal needs about {pl['sales_needed']:g}"
             + (f", a gap of £{gap:,.0f} a month." if gap > 0 else ", so you're already there: the plan protects it.")
             + f" The one constraint is **{con['label'].lower()}**: moving it from {con['from']:g}{con['unit'] if con['unit'] == '%' else ''} to {con['to']:g}{con['unit'] if con['unit'] == '%' else ''} "
             f"is worth about £{con['uplift']:,.0f} a month on today's numbers, more than any other lever. Weeks 1-2 measure, weeks 3-8 fix that, weeks 9-12 work the next lever."
             f"\n\nThe mistake to avoid: {pl['mistake']}\n\nEvery target below is editable, and you can log each week's actual number on the card. These are planning targets, not promises.")
    turn.emit({"t": "card", "kind": "scaling_plan", "plan": pl})
    if cites: turn.emit({"t": "card", "kind": "sources", "items": cites, "covered": True})
    turn.emit({"t": "suggest", "items": ["Build the fix for my " + con["label"].lower(), "Every Monday send me my numbers summary", "Make me ads"]})
    return {"tool": "scaling_plan", "constraint": con["key"], "final": True}

# ---------------- one-sentence assistants ----------------
def t_assistant_create(turn, sid, c, user):
    from . import agent_assistants as AA, db
    p = AA.parse(turn.user_text, AA.items(user["username"]))
    a = AA.create(user["username"], p)
    try: db.x("UPDATE threads SET title=? WHERE id=?", (f"New assistant: {a['name']}"[:80], turn.tid))
    except Exception: pass
    turn.step(sid, label=f"Made your assistant: {a['name']}", status="done", detail=a["job"][:120])
    extra = []
    if p["persona_refused"]: extra.append("I left out the part about being a real person: it's an AI and always says so if asked.")
    if p["outward"]: extra.append("It drafts the messages; anything going out waits in your approval queue for you to send.")
    if p["integrations"]: extra.append(f"Connecting {', '.join(x.title() for x in p['integrations'])} needs a key set up in Settings first; until then it works right here in the app.")
    turn.say(f"Done. Meet **{a['name']}**: it {AA.you(a['job'])}. Start any message with **@{a['name']}** and it takes the job, using your business profile and your programme material. "
             "The chat stays with it after that. " + " ".join(extra))
    turn.emit({"t": "card", "kind": "assistant", "assistant": AA.public(a)})
    turn.emit({"t": "suggest", "items": [f"@{a['name']} {a['starters'][0]}".strip(), "Show my assistants", f"Every weekday at 8am @{a['name']} {a['starters'][0]}".strip()]})
    return {"tool": "assistant_create", "final": True}

def t_assistants(turn, sid, c, user):
    from . import agent_assistants as AA
    xs = AA.items(user["username"])
    turn.step(sid, label="Your assistants", status="done", detail=f"{len(xs)} made")
    if not xs:
        turn.say("You haven't made one yet. Say it in one sentence, like “Make me an assistant that writes my reel hooks, short and punchy”.")
        turn.emit({"t": "suggest", "items": ["Make me an assistant that writes my reel hooks, short and punchy", "Make me an assistant that coaches my setters on objections"]})
    else:
        turn.say(f"You've got {len(xs)}. Start a message with @ and its name to use one.")
        for a in xs[-6:]: turn.emit({"t": "card", "kind": "assistant", "assistant": AA.public(a)})
    return {"tool": "assistants", "final": True}

def register():
    agent.TOOLS["assistant_create"] = t_assistant_create; agent.LABELS["assistant_create"] = "Making your assistant"
    agent.TOOLS["assistants"] = t_assistants; agent.LABELS["assistants"] = "Your assistants"
    agent.TOOLS["schedule"] = t_schedule; agent.LABELS["schedule"] = "Setting up the schedule"
    agent.TOOLS["schedules"] = t_schedules; agent.LABELS["schedules"] = "Your schedules"
    agent.TOOLS["numbers_summary"] = t_numbers_summary; agent.LABELS["numbers_summary"] = "Numbers summary"
    agent.TOOLS["quick_answer"] = t_quick_answer; agent.LABELS["quick_answer"] = "Quick answer"
    agent.TOOLS["accountability"] = t_accountability; agent.LABELS["accountability"] = "Your commitments"
    from . import funnel_math as _fm
    agent.TOOLS["funnel_math"] = _fm.t_funnel_math; agent.LABELS["funnel_math"] = "Working out your numbers"
    agent.TOOLS["scaling_plan"] = t_scaling_plan; agent.LABELS["scaling_plan"] = "Scaling plan"

if "scaling_plan" not in agent.TOOLS: register()
