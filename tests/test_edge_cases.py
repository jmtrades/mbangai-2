"""Enterprise edge cases (W6, docs/EDGE_CASES.md): approval expiry closes the queue card too, a client workspace removed mid-project
(suspend) cancels its pending approvals, signs everyone out and stops approved work, writes are never blindly retried after a timeout,
Stripe writes carry an idempotency key, partial refunds keep access, and duplicate payment events are ignored. Fake network only."""
import json, time
import pytest, requests
from operator_ai import spend_guard
from fastapi.testclient import TestClient
from operator_ai import tenancy, db, auth, exec_hub as hub, usage
from tests.exec_fakes import net, OWNER  # noqa: F401
from tests.test_api_exec import app, owner, P  # noqa: F401
from tests.test_exec_google_ads import LAUNCH

@pytest.fixture(scope="module")
def boss(app):
    with db.use(db.DB):
        try: auth.create_user("owner-edge", "owner", "Owner", pw="owner-edge-password-1", demo=False)
        except Exception: pass
    c = TestClient(app); c.__enter__()
    assert c.post("/api/auth/login", json={"username": "owner-edge", "password": "owner-edge-password-1"}).status_code == 200
    return c

def _qstatus(qid): return db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"]

def test_expired_approval_closes_action_and_queue_card(app, net):
    c, tid = owner(app)
    assert c.post("/api/mbang/exec/areas/google_ads/practice", json={"on": True}).status_code == 200   # labelled practice opt-in (setup mode otherwise)
    with tenancy.use(tid):
        a = hub.propose("google_ads", "launch", LAUNCH, OWNER); qid = db.q("SELECT qid FROM ex_actions WHERE id=?", (a["id"],), one=True)["qid"]
        assert a["status"] == "awaiting" and qid and _qstatus(qid) == "pending"
        assert hub.expire_stale(time.time() + hub.APPROVAL_TTL + 60) == 1
        assert hub.public(a["id"])["status"] == "expired" and _qstatus(qid) == "expired"
        assert hub.decide(a["id"], "approved", OWNER)["status"] == "expired"          # a stale Approve tap does nothing
        assert hub.expire_stale(time.time() + hub.APPROVAL_TTL + 60) == 0
    assert net.calls == []

def test_client_workspace_suspended_mid_project(app, net, boss):
    c, tid = owner(app)
    assert c.post("/api/mbang/exec/areas/google_ads/practice", json={"on": True}).status_code == 200   # labelled practice opt-in (setup mode otherwise)
    with tenancy.use(tid):
        a = hub.propose("google_ads", "launch", LAUNCH, OWNER)
        b = hub.propose("google_ads", "launch", {**LAUNCH, "name": "second"}, OWNER)
        hub.decide(b["id"], "approved", OWNER, wait=False)                      # approved, but runs after the suspend (below)
    assert c.post("/api/owner/workspaces/" + tid + "/suspend").status_code in (401, 403)   # a client can't suspend anyone
    lst = boss.get("/api/owner/workspaces").json()["workspaces"]; assert any(w["id"] == tid and w["status"] == "active" for w in lst)
    r = boss.post(f"/api/owner/workspaces/{tid}/suspend").json(); assert r["status"] == "suspended" and r["cancelled_approvals"] == 1
    me = c.get("/api/me"); assert me.status_code == 401 or me.json().get("user") is None, me.text           # signed out: no user is served
    assert c.get(P + "/areas").status_code == 401
    t = tenancy.get(tid); assert t["status"] == "suspended"
    with pytest.raises(tenancy.TenantError):
        with tenancy.use(tid): pass
    ou = boss.get("/api/owner/usage").json()["workspaces"]; assert any(w["tenant"] == tid and w.get("status") == "suspended" for w in ou)
    # an approval that was already running when the client was removed fails closed (nothing sent)
    with tenancy.use({**t, "status": "active"}):
        db.x("UPDATE ex_actions SET status='running' WHERE id=?", (b["id"],)); hub._run(b["id"])
        x = hub.public(b["id"]); assert x["status"] == "failed" and "suspended" in x["error"]["message"]
        assert hub.public(a["id"])["status"] == "cancelled"
    assert boss.post(f"/api/owner/workspaces/{tid}/resume").json()["status"] == "active"
    with tenancy.use(tid): assert hub.public(a["id"])["status"] == "cancelled"        # stays cancelled: ask again
    assert boss.post("/api/owner/workspaces/nope/suspend").status_code == 404

class _Resp:
    def __init__(self, code=200, j=None): self.status_code, self._j, self.headers, self.content = code, j or {}, {}, b"{}"
    def json(self): return self._j

