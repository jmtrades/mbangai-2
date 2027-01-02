"""ux1: one short guided onboarding for every member (offer, audience, price, results, voice samples, brand, goals, assets, links).
Answers are written ONCE into the member's own profile (workers.profiles, keyed by username inside their own workspace database), mirrored
into the workspace business settings and the member's long-term memory, so every builder, coach answer and worker reads the same facts.
It never re-asks: answers already given anywhere (Get started, Profile, earlier steps) are prefilled, a finished or skipped flow is never
shown again, and everything stays editable on the Profile page. Zero AI, nothing sent anywhere.
Package 19: the answers also drive a phased roadmap (build_roadmap) with named owners, BLOCKED phases when a host/booking/ad account is
absent, an explicit `missing` list of required intake, and no invented dates; it re-derives whenever a step is re-posted."""
import time
from fastapi import APIRouter, Body, Depends, HTTPException
from . import auth, db, settings, tenancy, workers

router = APIRouter()
R = auth.require
# (field, label, kind, required, hint)
STEPS = [
    {"id": "business", "title": "Your business", "why": "So everything is written for your business, not a template.", "fields": [
        ("business_name", "Business name", "text", True, "e.g. Northside Physio"),
        ("offer", "What you sell", "area", True, "One or two lines: the offer, service or product and how it's delivered"),
        ("price", "Price", "number", False, "Numbers only, e.g. 1500")]},
    {"id": "audience", "title": "Who it's for", "why": "Ads, pages and follow-ups speak to this person.", "fields": [
        ("avatar", "Who you help", "area", True, "e.g. desk workers in Leeds with back pain who've tried rest and pills"),
        ("result", "The result they get", "text", False, "e.g. pain-free walking in 6 weeks"),
        ("timeframe_days", "How long it takes (days)", "number", False, ""),
        ("proof", "Real client results", "area", False, "Only real results you have permission to share. Leave blank if none yet; we'll never invent any.")]},
    {"id": "voice", "title": "How you sound", "why": "Copy is written in your words, not generic marketing speak.", "fields": [
        ("tone", "Your tone", "text", False, "e.g. direct and warm, no hype"),
        ("voice_samples", "Paste something you wrote", "long", False, "A post, email or caption. 2-3 short pieces is plenty.")]},
    {"id": "brand", "title": "Brand and links", "why": "Pages and designs match your look and point to your real links.", "fields": [
        ("brand_style", "Brand look", "text", False, "Colours, fonts, words you never use"),
        ("website", "Website", "text", False, "https://"),
        ("links", "Other links", "area", False, "Socials, booking page, lead magnet. One per line."),
        ("assets", "What you already have", "area", False, "Videos, case studies, a lead magnet, an email list")]},
    {"id": "goals", "title": "Goals", "why": "Plans and workers focus on what matters to you this quarter.", "fields": [
        ("goal_90d", "90-day goal", "text", True, "e.g. 10 new clients a month"),
        ("bottleneck", "What feels stuck", "text", False, "e.g. people book calls but don't show"),
        ("channels", "Where your clients come from", "text", False, "e.g. Instagram, referrals, Facebook ads"),
        ("team", "Who's on your team", "text", False, "Name and role, e.g. Dana (editor), Raj (setter). Leave blank if it's just you"),
        ("funnel", "How people reach you", "text", False, "e.g. call funnel, webinar, DM, VSL"),
        ("calendar", "Booking tool", "text", False, "e.g. Calendly, Cal.com, a booking page. Leave blank if none yet"),
        ("capacity", "Clients you can take on a month", "number", False, "Numbers only; sets the ceiling the roadmap scales to")]},
    # P9 #9: one short, skippable screen with what the builders read but onboarding never asked for. Everything is editable on Profile.
    {"id": "yours", "title": "Make it yours", "why": "About 2 minutes. Ads, webinars, pages and outreach use these so nothing reads like a template. Skip anything.", "fields": [
        ("niche", "Your niche, in your words", "text", False, "e.g. physio for desk workers in Leeds"),
        ("offer_type", "What kind of offer is it", "choice", False, ""),
        ("currency", "Currency you charge in", "choice", False, ""),
        ("deliverables", "What clients get", "area", False, "e.g. 6 weekly sessions, a home plan, WhatsApp support"),
        ("pain", "What they want to avoid", "text", False, "e.g. another month of painkillers"),
        ("mechanism", "Your named method, if you have one", "text", False, "Leave blank, we'll help you build it"),
        ("stage", "Where you are now", "choice", False, ""),
        ("clients", "Clients right now", "number", False, "Private. Never shown on public pages"),
        ("monthly_revenue", "Revenue last month", "number", False, "Private. Never shown on public pages"),
        ("lead_gen", "How you want to find clients", "multi", False, "Pick any"),
        ("competitors", "Up to 3 competitors or accounts you admire", "area", False, "Links, one per line"),
        ("objections", "Top objections you hear", "area", False, "e.g. too expensive, no time, tried it before")]},
    # Fix 13 Nov (onboarding P1): caps are asked ONCE, here, and saved through the existing /api/mbang/autonomy writer (autonomy.save);
    # never into the profile or memory. Owner of a client workspace only. Skipping keeps the safe defaults (approval for everything).
    {"id": "autonomy", "title": "Spending limits", "why": "Set once. Nothing is spent or sent without your approval unless you choose otherwise here.", "fields": [
        ("ad_cap_month", "Monthly ad spend cap (in your currency)", "number", False, "0 means no ad spend at all"),
        ("credits_cap", "Monthly credits cap", "number", False, "0 means every credit use waits for you"),
        ("approval", "Approval", "choice", False, "")]},
]
_BLANK = [{"value": "", "label": "Not sure / skip"}]
OPTIONS = {**{k: _BLANK + [{"value": v, "label": l} for v, l in workers.CHOICES[k]] for k in ("offer_type", "currency", "stage")},
           "lead_gen": [{"value": v, "label": l} for v, l in workers.CHOICES["lead_gen"]],
           "approval": [{"value": "ask", "label": "Ask me before every action (recommended)"},
                        {"value": "standing", "label": "Run practice actions within these caps without asking (you confirm this with your password in Settings → Autonomy)"}]}
