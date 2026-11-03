"""agentichard-v1: every action runs once, decisions are final, failures are plain + recoverable, repeats are idempotent."""
import json, threading
import pytest
from operator_ai import db, action_safety as AS

def _client(role="owner"):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/demo", json={"role": role}).status_code == 200
    return c

def _item(agent="email", kind="email", body="DEMO: hi there, worth a chat this week?", meta=None):
    db.init()
    return db.enqueue(None, agent, kind, "email", "demo-lead@example.test", "DEMO subject", body, meta=meta or {"prior_contact": "lead application"}, demo=True)

# ---------------------------------------------------------------- decisions are final and atomic
def test_double_approve_runs_delivery_once(monkeypatch):
    from operator_ai import channels_ext
    calls = []
    monkeypatch.setattr(channels_ext, "deliver", lambda r: calls.append(r["id"]) or "MOCK: recorded, not sent")
    c = _client(); qid = _item()
    a = c.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}).json()
    b = c.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}).json()
    assert a["status"] == "approved" and calls == [qid]
    assert b.get("already_decided") and b["confirmation"]["state"] == "already" and calls == [qid]

def test_reject_then_approve_is_refused():
    qid = _item()
    assert db.decide(qid, "rejected", "boss")["status"] == "rejected"
    r = db.decide(qid, "approved", "boss")
    assert r["already_decided"] and db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"] == "rejected"
    assert db.q("SELECT 1 FROM audit WHERE action='decide_repeat_ignored' AND target=?", (f"queue:{qid}",), one=True)

def test_body_cannot_change_after_approval():
    qid = _item()
    db.decide(qid, "approved", "boss")
    r = db.decide(qid, "approved", "boss", body="DIFFERENT TEXT")
    assert r["already_decided"] and db.q("SELECT body FROM queue WHERE id=?", (qid,), one=True)["body"].startswith("DEMO: hi")

def test_concurrent_approves_one_winner(monkeypatch):
    from operator_ai import vslfunnel
    hits = []
    monkeypatch.setattr(vslfunnel, "on_queue_decision", lambda item, d, by="owner": hits.append(item["id"]))
    qid = _item(agent="vsl_funnel", kind="funnel-publish", meta={"vsl_funnel": "x", "prospect_facing": False})
    out = []
    ts = [threading.Thread(target=lambda: out.append(db.decide(qid, "approved", "boss"))) for _ in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(hits) == 1 and sum(1 for r in out if not r.get("already_decided")) == 1

# ---------------------------------------------------------------- plain failures + recovery
def test_delivery_failure_is_plain_saved_and_retryable(monkeypatch):
    from operator_ai import channels_ext
    state = {"fail": True, "n": 0}
    def deliver(r):
        state["n"] += 1
        if state["fail"]: raise ConnectionError("HTTPSConnectionPool(host='api.secret-provider.example', port=443): Max retries exceeded")
        return "MOCK: recorded, not sent"
    monkeypatch.setattr(channels_ext, "deliver", deliver)
    c = _client(); qid = _item()
    r = c.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}).json()
    assert r["delivery_ok"] is False and r["delivery"].startswith("NOT SENT:")
    assert "ConnectionError" not in r["delivery"] and "secret-provider" not in r["delivery"] and "Traceback" not in json.dumps(r)
    assert r["confirmation"]["state"] == "failed" and r["confirmation"]["retry"].endswith("/retry-delivery")
    m = json.loads(db.q("SELECT meta FROM queue WHERE id=?", (qid,), one=True)["meta"])
    assert m["delivery_failed"]["attempts"] == 1
    state["fail"] = False
    r2 = c.post(f"/api/queue/{qid}/retry-delivery").json()
    assert r2["delivery_ok"] is True and state["n"] == 2
    r3 = c.post(f"/api/queue/{qid}/retry-delivery")
    assert r3.status_code == 409 and r3.json()["code"] == "nothing_to_retry" and state["n"] == 2

def test_retry_never_runs_for_pending_or_rejected():
    c = _client(); qid = _item()
    r = c.post(f"/api/queue/{qid}/retry-delivery"); assert r.status_code == 409 and r.json()["code"] == "not_approved"
    db.decide(qid, "rejected", "boss")
    assert c.post(f"/api/queue/{qid}/retry-delivery").status_code == 409

def test_plain_reasons_hide_internals():
    for e in (TimeoutError("read timed out at /srv/x.py"), PermissionError("401 invalid token sk-abc"), RuntimeError("Traceback ... KeyError 'x'")):
        why, _ = AS.plain(e)
        assert "sk-" not in why and "/srv" not in why and "Error" not in why

def test_confirmation_shapes():
    assert AS.confirm({"id": 1, "status": "pending", "subject": "s"})["waiting_for"] == "your approval tap"
    assert "Nothing was sent" in AS.confirm({"id": 1, "status": "rejected", "subject": "s"})["what_happened"]
    assert "practice" in AS.confirm({"id": 1, "status": "approved", "subject": "s"}, {"ok": True, "text": "MOCK: recorded"})["what_happened"]

# ---------------------------------------------------------------- once()
def test_once_is_atomic_across_threads():
    db.init(); out = []
    ts = [threading.Thread(target=lambda: out.append(AS.once("k:test:1"))) for _ in range(10)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert out.count(True) == 1

# ---------------------------------------------------------------- Idempotency-Key middleware
def test_idempotency_replay_mismatch_and_bad_key(monkeypatch):
    from operator_ai import channels_ext
    calls = []
    monkeypatch.setattr(channels_ext, "deliver", lambda r: calls.append(1) or "MOCK")
    c = _client(); qid = _item(); h = {"Idempotency-Key": "test-key-0001"}
    a = c.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}, headers=h)
    b = c.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}, headers=h)
    assert a.status_code == b.status_code == 200 and b.headers.get("Idempotent-Replay") == "true" and a.json() == b.json() and calls == [1]
    m = c.post(f"/api/queue/{qid}/decide", json={"decision": "rejected"}, headers=h)
    assert m.status_code == 422 and m.json()["code"] == "idempotency_mismatch"
    assert c.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}, headers={"Idempotency-Key": "x y"}).status_code == 400

def test_idempotency_keys_are_per_session():
    c1, c2 = _client(), _client(); q1 = _item(); q2 = _item()
    h = {"Idempotency-Key": "shared-key-0002"}
    assert c1.post(f"/api/queue/{q1}/decide", json={"decision": "rejected"}, headers=h).status_code == 200
    r = c2.post(f"/api/queue/{q1}/decide", json={"decision": "rejected"}, headers=h)
    assert r.headers.get("Idempotent-Replay") is None   # another session's key never replays someone else's answer

def test_frontend_sends_idempotency_key():
    from pathlib import Path
    s = (Path(__file__).resolve().parents[1] / "web/src/lib/api.ts").read_text()
    assert '"Idempotency-Key": key' in s and "c-${body.client_id}" in s