def test_write_not_retried_after_read_timeout_reads_are(monkeypatch):
    hub.load_areas(); calls = []
    monkeypatch.setattr(hub, "SLEEP", lambda s: None)
    def boom(method, url, **kw):
        calls.append(method)
        if len(calls) == 1: raise requests.ReadTimeout("slow")
        return _Resp(200, {"ok": True})
    monkeypatch.setattr(requests, "request", boom)
    h = hub.Http("google_ads", "live", "ex_test")
    from tests.sg_helpers import ticket
    with pytest.raises(spend_guard.Blocked): h.req("POST", "https://example.invalid/send", json_body={"a": 1})   # hardening2: no approved card, no ad write
    assert calls == []
    with ticket(), pytest.raises(hub.ExError) as e: h.req("POST", "https://example.invalid/send", json_body={"a": 1})
    assert e.value.kind == "unknown" and "twice" in e.value.fix and calls == ["POST"]
    calls.clear(); assert hub.Http("google_ads", "live").req("GET", "https://example.invalid/read") == {"ok": True} and calls == ["GET", "GET"]
    calls.clear()
    def refused(method, url, **kw):
        calls.append(method)
        if len(calls) == 1: raise requests.ConnectionError("HTTPSConnectionPool: NewConnectionError: Failed to establish a new connection")
        return _Resp(200, {"ok": True})
    monkeypatch.setattr(requests, "request", refused)
    with ticket(): assert hub.Http("google_ads", "live").req("POST", "https://example.invalid/send") == {"ok": True} and calls == ["POST", "POST"]   # never sent: safe

def test_stripe_writes_carry_idempotency_key(monkeypatch):
    hub.load_areas(); seen = []
    monkeypatch.setattr(requests, "request", lambda m, u, **kw: seen.append(kw.get("headers") or {}) or _Resp(200, {"id": "x"}))
    h = hub.Http("stripe_pay", "live", "ex_abc")
    h.req("POST", "https://api.stripe.com/v1/payment_links", data={"a": 1}); h.req("GET", "https://api.stripe.com/v1/balance")
    assert seen[0]["Idempotency-Key"] == "ex_abc-1" and "Idempotency-Key" not in seen[1]

def _hook(ev):
    from operator_ai import console
    body = json.dumps(ev).encode(); return console.payment_webhook(body, console.sign(body))

def test_refunds_partial_keeps_access_full_revokes_duplicates_ignored(app, monkeypatch):
    from operator_ai import console; monkeypatch.setattr(console, "_real", lambda: False)   # signed MOCK events (DEMO)
    with db.use(db.DB):
        auth.create_user("refund.demo@example.com", "student", "Refund Demo (DEMO)", pw="refund-demo-pw-1", demo=True)
        ch = {"object": "charge", "billing_details": {"email": "refund.demo@example.com"}, "amount": 30000}
        r = _hook({"id": "evt_edge_partial", "type": "charge.refunded", "data": {"object": {**ch, "refunded": False, "amount_refunded": 5000}}})
        assert r["access"] == "kept" and r["partial_refund"] == 5000
        assert db.q("SELECT role, pw FROM users WHERE username=?", ("refund.demo@example.com",), one=True)["pw"] != "disabled$x"
        assert _hook({"id": "evt_edge_partial", "type": "charge.refunded", "data": {"object": {**ch, "refunded": True}}}) == {"duplicate": True}
        r = _hook({"id": "evt_edge_full", "type": "charge.refunded", "data": {"object": {**ch, "refunded": True, "amount_refunded": 30000}}})
        assert r["access"] == "revoked"
        assert db.q("SELECT pw FROM users WHERE username=?", ("refund.demo@example.com",), one=True)["pw"] == "disabled$x"


def test_meta_ads_expiry_and_suspend_cancel(app, boss):
    from operator_ai import meta_ads
    c, tid = owner(app)
    with tenancy.use(tid):
        sp = {"mode": "practice"}; summ = {"daily_txt": "£10 (PRACTICE)", "days": 3}
        a = meta_ads.propose("launch", sp, summ, {"username": "boss"}); qa = db.q("SELECT qid FROM meta_actions WHERE id=?", (a["id"],), one=True)["qid"]
        b = meta_ads.propose("launch", sp, summ, {"username": "boss"})
        assert hub.tick(time.time() + meta_ads.APPROVAL_TTL + 60) >= 2         # scheduler tick expires both
        assert meta_ads.public(a["id"])["status"] == "expired" and (not qa or _qstatus(qa) == "expired")
        d = meta_ads.propose("launch", sp, summ, {"username": "boss"})
    assert boss.post(f"/api/owner/workspaces/{tid}/suspend").json()["cancelled_approvals"] == 1
    with tenancy.use({**tenancy.get(tid), "status": "active"}):
        assert meta_ads.public(d["id"])["status"] == "cancelled"
        db.x("UPDATE meta_actions SET status='running' WHERE id=?", (d["id"],)); meta_ads._run(d["id"])
        x = meta_ads.public(d["id"]); assert x["status"] == "failed" and "suspended" in json.dumps(x["error"])
    boss.post(f"/api/owner/workspaces/{tid}/resume")
