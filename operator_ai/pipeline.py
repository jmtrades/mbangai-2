"""Job handlers, burst lead qualification, scale seeding and the one-button end-to-end demo run."""
import json, random, time, uuid
from . import db, jobs, auth
from .runtime import Run

@jobs.handler("qualify_lead")
def _qualify(p):
    from .agents import sales
    l = db.q("SELECT * FROM leads WHERE id=?", (p["lead_id"],), one=True)
    if not l: return {"skipped": "no lead"}
    if not jobs.still_mine(): return {"skipped": "reaped: another run owns this job"}   # hardening3
    if l["status"] and l["status"].startswith("routed") and l.get("score") is not None:   # idempotent: already done
        return {"skipped": "already routed", "lead_id": l["id"]}
    o = sales.run({"id": l["id"], "name": l["name"], "email": l["email"], "source": l["source"], "message": l["message"], "answers": json.loads(l["answers"] or "{}"), "demo": l["demo"]},
                  burst={"use_ai": p.get("use_ai", True), "batch": p.get("batch")})
    if o.get("opted_out"): return {"lead_id": l["id"], "opted_out": True}   # c87 AJ-7: opted out -> stopped, not an error to retry
    return {"lead_id": l["id"], "score": o["score"]["score"], "tier": o["score"]["tier"], "assigned": o["routing"]["assigned_to"]}

BUSINESSES = ["high-ticket business coach", "fitness coaching programme", "sales coaching programme", "executive coach", "relationship coach", "agency-owner mentor",
              "real estate investing coach", "health coach group programme", "trading education programme", "mindset coaching programme"]
# ICP (Junior, 14:16): high-ticket coaches at 40k-400k/month stated revenue. ~10% small leads stay in the mix (internal data only).
ICP_REVENUE = [40000, 50000, 60000, 75000, 90000, 120000, 150000, 180000, 220000, 260000, 320000, 400000]
SMALL_REVENUE = [0, 4000, 15000, 25000]
SMALL_SHARE = 0.05   # a few small leads stay in to show the guardrail (no figure -> owner writes line 1)
# Fictional DEMO brands (prefix + niche suffix). Used only on DEMO leads.
BRAND_PREFIX = "Brightforge Kestrel Tidewell Oakcrest Harbourline Northvale Emberly Silverbirch Fernhill Copperleaf Lumenway Stonefield Wrenmoor Ashgrove Bluefen".split()
NICHE_SUFFIX = {"high-ticket business coach": "Business Coaching", "fitness coaching programme": "Fitness Coaching", "sales coaching programme": "Sales Academy",
                "executive coach": "Leadership", "relationship coach": "Relationship Coaching", "agency-owner mentor": "Agency Mentors",
                "real estate investing coach": "Property Academy", "health coach group programme": "Health Collective", "trading education programme": "Trading School",
                "mindset coaching programme": "Mindset Lab"}
def demo_brand(rnd, business): return f"{rnd.choice(BRAND_PREFIX)} {NICHE_SUFFIX.get(business, 'Coaching')}"
BOTTLENECKS = ["no-shows on booked calls", "not enough booked calls from ads", "low close rate on sales calls", "leads go cold after the form", "can't find clients",
               "webinar attendance is low", "money", "", "ads stopped working after an update", "too many unqualified leads"]
FIRST = "Ada Ben Cleo Dan Eve Finn Gia Hugo Isla Jay Kim Leo Mia Ned Ola Pia Rex Sia Tom Uma Vic Wes Xan Yara Zed".split()
LAST = "Abbott Banks Carver Dalton Ellis Foster Grant Hale Irwin Jensen Kerr Lowe Marsh Nolan Orton Pryce Quinn Rowe Stone Tate Upton Vance Wells Xu Young Zane".split()
def demo_name(i): return f"{FIRST[i % len(FIRST)]} {LAST[(i // len(FIRST)) % len(LAST)]} (DEMO)"

