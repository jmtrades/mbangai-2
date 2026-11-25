"""Parity T1: embedded Whop checkout, $297 a month USD. Offline: signed webhooks with a dummy ws_test_ secret, no network.
Access is granted by a verified webhook only; the return page and onComplete never grant. Sandbox is the default; production is
refused without the box-only owner switch AND a separate approval record."""
import base64, hashlib, hmac, json, logging, pathlib, re, time, uuid
import pytest
from fastapi.testclient import TestClient
from operator_ai import db, settings, tenancy, whop_billing as wb

SECRET = "ws_test_dummy_0123456789abcdef"
ROOT = pathlib.Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module", autouse=True)
def booted():
    from operator_ai.app import app
    c = TestClient(app); c.__enter__(); yield


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", SECRET)
    monkeypatch.setenv("WHOP_PLAN_ID", "plan_demo297sandbox")
    monkeypatch.delenv("WHOP_ENVIRONMENT", raising=False)
    monkeypatch.delenv("WHOP_PLAN_PRICE_USD", raising=False)
    monkeypatch.delenv("WHOP_API_KEY", raising=False)


def _mail(): return f"qa.test.{uuid.uuid4().hex[:8]}@example.com"

def _signed(ev, secret=SECRET, ts=None, mid=None):
    body = json.dumps(ev).encode(); mid = mid or ("msg_" + uuid.uuid4().hex); ts = str(int(ts or time.time()))
    sig = base64.b64encode(hmac.new(secret.encode(), f"{mid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return body, {"webhook-id": mid, "webhook-timestamp": ts, "webhook-signature": "v1," + sig}

def _pay(email, typ="payment.succeeded", tenant=None, order="ord_test_1", **data):
    md = {"order": order}
    if tenant: md["tenant"] = tenant
    return {"id": "msg_x", "type": typ, "api_version": "v1", "timestamp": "2026-11-25T10:00:00Z", "account_id": "biz_DEMO000001",
            "data": {"id": "pay_" + uuid.uuid4().hex[:10], "status": "paid", "metadata": md, "user": {"email": email, "name": "Qa Test"},
                     "plan": {"id": "plan_demo297sandbox"}, **data}}

def _client():
    from operator_ai.app import app
    c = TestClient(app); c.__enter__(); return c


# ---- signature -------------------------------------------------------------------------------------------------------------
def test_valid_signature_accepted_wrong_and_stale_refused():
    body, h = _signed(_pay(_mail()))
    assert wb.handle(body, h).get("member")
    body, h = _signed(_pay(_mail()), secret="ws_test_other_secret")
    with pytest.raises(PermissionError): wb.handle(body, h)
    body, h = _signed(_pay(_mail()), ts=time.time() - 301)
    with pytest.raises(PermissionError): wb.handle(body, h)
    body, h = _signed(_pay(_mail()), ts=time.time() + 301)
    with pytest.raises(PermissionError): wb.handle(body, h)
    body, h = _signed(_pay(_mail())); h.pop("webhook-signature")
    with pytest.raises(PermissionError): wb.handle(body, h)

def test_tampered_body_refused():
    body, h = _signed(_pay(_mail()))
    with pytest.raises(PermissionError): wb.handle(body.replace(b"plan_demo297sandbox", b"plan_other"), h)

def test_no_secret_configured_refuses_every_event(monkeypatch):
    monkeypatch.delenv("WHOP_WEBHOOK_SECRET")
    body, h = _signed(_pay(_mail()), secret="")
    with pytest.raises(PermissionError): wb.handle(body, h)

def test_http_route_401_on_bad_signature_and_stale():
    c = _client()
    body, h = _signed(_pay(_mail()), secret="ws_test_wrong")
    assert c.post("/api/payments/whop/webhook", content=body, headers=h).status_code == 401
    body, h = _signed(_pay(_mail()), ts=time.time() - 3600)
    assert c.post("/api/payments/whop/webhook", content=body, headers=h).status_code == 401
    body, h = _signed(_pay(_mail()))
    r = c.post("/api/payments/whop/webhook", content=body, headers=h)
    assert r.status_code == 200 and SECRET not in r.text


# ---- payment.succeeded ------------------------------------------------------------------------------------------------------
def test_replay_is_duplicate_and_makes_no_second_member():
    email = _mail(); body, h = _signed(_pay(email))
    assert wb.handle(body, h)["member"] == email
    assert wb.handle(body, h) == {"duplicate": True}
    assert len(db.q("SELECT id FROM users WHERE username=?", (email,))) == 1

def test_succeeded_makes_one_member_in_the_tenant_with_plan_audit_and_one_pending_welcome():
    tid = f"w{uuid.uuid4().hex[:8]}"; tenancy.provision(tid, "QA TEST Co", "client", owner_username=f"boss-{tid}", owner_password="correct-horse-battery-1")
    email = _mail(); body, h = _signed(_pay(email, tenant=tid, order="ord_qa_77"))
    res = wb.handle(body, h)
    assert res["member"] == email and res["plan"] == "whop_297_month_usd" and res["demo"] is True
    assert not db.q("SELECT id FROM users WHERE username=?", (email,))            # not in the default workspace
    with tenancy.use(tid):
        us = db.q("SELECT * FROM users WHERE username=?", (email,)); assert len(us) == 1 and us[0]["demo"] == 1 and us[0]["role"] == "student"
        b = wb.billing(email); assert (b["provider"], b["plan"], b["status"], b["demo"]) == ("whop", "whop_297_month_usd", "active", 1)
        st = db.q("SELECT name, demo FROM students WHERE email=?", (email,), one=True); assert st["demo"] == 1 and "(DEMO)" in st["name"]
        drafts = db.q("SELECT status, agent, kind FROM queue WHERE recipient=? AND agent='members' AND kind='welcome'", (email,))
        assert [d["status"] for d in drafts] == ["pending"]
        assert not db.q("SELECT id FROM queue WHERE recipient=? AND status IN ('sent','approved')", (email,))
        assert db.q("SELECT id FROM audit WHERE action='whop_payment.succeeded'")
    o = wb.order("ord_qa_77"); assert o and o["status"] == "paid"

def test_unknown_tenant_in_metadata_is_refused_not_granted_elsewhere():
    email = _mail(); body, h = _signed(_pay(email, tenant="no_such_workspace"))
    with pytest.raises(ValueError): wb.handle(body, h)
    assert not db.q("SELECT id FROM users WHERE username=?", (email,))

def test_wrong_plan_is_not_granted():
    email = _mail(); ev = _pay(email); ev["data"]["plan"] = {"id": "plan_something_else"}
    body, h = _signed(ev); res = wb.handle(body, h)
    assert res.get("ignored") and not db.q("SELECT id FROM users WHERE username=?", (email,))


# ---- failed / cancel -------------------------------------------------------------------------------------------------------
def test_failed_creates_no_member_and_queues_one_dunning_draft():
    email = _mail(); body, h = _signed(_pay(email, typ="payment.failed"))
    res = wb.handle(body, h)
    assert res["dunning"] == "drafted (not sent)" and not db.q("SELECT id FROM users WHERE username=?", (email,))
    d = db.q("SELECT status FROM queue WHERE recipient=? AND kind='dunning'", (email,)); assert [x["status"] for x in d] == ["pending"]

def _member(email):
    body, h = _signed(_pay(email)); wb.handle(body, h)

def _mem_ev(email, typ="membership.updated", **data):
    return {"id": "msg_y", "type": typ, "data": {"id": "mem_" + uuid.uuid4().hex[:8], "user": {"email": email}, "plan": {"id": "plan_demo297sandbox"}, **data}}

def test_cancel_revokes_at_period_end_not_before_and_drafts_one_win_back():
    email = _mail(); _member(email); end = time.time() + 5 * 86400
    body, h = _signed(_mem_ev(email, status="active", cancel_at_period_end=True, renewal_period_end=end))
    res = wb.handle(body, h); assert res["access"] == "ends at period end"
    assert db.q("SELECT pw FROM users WHERE username=?", (email,), one=True)["pw"] != "disabled$x"
    assert wb.sweep(now=end - 60)["revoked"] == 0
    assert db.q("SELECT pw FROM users WHERE username=?", (email,), one=True)["pw"] != "disabled$x"
    assert wb.sweep(now=end + 60)["revoked"] == 1
    assert db.q("SELECT pw FROM users WHERE username=?", (email,), one=True)["pw"] == "disabled$x"
    assert wb.billing(email)["status"] == "ended"
    body, h = _signed(_mem_ev(email, status="active", cancel_at_period_end=True, renewal_period_end=end))
    wb.handle(body, h)   # the same state again: no second win-back
    assert [x["status"] for x in db.q("SELECT status FROM queue WHERE recipient=? AND kind='win-back'", (email,))] == ["pending"]

def test_membership_ended_status_revokes_now():
    email = _mail(); _member(email)
    body, h = _signed(_mem_ev(email, status="canceled")); res = wb.handle(body, h)
    assert res["access"] == "revoked" and db.q("SELECT pw FROM users WHERE username=?", (email,), one=True)["pw"] == "disabled$x"

def test_membership_activated_syncs_renewal():
    email = _mail(); _member(email); end = time.time() + 30 * 86400
    body, h = _signed(_mem_ev(email, typ="membership.activated", status="active", renewal_period_end=end)); wb.handle(body, h)
    b = wb.billing(email); assert b["status"] == "active" and abs(b["renews_at"] - end) < 2 and not b["ends_at"]


# ---- return page / config --------------------------------------------------------------------------------------------------
def test_return_page_status_never_grants():
    c = _client(); email = _mail()
    o = c.post("/api/billing/whop/order", json={}).json(); assert o["order"].startswith("ord_")
    r = c.get(f"/api/billing/whop/return?order={o['order']}&status=succeeded&payment=pay_fake123")
    assert r.status_code == 200 and r.json()["access"] is False and r.json()["status"] == "pending"
    assert wb.order(o["order"])["status"] == "created" and not db.q("SELECT id FROM users WHERE username=?", (email,))
    assert c.get(f"/api/billing/whop/return?order={o['order']}&status=failed").json()["status"] == "failed"
    assert c.get("/api/billing/whop/return?order=ord_nope&status=succeeded").json()["access"] is False

def test_config_default_is_sandbox_with_price_and_banner():
    c = _client(); j = c.get("/api/billing/whop/config").json()
    assert j["environment"] == "sandbox" and j["plan"] == "plan_demo297sandbox" and j["price_usd"] == 297 and j["currency"] == "USD"
    assert j["price_label"] == "$297 / month (USD)" and "no real charge" in j["banner"] and j["terms"]
    assert SECRET not in json.dumps(j)

def test_production_refused_without_switch_and_approval(monkeypatch):
    monkeypatch.setenv("WHOP_ENVIRONMENT", "production"); c = _client()
    r = c.get("/api/billing/whop/config"); assert r.status_code == 409 and "sandbox" in r.json()["detail"].lower()
    monkeypatch.setattr(wb, "_live_switch", lambda: True)          # the switch alone is not enough
    assert c.get("/api/billing/whop/config").status_code == 409
    monkeypatch.setattr(wb, "_live_approval", lambda: {"by": "owner", "at": 1})
    assert c.get("/api/billing/whop/config").json()["environment"] == "production"
    assert "live_whop_enabled" in settings.BOX_ONLY and "live_whop_approval" in settings.BOX_ONLY   # never writable over HTTP

def test_production_env_refuses_webhooks_too_without_the_gate(monkeypatch):
    monkeypatch.setenv("WHOP_ENVIRONMENT", "production")
    body, h = _signed(_pay(_mail()))
    with pytest.raises(wb.NotEnabled): wb.handle(body, h)

def test_price_drift_is_caught(monkeypatch):
    monkeypatch.setenv("WHOP_PLAN_PRICE_USD", "197")
    with pytest.raises(wb.NotEnabled): wb.config()
    monkeypatch.setenv("WHOP_PLAN_PRICE_USD", "297"); assert wb.config()["price_usd"] == 297

def test_missing_plan_id_is_an_honest_not_set_up(monkeypatch):
    monkeypatch.delenv("WHOP_PLAN_ID")
    with pytest.raises(wb.NotEnabled): wb.config()

def test_pricing_page_shows_price_currency_and_sandbox_banner():
    c = _client(); t = c.get("/billing/checkout").text
    assert "$297" in t and "USD" in t and "Test mode: sandbox, no real charge" in t


# ---- owner console ---------------------------------------------------------------------------------------------------------
def test_owner_simulate_makes_a_demo_member_and_members_list_shows_whop(monkeypatch):
    c = _client(); assert c.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
    email = _mail(); r = c.post("/api/owner/members/simulate-whop", json={"email": email, "name": "Qa Test"})
    assert r.status_code == 200 and r.json()["demo"] is True
    m = c.get("/api/owner/members").json()
    row = [x for x in m["members"] if x["username"] == email][0]
    assert row["provider"] == "whop" and row["plan"] == "whop_297_month_usd" and row["billing_status"] == "active" and row["demo"] == 1
    assert "sandbox" in m["mode"].lower() and "MOCK payments only" not in m["mode"]

def test_simulate_is_owner_only():
    c = _client(); assert c.post("/api/owner/members/simulate-whop", json={"email": _mail()}).status_code in (401, 403)
    assert c.post("/api/auth/demo", json={"role": "student"}).status_code == 200
    assert c.post("/api/owner/members/simulate-whop", json={"email": _mail()}).status_code == 403

def test_simulate_refused_in_production_env(monkeypatch):
    monkeypatch.setenv("WHOP_ENVIRONMENT", "production")
    with pytest.raises(PermissionError): wb.simulate(_mail(), "Qa Test")


# ---- secrets / no Stripe ---------------------------------------------------------------------------------------------------
def test_secret_never_in_logs_or_responses(caplog, monkeypatch):
    monkeypatch.setenv("WHOP_API_KEY", "apik_test_dummy_zzz")
    caplog.set_level(logging.DEBUG); c = _client(); email = _mail()
    body, h = _signed(_pay(email)); out = [c.post("/api/payments/whop/webhook", content=body, headers=h).text]
    body, h = _signed(_pay(email), secret="ws_test_wrong"); out.append(c.post("/api/payments/whop/webhook", content=body, headers=h).text)
    out.append(c.get("/api/billing/whop/config").text)
    blob = "\n".join(out) + caplog.text + json.dumps([dict(r) for r in db.q("SELECT * FROM audit ORDER BY id DESC LIMIT 200")], default=str)
    assert SECRET not in blob and "apik_test_dummy_zzz" not in blob

def test_no_stripe_in_the_whop_flow():
    src = (ROOT / "operator_ai" / "whop_billing.py").read_text(encoding="utf-8")
    assert not re.search(r"stripe", src, re.I)
    for p in ("web/src/components/WhopCheckout.tsx", "web/src/door/BillingReturn.tsx"):
        f = ROOT / p
        assert f.exists(), p
        assert not re.search(r"stripe", f.read_text(encoding="utf-8"), re.I), p

def test_the_297_flow_never_calls_credits_checkout(monkeypatch):
    from operator_ai import credits
    def boom(*a, **k): raise AssertionError("credits checkout called from the Whop flow")
    for n in ("checkout", "start_checkout", "create_checkout"):
        if hasattr(credits, n): monkeypatch.setattr(credits, n, boom)
    import requests
    def no_net(method, url, **k): raise AssertionError(f"network call in the Whop flow: {url}")
    monkeypatch.setattr(requests, "request", no_net)
    email = _mail(); body, h = _signed(_pay(email)); assert wb.handle(body, h)["member"] == email
    wb.config(); wb.new_order()

def test_checkout_component_oncomplete_never_grants():
    """Front-end rule checked on the source: onComplete only records analytics; no grant/webhook/member endpoint in the component."""
    src = (ROOT / "web/src/components/WhopCheckout.tsx").read_text(encoding="utf-8")
    assert "onComplete" in src and "CheckoutElement" in src and "@whop/elements-react" in src
    assert not re.search(r"/api/(payments|owner|members|auth)", src)
    calls = set(re.findall(r"/api/[\w/\-]+", src)); assert calls <= {"/api/billing/whop/config", "/api/billing/whop/order", "/api/billing/whop/analytics"}, calls
