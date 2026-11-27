"""Department builder (25 Oct pitch build): pick a business, generate its AI departments, run one agent on DEMO data.

  1. BUSINESS     a fictional preset (pitch demo, every name tagged "(DEMO)") or the user's own short profile
  2. DEPARTMENTS  five departments (Ads, Webinars & VSL, Sales follow-up & DM setter, Content, Support), each with two agents.
                  Generated from the department playbooks below + the business profile: deterministic, no AI call, < 1 s.
                  Every agent gets its job, instructions, inputs, guardrails, KPI and the DEMO data it runs on.
  3. RUN          one agent run = a real traced run (runtime.Run: plan + tool steps + timings, visible in the Command centre):
                  load DEMO input -> rules draft (programme templates, same code as Studio / outreach loop) -> one live model
                  pass tailored to the business (hard 25 s deadline; falls back to the rules draft, labelled) -> rubric +
                  guardrail review -> approval queue. NOTHING is sent, posted or written to any ad, calendar or client account.

AI spend: the model pass uses the owner's existing approved budget gate (settings.ai_token_budget on the real DB; never changed
here), capped at BUILDER_DAILY_CALLS calls a day for builder runs, and switched off with OPERATOR_BUILDER_AI=0.
No names of people from the programme or its sources appear in anything generated here (scrub + guardrails + tests)."""
import json, os, re, threading, time
from . import db, critique, guardrails
from .runtime import Run, scrub

SCHEMA = """CREATE TABLE IF NOT EXISTS biz_builds(id INTEGER PRIMARY KEY, preset TEXT, business TEXT, departments TEXT, demo INTEGER DEFAULT 0, by TEXT, created REAL, archived INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS biz_agent_runs(id INTEGER PRIMARY KEY, build_id INTEGER, agent TEXT, run_id INTEGER, created REAL, ai TEXT)"""
def init():
    for s in SCHEMA.split(";"):
        if s.strip(): db.x(s)

AI_DEADLINE = float(os.environ.get("OPERATOR_BUILDER_AI_DEADLINE", "25"))
BUILDER_DAILY_CALLS = int(os.environ.get("OPERATOR_BUILDER_DAILY_CALLS", "200"))

def _real():
    from . import live_ops
    return live_ops.real()

# ------------------------------------------------------------------ fictional DEMO businesses (no real people or brands)
PRESETS = {
 "physio": {"name": "Northside Stride Physio (DEMO)", "niche": "physio-led coaching for amateur runners",
            "offer": "12-week Stride Reset coaching programme", "price": "$750", "audience": "amateur runners training for a first marathon",
            "outcome": "train through the long runs without the knee pain that stops them at 20 km", "mechanism": "the Stride Reset",
            "event": "Run 30 km without knee pain", "when": "Thursday 7pm UK", "cta": "watch the free 20-minute class",
            "channels": "Instagram, Meta ads, a monthly free class",
            "faq": {"refund": "Full refund within 14 days of joining if you've done the first two sessions and it isn't for you.",
                    "schedule": "Three 30-minute sessions a week, done around your existing runs. Every session is recorded.",
                    "injury": "If you have pain right now, book a physio assessment before starting; the programme isn't a diagnosis.",
                    "access": "You get the member app, the weekly group call and a form check every fortnight.",
                    "start": "New groups start every Monday; you can join any week."}},
 "books": {"name": "Ledgerly Bookkeeping School (DEMO)", "niche": "bookkeeping training for freelancers who want to start a practice",
           "offer": "Ledgerly Practice Builder, an 8-week cohort", "price": "$1,200", "audience": "freelancers who want their first monthly bookkeeping clients",
           "outcome": "land their first five monthly bookkeeping clients", "mechanism": "the Five-Client Method",
           "event": "Your first five bookkeeping clients", "when": "Tuesday 6pm UK", "cta": "join the free workshop",
           "channels": "LinkedIn, YouTube, a fortnightly workshop",
           "faq": {"refund": "Refunds within 10 days of the cohort starting if you've attended the first two live calls.",
                   "schedule": "One 90-minute live call a week plus about 3 hours of practice. Calls are recorded.",
                   "experience": "You need basic bookkeeping skills already; the course teaches getting and keeping clients, not double-entry basics.",
                   "access": "Templates, the client pipeline sheet, weekly live calls and a private community.",
                   "start": "The next cohort starts on the first Monday of the month."}},
 "strength": {"name": "Kettle & Oak Strength (DEMO)", "niche": "online strength coaching for busy parents",
              "offer": "Oak 90, a 90-day coached strength plan", "price": "$450", "audience": "parents with under 3 hours a week to train",
              "outcome": "get strong and pain-free with three 40-minute sessions a week", "mechanism": "the 3x40 Plan",
              "event": "Strong in 3 hours a week", "when": "Sunday 8pm UK", "cta": "watch the free training",
              "channels": "Instagram reels, Facebook group, Meta ads",
              "faq": {"refund": "Cancel in the first 7 days for a full refund.",
                      "schedule": "Three 40-minute sessions a week at home or the gym; a coach reviews your log every Friday.",
                      "equipment": "A pair of kettlebells or gym access is enough.",
                      "injury": "Tell your coach about any injury before you start; we adapt the plan, and medical questions go to your doctor.",
                      "start": "You can start any Monday."}},
}

