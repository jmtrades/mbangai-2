"""ux1 onboarding: one short guided flow saved once to the member's own profile, mirrored to business settings + memory, prefilled from
anything already given, never shown again once finished or skipped, editable later, isolated per member. Run on its own."""
import pytest
from pathlib import Path
from fastapi.testclient import TestClient

PW = "Onboard-test-pw-9"

@pytest.fixture(scope="module")
def env():
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("demo_ux1onb.db")
    from operator_ai.app import app
    from operator_ai import auth
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB): auth.create_user("owner-onb", "owner", "Owner", pw="owner-onb-pw-12", demo=False)
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-onb", "password": "owner-onb-pw-12"}).status_code == 200
    code = owner.post("/api/buyers/community", json={"max_uses": 20, "days": 7, "note": "ux1onb"}).json()["code"]
    yield {"app": app, "code": code}

def _member(env, name, email):
    from operator_ai import buyer; buyer._RL.clear()
    c = TestClient(env["app"]); c.__enter__()
    r = c.post("/api/signup", json={"invite": env["code"], "display": name, "email": email, "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return c

A = {"business": {"business_name": "Northside Physio", "offer": "6-week back pain programme, in clinic in Leeds", "price": "£1,500"},
     "audience": {"avatar": "Desk workers in Leeds with back pain", "result": "Pain-free walking", "timeframe_days": "42", "proof": ""},
     "voice": {"tone": "Direct and warm, no hype", "voice_samples": "Sitting all day wrecks your back. Here's the 2-minute fix I give every patient."},
     "brand": {"brand_style": "Navy and white, never say 'miracle'", "website": "https://northside.example", "links": "https://cal.example/northside", "assets": "Exercise videos"},
     "goals": {"goal_90d": "10 new patients a month", "bottleneck": "No-shows", "channels": "Instagram, referrals"}}

def test_fresh_member_needs_onboarding_prefilled(env):
    c = _member(env, "Jane Doe", "jane@onb.example")
    s = c.get("/api/tenant/onboard").json()
    assert s["needed"] and not s["done"] and s["next"] == "business"
    assert s["answers"]["business_name"] == "Jane's business"     # what sign-up already knew is not asked again
    assert [x["id"] for x in s["steps"]] == ["business", "audience", "voice", "brand", "goals", "yours", "autonomy"]   # fix 13 Nov: the owner sets caps once; P9 #9: + "Make it yours"
    env["a"] = c

def test_clear_errors(env):
    c = env["a"]
    r = c.post("/api/tenant/onboard", json={"step": "business", "data": {"business_name": "Northside Physio", "offer": ""}})
    assert r.status_code == 400 and "What you sell is needed" in r.json()["detail"]
    r = c.post("/api/tenant/onboard", json={"step": "business", "data": {"business_name": "N", "offer": "x", "price": "lots"}})
    assert r.status_code == 400 and "numbers only" in r.json()["detail"]
    r = c.post("/api/tenant/onboard", json={"step": "done"})
    assert r.status_code == 400 and "what you sell" in r.json()["detail"]
    assert c.post("/api/tenant/onboard", json={"step": "nope", "data": {}}).status_code == 400

def test_full_flow_saved_everywhere_and_never_reasked(env):
    c = env["a"]
    for step, data in A.items():
        r = c.post("/api/tenant/onboard", json={"step": step, "data": data}); assert r.status_code == 200, r.text
    s = c.post("/api/tenant/onboard", json={"step": "done"}).json()
    assert s["done"] and not s["needed"] and s["next"] is None
    p = c.get("/api/profile").json()["data"]
    assert p["offer"].startswith("6-week") and p["price"] == 1500 and p["voice_samples"].startswith("Sitting all day") and p["goal_90d"] == "10 new patients a month"
    setup = c.get("/api/tenant/setup").json()["business"]
    assert setup["name"] == "Northside Physio" and setup["icp"].startswith("Desk workers")
    mem = c.get("/api/mbang/agent/memory").json()
    txt = str(mem)
    assert "6-week back pain" in txt and "10 new patients" in txt and "Sitting all day" not in txt
    again = c.get("/api/tenant/onboard").json()
    assert again["done"] and not again["needed"]       # never shown again

def test_context_uses_profile(env):
    from operator_ai import mbang, db, tenancy
    me = env["a"].get("/api/me").json()
    tid = me["tenant"]["id"]
    with tenancy.use(tid):
        ctx = mbang._context("jane@onb.example")
    assert "Northside Physio" in ctx and "6-week back pain" in ctx and "Sitting all day" in ctx and "Navy and white" in ctx

def test_editable_later_and_reopen(env):
    c = env["a"]
    assert c.put("/api/profile", json={"data": {"offer": "8-week programme"}}).status_code == 200
    assert c.get("/api/tenant/onboard").json()["answers"]["offer"] == "8-week programme"
    s = c.post("/api/tenant/onboard", json={"step": "reopen"}).json(); assert s["needed"]
    s = c.post("/api/tenant/onboard", json={"step": "done"}).json(); assert not s["needed"]

def test_skip_never_reasks_and_isolated(env):
    b = _member(env, "Sam Lee", "sam@onb.example")
    s = b.get("/api/tenant/onboard").json()
    assert s["answers"]["offer"] == "" and "Northside" not in str(s["answers"])          # member B never sees member A's answers
    s = b.post("/api/tenant/onboard", json={"step": "skip"}).json()
    assert s["done"] and s["skipped"] and not s["needed"]
    assert "Northside" not in str(b.get("/api/profile").json())

def test_anonymous_blocked(env):
    c = TestClient(env["app"]); c.__enter__()
    assert c.get("/api/tenant/onboard").status_code == 401
    assert c.post("/api/tenant/onboard", json={"step": "skip"}).status_code == 401
