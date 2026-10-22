"""Go-live scorecard (22 Oct): all 38 rows end as REAL_OK, NEEDS_LOGIN or NEEDS_AI_BUDGET; every NEEDS_LOGIN row has a mock flow
test, a key slot in the vault and the exact login; every evidence test file exists; owner only; no secret is ever returned."""
import re
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
ROOT = Path(__file__).resolve().parents[1]
LOGIN_ROWS = {14, 15, 16, 17, 18, 20, 21, 25, 27, 29, 33}; AI_ROWS = {1, 23, 26, 34}

@pytest.fixture(scope="module")
def env():
    from operator_ai import db
    db.DEMO_DB = Path(db.DB).with_name("readiness_demo.db")
    from operator_ai.app import app
    from operator_ai import auth
    TestClient(app).__enter__()
    with db.use(db.DB): auth.create_user("ready-owner", "owner", "Owner", pw="test-only-pw", demo=False)
    o = TestClient(app); o.__enter__(); assert o.post("/api/auth/login", json={"username": "ready-owner", "password": "test-only-pw"}).status_code == 200
    d = TestClient(app); d.__enter__(); assert d.post("/api/auth/demo", json={"role": "coach"}).status_code == 200
    return {"o": o, "d": d}

def test_38_rows_with_only_the_three_final_statuses(env):
    j = env["o"].get("/api/owner/scorecard").json(); rows = j["rows"]
    assert [r["row"] for r in rows] == list(range(1, 39))
    assert {r["status"] for r in rows} <= {"REAL_OK", "NEEDS_LOGIN", "NEEDS_AI_BUDGET"}
    assert {r["row"] for r in rows if r["status"] == "NEEDS_LOGIN"} == LOGIN_ROWS
    assert {r["row"] for r in rows if r["status"] == "NEEDS_AI_BUDGET"} == AI_ROWS
    assert j["totals"] == {"REAL_OK": 23, "NEEDS_LOGIN": 11, "NEEDS_AI_BUDGET": 4} and j["ai_budget"]["budget"] == 0

def test_every_login_row_has_a_key_slot_and_the_exact_login(env):
    from operator_ai import connections
    for r in env["o"].get("/api/owner/scorecard").json()["rows"]:
        if r["status"] != "NEEDS_LOGIN": continue
        k = r["key"]; assert k["connection"] in connections.CONN and r["row"] in connections.CONN[k["connection"]]["rows"]
        assert k["login"] and k["fields"] and k["state"] == "waiting for the key"

def test_every_evidence_test_exists(env):
    for r in env["o"].get("/api/owner/scorecard").json()["rows"] + env["o"].get("/api/owner/scorecard").json()["beyond"]:
        f, _, name = r["test"].replace("tests/", "tests/test_", 1).partition("::"); p = ROOT / f
        assert p.exists(), r["test"]
        if name: assert re.search(rf"def {re.escape(name)}\w*\(", p.read_text()), r["test"]

def test_owner_only_and_no_banned_names(env):
    assert env["d"].get("/api/owner/scorecard").status_code == 403
    t = env["o"].get("/api/owner/scorecard").text
    assert not re.search(r"haynes|fladlien|\bdevin\b", t, re.I)
    MARK = re.compile(r"\(DEMO\)|\.demo@example\.invalid|act_DEMO|_DEMO_|DEMO \||\"demo\":\s*(?:true|1)\b|fixture", re.I)   # same as scripts/live_audit.py
    assert not MARK.search(t)

def test_saved_key_flips_state_without_exposing_it(env):
    o = env["o"]; secret = "test-only-drive-token-" + "7" * 12
    assert o.post("/api/owner/connections/drive", json={"values": {"access_token": secret, "folder_id": "folder-test"}}).status_code == 200
    j = o.get("/api/owner/scorecard"); assert secret not in j.text
    row = [r for r in j.json()["rows"] if r["row"] == 25][0]; assert row["key"]["state"] == "key saved, not tested"
    o.delete("/api/owner/connections/drive")