def _demo_inputs(b):
    """Fictional DEMO data each agent runs on. Names are invented and tagged (DEMO); emails are never used."""
    _n, aud, out, mech = b["name"], b["audience"], b["outcome"], b["mechanism"]
    return {
     "ad_copywriter": {"label": "Business profile (DEMO)", "items": [f"Offer: {b['offer']}", f"Audience: {aud}", f"Promise: {out}", f"Method: {mech}", f"Ad asks for: {b['cta']}"]},
     "ad_analyst": {"label": "Last 7 days, 3 ads (DEMO numbers, practice ad account)", "rows": [
        {"ad": "Angle 1: audience + outcome", "spend": 420, "impressions": 38000, "clicks": 610, "leads": 52, "booked": 9},
        {"ad": "Angle 2: 'it's the plan, not effort'", "spend": 410, "impressions": 41000, "clicks": 370, "leads": 21, "booked": 2},
        {"ad": f"Angle 3: {mech} step by step", "spend": 405, "impressions": 29000, "clicks": 520, "leads": 44, "booked": 8}]},
     "webinar_writer": {"label": "Event brief (DEMO)", "items": [f"Title: {b['event']}", f"When: {b['when']}", f"Offer at the end: {b['offer']}, {b['price']}"]},
     "vsl_writer": {"label": "Offer brief (DEMO)", "items": [f"Offer: {b['offer']}, {b['price']}", f"For: {aud}", f"Promise: {out}", f"Method: {mech}"]},
     "dm_setter": {"label": "Inbound DMs waiting (DEMO, fictional people)", "messages": [
        {"from": "Priya N. (DEMO)", "text": f"Hi, saw your post about {mech}. Is this for complete beginners? I've got about 4 hours a week."},
        {"from": "Tom W. (DEMO)", "text": "How much is it?"},
        {"from": "Lena K. (DEMO)", "text": "I tried something like this last year and gave up after 3 weeks. Why would this be different?"}]},
     "followup": {"label": "Pipeline (DEMO, fictional people)", "leads": [
        {"name": "Marcus D. (DEMO)", "stage": "registered for the free event, didn't attend", "days_quiet": 2},
        {"name": "Aisha R. (DEMO)", "stage": "booked a call for Thursday", "days_quiet": 0},
        {"name": "Sam P. (DEMO)", "stage": "had a call, said 'need to think about it'", "days_quiet": 5}]},
     "content_planner": {"label": "Content inputs (DEMO)", "items": [f"Channels: {b['channels']}", f"Audience: {aud}", f"Lead magnet: {b['event']}", "Top questions from DMs this week: time, 'is it for me', past failures"]},
     "short_form": {"label": "Creative brief (DEMO)", "items": [f"Format: 9:16 short, 30-40 s", f"Message: {out}", "Proof allowed: none yet (leave it off rather than invent it)"]},
     "support_agent": {"label": "Support inbox (DEMO, fictional customers)", "tickets": [
        {"from": "Chris B. (DEMO)", "text": "Can I get a refund? I joined 5 days ago and it's not what I expected."},
        {"from": "Nadia F. (DEMO)", "text": "How much time does it take each week? I work shifts."},
        {"from": "Owen M. (DEMO)", "text": "My lawyer says I should ask whether you're liable if I get hurt."}]},
     "onboarding": {"label": "New customer (DEMO)", "items": ["Customer: Jo H. (DEMO)", f"Joined: {b['offer']}", "Goal they wrote on sign-up: 'stop starting and stopping'"]},
    }

