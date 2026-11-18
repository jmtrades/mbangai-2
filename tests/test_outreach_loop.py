"""Approval-gated outreach loop (Junior voice stack item 3, 23 Oct 2026).
Practice / MOCK path only: opener → follow-ups → booking → ladder. Never auto-sends; email never used."""
import json, re
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

RANGE = "$50k-$100k a month"   # P6 item 3: no longer allowed anywhere in prospect copy
NOFIG = "Let me help "
BANNED = re.compile(r"haynes|fladlien|\bdevin\b|m\s?-?bang|ambang", re.I)
EMAILISH = re.compile(r"\b[\w.+-]+@[\w.-]+\.\w+\b|mailto:|channel.:\s*['\"]?email", re.I)

@pytest.fixture(scope="module")
def env():
    from operator_ai import db, outreach_loop, channels
    db.DEMO_DB = Path(db.DB).with_name("outreach_demo.db")
    from operator_ai.app import app
    from operator_ai import auth
    TestClient(app).__enter__()
    with db.use(db.DB):
        auth.create_user("outreach-owner", "owner", "Owner", pw="test-only-pw", demo=False)
        outreach_loop.init(); channels.init()
    with db.use(db.DEMO_DB):
        outreach_loop.init(); channels.init()
    o = TestClient(app); o.__enter__()
    assert o.post("/api/auth/login", json={"username": "outreach-owner", "password": "test-only-pw"}).status_code == 200
    d = TestClient(app); d.__enter__()
    assert d.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
    return {"o": o, "d": d}

def test_draft_opener_is_one_blunt_money_sentence(env):
    from operator_ai import outreach_loop, guardrails
    op = outreach_loop.draft_opener("Summit Sales Academy", "weekly live webinar + calendar bookings")
    assert op["body"].startswith(NOFIG) and RANGE not in op["body"] and "$" not in op["body"] and "?" not in op["body"]
    assert not op["guard"]["blocked"]
    g = guardrails.check(op["body"], prospect=True, opener=True)
    assert not g["blocked"], g["flags"]
    assert not BANNED.search(op["body"])

def test_draft_followup_and_booking_stay_in_range(env):
    from operator_ai import outreach_loop
    fu = outreach_loop.draft_followup("ClearPath Coaching", day=3)
    assert fu["body"].startswith(NOFIG) and "$" not in fu["body"] and not fu["guard"]["blocked"]
    assert "just checking in" not in fu["body"].lower()
    bk = outreach_loop.draft_booking("ClearPath Coaching")
    assert bk["body"].startswith(NOFIG) and "$" not in bk["body"] and not bk["guard"]["blocked"] and len(bk["slots"]) >= 1

def test_start_queues_opener_and_followups_nothing_sent(env):
    from operator_ai import db
    d = env["d"]
    before = d.get("/api/queue").json() if False else None
    with db.use(db.DEMO_DB):
        q_before = db.q("SELECT COUNT(*) n FROM queue WHERE status='pending'", one=True)["n"]
        sent_before = db.q("SELECT COUNT(*) n FROM channel_messages WHERE status='delivered_mock'", one=True)["n"]
    r = d.post("/api/outreach/start", json={"brief": {"prospect_id": "practice-0142"}, "queue_followups": True})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["stage"] == "opener_queued" and j["summary"]["delivered_mock"] == 0   # queued for approval, nothing sent
    assert j["summary"]["pending_approval"] >= 1
    assert any(s["step"] == "opener" for s in j["steps"])
    assert sum(1 for s in j["steps"] if s["step"] == "followup") >= 1
    assert j["steps"][0]["body"].startswith(NOFIG) and "$" not in j["steps"][0]["body"]
    assert not BANNED.search(json.dumps(j))
    with db.use(db.DEMO_DB):
        assert db.q("SELECT COUNT(*) n FROM queue WHERE status='pending'", one=True)["n"] > q_before
        assert db.q("SELECT COUNT(*) n FROM channel_messages WHERE status='delivered_mock'", one=True)["n"] == sent_before
        # Email never used as outreach channel
        rows = db.q("SELECT channel, subject, body, meta FROM queue ORDER BY id DESC LIMIT 20")
        for row in rows:
            meta = json.loads(row["meta"] or "{}")
            if meta.get("outreach_loop"):
                assert "email" not in (row["channel"] or "").lower()
                assert meta.get("channel") == "instagram"
                assert not EMAILISH.search(row["body"] or "")