AUTONOMY_FIELDS = ("ad_cap_month", "credits_cap", "approval")
IDS = [s["id"] for s in STEPS]
FIELDS = {f[0]: f for s in STEPS for f in s["fields"]}
CAP = {"text": 300, "number": 30, "area": 800, "long": 3000, "choice": 20, "multi": 200}
# P9 #9: completeness is measured against every field the builders read (webinarrun.PUBLIC_P/PRIVATE_P, creative_brief, apply_persona),
# not only onboarding's own questions. Each says what it unlocks.
UNLOCKS = {
    "business_name": "Your name on every page and message", "offer": "Every ad, page and DM says what you actually sell",
    "price": "Offer pages and money maths", "avatar": "Copy speaks to your real buyer, not 'people like you'", "result": "Headlines and promises stay true to you",
    "timeframe_days": "Realistic timelines in plans", "proof": "Real proof only, never invented", "tone": "Copy sounds like you",
    "voice_samples": "Drafts in your own words", "niche": "Hooks and research for your niche", "offer_type": "The right funnel and plan shape",
    "currency": "Prices in your own currency", "deliverables": "Offer docs list what clients really get", "pain": "Problem-aware hooks and ads",
    "mechanism": "Solution-aware ads and webinar teaching", "stage": "A plan for where you are now", "clients": "Targets from where you are",
    "monthly_revenue": "Targets from where you are (private)", "lead_gen": "Lead generation plan in the channels you chose",
    "competitors": "Angles that stand apart from them", "objections": "Scripts and FAQs that answer them", "goal_90d": "Weekly targets from your goal",
    "bottleneck": "The plan starts where you're stuck", "channels": "Where your ads and content go", "capacity": "Targets you can actually deliver",
    "close_rate": "Call targets from your real close rate", "show_rate": "Reminder plans from your real show rate", "ad_spend": "Ad plans sized to your budget",
}
BUILDER_FIELDS = list(UNLOCKS)
MEM_SKIP = {"voice_samples", "links", "website", "ad_cap_month", "credits_cap", "approval"}
REQUIRED = [(f[0], f[1], s["id"]) for s in STEPS for f in s["fields"] if f[3]]

def missing(a):
    """Required intake fields still empty: explicit list, never silently skipped (the 'done' check and the roadmap both read it)."""
    return [{"id": k, "label": label, "step": step} for k, label, step in REQUIRED if not str(a.get(k, "") or "").strip()]

