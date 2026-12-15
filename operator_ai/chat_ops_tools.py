"""Chat tools for the ops modules: read-only views and drafts the member chat (agent.py) can run. Same rules as the routes: the
caller's own data (or the workspace's, for owner/coach tools), and every outward item is an approval-queue draft.

register()  adds the tools to agent.TOOLS / agent.LABELS (called from api_ops at import; agent._register_plus can call it too).
route()     deterministic routing for explicit asks ("show my practice plan", "thinking time questions", ...). agent.plan() must call it;
            agent.py is owned by another stream, so that one-line hook is in docs/API_OPS_CONTRACT.md ("Chat tool registration patch").
doc()       the tool lines to append to agent.tool_doc() for the AI planner (same patch).
Every tool has the agent signature f(turn, sid, call_args, user) and returns {"tool": name, ...}."""
from __future__ import annotations
from . import plurals as _pl
import re
from . import ops_features as F, ops_store as S

OWNER_ONLY = {"ops_rev_share", "ops_experiments", "ops_team_plan"}
LEAD = {"ops_retention"}

def _deny(turn, sid, name, why):
    turn.step(sid, status="blocked", detail=why); turn.say(why)
    return {"tool": name, "final": True, "refused": True}

def _role_ok(name, user):
    r = (user or {}).get("role")
    if name in OWNER_ONLY: return r == "owner"
    if name in LEAD: return r in ("owner", "coach")
    return bool(r)

def _wrap(name, label, fn):
    def tool(turn, sid, c, user):
        if not _role_ok(name, user): return _deny(turn, sid, name, "That view is for the workspace owner; ask them, or open your own plan instead.")
        turn.step(sid, label=label, tool=name, status="running")
        try:
            md, card = fn(c or {}, user)
        except S.NotFound:
            md, card = None, None
            turn.step(sid, status="done", detail="nothing saved yet")
            turn.say(EMPTY.get(name, "Nothing saved yet."))
            return {"tool": name, "final": True, "empty": True}
        except (ValueError, PermissionError) as e:
            turn.step(sid, status="blocked", detail=str(e)[:160]); turn.say(f"I couldn't do that yet: {str(e)[:300]}")
            return {"tool": name, "final": True, "error": str(e)[:300]}
        turn.step(sid, status="done")
        turn.say(md)
        if card: turn.emit({"t": "card", "kind": "ops", "tool": name, **card})
        return {"tool": name, "final": True}
    return tool

EMPTY = {"ops_practice_plan": "You don't have a practice plan yet. It's optional: say \"start a practice plan\" and tell me the one skill you want to practise.",
         "ops_positioning": "No positioning draft yet. Say \"draft my positioning\" and I'll build it from your profile, with unknowns listed.",
         "ops_rev_share": "No rev-share agreements yet.", "ops_experiments": "No experiments planned yet."}

# ------------------------------------------------------------------ tool bodies: (args, user) -> (markdown, card | None)
def _practice(c, u):
    v = F.pp_get(u); s = v["summary"]; plan = v["data"]
    skill = (plan.get("skill") or {}).get("label") or "not chosen yet"
    md = (f"Your practice plan is **{s['status']}** (optional; you can pause or stop it any time). Skill: {skill}. "
          f"Check-ins: {s['counts'].get('kept', 0)} kept, {s['counts'].get('not_kept', 0)} not kept, {s['counts'].get('unknown', 0)} unknown "
          f"(unknown is not a miss).")
    if plan.get("needs_clarification"): md += "\n\nBefore it starts: " + " ".join(plan["needs_clarification"][:2])
    return md, {"status": s["status"], "counts": s["counts"]}

def _thinking(c, u):
    out = F.tt_questions(u, {})
    qs = out["questions"] if isinstance(out["questions"], list) else (out["questions"] or {}).get("questions") or []
    lines = [f"{i}. {q.get('question') if isinstance(q, dict) else q}" for i, q in enumerate(qs[:7], 1)]
    md = "Thinking-time questions from your own constraints (paper and pen; your answers stay yours):\n\n" + ("\n".join(lines) or "Fill in your profile so the questions can come from your real constraints.")
    return md, {"questions": qs[:7]}

def _positioning(c, u):
    req = str(c.get("request") or "")
    if c.get("build") or re.search(r"\b(draft|build|write|make)\b", req, re.I):
        out = F.pos_cpo(u, {})
    else:
        out = F.pos_latest(u)["data"]
    off = out.get("offer") or {}
    hooks = [h.get("text") if isinstance(h, dict) else str(h) for h in (out.get("hooks") or [])][:3]
    md = "Positioning draft (your facts only; unknowns are listed, never filled in):\n\n" + "\n".join(f"- {h}" for h in hooks if h)
    unk = off.get("unknowns") or (out.get("cpo") or {}).get("unknowns") or []
    if unk: md += "\n\nStill unknown: " + "; ".join(str(x.get("ask") if isinstance(x, dict) else x) for x in unk[:4])
    return md, {"hooks": hooks}