def make_leads(n, batch, seed=None):
    rnd = random.Random(seed); ids = []
    rows = []
    for i in range(n):
        nm = f"{FIRST[i % len(FIRST)]} {rnd.choice(LAST)} (DEMO)"
        biz = rnd.choice(BUSINESSES)
        a = {"business": biz, "brand": demo_brand(rnd, biz), "revenue": rnd.choice(SMALL_REVENUE) if rnd.random() < SMALL_SHARE else rnd.choice(ICP_REVENUE), "capital": rnd.choice(["yes", "some", "no"]),
             "timeline": rnd.choice(["now", "1-3 months", "later"]), "decision": rnd.choice(["yes", "shared", "no"]), "bottleneck": rnd.choice(BOTTLENECKS)}
        rows.append((nm, f"{batch}.{i}.demo@example.invalid", "burst DEMO", "DEMO inbound form", json.dumps(a), None, None, "new", time.time(), 1))
    with db._lock, db.conn() as c:
        c.executemany("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
        ids = [r[0] for r in c.execute("SELECT id FROM leads WHERE email LIKE ? ORDER BY id", (f"{batch}.%",))]
    return ids

def burst(n=500, use_ai=True):
    batch = "burst_" + uuid.uuid4().hex[:6]
    ids = make_leads(n, batch)
    for lid in ids: jobs.enqueue("qualify_lead", {"lead_id": lid, "use_ai": use_ai, "batch": batch}, idem_key=f"qualify:{batch}:{lid}", batch=batch)
    db.audit("owner", "burst_started", batch, f"{n} DEMO leads, ai={use_ai}")
    return {"batch": batch, "leads": len(ids)}

def burst_report(batch):
    st = jobs.batch_status(batch)
    tiers = db.q("SELECT tier, COUNT(*) n FROM leads WHERE email LIKE ? AND tier IS NOT NULL GROUP BY tier", (f"{batch}.%",))
    routed = db.q("SELECT status, COUNT(*) n FROM leads WHERE email LIKE ? AND status LIKE 'routed:%' GROUP BY status ORDER BY n DESC", (f"{batch}.%",))
    total = sum(st["counts"].values()); done = st["counts"].get("done", 0) + st["counts"].get("failed", 0)
    el = (st["last_finished"] or time.time()) - (st["started"] or time.time()) if done else time.time() - (st["started"] or time.time())
    return {**st, "total": total, "done": done, "elapsed_s": round(el, 1), "per_min": round(done / el * 60, 1) if el > 0 and done else 0,
            "tiers": {t["tier"]: t["n"] for t in tiers}, "routed_to": {r["status"][7:]: r["n"] for r in routed}}

def seed_scale(students=2000, leads=300, seed=11):
    """~2,000 DEMO students with 4 weeks of check-ins, a few hundred DEMO leads, DEMO staff users. Idempotent."""
    auth.init()
    if db.q("SELECT COUNT(*) n FROM users", one=True)["n"] == 0:
        auth.create_user("owner_demo", "owner", "Owner (DEMO)")
        for i in range(1, 6): auth.create_user(f"coach_demo_{i}", "coach", f"Coach {i} (DEMO)")
        for i in range(1, 5): auth.create_user(f"setter_demo_{i}", "setter", f"Setter {i} (DEMO)")
        for i in range(1, 3): auth.create_user(f"closer_demo_{i}", "closer", f"Closer {i} (DEMO)")
        auth.create_user("student_demo", "student", "Ava Linton (DEMO)", student_id=1)
    have = db.q("SELECT COUNT(*) n FROM students", one=True)["n"]
    if have >= students: return {"students": have}
    try: db.x("ALTER TABLE students ADD COLUMN coach TEXT")
    except Exception: pass
    rnd = random.Random(seed); niches = ["dental clinics", "roofers", "fitness coaches", "B2B SaaS", "med spas", "law firms", "physio clinics", "real estate", "e-commerce", "solar"]
    import datetime as dt
    today = dt.date.today(); srows, start_id = [], (db.q("SELECT MAX(id) m FROM students", one=True)["m"] or 0) + 1
    for i in range(students - have):
        sid = start_id + i; ago = rnd.choice([1, 2, 3, 4, 5, 6, 8, 12, 16, 25])
        srows.append((sid, f"{rnd.choice(FIRST)} {chr(65 + rnd.randint(0, 25))}{sid} (DEMO)", f"s{sid}.demo@example.invalid", rnd.choice(niches), "growth operator offer",
                      (today - dt.timedelta(days=rnd.randint(10, 120))).isoformat(), "active", "first client", (today - dt.timedelta(days=ago)).isoformat(), 1, f"coach_demo_{sid % 5 + 1}"))
    crows = []
    for s in srows:
        base = rnd.choice([20, 40, 80, 120, 160]); mood = rnd.choice([2, 3, 3, 4, 4, 5])
        for w in range(4):
            b = rnd.randint(0, max(1, base // 20)); crows.append((s[0], (today - dt.timedelta(days=(today - dt.date.fromisoformat(s[8])).days + 7 * w)).isoformat(),
                         max(0, base + rnd.randint(-15, 15)), b, rnd.randint(0, b), 1 if rnd.random() < .05 else 0, 0, "DEMO", max(1, min(5, mood + rnd.randint(-1, 1))), 1))
    with db._lock, db.conn() as c:
        c.executemany("INSERT INTO students(id,name,email,niche,offer,joined,stage,goal,last_checkin,demo,coach) VALUES(?,?,?,?,?,?,?,?,?,?,?)", srows)
        c.executemany("INSERT INTO checkins(student_id,week,outreach,calls_booked,calls_shown,clients,revenue,blockers,mood,demo) VALUES(?,?,?,?,?,?,?,?,?,?)", crows)
    if db.q("SELECT COUNT(*) n FROM leads", one=True)["n"] < leads: make_leads(leads, "seed", seed)
    db.audit("system", "seeded_scale_demo", "", f"{len(srows)} DEMO students, {len(crows)} check-ins")
    return {"students": students, "checkins": len(crows)}

def demo_run(_started=None):
    """One button: lead comes in -> sales agent -> onboarding -> ads built (mock, PAUSED) -> webinar ops -> reporting. Every step is a child run."""
    from .agents import sales, onboarding, ads_ops, webinar_ops, accountability
    r = Run("demo", "End-to-end DEMO run", {})
    if _started: _started(r.id)
    r.plan(["New DEMO lead arrives -> Sales Agent qualifies, drafts, routes", "Lead becomes a student -> Onboarding Agent builds the 30/60/90 plan",
            "Ads Ops builds a Thunder Dome test on the MOCK ad account (all PAUSED) and queues live changes", "Webinar Ops forecasts, drafts sequences, hands hot attendees to sales",
            "Reporting: Accountability sweep + owner digest"])
    child = {}
    lead = {"name": "Morgan Hale (DEMO)", "email": "morgan.demo@example.invalid", "source": "Demo run", "message": "Saw the webinar ad. Can you help us fill calls?", "demo": 1,
            "answers": {"business": "High-ticket fitness coaching programme", "brand": "Kestrel Lane Fitness", "revenue": 260000, "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "lots of no-shows on booked calls"}}
    prev = db.q("SELECT id FROM leads WHERE email=? AND source='Demo run' ORDER BY id LIMIT 1", (lead["email"],), one=True)
    if prev: lead["id"] = prev["id"]   # re-runs reuse the one DEMO lead (no duplicate rows in the lead list)
    o = r.tool("agent.sales", {"lead": lead["name"]}, lambda: sales.run(lead), plan_idx=0, summarize=lambda o: {"score": o["score"], "routing": o["routing"]}); child["sales"] = o
    o = r.tool("agent.onboarding", {}, lambda: onboarding.run({"name": "Morgan Hale (DEMO)", "email": lead["email"], "niche": "high-ticket fitness coaching", "offer": "webinar-to-call funnel",
               "goal": "fill booked calls and cut no-shows", "experience": "runs a 1:1 online fitness coaching business, about 40 clients", "hours_per_week": "10", "demo": True}), plan_idx=1, summarize=lambda o: {"student_id": o["student_id"], "queued": o["queued"]}); child["onboarding"] = o
    o = r.tool("agent.ads_ops", {"adapter": "mock"}, lambda: ads_ops.run(brief="DEMO Kestrel Lane Fitness: webinar registrations + booked strategy calls", mode="build"), plan_idx=2,
               summarize=lambda o: [(a["op"], a["status"]) for a in o["actions"]]); child["ads"] = o
    o = r.tool("agent.webinar_ops", {}, lambda: webinar_ops.run({"title": "DEMO: How coaches fill their calendar without discounting", "registrants": 140, "days_left": 6, "daily_registrations": 30, "show_rate": .3, "length_min": 75}),
               plan_idx=3, summarize=lambda o: {"forecast": o["forecast"]["expected"], "handoff": len(o["handoff"])}); child["webinar"] = o
    o = r.tool("agent.accountability", {}, lambda: accountability.run(limit=300), plan_idx=4, summarize=lambda o: {"at_risk": o["at_risk"]}); child["report"] = o
    kids = {k: v.get("_run_id") for k, v in child.items()}
    used = {k: json.loads((db.q("SELECT llm FROM runs WHERE id=?", (rid,), one=True) or {}).get("llm") or "[]") for k, rid in kids.items()}
    ai_full = all(used.values())
    from . import settings as _st, llm as _llm
    cached = None
    if not ai_full:   # AI unavailable for some steps (e.g. credits): point the UI at the last full-AI demo run, clearly labelled as cached
        cached = _st.get("demo_cache")
        if cached: r.note(f"AI unavailable for: {[k for k, v in used.items() if not v]}. Showing the last full-AI demo run (run #{cached['run_id']}) alongside this rules-only run.")
    out = {"children": kids, "ai_steps": {k: bool(v) for k, v in used.items()}, "ai_full": ai_full, "ai_status": _llm.status(), "cached_ai_run": cached, "summary": {
        "lead": child["sales"]["score"], "routing": child["sales"]["routing"], "plan_30": child["onboarding"]["plan"].get("days_30", [])[:3],
        "ads_actions": [(a["op"], a["status"]) for a in child["ads"]["actions"]], "webinar_forecast": child["webinar"]["forecast"]["expected"],
        "hot_handoffs": sum(h["heat"] >= 60 for h in child["webinar"]["handoff"]), "digest": child["report"]["digest"][:1500]}}
    if ai_full:
        _st.put("demo_cache", {"run_id": r.id, "ts": time.time(), "children": kids, "summary": out["summary"]}, "system")
    return r.finish(out)
