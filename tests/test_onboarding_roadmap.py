"""Package 19: member onboarding -> phased roadmap adapted to the member's real assets, team owners, readiness and resource limits.
Two contrasting members get distinct tasks/owners/first phase; a phase whose host/booking/ad account is absent is BLOCKED with a reason;
missing required intake produces an explicit list and blocks "done"; a corrected step re-derives the roadmap; repeats never duplicate
milestones or the welcome draft; the kickoff calendar item is a REQUEST placeholder; nothing is sent. Run on its own (own demo DB)."""
import re
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

PW = "Roadmap-test-pw-19"
DATE_OR_PROMISE = re.compile(r"within (?:the first )?24 ?h|within 24 hours|launch(?:es|ing)? (?:on|by) |\b20\d\d-\d\d-\d\d\b|\bguaranteed\b|\bby (?:mon|tues|wednes|thurs|fri|satur|sun)day\b", re.I)

# fixture members (DEMO): a solo clinic with real assets, a hosted page and organic channels vs a team agency with no page and paid ads
SOLO = {"business_name": "Northside Physio (DEMO)", "offer": "6-week back pain programme, in clinic", "avatar": "Desk workers in Leeds with back pain",
        "goal_90d": "10 new patients a month", "assets": "Exercise videos, two written testimonials", "website": "https://northside.example",
        "links": "https://cal.example/northside", "channels": "Instagram, referrals", "bottleneck": "No-shows", "tone": "Direct and warm"}
TEAM = {"business_name": "Growth Lab (DEMO)", "offer": "Done-for-you webinar funnels", "avatar": "", "goal_90d": "$20k/mo",
        "team": "Dana (editor), Raj (setter)", "funnel": "webinar + call funnel", "channels": "Facebook ads", "capacity": "5"}

def _text(rm): return " ".join(t for ph in rm["phases"] for t in ph["tasks"]) + " " + rm["note"] + " ".join(rm["constraints"])

# ---------------------------------------------------------------- pure roadmap (no DB, no HTTP)
def test_two_contrasting_members_get_distinct_tasks_owners_and_first_phase():
    from operator_ai.member_onboard import build_roadmap
    a, b = build_roadmap(SOLO), build_roadmap(TEAM)
    assert [p["id"] for p in a["phases"]] == [p["id"] for p in b["phases"]]            # phases and their order are preserved
    assert a["first_phase"] == "assets" and b["first_phase"] == "intake"                # different starting point
    assert a["owners"] == ["you"] and {"Dana (editor)", "Raj (setter)"} <= set(b["owners"])   # named team owners vs solo
    pa, pb = {p["id"]: p for p in a["phases"]}, {p["id"]: p for p in b["phases"]}
    assert pb["assets"]["owner"] == "Dana (editor)" and pb["funnel"]["owner"] == "Raj (setter)" and pa["assets"]["owner"] == "you"
    assert "Exercise videos" in pa["assets"]["tasks"][0] and "Exercise videos" not in _text(b)   # tasks cite the member's own assets
    assert "Desk workers in Leeds" in _text(a) and "No-shows" in _text(a)
    assert "5 clients a month" in _text(b) and "5 clients" not in _text(a)              # capacity constraint only where given
    assert any("solo" in c for c in a["constraints"]) and any("team" in c for c in b["constraints"])
    assert set(pa["tasks"][0] for pa in a["phases"]) != set(pb["tasks"][0] for pb in b["phases"])

def test_blocked_phase_when_required_account_or_host_absent():
    from operator_ai.member_onboard import build_roadmap
    b = {p["id"]: p for p in build_roadmap(TEAM)["phases"]}
    assert b["funnel"]["status"] == "blocked" and "no website or hosted page" in b["funnel"]["blocked_reason"]
    assert b["traffic"]["status"] == "blocked" and "Facebook ads" in b["traffic"]["blocked_reason"] and "ad spend" in b["traffic"]["blocked_reason"]
    fixed = build_roadmap({**TEAM, "website": "https://growthlab.example", "calendar": "Calendly", "ad_spend": "1500"})
    f = {p["id"]: p for p in fixed["phases"]}
    assert f["funnel"]["status"] == "ready" and f["traffic"]["status"] == "ready" and fixed["blocked"] == []
    assert "1500/month" in f["traffic"]["tasks"][0] and "no increase without approval" in f["traffic"]["tasks"][0]
    # a call funnel with a page but no booking tool is blocked for that reason, not scheduled
    c = {p["id"]: p for p in build_roadmap({**TEAM, "website": "https://growthlab.example"})["phases"]}
    assert c["funnel"]["status"] == "blocked" and "booking tool" in c["funnel"]["blocked_reason"]
    assert build_roadmap({**SOLO, "channels": ""})["blocked"][0]["phase"] == "traffic"