def _creative(c, u):
    out = F.cb_brief(u, {"awareness": c.get("awareness") or "problem_aware"})
    return out["markdown"][:6000], {"id": out["id"]}

def _referrals(c, u):
    out = F.ref_summary(u); s = out["summary"]
    md = f"Your warm-introduction map: {_pl.n(len(out['contacts']), 'contact')}. " + (s.get("text") if isinstance(s, dict) and s.get("text") else "")
    if not out["contacts"]: md += "\nList a few people you already know (name, how you know them) and I'll map them; every intro stays a draft for you to send."
    return md, {"contacts": len(out["contacts"])}

def _content(c, u):
    cal = F.ce_calendar(u, {"days": int(c.get("days") or 14), "networks": c.get("networks") or ["instagram"], "queue": True})
    md = f"Content calendar drafted: {_pl.n(len(cal['items']), 'post draft')}, {len(cal['blocked'])} blocked (missing asset). {_pl.n(cal['queued'], 'draft')} {_pl.verb(cal['queued'], 'is', 'are')} in your approval queue; nothing is published.\n\n" + cal["markdown"][:5000]
    return md, {"calendar": cal["calendar"], "queued": cal["queued"]}

def _lead_magnets(c, u):
    lad = F.lm_ladder(u)
    steps = lad.get("steps") if isinstance(lad, dict) else lad
    lines = [f"- {s.get('tier')}: {s.get('title') or 'gap (create this)'} [{s.get('status')}]" for s in (steps or [])]
    return "Your lead-magnet ladder (only resources you registered; gaps are gaps):\n" + "\n".join(lines), {"steps": len(steps or [])}

def _sop(c, u):
    wf = str(c.get("workflow") or "")
    items = F.sop_list()
    if wf and wf in {i["workflow"] for i in items}:
        d = F.sop_get(wf)
        return f"**{d.get('title')}**: {d.get('purpose')}\n\n" + "\n".join(f"{i + 1}. {s.get('text') if isinstance(s, dict) else s}" for i, s in enumerate((d.get("steps") or [])[:12])), {"workflow": wf}
    return "Workflows with a source-checked SOP:\n" + "\n".join(f"- {i['workflow']}: {i['title']}" for i in items), {"workflows": len(items)}

def _refunds(c, u):
    from . import refund_triage as RT
    xs = RT.list_cases(u, "platform_member", True)
    if not xs: return "You have no open billing or refund requests.", {"open": 0}
    return "Your open requests:\n" + "\n".join(f"- {x['id']}: {x['category']} ({x['state']})" for x in xs[:10]), {"open": len(xs)}

def _rev_share(c, u):
    xs = F.rs_list(u)
    if not xs: raise S.NotFound("rev_share")
    lines = [f"- {x['data']['client']}: v{x['data']['versions'][-1]['version']} {x['status']} ({x['data']['versions'][-1]['percentage']}% / retainer {x['data']['versions'][-1]['retainer']})" for x in xs[:20]]
    return "Rev-share agreements (nothing is charged from here; invoices are drafts for your approval):\n" + "\n".join(lines), {"agreements": len(xs)}

def _experiments(c, u):
    xs = F.xp_list(u)
    if not xs: raise S.NotFound("experiments")
    return "Experiments:\n" + "\n".join(f"- {x['data']['id']}: {x['data']['factor']} ({x['status']}, {x['data']['causal_label']})" for x in xs[:20]), {"experiments": len(xs)}

def _team_plan(c, u):
    xs = F.team_capacity_history(u)
    if not xs: return "No capacity model saved yet. Send your numbers on the Team page (goal, price, rates, team hours) and I'll say whether the answer is hiring, enablement or demand.", None
    d = xs[0]["data"]["need"]
    return f"Latest capacity reading: **{d['finding']}**. {d['recommendation']}", {"finding": d["finding"]}

def _retention(c, u):
    cid = str(c.get("client_id") or "")
    if not cid: return "Which client? Give me the client id you recorded retention evidence under.", None
    p = F.ret_plan(u, cid); st = p["star"]
    return (f"Client {cid}: {st['stars']}/{st['of']} retention stars. At risk: {', '.join(st['at_risk']) or 'none'}; unknown: {', '.join(st['unknown']) or 'none'}. "
            "Touchpoint drafts go to your approval queue only when you ask."), {"stars": st["stars"]}