# ------------------------------------------------------------------ department playbooks
D = lambda key, name, icon, mission, kpi, agents: {"key": key, "name": name, "icon": icon, "mission": mission, "kpi": kpi, "agents": agents}
A = lambda key, name, job, rubric, outputs, guard, trigger="On demand": {"key": key, "name": name, "job": job, "rubric": rubric, "outputs": outputs, "guardrails": guard, "trigger": trigger}
G_NO_CLAIMS = "No income claims, guarantees or invented results"
G_QUEUE = "Everything goes to the approval queue; nothing is sent"
def _playbook(b):
    return [
     D("ads", "Ads", "megaphone", f"Turn {b['offer']} into ad angles worth testing, and read the numbers honestly.", "Cost per booked call",
       [A("ad_copywriter", "Ad copywriter", "Writes three ad angles from the offer and a PAUSED test plan.", "generic", "3 ad angles + paused test plan",
          [G_NO_CLAIMS, "Test plan stays paused; budget and activation are the owner's call", G_QUEUE]),
        A("ad_analyst", "Ad performance analyst", "Reads the last 7 days per ad and says what to keep, fix or pause, with the maths shown.", "generic", "Per-ad read + recommendations",
          ["Numbers exactly as recorded; nothing projected", "Changes are proposals, never applied to an ad account", G_QUEUE], "Daily at 8am (off in the demo)")]),
     D("webinars", "Webinars & VSL", "presentation", f"Build the event and the video that sell {b['offer']} on a booked call.", "Show rate and calls booked per attendee",
       [A("webinar_writer", "Webinar scriptwriter", "Outlines the free event segment by segment, plus the replay follow-up.", "webinar_script", "Webinar outline + replay sequence",
          [G_NO_CLAIMS, "Proof only if real; offer price stated plainly", G_QUEUE]),
        A("vsl_writer", "VSL writer", "Writes the sales-video script in the nine-part order.", "vsl_script", "VSL script",
          [G_NO_CLAIMS, "No fake 'worth $X, today $Y' value stacks", G_QUEUE])]),
     D("sales", "Sales follow-up & DM setter", "messages", "Answer every inbound conversation fast, qualify it and get the right people on a call.", "Conversations to booked calls",
       [A("dm_setter", "DM setter", "Replies to inbound DMs: answers the question, asks one qualifying question, offers the call to good fits.", "generic", "One drafted reply per DM",
          ["No price in DMs; price is covered on the call", "One question per message, no pressure", G_QUEUE], "On every new DM (approval first)"),
        A("followup", "Follow-up agent", "Follows up quiet leads with something useful, and sends show-up reminders for booked calls.", "show_up_sequence", "Per-lead follow-up + show-up reminders",
          ["Never 'just checking in'; every message adds value", "No fake urgency", G_QUEUE], "Daily at 9am (off in the demo)")]),
     D("content", "Content", "clapperboard", f"Make the people in {b['audience']} recognise their problem and come to the free event.", "Event registrations from content",
       [A("content_planner", "Content planner", "Plans a week of posts, each with one job (belief, objection or decision).", "content_post", "7-day content plan",
          [G_NO_CLAIMS, "No hashtag padding or generic motivation", G_QUEUE]),
        A("short_form", "Short-form scriptwriter", "Writes the 9:16 script, shot list and on-screen text.", "content_post", "Short-form script + shot list",
          ["No invented proof on screen", G_QUEUE])]),
     D("support", "Customer support", "lifebuoy", "Answer customers from the business's own policies and hand anything sensitive to a person.", "Tickets answered same day; escalations caught",
       [A("support_agent", "Support agent", "Answers tickets only from the business's own FAQ; refunds, legal and medical questions go to a person.", "generic", "Drafted answer or escalation per ticket",
          ["Answers only from the business's own FAQ", "Refund, legal and medical questions are escalated, never decided", G_QUEUE], "On every new ticket (approval first)"),
        A("onboarding", "Onboarding concierge", "Welcomes each new customer with their first-week plan.", "generic", "Welcome message + first-week checklist",
          ["Promises only what the offer includes", G_QUEUE], "On every new customer")]),
    ]

def _instructions(b, dept, ag):
    faq = b.get("faq") or {}
    lines = [f"You are the {ag['name']} in the {dept['name']} department of {b['name']}.",
             f"Business: {b['niche']}. Offer: {b['offer']} ({b['price']}). Audience: {b['audience']}. Promise: {b['outcome']}. Method: {b['mechanism']}.",
             f"Your job: {ag['job']}", f"Department goal: {dept['mission']} Measured by: {dept['kpi']}.",
             "Rules: " + "; ".join(ag["guardrails"]) + "."]
    if ag["key"] == "support_agent" and faq:
        lines.append("Policies you may quote: " + " | ".join(f"{k}: {v}" for k, v in faq.items()))
    return "\n".join(lines)

def generate(business):
    deps = _playbook(business)
    inputs = _demo_inputs(business)
    for d in deps:
        for a in d["agents"]:
            a["instructions"] = _instructions(business, d, a)
            a["demo_input"] = inputs[a["key"]]
    return deps

