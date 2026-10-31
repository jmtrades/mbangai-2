"""Agent extensions (31 Oct): the 90-day scaling plan, chat-made schedules and one-sentence assistants, plus their fast routing.
Registered into agent.TOOLS at import time (bottom of agent.py). Nothing here sends anything anywhere."""
import re, traceback
from . import agent, agent_memory, scaling_plan as SP

SCALING = re.compile(r"\b(?:90|ninety)[- ]?day (?:scaling |growth )?plan\b|\bscaling plan\b|\bplan (?:to|for) scal|\bhow do i scale\b|\bscale (?:my|the) (?:business|offer|coaching)\b|^my scaling numbers\b|\bgrowth plan\b", re.I)

def fast_plan(text, tid, user):
    t = text or ""
    if "[Attached " in t: return None
    if SCALING.search(t): return {"action": "tools", "say": "", "calls": [{"tool": "scaling_plan"}]}, "fast"
    return None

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
    agent.TOOLS["scaling_plan"] = t_scaling_plan; agent.LABELS["scaling_plan"] = "Scaling plan"
