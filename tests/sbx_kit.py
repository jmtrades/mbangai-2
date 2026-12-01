"""Shared helpers for the sandbox-wiring regression tests (tests/test_s*.py, Junior's S1-S15 of 1 Dec 2026).

The owner workspace is the sandbox scope (test_accounts.in_scope()), exactly as Junior's tester ran it: OPERATOR_TEST_GHL_LOCATION_ID
names the stand-in's sandbox location, GoHighLevel is connected with the obviously fake token and switched live, and every provider
call is answered by tests/standins (no network)."""
import json, time
from fastapi.testclient import TestClient
from operator_ai import db
from tests.standins import SANDBOX_LOC, ALDERSTONE, TOKEN, MANAGER, CLIENT   # noqa: F401
from tests.standins import ghl as SG   # noqa: F401

A = "/api/mbang/agent"
PW = "test-only-pw-sbx-1"
OWNER = {"role": "owner", "username": "sbx-owner"}


def sandbox_env(monkeypatch, location=SANDBOX_LOC):
    monkeypatch.setenv("OPERATOR_TEST_GHL_LOCATION_ID", location)
    monkeypatch.setenv("OPERATOR_TEST_GOOGLE_ADS_LOGIN_CUSTOMER_ID", "444-555-6667")
    monkeypatch.delenv("OPERATOR_TEST_GHL_LOCATION_ALLOWLIST", raising=False)


def real_owner(name="sbx-owner"):
    """A signed-in REAL (non-demo) owner of the owner workspace: the only account that may read or write the connection vault."""
    from operator_ai.app import app
    from operator_ai import auth
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB):
        if not db.q("SELECT 1 FROM users WHERE username=?", (name,), one=True): auth.create_user(name, "owner", "Sandbox Owner", pw=PW, demo=False)
    c = TestClient(app); c.__enter__()
    r = c.post("/api/auth/login", json={"username": name, "password": PW}); assert r.status_code == 200, r.text
    return c


def vault_put(cid, values):
    """Write connection values straight into the vault, bypassing save()'s gate: how a location stored BEFORE the guard existed (or
    before the env changed) looks. Used to prove the later layers refuse it too."""
    from operator_ai import connections
    with db.use(db.DB):
        v = connections._load(); v.setdefault(cid, {}).update(values); connections._bump(v, cid); connections._save(v)


def connect_ghl(live=True, location=SANDBOX_LOC, token=TOKEN, calendar_id="", pipeline_id=""):
    """Both GoHighLevel cards as the tester had them, switched live."""
    from operator_ai import connections, settings, exec_hub as hub
    with db.use(db.DB):
        hub.load_areas()
        connections.save("ghl", {"private_token": token, "location_id": location, **({"calendar_id": calendar_id} if calendar_id else {}),
                                 **({"pipeline_id": pipeline_id} if pipeline_id else {})}, "test")
        connections.save("ghl_full", {"token": token, "location_id": location}, "test")
        settings.put("live_ghl_enabled", bool(live), "box")
        settings.put("ex_live_ghl_full", bool(live), "test")


def turn(c, text, tid=None, t=120):
    r = c.post(f"{A}/threads/{tid}/messages" if tid else f"{A}/threads", json={"text": text}); assert r.status_code == 200, r.text
    j = r.json(); tid = tid or j["id"]; mid = j["message_id"]
    for _ in range(t * 10):
        m = c.get(f"{A}/threads/{tid}/messages/{mid}").json()
        if m["meta"].get("status") != "running": return tid, m
        time.sleep(0.1)
    raise AssertionError("turn did not finish: " + text)


def cards(m, kind=None): return [e for e in m["meta"].get("events") or [] if e.get("t") == "card" and (kind is None or e.get("kind") == kind)]
def tools_run(m): return [t.get("tool") for t in (m["meta"].get("tools") or []) if isinstance(t, dict)]


def queue(status=("pending", "blocked_guardrail"), kind_like="%"):
    with db.use(db.DB):
        rows = db.q(f"SELECT * FROM queue WHERE status IN ({','.join('?' * len(status))}) AND kind LIKE ? ORDER BY id", (*status, kind_like))
    for r in rows: r["meta"] = json.loads(r["meta"] or "{}")
    return rows


def audit_rows(action):
    with db.use(db.DB): return db.q("SELECT * FROM audit WHERE action=? ORDER BY ts", (action,))
