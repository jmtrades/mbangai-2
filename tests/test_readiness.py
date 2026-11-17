"""Go-live scorecard: all 38 rows end as REAL_OK, PRACTICE_OK, NEEDS_LOGIN or NEEDS_AI_BUDGET, each with mode REAL/PRACTICE/RULES.
AI rows 1/23/26/34 promote to REAL_OK only when ai_token_budget > 0, the model is available AND the mandatory spend gate is open
(healthy active ledger, verified pricing, bound approval, supplier verified by a real call) - Package 42.
honesty1: login rows 14/15/16/17/18/20/21/25/27/29/33 are PRACTICE_OK on the practice/mock/local path and REAL_OK only once the
live key is saved AND its connection test passed. Row 20 states whether Meta writes are off (read-only / kill switch).
Every evidence test file exists; owner only; no secret is ever returned. ai_budget.budget reads live settings (not hardcoded 0)."""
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

def test_38_rows_with_honest_real_practice_split(env):
    j = env["o"].get("/api/owner/scorecard").json(); rows = j["rows"]
    assert [r["row"] for r in rows] == list(range(1, 39))
    assert {r["status"] for r in rows} <= {"REAL_OK", "PRACTICE_OK", "NEEDS_LOGIN", "NEEDS_AI_BUDGET"}
    assert {r["mode"] for r in rows} <= {"REAL", "PRACTICE", "RULES"}
    assert "budget" in j["ai_budget"] and isinstance(j["ai_budget"]["budget"], int)
    bud = j["ai_budget"]["budget"]
    ai_statuses = {r["row"]: r["status"] for r in rows if r["row"] in AI_ROWS}
    if bud > 0 and j["ai_budget"].get("live"):
        assert set(ai_statuses.values()) == {"REAL_OK"} and j["totals"]["NEEDS_AI_BUDGET"] == 0
    else:
        assert set(ai_statuses.values()) == {"NEEDS_AI_BUDGET"} and j["totals"]["NEEDS_AI_BUDGET"] == 4
    for r in rows:
        if r["row"] in LOGIN_ROWS:
            # REAL only with a verified live key; otherwise PRACTICE, never a silent REAL_OK
            if r["key"]["verified"]: assert (r["status"], r["mode"]) == ("REAL_OK", "REAL")
            else: assert (r["status"], r["mode"]) == ("PRACTICE_OK", "PRACTICE") and "Not live" in r["how"]
        if r["status"] == "REAL_OK": assert r["mode"] == "REAL"
        if r["status"] == "PRACTICE_OK": assert r["mode"] == "PRACTICE"
    assert sum(j["totals"].values()) == 38 and sum(j["split"].values()) == 38
    assert j["split"]["REAL"] == j["totals"]["REAL_OK"] and j["split"]["PRACTICE"] == j["totals"]["PRACTICE_OK"]
    assert j["totals"]["REAL_OK"] < 38 or all(r["key"]["verified"] for r in rows if r["row"] in LOGIN_ROWS)
    assert f"{j['split']['REAL']} of 38 rows REAL" in j["headline"]

def test_practice_rows_flip_to_real_only_when_the_key_test_passed(env, monkeypatch):
    from operator_ai import connections, readiness
    real = connections.status
    def fake(cid=None):
        out = real(cid)
        for c in out:
            if c["id"] == "drive": c["ready"] = True; c["last_test"] = {"ok": True, "at": 1, "ts": __import__("time").time()}
            if c["id"] == "slack": c["ready"] = True; c["last_test"] = {"ok": False, "at": 1}
            if c["id"] == "stripe": c["ready"] = True; c["last_test"] = None
        return out
    monkeypatch.setattr(connections, "status", fake)
    rows = {r["row"]: r for r in readiness.scorecard()["rows"]}
    drive = rows[connections.CONN["drive"]["rows"][0]]; slack = rows[connections.CONN["slack"]["rows"][0]]; stripe = rows[connections.CONN["stripe"]["rows"][0]]
    assert (drive["status"], drive["mode"], drive["key"]["state"]) == ("REAL_OK", "REAL", "key saved, test passed")
    assert (slack["status"], slack["mode"]) == ("PRACTICE_OK", "PRACTICE")
    assert (stripe["status"], stripe["key"]["state"]) == ("PRACTICE_OK", "key saved, not tested")

def test_row20_reports_meta_writes_off(env, monkeypatch):
    from operator_ai import readiness, spend_guard
    from operator_ai.live import meta as lm
    monkeypatch.setattr(lm, "read_only", lambda: True); monkeypatch.setattr(spend_guard, "frozen", lambda: True)
    r20 = [r for r in readiness.scorecard()["rows"] if r["row"] == 20][0]
    assert r20["writes"]["writes_off"] and "Meta read-only" in r20["how"] and "kill switch ON" in r20["how"]
    monkeypatch.setattr(lm, "read_only", lambda: False); monkeypatch.setattr(spend_guard, "frozen", lambda: False)
    r20 = [r for r in readiness.scorecard()["rows"] if r["row"] == 20][0]
    assert not r20["writes"]["writes_off"] and "owner's tap" in r20["how"]

def test_every_login_row_has_a_key_slot_and_practice_state(env):
    from operator_ai import connections
    for r in env["o"].get("/api/owner/scorecard").json()["rows"]:
        if r["row"] not in LOGIN_ROWS: continue
        k = r["key"]; assert k["connection"] in connections.CONN and r["row"] in connections.CONN[k["connection"]]["rows"]
        assert k["login"] and k["fields"]
        assert k["state"] in ("practice only; no live key", "key saved, not tested", "key saved, test passed", "waiting for the key")