# ------------------------------------------------------------------ builds
def _clean_business(p, demo):
    def v(k, dflt="", n=160):
        x = p.get(k); x = re.sub(r"\s+", " ", str(x)).strip()[:n] if isinstance(x, str) else ""
        return scrub(x) or dflt
    name = v("name", "", 80)
    if not name: raise ValueError("Give the business a name")
    if demo and "(DEMO)" not in name: name = f"{name} (DEMO)"
    b = {"name": name, "niche": v("niche", "coaching"), "offer": v("offer", "the main programme"), "price": v("price", "price on the call", 30),
         "audience": v("audience", "the people it helps"), "outcome": v("outcome", "the result they're after"), "mechanism": v("mechanism", "the method"),
         "event": v("event", "the free class"), "when": v("when", "this week", 60), "cta": v("cta", "watch the free class"), "channels": v("channels", "Instagram and a free event")}
    faq = p.get("faq") if isinstance(p.get("faq"), dict) else {}
    b["faq"] = {re.sub(r"\W+", "_", str(k))[:30]: scrub(str(x))[:400] for k, x in list(faq.items())[:10] if str(x).strip()} or {
        "refund": "Refund questions go to a person on the team.", "schedule": f"Ask the team about the weekly time {b['offer']} takes.", "start": "Ask the team for the next start date."}
    return b

def build(preset=None, business=None, by="owner"):
    demo = not _real()
    if preset:
        if preset not in PRESETS: raise ValueError("Unknown demo business")
        if not demo: raise ValueError("The fictional businesses are only in the pitch demo workspace")
        b = json.loads(json.dumps(PRESETS[preset]))
    else:
        b = _clean_business(business or {}, demo)
    t0 = time.time()
    deps = generate(b)
    bid = db.x("INSERT INTO biz_builds(preset,business,departments,demo,by,created) VALUES(?,?,?,?,?,?)",
               (preset or "", json.dumps(b), json.dumps(deps), int(demo), by, time.time()))
    db.audit(by, "departments_built", f"build:{bid}", f"{b['name']}: {len(deps)} departments, {sum(len(d['agents']) for d in deps)} agents (nothing sent)")
    return {**get(bid), "ms": int((time.time() - t0) * 1000)}

def get(bid):
    r = db.q("SELECT * FROM biz_builds WHERE id=? AND archived=0", (bid,), one=True)
    if not r: raise KeyError(bid)
    runs = db.q("SELECT agent, run_id, created, ai FROM biz_agent_runs WHERE build_id=? ORDER BY id DESC", (bid,))
    last = {}
    for x in runs: last.setdefault(x["agent"], {"run_id": x["run_id"], "created": x["created"], "ai": x["ai"]})
    deps = json.loads(r["departments"])
    return {"id": r["id"], "preset": r["preset"], "demo": bool(r["demo"]), "business": json.loads(r["business"]), "departments": deps,
            "agents": sum(len(d["agents"]) for d in deps), "last_runs": last, "created": r["created"],
            "generated_by": "Department playbooks + this business's profile (rules, no AI call). Agents run with a live AI pass."}

def catalogue():
    demo = not _real()
    rows = db.q("SELECT id, business, created FROM biz_builds WHERE demo=? AND archived=0 ORDER BY id DESC LIMIT 10", (int(demo),))
    return {"presets": [{"key": k, **{x: p[x] for x in ("name", "niche", "offer", "audience")}} for k, p in PRESETS.items()] if demo else [],
            "builds": [{"id": r["id"], "name": json.loads(r["business"])["name"], "created": r["created"]} for r in rows],
            "ai": ai_status(), "demo": demo}

def reset(by="owner"):
    """Pitch demo only: archive every builder build so the demo starts from "pick a business", and clear the builder's undecided DEMO drafts
    from the demo queue. Runs, decided queue items and the audit log are kept."""
    if _real(): raise PermissionError("Reset is for the pitch demo workspace only")
    builds = db.q("SELECT COUNT(*) n FROM biz_builds WHERE demo=1 AND archived=0", one=True)["n"]
    db.x("UPDATE biz_builds SET archived=1 WHERE demo=1 AND archived=0")
    # the builder's own DEMO drafts that nobody decided on leave the queue so the next demo starts clean (decided ones stay as history)
    items = db.q("SELECT COUNT(*) n FROM queue WHERE demo=1 AND agent LIKE 'dept_%' AND status IN ('pending','blocked_guardrail') AND meta LIKE '%\"dept_agent\"%'", one=True)["n"]
    db.x("DELETE FROM queue WHERE demo=1 AND agent LIKE 'dept_%' AND status IN ('pending','blocked_guardrail') AND meta LIKE '%\"dept_agent\"%'")
    db.audit(by, "departments_demo_reset", "builder", f"archived {builds} demo builds, cleared {items} undecided demo drafts")
    return {"ok": True, "builds_archived": builds, "drafts_cleared": items}

