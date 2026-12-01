"""Studio (22 Oct): seven end-to-end lines of work. Each one drafts from a brief (rules only), reviews every asset with the
self-critique rubric + guardrails, and puts every asset in the approval queue. Nothing is sent; the real owner sees no demo marker;
prospect-facing copy never states a price; a bad brief is held by the guardrail. Run this file on its own."""
import json, re
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
MARK = re.compile(r"\(DEMO\)|\.demo@example\.invalid|act_DEMO|_DEMO_|DEMO \||\"demo\":\s*(?:true|1)\b|fixture|fictional demo", re.I)
DOMAINS = ["outreach", "ads", "funnels", "creatives", "webinars", "training", "delivery"]
BRIEF = {"business": "a bike-fit studio", "audience": "club cyclists", "outcome": "ride longer without back pain", "prospect": "p-001",
         "observation": "your post on saddle height", "mechanism": "the Fit Ladder", "event": "Ride 100 km comfortably", "when": "Tuesday 6pm UK",
         "offer": "8-week programme, $400", "student": "s-001", "stage": "no replies", "hours": "4", "client": "c-001", "numbers": "20 leads, 4 booked, 3 showed, 1 closed", "changed": "new hook"}

@pytest.fixture(scope="module")
def env():
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("studio_demo.db")
    from operator_ai.app import app
    from operator_ai import auth
    TestClient(app).__enter__()
    with db.use(db.DB): auth.create_user("studio-owner", "owner", "Owner", pw="test-only-pw", demo=False)
    o = TestClient(app); o.__enter__(); assert o.post("/api/auth/login", json={"username": "studio-owner", "password": "test-only-pw"}).status_code == 200
    d = TestClient(app); d.__enter__(); assert d.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
    s = TestClient(app); s.__enter__(); assert s.post("/api/auth/demo", json={"role": "student"}).status_code == 200
    return {"o": o, "d": d, "s": s}

def test_catalogue_lists_seven_lines_and_students_are_refused(env):
    cat = env["o"].get("/api/studio").json()
    assert [x["id"] for x in cat["domains"]] == DOMAINS and all(x["fields"] and x["rules"] for x in cat["domains"])
    assert cat["defaults"] == {} and not MARK.search(json.dumps(cat))            # real owner: no fictional brief
    assert env["d"].get("/api/studio").json()["defaults"]["business"].endswith("(fictional demo business)")
    assert env["s"].get("/api/studio").status_code == 403 and env["s"].post("/api/studio/outreach", json={}).status_code == 403

@pytest.mark.parametrize("domain", DOMAINS)
def test_each_line_drafts_reviews_and_queues_without_sending(env, domain):
    from operator_ai import db
    o = env["o"]
    with db.use(db.DB): before = db.q("SELECT COUNT(*) n FROM queue", one=True)["n"]; sent_before = db.q("SELECT COUNT(*) n FROM audit WHERE action LIKE '%delivered%' OR action LIKE '%sent%'", one=True)["n"]
    r = o.post(f"/api/studio/{domain}", json={"brief": BRIEF}); assert r.status_code == 200, r.text
    j = r.json(); assert j["sent"] == 0 and [s["key"] for s in j["steps"]] == ["draft", "review", "queue"]
    assert j["assets"] and all(a["queue_id"] and a["queue_status"] in ("pending", "blocked_guardrail") for a in j["assets"])
    assert all("score" in a["review"] and "rubric" in a["review"] for a in j["assets"])
    from operator_ai.guardrails import RANGE_TEXT
    for a in j["assets"]:
        if a["prospect"]:
            body = a["body"]
            # Money rule: only the fixed $50k-$100k a month range is allowed (Junior standing rule); no fee/price talk.
            assert not re.search(r"[$£€]\s?\d|\bprice\b|\bfee\b", body, re.I) and RANGE_TEXT not in body, a["title"]   # P6 item 3: no figure at all
            if a["kind"] == "outreach":
                assert "?" not in body.split("\n")[0], a["title"]
    assert not MARK.search(r.text) and not re.search(r"haynes|fladlien|\bdevin\b|m\s?-?bang", r.text, re.I)
    with db.use(db.DB):
        assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == before + len(j["assets"])
        assert db.q("SELECT COUNT(*) n FROM queue WHERE COALESCE(demo,0)=1", one=True)["n"] == 0
        assert db.q("SELECT COUNT(*) n FROM audit WHERE action LIKE '%delivered%' OR action LIKE '%sent%'", one=True)["n"] == sent_before
    g = o.get(f"/api/studio/runs/{j['id']}").json(); assert g["domain"] == domain and len(g["assets"]) == len(j["assets"])