# ---------------------------------------------------------------- phased roadmap
# S15 (otf8md29en 117-128): assets go to a NAMED owner, intake form first, then "specific time line and who does what" on the kickoff.
# 8xsfb6vgag 71-122: day zero -> departments assigned -> launch -> optimisation/bottleneck -> scale; the diagram itself is not in the
# source, so phases below are derived from the member's own fields, never from an invented template. esbupucpql 50-55: onboarding is
# setting expectations honestly; the REVISED assets-ready-before-invoice order is used, the earlier admitted-failure order is not.
import re as _re
_ROLES = [("editor", "assets"), ("video", "assets"), ("designer", "assets"), ("copywriter", "message"), ("writer", "message"), ("marketer", "message"),
          ("marketing", "message"), ("setter", "funnel"), ("closer", "funnel"), ("media buyer", "traffic"), ("ads manager", "traffic"), ("ad manager", "traffic"),
          ("va", "intake"), ("assistant", "intake")]
_PAID = ("ads", "facebook", "meta", "google", "tiktok", "youtube ads", "paid")

def _team(text):
    """'Dana (editor), Raj (setter)' -> {'assets': 'Dana (editor)', 'message': 'Dana (editor)', 'funnel': 'Raj (setter)'}; '1 setter' -> {'funnel': 'your setter (unnamed)'}."""
    out = {}
    for chunk in _re.split(r"(?:,(?!\d{3}(?!\d))|[;\n])|\band\b|\+", str(text or "")):
        c = chunk.strip()
        if not c: continue
        low = c.lower()
        for role, phase in _ROLES:
            if _re.search(r"\b" + _re.escape(role) + r"s?\b", low):
                name = _re.sub(r"(?i)\b" + _re.escape(role) + r"s?\b", "", c)
                name = _re.sub(r"[()\[\]:\-/]+", " ", name)
                name = " ".join(w for w in name.split() if not w.isdigit() and w.lower() not in ("a", "an", "one", "my", "our", "the", "x"))
                owner = f"{name[:40]} ({role})" if name else f"your {role} (unnamed)"
                for ph in ([phase] + (["message"] if phase == "assets" else [])):
                    out.setdefault(ph, owner)
                break
    return out

def _s(f, k): return str(f.get(k, "") or "").strip()