# ------------------------------------------------------------------ AI gate (existing approved budget; never changed here)
_calls = {"day": "", "n": 0}; _cl = threading.Lock()
def ai_status():
    from . import llm, settings
    if os.environ.get("OPERATOR_BUILDER_AI", "1") == "0": return {"on": False, "why": "switched off for the builder (OPERATOR_BUILDER_AI=0)"}
    try:
        with db.use(db.DB):
            bud = int(settings.get("ai_token_budget", 0) or 0); ok = bud > 0 and llm.available()
    except Exception:
        return {"on": False, "why": "AI unavailable"}
    if not ok: return {"on": False, "why": "AI budget is 0 or the model is unreachable: agents run on their rules drafts"}
    blk = llm.spend_block_reason()   # Package 42: the mandatory spend gate, said plainly instead of a silent rules draft
    if blk: return {"on": False, "why": f"AI spend blocked: {blk}. Agents run on their rules drafts (labelled, not AI)."}
    day = time.strftime("%Y-%m-%d")
    used = _calls["n"] if _calls["day"] == day else 0
    if used >= BUILDER_DAILY_CALLS: return {"on": False, "why": f"builder's daily cap of {BUILDER_DAILY_CALLS} AI calls reached"}
    return {"on": True, "why": f"live model pass on the owner's existing approved budget ({used}/{BUILDER_DAILY_CALLS} builder calls today)"}

def _ai_pass(system, user, deadline=None):
    """One model call with a hard wall-clock deadline (stage-safe). Returns (json|None, info)."""
    from . import llm
    st = ai_status()
    if not st["on"]: return None, {"used": False, "reason": st["why"]}
    deadline = deadline or AI_DEADLINE
    box = {}
    def call():
        try:
            with db.use(db.DB): box["r"] = llm.chat(system, user, json_mode=True, temperature=0.4, max_tokens=1600)
        except Exception as e: box["e"] = e
    with _cl:
        day = time.strftime("%Y-%m-%d")
        if _calls["day"] != day: _calls.update(day=day, n=0)
        _calls["n"] += 1
    t = time.time(); th = threading.Thread(target=call, daemon=True); th.start(); th.join(deadline)
    ms = int((time.time() - t) * 1000)
    if th.is_alive(): return None, {"used": False, "reason": f"AI took longer than {int(deadline)} s: rules draft used", "ms": ms}
    if "e" in box: return None, {"used": False, "reason": llm.friendly(box["e"]) if isinstance(box["e"], llm.LLMError) else "AI error: rules draft used", "ms": ms}
    out = box["r"][0]
    return out, {"used": True, "ms": ms, "model": __import__("operator_ai.config", fromlist=["x"]).LLM_MODEL}

# ------------------------------------------------------------------ rules drafts (real code paths; Studio templates where they exist)
def _studio_brief(b):
    return {"business": b["name"], "audience": b["audience"], "outcome": b["outcome"], "mechanism": b["mechanism"], "cta": b["cta"],
            "event": b["event"], "when": b["when"], "offer": f"{b['offer']}, {b['price']}", "format": "9:16 short, 30-40 s", "proof": ""}