def test_every_evidence_test_exists(env):
    for r in env["o"].get("/api/owner/scorecard").json()["rows"] + env["o"].get("/api/owner/scorecard").json()["beyond"]:
        f, _, name = r["test"].replace("tests/", "tests/test_", 1).partition("::"); p = ROOT / f
        assert p.exists(), r["test"]
        if name: assert re.search(rf"def {re.escape(name)}\w*\(", p.read_text()), r["test"]

def test_owner_only_and_no_banned_names(env):
    assert env["d"].get("/api/owner/scorecard").status_code == 403
    t = env["o"].get("/api/owner/scorecard").text
    assert not re.search(r"haynes|fladlien|\bdevin\b", t, re.I)
    MARK = re.compile(r"\(DEMO\)|\.demo@example\.invalid|act_DEMO|_DEMO_|DEMO \||\"demo\":\s*(?:true|1)\b|fixture", re.I)
    assert not MARK.search(t)

def test_saved_key_flips_state_without_exposing_it(env):
    o = env["o"]; secret = "test-only-drive-token-" + "7" * 12
    assert o.post("/api/owner/connections/drive", json={"values": {"access_token": secret, "folder_id": "folder-test"}}).status_code == 200
    j = o.get("/api/owner/scorecard"); assert secret not in j.text
    row = [r for r in j.json()["rows"] if r["row"] == 25][0]
    assert row["key"]["state"] in ("key saved, not tested", "key saved, test passed")
    o.delete("/api/owner/connections/drive")

def test_ai_budget_reads_live_settings(env):
    from operator_ai import settings
    j = env["o"].get("/api/owner/scorecard").json()
    assert j["ai_budget"]["budget"] == int(settings.get("ai_token_budget", 0) or 0)


def test_stale_mock_or_rekeyed_connection_test_is_not_real(env, monkeypatch):
    """Package 43: a saved pass that is old, from a mock, or from before a reconnect never makes a row REAL_OK."""
    import time as _t
    from operator_ai import connections, readiness
    real = connections.status
    cases = {"old": {"ok": True, "ts": _t.time() - 3 * 86400}, "mock": {"ok": True, "ts": _t.time(), "mock": True},
             "rekeyed": {"ok": True, "ts": _t.time(), "gen": 999999}, "no_ts": {"ok": True, "at": 1}}
    for name, lt in cases.items():
        def fake(cid=None, lt=lt):
            out = real(cid)
            for c in out:
                if c["id"] == "drive": c["ready"] = True; c["last_test"] = lt
            return out
        monkeypatch.setattr(connections, "status", fake)
        drive = {r["row"]: r for r in readiness.scorecard()["rows"]}[connections.CONN["drive"]["rows"][0]]
        assert (drive["status"], drive["mode"]) == ("PRACTICE_OK", "PRACTICE"), name

def test_ai_rows_need_the_full_spend_gate_whatever_the_env_says(env, monkeypatch, tmp_path):
    """Package 42/43 (replaces the old 'only when OPERATOR_AI_LEDGER=1' version): model availability and budget alone are never
    REAL_OK, with or without the env var; a faked ACTIVE activation without verified pricing is not enough either. Only the
    controlled fixture (temp ledger + verified-in-test pricing + approval + verified fake supplier) opens it."""
    from operator_ai import readiness, settings, llm, ai_ledger
    from tests import _spend_fixture as F
    monkeypatch.setattr(llm, "budget_zero", lambda: False); monkeypatch.setattr(llm, "real_available", lambda: True)
    monkeypatch.setattr(settings, "get", lambda k, d=None: 1000 if k == "ai_token_budget" else d)
    for v in (None, "0", "1"):
        if v is None: monkeypatch.delenv("OPERATOR_AI_LEDGER", raising=False)
        else: monkeypatch.setenv("OPERATOR_AI_LEDGER", v)
        assert readiness._ai_live() is False
    live, why = readiness._ai_gate()
    assert why.startswith("AI spend blocked:")
    # patched ACTIVE + chain ok, but the chat model's pricing is a placeholder: still not REAL_OK
    # (17 Nov: the shipped grok-4.20 rows are owner-verified, so the placeholder comes from a table copy with only images verified)
    F.write_pricing(tmp_path, monkeypatch, verified=["grok-imagine-image"])
    monkeypatch.setattr(ai_ledger, "activation", lambda: {"state": "ACTIVE", "reasons": [], "approvals": [], "cap_usd": 40.0, "record": {}})
    monkeypatch.setattr(ai_ledger, "health", lambda: {"ok": True, "code": "ok", "reason": None})
    assert readiness._ai_live() is False and "pricing not verified" in readiness._ai_gate()[1]
    monkeypatch.undo()
    monkeypatch.setattr(llm, "budget_zero", lambda: False); monkeypatch.setattr(llm, "real_available", lambda: True)
    monkeypatch.setattr(settings, "get", lambda k, d=None: 1000 if k == "ai_token_budget" else d)
    F.setup(tmp_path, monkeypatch); F.verified_supplier(monkeypatch)
    assert readiness._ai_gate() == (True, None)
    rows = {r["row"]: r for r in readiness.scorecard()["rows"]}
    assert all(rows[n]["status"] == "REAL_OK" for n in AI_ROWS)
