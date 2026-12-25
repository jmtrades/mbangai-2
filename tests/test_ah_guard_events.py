"""A1: what the reply guards did is recorded, printed on stdout and countable by the owner, without any chat text."""
import json
import os
import socket
import subprocess
import sys
import time

import pytest

from operator_ai import auth, db
from tests.audit596_kit import client, lazy, model_off, turn

ge = lazy("guard_events")


def test_the_table_holds_ids_and_codes_only_and_is_trimmed(monkeypatch):
    with db.use(db.DB):
        ge.record("Action claims!", "blocked", "They typed: my secret name is Bob", "ValueError")
        row = db.q("SELECT * FROM guard_events ORDER BY id DESC LIMIT 1", one=True)
        assert set(row) == {"id", "ts", "tenant_id", "thread_id", "message_id", "guard", "action", "reason_code", "error_type", "build_sha"}
        assert row["guard"] == "action_claims" and " " not in row["reason_code"] and len(row["reason_code"]) <= 48
        db.x("INSERT INTO guard_events(ts,tenant_id,guard,action) VALUES(?,?,?,?)", (time.time() - 40 * 86400, "old", "x", "error"))
        ge.trim()
        assert not db.q("SELECT 1 FROM guard_events WHERE tenant_id='old'")


def test_a_real_chat_leaves_one_row_a_reply(monkeypatch):
    model_off(monkeypatch)
    c = client("student")
    try: tid, m = turn(c, "what should I say on a sales call?")
    finally: c.__exit__(None, None, None)
    with db.use(db.DB): rows = db.q("SELECT * FROM guard_events WHERE thread_id=? AND message_id=? AND guard='reply'", (tid, m["id"]))
    assert len(rows) == 1 and rows[0]["action"] in ge.ACTIONS


def test_the_owner_sees_counts_and_members_do_not(monkeypatch):
    from fastapi.testclient import TestClient
    from operator_ai import owner_analytics
    from operator_ai.app import app
    pw = __import__("secrets").token_urlsafe(18)
    with db.use(db.DB):
        try: auth.create_user("guards-owner", "owner", "Owner", pw=pw, demo=False)
        except Exception: pytest.fail("no owner")
        db.x("DELETE FROM guard_events") if db.q("SELECT 1 FROM sqlite_master WHERE name='guard_events'") else None
    ge.record("told_numbers", "rewritten"); now = time.time()
    with db.use(db.DB):
        db.x("DELETE FROM guard_events")
        for tid, guard, action, ago in [("real1", "reply", "error", 1), ("real1", "reply", "pass", 1), ("real1", "action_claims", "error", 1),
                                        ("real1", "action_claims", "blocked", 50), ("test1", "action_claims", "error", 1)]:
            db.x("INSERT INTO guard_events(ts,tenant_id,guard,action) VALUES(?,?,?,?)", (now - ago * 3600, tid, guard, action))
    monkeypatch.setattr(owner_analytics, "scans", lambda *a: [{"id": "real1", "test": False}, {"id": "test1", "test": True}])
    with TestClient(app) as c:
        assert c.get("/api/owner/insights/guards").status_code == 401
        assert c.post("/api/auth/login", json={"username": "guards-owner", "password": pw}).status_code == 200
        d = c.get("/api/owner/insights/guards").json()
        assert d["day"]["turns"] == 2 and d["day"]["rows"] == [{"guard": "action_claims", "pass": 0, "rewritten": 0, "blocked": 0, "error": 1, "error_rate_pct": 50.0}]
        assert d["week"]["rows"][0]["blocked"] == 1
        assert c.get("/api/owner/insights/guards?include_test=1").json()["day"]["rows"][0]["error"] == 2
    c = client("student")
    try: assert c.get("/api/owner/insights/guards").status_code in (401, 403, 404)
    finally: c.__exit__(None, None, None)


def test_a_real_app_start_prints_the_records_on_stdout(tmp_path):
    """The telemetry question: the server is started the way the container starts it, and its stdout is read."""
    import httpx
    with socket.socket() as s: s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    env = {**os.environ, "OPERATOR_DATA_DIR": str(tmp_path), "OPERATOR_DISABLE_LLM": "1", "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    for k in ("OPERATOR_DEMO_DB", "OPERATOR_ALLOW_NET"): env.pop(k, None)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    mint = subprocess.run([sys.executable, "-c", "from operator_ai import buyer; print('CODE=' + buyer.new_invite('guards', 1, 'test'))"], env=env, cwd=root, capture_output=True, text=True, timeout=120)
    code = mint.stdout.rsplit("CODE=", 1)[-1].strip(); assert code, mint.stderr[-2000:]
    with open(tmp_path / "out.txt", "wb") as out, open(tmp_path / "err.txt", "wb") as err:
        p = subprocess.Popen([sys.executable, "-m", "uvicorn", "operator_ai.app:app", "--host", "127.0.0.1", "--port", str(port)], stdout=out, stderr=err, env=env, cwd=root)
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30, trust_env=False) as c:
                for _ in range(240):
                    try:
                        if c.get("/health").status_code == 200: break
                    except httpx.HTTPError: pass
                    assert p.poll() is None, (tmp_path / "err.txt").read_text("utf-8", "replace")[-2000:]
                    time.sleep(0.5)
                h = {"Origin": f"http://127.0.0.1:{port}"}
                s = c.post("/api/signup", headers=h, json={"invite": code, "business": "Riverside Growth DEMO", "display": "Sam", "username": "guards-member",
                                                           "password": __import__("secrets").token_urlsafe(18), "accept_terms": True})
                assert s.status_code == 200, s.text
                h["X-CSRF-Token"] = c.cookies.get("opai_csrf") or ""   # what the web app does (web/src/lib/csrf.ts)
                r = c.post("/api/mbang/agent/threads", json={"text": "what should I say on a sales call?"}, headers=h)
                assert r.status_code == 200, r.text
                for _ in range(240):
                    m = c.get(f"/api/mbang/agent/threads/{r.json()['id']}/messages/{r.json()['message_id']}").json()
                    if m["meta"].get("status") != "running": break
                    time.sleep(0.5)
        finally:
            p.terminate()
            try: p.wait(20)
            except subprocess.TimeoutExpired: p.kill(); p.wait(20)
    lines = [json.loads(x) for x in (tmp_path / "out.txt").read_text("utf-8", "replace").splitlines() if x.startswith('{"event":')]
    seen = [x for x in lines if x["event"] == "turn_grounding"]
    assert seen and seen[0]["thread_id"] and seen[0]["grounding_gate"] in ("pass", "rewritten", "blocked")
    assert "sales call" not in json.dumps(lines)