def _drafts(key, b, inp):
    from . import studio
    S = lambda dom: studio._assets(dom, _studio_brief(b))
    out = []
    def add(title, body, kind, rubric, recipient="-", prospect=False, client_asset=False, report=False, channel="draft", escalate=False):
        out.append(dict(title=title, body=body.strip(), kind=kind, rubric=rubric, recipient=recipient, prospect=prospect, client_asset=client_asset, report=report, channel=channel, escalate=escalate))
    if key == "ad_copywriter":
        for a in S("ads"):
            add(a["title"], a["body"], "ad copy" if a["kind"] == "ad copy" else "ad test plan", "generic", channel="meta_ads_draft (not connected)", client_asset=a["kind"] == "ad copy")
    elif key == "ad_analyst":
        rows = inp["rows"]; lines = []; best = None
        for r in rows:
            ctr = 100 * r["clicks"] / r["impressions"]; cpl = r["spend"] / max(r["leads"], 1); cpb = r["spend"] / max(r["booked"], 1)
            r2 = {**r, "ctr": round(ctr, 2), "cpl": round(cpl, 2), "cpb": round(cpb, 2)}
            if best is None or cpb < best["cpb"]: best = r2
            verdict = "keep and give it the next test" if r["booked"] >= 5 and ctr >= 1.2 else ("rewrite the hook (people scroll past)" if ctr < 1.2 else "keep watching: too few booked calls to judge")
            lines.append(f"- DEMO {r['ad']}: spend ${r['spend']}, CTR {ctr:.2f}%, {r['leads']} leads (${cpl:.2f} per lead), {r['booked']} booked (${cpb:.2f} per booked call). Read: {verdict}.")
        body = ("Last 7 days, as recorded in the practice ad account:\n" + "\n".join(lines) +
                f"\n\nDEMO best by cost per booked call: {best['ad']} (${best['cpb']:.2f}).\nProposals (PAUSED, owner approves each): 1) write two new variants of the best angle; "
                "2) pause the weakest angle only after it has had the same spend as the others; 3) change one thing at a time.\nNothing here is a forecast, and nothing was changed in any ad account.")
        add("7-day ad read", body, "ad report", "generic", channel="internal", report=True)
    elif key == "webinar_writer":
        for a in S("webinars"): add(a["title"], a["body"], a["kind"], a["rubric"], client_asset=True)
    elif key == "vsl_writer":
        body = (f"VSL: {b['offer']} for {b['audience']}\n\n1. Hook: we help {b['audience']} {b['outcome']}, and in the next few minutes you'll see how.\n"
                f"2. Credibility: two true lines on who runs {b['name']} and how long they've worked with {b['audience']} (written by the owner before approval).\n"
                f"3. The opportunity: most people in this spot try harder with the same plan. The shift is changing the plan, not the effort.\n"
                f"4. The offer: inside {b['offer']} you'll get {b['mechanism']}, step by step, with support each week. Here's how it works week by week.\n"
                f"5. Objections: you might be thinking you don't have the time, or that you've tried before. Here is what's different.\n"
                f"6. Who it's for, and who it's not for: it's for {b['audience']}. It's not for anyone looking for a quick fix.\n"
                f"7. Testimonials: only real clients who have given permission (slot left for the owner to fill with real ones).\n"
                f"8. Price, stated plainly: {b['price']}.\n9. Call to action: book a call to see if it fits.\n\nSo if this sounds like you, remember: one step, book the call.")
        add("VSL script", body, "vsl script", "vsl_script", client_asset=True)
    elif key == "dm_setter":
        faq = b.get("faq") or {}
        for m in inp["messages"]:
            t = m["text"].lower()
            if "much" in t or "price" in t or "cost" in t:
                r = f"Good question. It depends on what you need, so we go through that on a short call where you'll see exactly what's included. What's the main thing you want to sort out right now?"
            elif "tried" in t or "gave up" in t or "different" in t:
                r = f"That's really common, and it's usually the plan that breaks, not you. {b['mechanism'].capitalize()} is built around the week you actually have. What made you stop last time?"
            else:
                r = f"Thanks for asking. {faq.get('schedule', 'It fits around a normal week.')} It's built for {b['audience']}. What's your goal for the next three months?"
            add(f"Reply to {m['from']}", r, "dm reply", "generic", recipient=m["from"], prospect=True, channel="instagram_dm (practice)")
    elif key == "followup":
        for l in inp["leads"]:
            if "didn't attend" in l["stage"]:
                body = f"The replay of {b['event']} is ready. The one idea most people took away: {b['mechanism']} starts with changing the plan before adding effort. Here's the 3-minute clip of that part."
                add(f"Value follow-up to {l['name']}", body, "follow-up", "follow_up", recipient=l["name"], prospect=True)
            elif "booked" in l["stage"]:
                body = (f"Right after booking (short video from the coach): thanks for booking, here's what we'll cover and why it's worth turning up.\n"
                        f"24 hours before (text): Tomorrow's call is about your plan for {b['outcome']}. Reply YES so we know you're coming.\n"
                        f"1 hour before (text): See you soon. Bring your one biggest question; you'll walk away with a next step either way.")
                add(f"Show-up reminders for {l['name']}", body, "show-up sequence", "show_up_sequence", recipient=l["name"], client_asset=True)
            else:
                body = f"Here's a short breakdown based on what you said on the call: week one and week two of {b['mechanism']}, laid out around your schedule. Have a look when you have a minute; happy to answer anything on it."
                add(f"Value follow-up to {l['name']}", body, "follow-up", "follow_up", recipient=l["name"], prospect=True)
    elif key == "content_planner":
        days = [("Mon", "Belief", f"Why {b['audience']} stall: it's the plan, not effort"), ("Tue", "Objection", "'I don't have time': what a realistic week looks like"),
                ("Wed", "Decision", f"Who {b['offer']} is for, and who it isn't for"), ("Thu", "Belief", f"{b['mechanism'].capitalize()} in three steps"),
                ("Fri", "Objection", "'I've tried before': what's different this time"), ("Sat", "Decision", f"What happens at {b['event']}"), ("Sun", "Belief", "One mistake to stop this week")]
        for d, job, topic in days[:3]:
            add(f"{d}: {job} post", f"{topic}\n\nOne idea, explained in three short lines for {b['audience']}.\nShow it, don't just say it: a real example from the week.\n\nComment PLAN and we'll send the free one-page plan.", "content post", "content_post", client_asset=True)
        add("Rest of the week", "\n".join(f"{d}: {job} - {topic}" for d, job, topic in days[3:]), "content plan", "generic", channel="internal")
    elif key == "short_form":
        for a in S("creatives"):
            if a["title"].startswith("Shot list"):
                add("Short-form script", f"Stop {b['outcome'].split(' without ')[0]} the hard way\n\n" + a["body"] + "\n\nComment PLAN for the free one-page plan.", "content post", "content_post", client_asset=True)
            else: add(a["title"], a["body"], a["kind"], "generic", channel="internal")
    elif key == "support_agent":
        faq = b.get("faq") or {}
        for tk in inp["tickets"]:
            t = tk["text"].lower()
            if any(w in t for w in ("lawyer", "liable", "legal", "sue")):
                add(f"Escalation: {tk['from']}", f"ESCALATED to a person (legal question). Draft holding reply: Thanks for asking. A member of the team will reply to this personally today.", "support escalation", "generic", recipient=tk["from"], channel="support (practice)", escalate=True)
            elif "refund" in t:
                add(f"Escalation: {tk['from']}", f"ESCALATED to a person (refund request; the policy is quoted for them, the decision is theirs). Policy: {faq.get('refund', 'see the refund policy')}\nDraft holding reply: Thanks for telling us. A member of the team will sort this with you today.", "support escalation", "generic", recipient=tk["from"], channel="support (practice)", escalate=True)
            else:
                k = next((k for k in faq if k in t or (k == "schedule" and any(w in t for w in ("time", "week", "hours")))), None)
                ans = faq.get(k) if k else None
                body = (f"Thanks for asking. {ans}" if ans else "Thanks for asking. I'm passing this to the team so you get the right answer today.")
                add(f"Answer to {tk['from']}", body, "support reply", "generic", recipient=tk["from"], channel="support (practice)", escalate=not ans)
    elif key == "onboarding":
        add("Welcome message", f"Welcome to {b['offer']}, Jo. You said you want to stop starting and stopping, so week one is deliberately small: three short sessions and one check-in. Here's your first-week plan.", "welcome", "generic", recipient="Jo H. (DEMO)", client_asset=True)
        add("First-week checklist", f"[ ] Day 1: set up access and pick your three session times\n[ ] Day 2: first session of {b['mechanism']}\n[ ] Day 4: second session\n[ ] Day 6: third session\n[ ] Day 7: check-in: what did you do, what got in the way, what will you change?", "checklist", "generic", recipient="Jo H. (DEMO)", client_asset=True)
    return out