def test_approve_delivers_instagram_mock_only(env):
    from operator_ai import db
    d = env["d"]
    j = d.post("/api/outreach/start", json={"brief": {"prospect_id": "practice-0143"}, "queue_followups": False}).json()
    opener = next(s for s in j["steps"] if s["step"] == "opener")
    qid = opener["queue_id"]
    r = d.post(f"/api/queue/{qid}/decide", json={"decision": "approved", "note": "practice"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["status"] == "approved"
    assert "MOCK" in (out.get("delivery") or "").upper() or "mock" in (out.get("delivery") or "").lower()
    assert "email" not in (out.get("delivery") or "").lower()
    with db.use(db.DEMO_DB):
        m = db.q("SELECT * FROM channel_messages WHERE queue_id=?", (qid,), one=True)
        assert m and m["channel"] == "instagram" and m["status"] == "delivered_mock"
        loop = db.q("SELECT stage FROM outreach_loops WHERE id=?", (j["id"],), one=True)
        assert loop["stage"] == "opener_sent"

def test_practice_end_to_end_booking_and_ladder(env):
    from operator_ai import db
    d = env["d"]
    r = d.post("/api/outreach/practice/run", json={"approve": True, "prospect_id": "practice-0144"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["sent"] == 0
    loop = j["loop"]
    assert loop["stage"] == "ladder_queued"
    steps = {s["step"] for s in loop["steps"]}
    assert "opener" in steps and "booking" in steps and "ladder" in steps
    with db.use(db.DEMO_DB):
        # No email channel on any outreach_loop queue item
        for row in db.q("SELECT channel, meta FROM queue WHERE meta LIKE '%outreach_loop%'"):
            assert not (row["channel"] or "").lower().startswith("email")
            meta = json.loads(row["meta"] or "{}")
            assert meta.get("channel") != "email"

def test_studio_outreach_feeds_loop_format(env):
    d = env["d"]
    r = d.post("/api/studio/outreach", json={"brief": {
        "business": "Northside Physio Lab", "audience": "runners", "outcome": "pain-free long runs",
        "prospect": "practice-0142", "observation": "running Meta ads to a free class"}})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["sent"] == 0
    opener = next(a for a in j["assets"] if a["kind"] == "outreach")
    assert RANGE not in opener["body"] and "$" not in opener["body"] and "?" not in opener["body"].split("\n")[0]
    assert opener["channel"].startswith("instagram")
    assert opener["queue_status"] in ("pending", "blocked_guardrail")
    assert not BANNED.search(opener["body"])

def test_rescue_dms_never_queue_email(env):
    d = env["d"]
    r = d.post("/api/outreach/rescue", json={"leads": [
        {"id": "rescue-1", "brand": "Summit Sales Academy", "status": "went quiet"},
        {"id": "rescue-2", "name": "ClearPath Coaching", "status": "no-show"},
    ]})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["sent"] == 0 and len(j["queued"]) >= 1
    for q in j["queued"]:
        assert "@" not in q["body"] and "Subject:" not in q["body"]
        # rescue drafts are value-only: they may omit the range, but never carry any other dollar figure or a banned name
        assert q["body"].strip() and "$" not in q["body"].replace(RANGE, "") and not BANNED.search(q["body"])
    from operator_ai import db
    with db.use(db.DEMO_DB):
        for q in j["queued"]:
            row = db.q("SELECT channel, body, meta FROM queue WHERE id=?", (q["queue_id"],), one=True)
            assert "instagram" in (row["channel"] or "").lower()
            meta = json.loads(row["meta"] or "{}")
            assert meta.get("rescue") and meta.get("channel") == "instagram"
            assert "EMAIL" not in (row["body"] or "")

def test_status_and_prospects_endpoints(env):
    d = env["d"]
    st = d.get("/api/outreach").json()
    assert "go_live" in st and st["practice_prospects"] >= 3 and st["loops"] >= 1 and st["pending_in_queue"] >= 1
    from operator_ai import db
    with db.use(db.DEMO_DB):   # the status count is the real number of practice deliveries: nothing went out behind it
        assert st["mock_delivered"] == db.q("SELECT COUNT(*) n FROM channel_messages WHERE status='delivered_mock'", one=True)["n"]
    assert "Meta" in st["go_live"] or "Instagram" in st["go_live"]
    ps = d.get("/api/outreach/prospects").json()
    assert len(ps["prospects"]) >= 3
