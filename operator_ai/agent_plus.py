"""Agent extensions (31 Oct): the 90-day scaling plan, chat-made schedules and one-sentence assistants, plus their fast routing.
Registered into agent.TOOLS at import time (bottom of agent.py). Nothing here sends anything anywhere."""
import re, time, threading, traceback
from collections import OrderedDict
from . import agent, agent_memory, scaling_plan as SP

SCALING = re.compile(r"\b(?:90|ninety)[- ]?day (?:scaling |growth )?plan\b|\bscaling plan\b|\bplan (?:to|for) scal|\bhow do i scale\b|\bscale (?:my|the) (?:business|offer|coaching)\b|^my scaling numbers\b|\bgrowth plan\b", re.I)

def fast_plan(text, tid, user):
    t = text or ""
    if "[Attached " in t: return None
    if SCALING.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "scaling_plan"}]}, "fast"
    if quick_question(t, tid): return {"action": "tools", "say": "", "calls": [{"tool": "quick_answer"}]}, "quick"
    return None

# ---------------- speed: short questions skip the planner and stream a grounded answer ----------------
QWORD = re.compile(r"^\s*(?:what|what's|whats|how|how's|why|when|where|which|who|should|is|are|do|does|can|could|would|will|any tips|tips? (?:on|for)|best way)\b", re.I)
NOT_QUICK = re.compile(r"\b(?:build|write|make|create|draft|generate|design|render|review|critique|score|roleplay|role-play|find (?:me )?(?:leads|prospects)|"
                       r"latest|news|this week|today|search the web|google|look up|competitor|remember|forget|schedule|every (?:day|week|monday|tuesday|wednesday|thursday|friday|morning)|"
                       r"assistant|bottleneck|send|email (?:it|them)|launch)\b", re.I)
DEICTIC = re.compile(r"\b(?:it|this|that|these|those|above|the (?:script|deck|ad|ads|webinar|vsl|offer|email|draft|card|hook|headline))\b", re.I)

def quick_question(t, tid=None):
    t = (t or "").strip()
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
def retrieve(q):
    """Hybrid recall (no LLM decompose/rerank) + a coverage signal, cached per tenant + normalised question for an hour."""
    from . import tenancy, retrieval, tools, index
    from .agents import coach
    ten = (tenancy.current() or {}).get("id", "owner") if tenancy.is_client() else "owner"
    key = (ten, _norm(q))
    with _CL:
        hit = _CACHE.get(key)
        if hit and time.time() - hit[0] < CACHE_TTL: _CACHE.move_to_end(key); return hit[1], True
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

QUICK_SYS = ("\nAnswer the user's short question in the chat, ONLY from the numbered SOURCES. After each claim put the source ref in square brackets, e.g. [S2]. "
             "3-6 short lines or a tight list, under 120 words, practical, plain words. Copy numbers exactly as the source states them and treat them as the speaker's claims. "
             "If the sources only partly answer it, say which part they don't cover in one sentence. Never speak as the course owner, never claim results, never invent examples, "
             "no headings, no sign-off, don't open with a filler word (Listen, Look, So). End with one short line starting 'Next:' naming one concrete action.")

def t_quick_answer(turn, sid, c, user):
    from . import llm, config, tools, guardrails, voice_style
    q = agent.scrub(turn.user_text)[:600]
    turn.step(sid, label="Searching the lessons", tool="quick_answer", status="running")
    try: r, cached = retrieve(q)
    except Exception:
        traceback.print_exc(); r, cached = {"ev": [], "covered": False}, False
    ev = r["ev"]
    if not r["covered"] or not llm.available():   # thin material or no AI: the full coach pipeline gives the honest not-covered / extractive answer
        turn.step(sid, label="Checking the programme's lessons more deeply", status="running")
        return agent.t_coach(turn, sid, {"question": q}, user)
    turn.step(sid, label=f"Found {len(ev)} passages" + (" (cached)" if cached else ""), status="done", detail="Answering from the lessons")
    src = "\n\n".join(f"[{e['ref']}] {e['title']}\n{(e.get('quote') or '')[:700]}" for e in ev)
    start = len(turn.text)
    got = turn.stream(tools.persona() + QUICK_SYS, f"QUESTION: {q}\n\nSOURCES:\n{src}", "", max_tokens=320, model=config.FAST_MODEL)
    if not (got or "").strip():
        turn.text = turn.text[:start]
        return agent.t_coach(turn, sid, {"question": q}, user)
    ans, _red = guardrails.redact_deceptive(got)
    ans = voice_style.depersonalise(ans)
    try: ans, used, _bad = tools.verify_citations(ans, ev)
    except Exception: used = [e["ref"] for e in ev]
    ans = agent.safe(ans).strip()
    if ans != got.strip():
        turn.text = turn.text[:start] + ans
        turn.emit({"t": "final_text", "text": turn.text})
    used = set(used or []) or {e["ref"] for e in ev}
    cites = [{k: e.get(k) for k in ("ref", "title", "file", "lines", "quote", "method", "kind")} for e in ev if e["ref"] in used][:6]
    if cites: turn.emit({"t": "card", "kind": "sources", "items": [{**x, "title": agent.safe(x.get("title") or ""), "quote": agent.safe((x.get("quote") or "")[:400])} for x in cites], "covered": "yes"})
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
    from . import workers
    try: prof = workers.get_profile(user["username"])["data"]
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
    nums = {**base, **SP.parse(agent_memory.context(user["username"], 1200), prof), **said}
    miss = SP.missing(nums)
    if miss:
        turn.step(sid, label="Need a few numbers first", status="done", detail=f"{len(miss)} to fill")
        turn.say("Let's build your 90-day scaling plan. I need a few numbers first: fill in what you know below (rough is fine) and I'll do the maths, "
                 "find the one constraint and lay out the 12 weeks.")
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

def register():
    agent.TOOLS["quick_answer"] = t_quick_answer; agent.LABELS["quick_answer"] = "Answering from the lessons"
    agent.TOOLS["scaling_plan"] = t_scaling_plan; agent.LABELS["scaling_plan"] = "Scaling plan"

if "scaling_plan" not in agent.TOOLS: register()