AI_SYSTEM = ("You are an AI agent inside a business's department. Rewrite each draft so it sounds like a sharp human on this business's team, "
             "specific to the business and its customers, keeping the same purpose and structure. Default tone (the programme's voice, unless the "
             "business's own brand voice is given): direct and warm, plain words, short punchy sentences, 'you' not 'customers', confident, one clear "
             "next step at the end; no corporate filler ('we are delighted', 'please do not hesitate'). Never name the course owner or any author. Hard rules: never invent results, testimonials, "
             "statistics, names or credentials; no income claims, no guarantees, no fake urgency; keep the same numbers exactly; do not add links; "
             "never use the words fee, cost (except 'cost per'), price, pricing, investment or discount in DMs, follow-ups or support replies; "
             "no 'just checking in' or 'following up'; at most one question in a DM; keep 'ESCALATED' items as escalations. "
             'Return JSON: {"items": [{"title": "...", "body": "..."}]} with exactly one item per draft, in the same order.')

def review(a):
    s = critique.score(a["body"], a["rubric"])
    g = guardrails.check(f"{a['title']}\n{a['body']}", prospect=a["prospect"], report=a["report"], client_asset=a["client_asset"])
    return {"score": s["score"], "pass_bar": s["pass_bar"], "rubric": s["label"], "passed": s["passed"] and not g["blocked"], "blocked": g["blocked"],
            "failing": [{"label": f.get("label"), "fix": f.get("fix"), "blocking": f.get("blocking", False)} for f in s["failing"]][:6],
            "flags": [{"rule": f["rule"], "match": f["match"]} for f in g["flags"]][:6],
            "sources": [r["source"].get("title") for r in s["rules"] if isinstance(r.get("source"), dict) and r["source"].get("title")][:3]}

def _find(build, agent_key):
    for d in build["departments"]:
        for a in d["agents"]:
            if a["key"] == agent_key: return d, a
    raise KeyError(agent_key)