def build_roadmap(f, who="you"):
    """Phases and responsibilities derived from THIS member's answers: real assets, named team owners, readiness and resource limits.
    No launch dates or fixed durations are invented; a phase whose required host/page, booking tool or ad budget is absent is BLOCKED
    with the reason instead of being scheduled. The course's 'within the first 24 hours' is the admin handover of assets that already
    exist, never a universal build duration. Pure function: nothing is read from or written to a database, nothing is sent."""
    f = dict(f or {}); miss = missing(f); team = _team(_s(f, "team")); solo = not team
    own = lambda ph: team.get(ph, who)
    you_have = "have" if who == "you" else "has"
    assets, chans, funnel = _s(f, "assets"), _s(f, "channels"), _s(f, "funnel")
    chan_low, fun_low, links_low = chans.lower(), funnel.lower(), _s(f, "links").lower()
    paid = any(w in chan_low or w in fun_low for w in _PAID)
    has_page = bool(_s(f, "website") or _s(f, "links"))
    has_cal = bool(_s(f, "calendar")) or any(w in links_low for w in ("cal.", "calendly", "book"))
    needs_booking = any(w in fun_low for w in ("call", "webinar", "book", "appointment")) or any(w in _s(f, "bottleneck").lower() for w in ("show", "book", "call"))
    unknown = lambda *ks: [FIELDS[k][1] if k in FIELDS else k for k in ks if not _s(f, k)]
    phases = []
    # 0 intake and expectations (owner: the member, or a named VA/assistant)
    tasks = [(f"{who}: finish the intake: " + ", ".join(m["label"] for m in miss)) if miss else f"Intake complete: {_s(f, 'business_name')} sells {_s(f, 'offer')[:80]}",
             "Set expectations honestly" + (f" around '{_s(f, 'result')[:60]}'" if _s(f, "result") else "") + ": only real results"
             + (" (proof on file)" if _s(f, "proof") else " (no proof on file yet, so none is claimed)") + "; no outcome is promised"]
    if _s(f, "timeframe_days"): tasks.append(f"Agree what '{_s(f, 'timeframe_days')} days' covers and what it does not, before any work starts")
    phases.append({"id": "intake", "title": "Intake and expectations", "owner": own("intake"), "status": "done" if not miss else "ready",
                   "missing": [m["label"] for m in miss], "tasks": tasks, "unknown": unknown("price", "result"), "after": None})
    # 1 assets ready (owner: named editor/designer if any)
    if assets:
        tasks = [f"{own('assets')}: collect and edit the assets {who} already {you_have}: {assets[:160]}",
                 "Admin handover of these existing assets is the quick part; anything new is scoped separately with its owner, no duration assumed"]
        st = "ready"
    else:
        tasks = [f"{own('assets')}: list what already exists (videos, case studies, lead magnet, list) before anything new is built; nothing is assumed"]
        st = "needs_input"
    if _s(f, "brand_style"): tasks.append(f"Keep every asset inside the brand rules: {_s(f, 'brand_style')[:80]}")
    phases.append({"id": "assets", "title": "Assets ready", "owner": own("assets"), "status": st, "tasks": tasks, "unknown": unknown("assets", "brand_style"), "after": "intake"})
    # 2 offer and message (owner: named copywriter/marketer if any)
    t = f"{own('message')}: write the offer for {_s(f, 'avatar')[:80] or 'the audience (not given yet)'}"
    if _s(f, "tone"): t += f" in a {_s(f, 'tone')[:50]} tone"
    if _s(f, "voice_samples"): t += ", in the member's own words from the pasted samples"
    tasks = [t, f"Lead with real proof: {_s(f, 'proof')[:80]}" if _s(f, "proof") else "No client results on file: the message runs without proof claims until real ones exist"]
    phases.append({"id": "message", "title": "Offer and message", "owner": own("message"), "status": "ready" if _s(f, "avatar") else "needs_input",
                   "tasks": tasks, "unknown": unknown("avatar", "tone", "proof"), "after": "assets"})
    # 3 funnel and booking: BLOCKED without a host/page, or without a booking tool when a call step is implied
    reason = None
    if not has_page: reason = "no website or hosted page is recorded, so there is nowhere to send people yet (add Website or Other links)"
    elif needs_booking and not has_cal: reason = "a call/booking step is implied but no booking tool is recorded (add Booking tool), so calls cannot be scheduled"
    tasks = [f"{own('funnel')}: set up the {funnel or 'funnel (type not given)'} on {_s(f, 'website') or 'the linked page'}"]
    if has_cal: tasks.append(f"Booking runs through {_s(f, 'calendar') or 'the booking link given'}; follow-ups owned by {own('funnel')}")
    if _s(f, "crm"): tasks.append(f"Every lead lands in {_s(f, 'crm')}")
    phases.append({"id": "funnel", "title": "Funnel and booking", "owner": own("funnel"), "status": "blocked" if reason else "ready", "blocked_reason": reason,
                   "tasks": tasks, "unknown": unknown("funnel", "website", "calendar", "crm"), "after": "message"})
    # 4 traffic: BLOCKED without a channel, or paid traffic without a recorded ad budget/account
    reason = None
    if not chans: reason = "no channel is named (add 'Where your clients come from'), so nothing can be launched"
    elif paid and not _s(f, "ad_spend"): reason = f"paid traffic is named ({chans[:60]}) but no monthly ad spend or ad account is recorded, so ads cannot start"
    if chans:
        tasks = [f"{own('traffic')}: run {chans[:100]}" + (f" at the recorded {_s(f, 'ad_spend')}/month, no increase without approval" if paid and _s(f, "ad_spend") else "")]
        if not paid: tasks.append("Organic only: results depend on posting consistency, so no lead volume is promised")
    else: tasks = [f"{own('traffic')}: name the channel first"]
    phases.append({"id": "traffic", "title": "Traffic", "owner": own("traffic"), "status": "blocked" if reason else "ready", "blocked_reason": reason,
                   "tasks": tasks, "unknown": unknown("channels") + (unknown("ad_spend") if paid else []), "after": "funnel"})
    # 5 optimise and bottleneck review (after first real numbers; no date)
    opt_owner = own("funnel") if needs_booking else who
    tasks = [f"{opt_owner}: review the bottleneck named in the intake: {_s(f, 'bottleneck')[:80]}" if _s(f, "bottleneck") else f"{who}: name the bottleneck once the first numbers exist; none was given"]
    for k, label in (("show_rate", "show rate"), ("close_rate", "close rate")):
        if _s(f, k): tasks.append(f"Baseline {label} {_s(f, k)}%: the review measures against this, not an invented target")
    phases.append({"id": "optimise", "title": "Optimise and bottleneck review", "owner": opt_owner, "status": "later", "tasks": tasks,
                   "unknown": unknown("bottleneck", "show_rate", "close_rate"), "after": "traffic"})
    # 6 scale, capped by delivery capacity
    cap = _s(f, "capacity")
    tasks = [f"Scale only up to {cap} clients a month (the delivery ceiling given)" if cap else "Capacity not given: scaling waits until the delivery ceiling is known"]
    if _s(f, "goal_90d"): tasks.append(f"Measured against the 90-day goal written in the intake: {_s(f, 'goal_90d')[:80]}")
    phases.append({"id": "scale", "title": "Scale", "owner": who, "status": "later", "tasks": tasks, "unknown": unknown("capacity", "goal_90d"), "after": "optimise"})
    for ph in phases: ph.setdefault("blocked_reason", None)
    first = next((ph for ph in phases if ph["status"] in ("ready", "needs_input")), None)
    cons = [f"solo: {who} {'wear' if who == 'you' else 'wears'} every hat, so phases run one at a time"] if solo else [f"team: {', '.join(sorted(set(team.values())))}"]
    if cap: cons.append(f"capacity {cap} clients/month")
    if _s(f, "hours_per_week"): cons.append(f"hours/week {_s(f, 'hours_per_week')}")
    return {"phases": phases, "first_phase": first["id"] if first else None, "first_owner": first["owner"] if first else None,
            "blocked": [{"phase": ph["id"], "reason": ph["blocked_reason"]} for ph in phases if ph["status"] == "blocked"],
            "owners": sorted(set(ph["owner"] for ph in phases)), "missing": [m["id"] for m in miss], "constraints": cons,
            "note": "Phases finish when their owner finishes them: no launch date is promised and no fixed build duration is assumed."}

