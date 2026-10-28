"""Owner morning brief (22 Oct, beyond parity): ranked, read-only, owner-only, no demo marker for the real owner, never sends. Run on its own."""
import json, re
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
MARK = re.compile(r"\(DEMO\)|\.demo@example\.invalid|act_DEMO|_DEMO_|DEMO \||\"demo\":\s*(?:true|1)\b|fixture|fictional demo", re.I)

@pytest.fixture(scope="module")
def env():
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("brief_demo.db")
    from operator_ai.app import app
    from operator_ai import auth
    TestClient(app).__enter__()
    with db.use(db.DB): auth.create_user("brief-owner", "owner", "Owner", pw="test-only-pw", demo=False)
    o = TestClient(app); o.__enter__(); assert o.post("/api/auth/login", json={"username": "brief-owner", "password": "test-only-pw"}).status_code == 200
    d = TestClient(app); d.__enter__(); assert d.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
    s = TestClient(app); s.__enter__(); assert s.post("/api/auth/demo", json={"role": "student"}).status_code == 200
    return {"o": o, "d": d, "s": s, "db": db}

def test_demo_brief_is_ranked_and_points_at_screens(env):
    b = env["d"].get("/api/owner/brief").json()
    assert b["sends"] is False and b["items"]
    assert [x["rank"] for x in b["items"]] == list(range(1, len(b["items"]) + 1))
    w = [x["weight"] for x in b["items"]]; assert w == sorted(w, reverse=True)
    from operator_ai import readiness, db as _db
    with _db.use(_db.DEMO_DB): waiting = [k for k in readiness.scorecard()["logins"] if k["state"] == "waiting for the key"]
    assert "funnel" in {x["key"] for x in b["items"]}
    assert ("logins" in {x["key"] for x in b["items"]}) == bool(waiting)   # the login item shows only while a connection still waits for its key
    assert all(x["screen"] in {"queue", "accountability", "studio", "scorecard"} for x in b["items"])
    assert b["text"].startswith("Morning brief") and b["items"][0]["title"] in b["text"]

def test_brief_is_read_only(env):
    db = env["db"]
    with db.use(db.DEMO_DB): before = (db.q("SELECT COUNT(*) n FROM queue", one=True)["n"], db.q("SELECT COUNT(*) n FROM audit", one=True)["n"])
    env["d"].get("/api/owner/brief")
    with db.use(db.DEMO_DB): after = (db.q("SELECT COUNT(*) n FROM queue", one=True)["n"], db.q("SELECT COUNT(*) n FROM audit", one=True)["n"])
    assert before == after

def test_real_owner_brief_has_no_demo_marker_and_students_are_refused(env):
    r = env["o"].get("/api/owner/brief"); assert r.status_code == 200 and not MARK.search(json.dumps(r.json()))
    assert env["s"].get("/api/owner/brief").status_code == 403