def test_no_dates_or_universal_24h_duration_invented():
    from operator_ai.member_onboard import build_roadmap
    for f in (SOLO, TEAM, {}):
        rm = build_roadmap(f)
        assert not DATE_OR_PROMISE.search(_text(rm)), _text(rm)
        assert "no launch date is promised" in rm["note"]
    empty = build_roadmap({})
    assert empty["first_phase"] == "intake" and set(empty["missing"]) == {"business_name", "offer", "avatar", "goal_90d"}
    assert all(p["unknown"] for p in empty["phases"])          # what is unknown is said, not papered over

# ---------------------------------------------------------------- HTTP flow: missing list, correction, repeats
@pytest.fixture(scope="module")
def env():
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("demo_p19onb.db")
    from operator_ai.app import app
    from operator_ai import auth
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB): auth.create_user("owner-p19", "owner", "Owner", pw="owner-p19-pw-12", demo=False)
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-p19", "password": "owner-p19-pw-12"}).status_code == 200
    code = owner.post("/api/buyers/community", json={"max_uses": 20, "days": 7, "note": "p19"}).json()["code"]
    yield {"app": app, "code": code}

def _member(env, name, email):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(env["app"]); c.__enter__()
    r = c.post("/api/signup", json={"invite": env["code"], "display": name, "email": email, "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return c

def test_missing_required_intake_is_explicit_and_blocks_done(env):
    c = _member(env, "Pat Roadmap", "pat@p19.example"); env["c"] = c
    s = c.get("/api/tenant/onboard").json()
    ids = [m["id"] for m in s["missing"]]
    assert "offer" in ids and "avatar" in ids and "goal_90d" in ids and all(m["label"] and m["step"] for m in s["missing"])
    r = c.post("/api/tenant/onboard", json={"step": "done"})
    assert r.status_code == 400 and "what you sell" in r.json()["detail"] and "Missing:" in r.json()["detail"] and "Who you help" in r.json()["detail"]
    assert c.post("/api/tenant/onboard", json={"step": "business", "data": {"business_name": "Growth Lab (DEMO)", "offer": "Done-for-you webinar funnels"}}).status_code == 200
    r = c.post("/api/tenant/onboard", json={"step": "done"})       # name + offer alone no longer finish: the rest of the required list is named
    assert r.status_code == 400 and "Who you help" in r.json()["detail"] and "90-day goal" in r.json()["detail"]
    assert not c.get("/api/tenant/onboard").json()["done"]

def test_correction_propagates_and_repeat_does_not_duplicate(env):
    c = env["c"]
    assert c.post("/api/tenant/onboard", json={"step": "audience", "data": {"avatar": "Coaches selling webinars"}}).status_code == 200
    g = {"goal_90d": "5 funnel clients", "channels": "Facebook ads", "team": "Dana (editor), Raj (setter)", "funnel": "webinar + call funnel", "capacity": "5"}
    assert c.post("/api/tenant/onboard", json={"step": "goals", "data": g}).status_code == 200
    s1 = c.get("/api/tenant/onboard").json(); rm1 = s1["roadmap"]; ph1 = {p["id"]: p for p in rm1["phases"]}
    assert s1["missing"] == [] and ph1["assets"]["owner"] == "Dana (editor)" and ph1["funnel"]["status"] == "blocked" and ph1["traffic"]["status"] == "blocked"
    # repeat the same step: values replaced, nothing duplicated
    assert c.post("/api/tenant/onboard", json={"step": "goals", "data": g}).status_code == 200
    s2 = c.get("/api/tenant/onboard").json()
    assert s2["roadmap"] == rm1 and s2["answers"]["team"] == g["team"] and str(s2["answers"]["team"]).count("Dana") == 1
    # correction: a hosted page + booking tool unblocks the funnel; a new editor takes over assets; organic channels unblock traffic
    assert c.post("/api/tenant/onboard", json={"step": "brand", "data": {"website": "https://growthlab.example", "assets": "Webinar recording"}}).status_code == 200
    assert c.post("/api/tenant/onboard", json={"step": "goals", "data": {"team": "Mia (editor), Raj (setter)", "calendar": "Calendly", "channels": "LinkedIn, referrals"}}).status_code == 200
    s3 = c.get("/api/tenant/onboard").json(); ph3 = {p["id"]: p for p in s3["roadmap"]["phases"]}
    assert ph3["assets"]["owner"] == "Mia (editor)" and "Dana" not in str(s3["roadmap"]) and "Webinar recording" in ph3["assets"]["tasks"][0]
    assert ph3["funnel"]["status"] == "ready" and ph3["traffic"]["status"] == "ready" and s3["roadmap"]["blocked"] == []
    assert s3["answers"]["channels"] == "LinkedIn, referrals"      # the re-posted value replaced the old one
    assert c.post("/api/tenant/onboard", json={"step": "done"}).json()["done"]   # required list complete -> done works
    assert c.get("/api/tenant/onboard").json()["roadmap"] == s3["roadmap"]        # restart/re-read: the same derived roadmap, nothing cached

def test_members_are_isolated(env):
    d = _member(env, "Lee Other", "lee@p19.example")
    s = d.get("/api/tenant/onboard").json()
    assert "Mia" not in str(s) and "Growth Lab" not in str(s) and s["roadmap"]["first_phase"] == "intake"

# ---------------------------------------------------------------- agent: non-generic fallback, requested kickoff, once-only drafts
def _agent(monkeypatch):
    from operator_ai import retrieval, db
    monkeypatch.setattr(retrieval, "recall", lambda *a, **k: [])
    db.init()
    db.x("CREATE TABLE IF NOT EXISTS coach_tasks(id INTEGER PRIMARY KEY, coach TEXT, student_id INTEGER, title TEXT, status TEXT DEFAULT 'open', ts REAL)")
    from operator_ai.agents import onboarding as ON
    return ON, db

def test_agent_fallback_cites_intake_and_names_unknowns(monkeypatch):
    ON, db = _agent(monkeypatch)
    noah = {"name": "Noah Grant (DEMO)", "email": "noah.p19@example.org", "niche": "online fitness coaches", "offer": "webinar-to-call funnel",
            "goal": "$10k a month guaranteed", "experience": "ran ads for a side project", "hours_per_week": "20", "channels": "Facebook ads", "demo": 1}
    mia = {"name": "Mia Chen (DEMO)", "email": "mia.p19@example.org", "niche": "dentists", "offer": "", "goal": "first client", "team": "Leo (editor)",
           "assets": "3 case studies", "website": "https://mia.example", "channels": "referrals", "demo": 1}
    pn, pm = ON.run(dict(noah))["plan"], ON.run(dict(mia))["plan"]
    allp = " ".join(str(pn[k]) for k in ("summary", "days_30", "days_60", "days_90", "welcome_message"))
    assert "online fitness coaches" in allp and "webinar-to-call funnel" in allp and "20 hours a week" in allp and "ran ads" in allp
    assert "$10k" not in allp and "guaranteed" not in allp.lower()      # income figure never echoed as a promise
    assert "Unknown:" in pn["summary"] and "assets" in pn["unknown"] and "team" in pn["unknown"]
    assert any(x.startswith("BLOCKED") and "Facebook ads" in x for x in pn["days_60"])
    assert "Template plan" not in pn["summary"] and "Finish core training modules" not in allp
    allm = " ".join(str(pm[k]) for k in ("summary", "days_30", "days_60", "days_90", "welcome_message"))
    assert "Leo (editor)" in allm and "3 case studies" in allm and "dentists" in allm and "offer" in pm["unknown"]
    assert pn["days_30"] != pm["days_30"] and pn["welcome_message"] != pm["welcome_message"]
    for pl in (pn, pm): assert not DATE_OR_PROMISE.search(" ".join(str(pl[k]) for k in ("days_30", "days_60", "days_90", "welcome_message")))
    assert "requested, not booked" in pn["welcome_message"]

def test_repeat_run_no_duplicate_milestones_or_welcome_kickoff_is_requested_nothing_sent(monkeypatch):
    ON, db = _agent(monkeypatch)
    intake = {"name": "Repeat Member (DEMO)", "email": "repeat.p19@example.org", "niche": "yoga studios", "offer": "retention emails", "goal": "first client", "demo": 1}
    r1 = ON.run(dict(intake)); r2 = ON.run(dict(intake)); r3 = ON.run({**intake, "goal": "two clients"})   # repeat + correction
    sid = r1["student_id"]; assert r2["student_id"] == sid == r3["student_id"]
    tasks = db.q("SELECT title FROM coach_tasks WHERE student_id=?", (sid,))
    assert len(tasks) == 4 and len({t["title"] for t in tasks}) == 4 and r2["assignment"]["tasks"] == 0 and r3["assignment"]["tasks"] == 0
    assert any(t["title"].startswith("Kickoff check: ") and "owner:" in t["title"] for t in tasks)
    q = db.q("SELECT kind, channel, subject, body, status, meta FROM queue WHERE agent='onboarding' AND meta LIKE ?", (f'%"student_id": {sid}%',))
    assert sorted(x["kind"] for x in q) == ["booking", "welcome"] and r2["queued"] == [] and r3["queued"] == []   # welcome drafted once
    k = next(x for x in q if x["kind"] == "booking")
    assert "requested" in k["subject"].lower() and "not booked" in k["subject"] and "placeholder" in k["channel"]
    assert "not a confirmed booking" in k["body"] and "confirmed" not in k["subject"].lower() and '"booking_status": "requested"' in k["meta"]
    assert all(x["status"] in ("pending", "blocked_guardrail") for x in q)       # drafts only, nothing sent
    assert "yoga studios" in next(x for x in q if x["kind"] == "welcome")["body"]