TOOLS = {
    "ops_practice_plan": ("Your practice plan", _practice),
    "ops_thinking_time": ("Thinking-time questions", _thinking),
    "ops_positioning": ("Positioning draft", _positioning),
    "ops_creative_brief": ("Creative brief", _creative),
    "ops_referrals": ("Warm introductions", _referrals),
    "ops_content_calendar": ("Content calendar", _content),
    "ops_lead_magnets": ("Lead-magnet ladder", _lead_magnets),
    "ops_sop": ("SOP ledger", _sop),
    "ops_refunds": ("Your requests", _refunds),
    "ops_rev_share": ("Rev-share agreements", _rev_share),
    "ops_experiments": ("Experiments", _experiments),
    "ops_team_plan": ("Team capacity", _team_plan),
    "ops_retention": ("Retention star", _retention),
}

def tools():
    return {k: _wrap(k, label, fn) for k, (label, fn) in TOOLS.items()}

def register():
    from . import agent
    if not hasattr(agent, "TOOLS"): return False   # agent mid-import: agent._register_plus calls register() later (patch in the contract doc)
    for k, f in tools().items():
        agent.TOOLS[k] = f; agent.LABELS[k] = TOOLS[k][0]
    return True

# ------------------------------------------------------------------ deterministic routes for explicit asks
ROUTES = [
    (re.compile(r"\b(?:show|open|see|check)\s+(?:me\s+)?my\s+practice\s+plan\b", re.I), "ops_practice_plan", {}),
    (re.compile(r"\bthinking[- ]time\s+questions?\b|\bquestions?\s+for\s+(?:my\s+)?thinking[- ]time\b", re.I), "ops_thinking_time", {}),
    (re.compile(r"\b(?:draft|build|write)\s+my\s+positioning\b", re.I), "ops_positioning", {"build": True}),
    (re.compile(r"\b(?:show|open)\s+my\s+positioning\b", re.I), "ops_positioning", {}),
    (re.compile(r"\bcreative\s+brief\b", re.I), "ops_creative_brief", {}),
    (re.compile(r"\b(?:warm\s+intro(?:duction)?s?|referral\s+map|cuban\s+link)\b", re.I), "ops_referrals", {}),
    (re.compile(r"\bcontent\s+calendar\b", re.I), "ops_content_calendar", {}),
    (re.compile(r"\blead[- ]magnet\s+ladder\b", re.I), "ops_lead_magnets", {}),
    (re.compile(r"\b(?:sop\s+ledger|which\s+sops?)\b", re.I), "ops_sop", {}),
    (re.compile(r"\bmy\s+(?:refund|billing)\s+requests?\b", re.I), "ops_refunds", {}),
    (re.compile(r"\brev[- ]share\s+(?:agreements?|statements?)\b", re.I), "ops_rev_share", {}),
    (re.compile(r"\b(?:my|our|the)\s+experiments\b", re.I), "ops_experiments", {}),
    (re.compile(r"\b(?:capacity\s+model|do\s+i\s+need\s+to\s+hire)\b", re.I), "ops_team_plan", {}),
]

def route(text, tid=None, user=None):
    """-> (plan, 'ops') for an explicit ask, else None. Never routes an owner-only view for another role."""
    t = (text or "").strip()
    if not t or len(t) > 400 or "[Attached " in t: return None
    for rx, name, args in ROUTES:
        if rx.search(t) and _role_ok(name, user):
            return {"action": "tools", "say": "", "calls": [{"tool": name, "request": t, **args}]}, "ops"
    return None

def doc(owner=False):
    lines = ["- ops_practice_plan: the member's own optional practice plan (status, check-ins). args: none",
             "- ops_thinking_time: thinking-time questions from the member's own constraints. args: none",
             "- ops_positioning: positioning/CPO draft from the profile (build=true to draft a new one). args: build",
             "- ops_creative_brief: ad/VSL creative brief from the member's own customer language. args: awareness",
             "- ops_referrals: warm-introduction map and terms (intros are approval drafts). args: none",
             "- ops_content_calendar: 14-day content calendar drafts (approval queue, never published). args: days, networks",
             "- ops_lead_magnets: the member's lead-magnet ladder (real registered assets only). args: none",
             "- ops_sop: source-checked SOP workflows; with workflow=<key> its steps. args: workflow",
             "- ops_refunds: the member's own open billing/refund requests. args: none",
             "- ops_retention: (owner/coach) retention star for one client. args: client_id"]
    if owner:
        lines += ["- ops_rev_share: rev-share agreements (owner; nothing charged). args: none",
                  "- ops_experiments: experiment plans and verdicts (owner). args: none",
                  "- ops_team_plan: latest capacity reading: hire, enablement or demand (owner). args: none"]
    return "\n".join(lines)