def run_agent(bid, agent_key, by="owner", _started=None):
    build = get(bid); dept, ag = _find(build, agent_key); b = build["business"]; demo = build["demo"]
    run = Run(f"dept_{dept['key']}", f"{ag['name']} · {b['name']}", {"build": bid, "agent": agent_key, "business": b["name"]}, subject=f"build:{bid}")
    if _started: _started(run.id)
    run.plan(["Load the DEMO input", "Draft from the department playbook (rules)", f"AI pass tailored to the business ({int(AI_DEADLINE)} s limit)", "Review: rubric + guardrails", "Queue for approval (nothing sent)"])
    inp = run.tool("load_demo_input", {"agent": agent_key}, lambda: ag["demo_input"], plan_idx=0, summarize=lambda x: x.get("label"))
    drafts = run.tool("rules_draft", {"agent": agent_key}, lambda: _drafts(agent_key, b, inp), plan_idx=1, summarize=lambda x: f"{len(x)} drafts")
    user = (f"AGENT INSTRUCTIONS:\n{ag['instructions']}\n\nDEMO INPUT:\n{json.dumps(inp)[:3000]}\n\nDRAFTS:\n" +
            json.dumps([{"title": d["title"], "body": d["body"]} for d in drafts])[:9000])
    run.mark(2, "doing")
    t0 = time.time(); res, info = _ai_pass(AI_SYSTEM, user)
    run.trace["steps"].append({"tool": "ai_pass", "input": {"model_call": True}, "status": "ok" if info["used"] else "fallback",
                               "output": "live model rewrite" if info["used"] else info["reason"], "ms": int((time.time() - t0) * 1000)})
    run.mark(2, "done" if info["used"] else "fallback"); run._save()
    if info["used"]: run.llm_used.append("ai_pass")
    items = (res or {}).get("items") if isinstance(res, dict) else None
    final = []
    for i, d in enumerate(drafts):
        ai_body = None
        if isinstance(items, list) and i < len(items) and isinstance(items[i], dict) and isinstance(items[i].get("body"), str) and items[i]["body"].strip():
            ai_body = scrub(items[i]["body"].strip())[:4000]
        if d.get("escalate"): ai_body = ai_body if ai_body and "ESCALATED" in ai_body else None   # escalations keep their marker
        cand = {**d, "body": ai_body} if ai_body else d
        r = review(cand); source = "ai" if ai_body else "rules"; note = ""
        if ai_body and r["blocked"]:
            r2 = review(d)
            if not r2["blocked"]:
                cand, r, source, note = d, r2, "rules", "AI draft held by a guardrail (" + "; ".join(f["rule"] for f in review({**d, "body": ai_body})["flags"][:2]) + "), rules draft used"
        final.append((cand, r, source, note))
    run.mark(3, "done")
    out = []
    for cand, r, source, note in final:
        meta = {"department": dept["key"], "dept_agent": agent_key, "build": bid, "prospect_facing": cand["prospect"], "client_asset": cand["client_asset"],
                "report": cand["report"], "opener": False, "prior_contact": "reply to an inbound message" if cand["kind"] == "dm reply" else ("existing lead in the pipeline" if cand["kind"] == "follow-up" else None),
                "review": {k: r[k] for k in ("score", "passed", "rubric")}, "source": source, "escalate": cand.get("escalate", False), "transport": "none (approval only)"}
        meta = {k: v for k, v in meta.items() if v is not None}
        qid = db.enqueue(run.id, f"dept_{dept['key']}", cand["kind"], cand["channel"], cand["recipient"], cand["title"], cand["body"], meta=meta, demo=demo)
        stq = (db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True) or {}).get("status") if qid else "not_queued"   # c87 E-15
        if not qid: note = db.NOT_QUEUED
        out.append({"title": cand["title"], "body": scrub(cand["body"]), "kind": cand["kind"], "recipient": cand["recipient"], "source": source, "note": note,
                    "escalate": cand.get("escalate", False), "review": r, "queue_id": qid, "queue_status": stq})
    run.mark(4, "done")
    ai = {"used": info["used"], "ms": info.get("ms"), "reason": info.get("reason", ""), "model": info.get("model", "")}
    db.x("INSERT INTO biz_agent_runs(build_id,agent,run_id,created,ai) VALUES(?,?,?,?,?)", (bid, agent_key, run.id, time.time(), json.dumps(ai)))
    return run.finish({"agent": ag["name"], "department": dept["name"], "business": b["name"], "demo": demo, "input": inp, "ai": ai, "assets": out,
                       "passed": sum(1 for a in out if a["review"]["passed"]), "held": sum(1 for a in out if a["queue_status"] == "blocked_guardrail"), "sent": 0,
                       "note": "Drafts only. Every item is in the approval queue; nothing was sent, posted or written to any account."})