def roadmap(user):
    """Roadmap for THIS member, re-derived from the current answers every time (a corrected step changes it; nothing cached, nothing sent)."""
    f = dict(workers.get_profile(user)["data"]); f.update({k: v for k, v in answers(user).items() if str(v).strip()})
    return build_roadmap(f)

def _sample():
    t = tenancy.current() or {}
    try:
        from .buyer import SAMPLE_TID
        return t.get("id") == SAMPLE_TID
    except Exception: return False

def _state_all(): return dict(settings.get("onboarding", {}) or {})
def _mine(user): return dict(_state_all().get(user) or {})
def _put_mine(user, st, by):
    allst = _state_all(); allst[user] = st; settings.put("onboarding", allst, by=by)

def answers(user):
    """What we already know about this member, from every place it might have been given (never ask twice)."""
    d = dict(workers.get_profile(user)["data"])
    from . import member_context
    own = member_context.business_owner(user)
    biz = (settings.get("business", {}) or {}) if own else {}
    for src, dst in (("name", "business_name"), ("offer", "offer"), ("icp", "avatar"), ("price", "price"), ("goal", "goal_90d"), ("audience", "channels")):
        if d.get(dst) in (None, "") and str(biz.get(src) or "").strip():
            v = str(biz[src]).strip()
            if dst == "price":
                v2 = v.replace(",", "").replace("£", "").replace("$", "").replace("€", "").strip()
                try: v = int(float(v2)) if float(v2) == int(float(v2)) else float(v2)
                except ValueError: continue
            d[dst] = v
    # Before account setup the only available voice is the local onboarding voice.
    if d.get("tone") in (None, "") and (own or not db.q(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'", one=True)):
        try:
            st = str((settings.get("personality", {}) or {}).get("speaking_style") or "").strip()
            from . import workers as _wk
            if _wk.is_seed(st): st = ""   # C5
            from . import voice_style as _vs   # AG-31: the platform's stock voice is never a member's tone
            if st in {str(getattr(_vs, n, "")).strip() for n in ("SPEAKING_STYLE", "NEUTRAL_SPEAKING_STYLE")}: st = ""
            if st: d["tone"] = st[:300]
        except Exception: pass
    return {k: ("" if d.get(k) is None else d.get(k)) for k in FIELDS}

def _caps_owner(u):
    return (u or {}).get("role") == "owner" and (tenancy.current() or {}).get("kind") == "client"

def _caps():
    from . import autonomy
    c = autonomy.get()
    return c, ({"ad_cap_month": f"{float(c['ad_cap_month'] or 0):g}", "credits_cap": str(int(c["credits_cap"] or 0)),
                "approval": "standing" if c["standing"] else "ask"} if c.get("set_at") else {})

def _weekly_report_default(u):
    """G30: a member workspace that finished onboarding has the weekly report schedule (created once; a deleted one stays deleted)."""
    if not tenancy.is_client() or _sample(): return None
    try:
        from . import weekly_report; return weekly_report.ensure_default(u)
    except Exception: return None

# 14 Dec: a member with 4 of 28 fields was "done" and every build came out generic. These five are what the builders cannot do without.
KEY_FIELDS = ("offer", "avatar", "result", "niche", "pain")

def key_missing(a):
    """The key facts still empty: [{id, label}] in the order they are asked."""
    return [{"id": k, "label": FIELDS[k][1]} for k in KEY_FIELDS if not str(a.get(k) if a.get(k) is not None else "").strip()]


def _gate(steps, a):
    """The first-run modal: two steps. The full step list stays on `steps` for Profile. The key facts (KEY_FIELDS) are asked for here
    as required, so a new member's first run saves all of them; "Skip for now" still leaves, and the reminder takes over."""
    by = {s["id"]: s for s in steps}

    def fields(sid, ids):
        src = by.get(sid) or {}
        return [({**f, "required": True} if f["id"] in KEY_FIELDS else f) for f in src.get("fields") or [] if f["id"] in ids]
    business = fields("business", ("business_name", "offer"))
    who = (fields("audience", ("avatar", "result")) + fields("goals", ("goal_90d",))
           + fields("yours", ("niche", "pain")))
    out = []
    if business:
        out.append({"id": "business", "title": "Your business", "why": "Your name and what you sell. About twenty seconds.",
                    "done": all(str(a.get(f["id"]) or "").strip() for f in business), "fields": business,
                    "saves": [{"step": "business", "fields": ["business_name", "offer"]}]})
    if who:
        out.append({"id": "gate_who", "title": "Who you help", "why": "Who it's for, the result they get, and the result you want in 90 days.",
                    "done": all(str(a.get(f["id"]) or "").strip() for f in who if f.get("required")), "fields": who,
                    "saves": [{"step": "audience", "fields": ["avatar", "result"]}, {"step": "goals", "fields": ["goal_90d"]},
                              {"step": "yours", "fields": ["niche", "pain"]}]})
    return out


def state(u):
    user = u["username"]; mine = _mine(user); a = answers(user)
    caps, capa = _caps() if _caps_owner(u) else ({}, {})
    a = {**{k: v for k, v in a.items() if k not in AUTONOMY_FIELDS}, **capa}
    steps = []
    for s in STEPS:
        if s["id"] == "autonomy" and not _caps_owner(u): continue   # only the workspace owner sets spending limits
        req = [f[0] for f in s["fields"] if f[3]]
        done = bool((mine.get("steps") or {}).get(s["id"])) or (bool(req) and all(str(a.get(k, "")).strip() for k in req))
        if s["id"] == "autonomy": done = done or bool(caps.get("set_at")) or bool(mine.get("done"))   # finished without it = safe defaults kept
        elif not req: done = done or bool(mine.get("done"))   # P9 addendum: an all-optional step ("Make it yours") skipped at finish is not "next"
        steps.append({"id": s["id"], "title": s["title"], "why": s["why"], "done": done,
                      "fields": [{"id": f[0], "label": f[1], "kind": f[2], "required": f[3], "hint": f[4], "max": CAP[f[2]],
                                  **({"options": OPTIONS[f[0]]} if f[0] in OPTIONS else {})} for f in s["fields"]]})
    finished = bool(mine.get("done"))
    in_tenant = bool((tenancy.current() or {}).get("kind") == "client")
    km = key_missing(a)
    if finished and in_tenant and not _sample(): _weekly_report_default(u)   # G30: members who finished before the schedule existed get it too (once)
    return {"steps": steps, "gate": _gate(steps, a), "answers": a, "done": finished, "skipped": bool(mine.get("skipped")), "missing": missing(a), "roadmap": roadmap(user),
            # launch v2 CP-05 / master I-5: no global overlay once the core facts (business name + offer) are saved; the rest is a banner
            "needed": in_tenant and not finished and not _sample() and (bool(mine.get("reopened")) or not all(s["done"] for s in steps if s["id"] == "business")),
            "banner": in_tenant and not finished and not _sample() and not mine.get("reopened") and all(s["done"] for s in steps if s["id"] == "business")
                      and not all(s["done"] for s in steps),
            "next": next((s["id"] for s in steps if not s["done"]), None),
            # a finished setup with key facts still empty: a reminder that never blocks (the member can close it and carry on)
            "key_missing": km, "thin": in_tenant and finished and not _sample() and bool(km), "complete": finished and not km,
            **_completeness(user, a),
            "note": "Saved to your own workspace only. Edit any of it later on the Profile page."}

def _completeness(user, a):
    """P9 #9: filled/total over every field the builders use, with what each missing one unlocks."""
    from .chat_capture import current
    prof = {**current(user), **{k:v for k,v in workers.get_profile(user)["data"].items() if v}}
    have = lambda k: str(a.get(k, "") if a.get(k, "") not in (None, "") else (prof.get(k) if prof.get(k) is not None else "")).strip()
    miss = [{"id": k, "label": (FIELDS[k][1] if k in FIELDS else dict(x for _, _, fs in workers.PROFILE for x in fs).get(k, k)), "unlocks": UNLOCKS[k]}
            for k in BUILDER_FIELDS if not have(k)]
    return {"filled": len(BUILDER_FIELDS) - len(miss), "total": len(BUILDER_FIELDS), "builder_missing": miss,
            "completeness_note": "Counts every detail the builders use. Anything here can be added later on Profile."}

NUM_EXAMPLE = {"timeframe_days": "like 30", "capacity": "like 10", "price": "like 1500"}

def _clean(step, data):
    out, errs = {}, []
    for f in step["fields"]:
        k, label, kind, _req = f[0], f[1], f[2], f[3]
        if k not in data: continue
        v = data.get(k)
        v = "" if v is None else str(v).strip()
        if len(v) > CAP[kind]: errs.append(f"{label}: keep it under {CAP[kind]} characters"); continue
        if kind == "multi":
            items = data.get(k) if isinstance(data.get(k), list) else v.split(",")
            try: v = workers._choice(k, items)
            except ValueError: errs.append(f"{label}: choose from the list"); continue
        elif kind == "choice" and k in workers.CHOICES:
            try: v = workers._choice(k, v)
            except ValueError: errs.append(f"{label}: choose from the list"); continue
        if kind == "number" and v:
            v2 = v.replace(",", "").replace("£", "").replace("$", "").replace("€", "").replace("%", "").strip()
            try: float(v2)
            except ValueError:   # AG-31: "42 days" / "about 10 a month" -> the number in it; the example fits the field
                mnum = _re.findall(r"\d+(?:\.\d+)?", v2)
                if len(mnum) == 1: v2 = mnum[0]
                else: errs.append(f"{label}: numbers only, {NUM_EXAMPLE.get(k, 'like 1500')}"); continue
            v = v2
        out[k] = v
    return out, errs

def _sync(u, data):
    """Mirror into the workspace business settings (what older screens read) and the member's long-term memory."""
    user = u["username"]
    try:
        if u.get("role") == "owner" and (tenancy.current() or {}).get("kind") == "client":
            biz = dict(settings.get("business", {}) or {})
            for src, dst in (("business_name", "name"), ("offer", "offer"), ("avatar", "icp"), ("price", "price"), ("goal_90d", "goal"), ("channels", "audience")):
                if data.get(src): biz[dst] = str(data[src])[:600]
            settings.put("business", biz, by=user)
            if data.get("business_name"):
                settings.put("brand", str(data["business_name"])[:120], by=user)
                tenancy.reg_exec("UPDATE tenants SET name=? WHERE id=?", (str(data["business_name"])[:120], tenancy.current()["id"]), write=True)
            if data.get("tone"):
                from . import workers
                try: workers.put_profile(user, {"tone": str(data["tone"])[:300]}, user)
                except Exception: pass
    except Exception: pass
    try:
        from . import member_memory as mm
        for k, v in data.items():
            if k in MEM_SKIP or not str(v).strip(): continue
            from .chat_capture import canonical
            try: mm.save(user, "goal" if k == "goal_90d" else "fact", f"{FIELDS[k][1]}: {v}", source="onboarding", key=canonical(f"onboard:{k}"))
            except ValueError: pass
    except Exception: pass

@router.get("/api/tenant/onboard")
def get_onboard(u=Depends(R("profile"))): return state(u)

@router.post("/api/tenant/onboard")
def post_onboard(p: dict = Body(...), u=Depends(R("profile"))):
    if _sample(): raise HTTPException(403, "This is the shared sample workspace, so nothing here can be changed. Create your own workspace to save your answers.")
    step = str(p.get("step") or ""); user = u["username"]; mine = _mine(user)
    if step in ("done", "skip"):
        a = answers(user)
        if step == "done":
            miss = missing(a)
            if miss:   # required fields are never silently skipped: the explicit list blocks "done" (skip stays available)
                head = ("Add your business name and what you sell first. That's the one thing every feature needs. "
                        if any(m["id"] in ("business_name", "offer") for m in miss) else "A few required answers are still empty. ")
                raise HTTPException(400, head + "Missing: " + ", ".join(m["label"] for m in miss))
        mine["done"] = time.time(); mine["skipped"] = step == "skip"
        _put_mine(user, mine, user); db.audit(user, "onboard_" + step, f"onboard:{user}", "")
        _weekly_report_default(u)   # G30: onboarding complete -> the default weekly report schedule (Monday 08:00 UK), once
        if step == "done" and str(a.get("goal_90d") or "").strip():   # LB-09 / AP-07: the 90-day goal starts Autopilot (same path as chat)
            try:
                from . import operator_brain as _ob
                _ob.start_goal(user, str(a["goal_90d"])[:300], source="onboarding")   # L-06 / L-31
            except Exception as e: db.audit(user, "autopilot_link_error", f"onboard:{user}", type(e).__name__)
        return state(u)
    if step == "reopen":
        mine.pop("done", None); mine.pop("skipped", None); mine["reopened"] = True; _put_mine(user, mine, user); return state(u)
    s = next((x for x in STEPS if x["id"] == step), None)
    if not s: raise HTTPException(400, "Unknown step")
    if step == "autonomy": return _post_caps(u, p.get("data") or {}, mine)
    data = p.get("data") or {}
    if not isinstance(data, dict): raise HTTPException(400, "Send the answers as fields")
    clean, errs = _clean(s, data)
    have = answers(user)
    for f in s["fields"]:
        if f[3] and not str(clean.get(f[0], have.get(f[0], ""))).strip(): errs.append(f"{f[1]} is needed")
    if errs: raise HTTPException(400, "; ".join(errs))
    try: workers.put_profile(user, clean, user)
    except ValueError as e: raise HTTPException(400, str(e))
    _sync(u, clean)
    mine.setdefault("steps", {})[step] = time.time(); _put_mine(user, mine, user)
    return state(u)

def _post_caps(u, data, mine):
    """Fix 13 Nov: the onboarding caps step writes through autonomy.save (the /api/mbang/autonomy writer), once. Blank = keep the
    safe default (0, approval for everything). Only 'standing' turns standing approval on, and even then only practice actions run."""
    from . import autonomy
    if not _caps_owner(u): raise HTTPException(403, "Only the workspace owner sets spending limits.")
    if not isinstance(data, dict): raise HTTPException(400, "Send the answers as fields")
    clean, errs = _clean(next(x for x in STEPS if x["id"] == "autonomy"), data)
    appr = str(clean.get("approval") or "ask")
    if appr not in ("ask", "standing"): errs.append("Approval: choose ask or standing")
    if errs: raise HTTPException(400, "; ".join(errs))
    # F-041: onboarding never turns standing approval ON (that needs the password + typed confirmation in Settings → Autonomy);
    # choosing "ask" here still turns it off.
    body = {"standing": False} if appr == "ask" else {}
    for k in ("ad_cap_month", "credits_cap"):
        if str(clean.get(k) or "").strip(): body[k] = float(clean[k]) if k == "ad_cap_month" else int(float(clean[k]))
    try: autonomy.save(body, u)
    except PermissionError as e: raise HTTPException(403, str(e))
    except ValueError as e: raise HTTPException(400, str(e))
    user = u["username"]; mine.setdefault("steps", {})["autonomy"] = time.time(); _put_mine(user, mine, user)
    return state(u)