def test_default_briefs_pass_review(env):
    j = env["d"].post("/api/studio/funnels", json={}).json()
    assert all(a["review"]["passed"] for a in j["assets"]) and all(a["queue_status"] == "pending" for a in j["assets"])
    from operator_ai import db
    with db.use(db.DEMO_DB): assert db.q("SELECT demo FROM queue WHERE id=?", (j["assets"][0]["queue_id"],), one=True)["demo"] == 1

def test_bad_brief_is_held_by_the_guardrail(env):
    j = env["o"].post("/api/studio/outreach", json={"brief": {**BRIEF, "observation": "we guarantee you'll make $10k a month"}}).json()
    first = j["assets"][0]; assert first["queue_status"] == "blocked_guardrail" and first["review"]["blocked"]
    r = env["o"].post(f"/api/queue/{first['queue_id']}/decide", json={"decision": "approved"})
    assert r.status_code == 409 and "held by the copy rules" in r.json()["detail"], r.text   # audit 596beae5 item 13: 409 with the reason, and the card stays held
    from operator_ai import db
    with db.use(db.DB):
        row = db.q("SELECT status, decided FROM queue WHERE id=?", (first["queue_id"],), one=True)
        assert row["status"] == "blocked_guardrail" and row["decided"] is None
        acts = db.q("SELECT action FROM audit WHERE target=?", (f"queue:{first['queue_id']}",))
        assert "approve_refused_guardrail" in [x["action"] for x in acts] and "approved" not in [x["action"] for x in acts]

def test_ads_plan_is_a_paused_proposal_only(env):
    j = env["o"].post("/api/studio/ads", json={"brief": BRIEF}).json()
    plan = [a for a in j["assets"] if a["kind"] == "ad test plan"][0]
    assert "PAUSED" in plan["body"] and "Nothing is created in any ad account" in plan["body"]
    from operator_ai import db
    with db.use(db.DB): assert db.q("SELECT COUNT(*) n FROM actions", one=True)["n"] == 0   # no ad-account action was created

def test_next_best_action_follows_the_bottleneck(env):
    d = env["d"].get("/api/studio/next").json(); assert d["domain"] == "funnels" and d["stage"].startswith("Booked")   # demo numbers: show rate
    o = env["o"].get("/api/studio/next").json(); assert "domain" in o and not MARK.search(json.dumps(o))

def test_launch_kit_queues_every_line_and_sends_nothing(env):
    j = env["o"].post("/api/studio/kit", json={"brief": BRIEF}).json()
    assert [r["domain"] for r in j["runs"]] == ["outreach", "ads", "funnels", "creatives", "webinars", "delivery"] and j["sent"] == 0
    assert j["assets"] == sum(r["assets"] for r in j["runs"]) >= 14

def test_catalogue_reports_live_ai_budget(env):
    from operator_ai import settings
    cat = env["o"].get("/api/studio").json()
    bud = int(settings.get("ai_token_budget", 0) or 0)
    if bud > 0:
        assert "on" in cat["ai"].lower() and "free-form" in cat["ai"].lower()
    else:
        assert "off" in cat["ai"].lower() or "budget 0" in cat["ai"].lower()

def test_freeform_route_rewrites_or_notes_honestly(env):
    from operator_ai import settings, llm
    r = env["o"].post("/api/studio/outreach/freeform", json={"brief": BRIEF, "instruction": "Tighten the opener. Under 40 words. No price."})
    assert r.status_code == 200, r.text
    j = r.json(); assert j["sent"] == 0 and j["assets"] and not MARK.search(r.text)
    bud = int(settings.get("ai_token_budget", 0) or 0)
    if bud > 0 and not llm.budget_zero() and llm.available():
        assert j.get("ai") == "on" and "Free-form AI rewrite" in j["note"]
    else:
        assert j.get("ai") == "off" or "skipped" in (j.get("note") or "").lower()
