"""Whop embedded checkout (Junior t900u-t902u, 3 Dec 2026: "Embed whop instead", "297 and 2997"). Offline, no keys, no network.

1  Prices: $297 a month, $2,497 a year, 50,000 credits a month on both; /pricing and the membership line say so.
2  Webhook: Standard Webhooks signature (HMAC-SHA256 keyed with the literal ws_ secret), 5-minute tolerance, 503 without a secret.
3  payment.succeeded for our product moves the workspace to the membership plan (50,000 a month); the same webhook-id twice is
   applied once; membership.deactivated moves it back to Free; another product's events are ignored.
4  A purchase from the public page (no workspace in metadata) is matched by the login email, or claimed at the next credits read.
5  Checkout page: hidden until the webhook secret is set (preview=1 shows it); the Whop element is mounted with our plan id and a
   CSP that allows only Whop's script besides our nonce; OPERATOR_BILLING_PROVIDER=stripe hides the Whop buttons."""
import base64, hashlib, hmac, json, time, uuid

import pytest
from fastapi.testclient import TestClient

from operator_ai import credits, db, price_book, tenancy, whop_billing as W
from tests.test_api_exec import app, owner  # noqa: F401

SECRET = "ws_test_" + "ab" * 24


def _sign(body: bytes, mid=None, ts=None, secret=SECRET):
    mid = mid or "msg_" + uuid.uuid4().hex[:16]; ts = str(int(ts or time.time()))
    sig = base64.b64encode(hmac.new(secret.encode(), f"{mid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
    return {"webhook-id": mid, "webhook-timestamp": ts, "webhook-signature": "v1," + sig, "content-type": "application/json"}


def _pay(tid=None, email="", plan=W.PLAN_MONTHLY, mem=None, typ="payment.succeeded", product=W.PRODUCT_ID):
    mem = mem or "mem_" + uuid.uuid4().hex[:12]
    if typ.startswith("membership."):
        d = {"id": mem, "product_id": product, "variant_id": plan, "status": "canceled" if "deactivated" in typ else "active", "metadata": {}}
    else:
        d = {"id": "pay_" + uuid.uuid4().hex[:10], "membership_id": mem, "customer_email": email, "billing_reason": "subscription_create",
             "metadata": {"app": "mbangai", "mbang_plan": plan, **({"mbang_tenant": tid} if tid else {})}}
        if product != W.PRODUCT_ID: d["metadata"] = {"app": "other"}; d["product_id"] = product
    return {"id": "msg_x", "type": typ, "api_version": "v1", "data": d}, mem


def _plan(tid):
    with tenancy.use(tid): return credits._wallet()["plan"], credits.balance().get("allowance")


@pytest.fixture
def secret(monkeypatch):
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", SECRET); monkeypatch.delenv("OPERATOR_BILLING_PROVIDER", raising=False)
    monkeypatch.delenv("WHOP_PLAN_YEARLY", raising=False)


def _post(c, ev, **kw):
    b = json.dumps(ev).encode()
    return c.post("/api/webhooks/whop", content=b, headers=_sign(b, **kw))


# ------------------------------------------------------------------ 1
def test_prices_are_297_and_2497_with_50k_credits():
    m = price_book.MEMBERSHIP
    assert (m["monthly"], m["yearly"], m["currency"], m["included_credits"]) == (297, 2497, "usd", 50000)
    assert price_book.membership_price_line() == "$297 a month, or $2,497 a year (save $1,067)"
    assert credits.config()["plans"]["membership"]["monthly_credits"] == 50000


def test_pricing_page_shows_new_prices_and_whop_join(app, secret):  # noqa: F811
    t = TestClient(app).get("/pricing").text
    assert "$297 a month" in t and "$2,497 a year (save $1,067)" in t and "$497" not in t and "4,000" not in t
    assert "/checkout/whop?plan=monthly" in t and "Secure checkout by Whop" in t
    assert "/checkout/whop?plan=yearly" in t and "Join yearly: $2,497 a year" in t
    assert "Yearly checkout opens shortly" not in t


def test_pricing_page_without_secret_stays_honest(app, monkeypatch):  # noqa: F811
    monkeypatch.delenv("WHOP_WEBHOOK_SECRET", raising=False)
    t = TestClient(app).get("/pricing").text
    assert "Card payments open shortly" in t and "/checkout/whop" not in t


# ------------------------------------------------------------------ 2
def test_verify_signature_rules():
    b = b'{"type":"payment.succeeded"}'
    h = _sign(b)
    assert W.verify(b, h, SECRET) == h["webhook-id"]
    with pytest.raises(PermissionError): W.verify(b + b" ", h, SECRET)
    with pytest.raises(PermissionError): W.verify(b, h, SECRET + "x")
    with pytest.raises(PermissionError): W.verify(b, _sign(b, ts=time.time() - 600), SECRET)
    with pytest.raises(PermissionError): W.verify(b, {k: v for k, v in h.items() if k != "webhook-signature"}, SECRET)
    with pytest.raises(PermissionError): W.verify(b, {**h, "webhook-signature": "v1,!!notbase64"}, SECRET)


def test_webhook_refuses_bad_signature_and_missing_secret(app, monkeypatch):  # noqa: F811
    c = TestClient(app); b = b'{"type":"payment.succeeded","data":{}}'
    monkeypatch.delenv("WHOP_WEBHOOK_SECRET", raising=False)
    assert c.post("/api/webhooks/whop", content=b, headers=_sign(b)).status_code == 503
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", SECRET)
    assert c.post("/api/webhooks/whop", content=b, headers=_sign(b, secret="ws_wrong")).status_code == 400
    assert c.post("/api/webhooks/whop", content=b, headers={"content-type": "application/json"}).status_code == 400


# ------------------------------------------------------------------ 3
def test_payment_grants_membership_once_and_cancel_revokes(app, secret):  # noqa: F811
    c0, tid = owner(app); c = TestClient(app)
    assert _plan(tid)[0] != "membership"
    ev, mem = _pay(tid=tid)
    b = json.dumps(ev).encode(); h = _sign(b)
    r = c.post("/api/webhooks/whop", content=b, headers=h)
    assert r.status_code == 200 and r.json().get("changed") is True, r.text
    plan, allow = _plan(tid)
    assert plan == "membership" and float(allow) == 50000
    r2 = c.post("/api/webhooks/whop", content=b, headers=h)              # Whop retry: same webhook-id
    assert r2.json().get("duplicate") is True
    r3 = _post(c, _pay(tid=tid, mem=mem)[0])                              # a renewal payment: still the membership, no change
    assert r3.json().get("changed") is False and _plan(tid)[0] == "membership"
    off, _ = _pay(mem=mem, typ="membership.deactivated")
    r4 = _post(c, off)
    assert r4.json().get("active") is False and _plan(tid)[0] == "free"
    j = c0.get("/api/credits").json()
    assert j["membership"]["monthly"] == 297 and j["membership"]["checkout"]["open"] is True
    assert f"ws={tid}" in j["membership"]["checkout"]["monthly_url"]


def test_other_products_are_ignored(app, secret):  # noqa: F811
    _, tid = owner(app)
    ev, _ = _pay(tid=tid, plan="plan_someoneelse", product="prod_other")
    r = _post(TestClient(app), ev)
    assert "ignored" in r.json() and _plan(tid)[0] != "membership"


def test_membership_cannot_be_moved_to_another_workspace(app, secret):  # noqa: F811
    _, a = owner(app); _, b = owner(app); c = TestClient(app)
    ev, mem = _pay(tid=a); _post(c, ev)
    ev2, _ = _pay(tid=b, mem=mem); r = _post(c, ev2)
    assert r.json()["tenant"] == a and _plan(b)[0] != "membership"


# ------------------------------------------------------------------ 4
def test_public_page_purchase_matched_by_email(app, secret):  # noqa: F811
    c0, tid = owner(app)
    login = tenancy.reg_exec("SELECT username FROM logins WHERE tid=?", (tid,), one=True)["username"]
    r = _post(TestClient(app), _pay(email=login.upper())[0])
    assert r.json()["tenant"] == tid and _plan(tid)[0] == "membership"


def test_claim_for_unlocks_mixed_case_pricing_email_on_a_lowercase_signup(app, secret):  # noqa: F811
    """A /pricing payment stored with mixed-case email still claims when the signup login is the lowercase form."""
    _, tid = owner(app)
    login = tenancy.reg_exec("SELECT username FROM logins WHERE tid=?", (tid,), one=True)["username"]
    assert login == login.lower()
    ev, mem = _pay(email="not-yet-" + uuid.uuid4().hex[:8] + "@example.com")
    assert _post(TestClient(app), ev).json().get("unclaimed") is True
    mixed = login.upper()
    assert mixed != login
    with db.use(db.DB): db.x("UPDATE whop_memberships SET email=? WHERE membership_id=?", (mixed, mem))
    out = W.claim_for(tenancy.get(tid))
    assert out and out.get("changed") is True and out.get("plan") == "membership"
    assert _plan(tid)[0] == "membership"


def test_a_failed_delivery_can_be_retried_and_then_grants(app, secret, monkeypatch):  # noqa: F811
    """Whop retries the same webhook-id after a 500. The failed row must not stick as a duplicate."""
    _, tid = owner(app)
    ev, _mem = _pay(tid=tid)
    real = W.handle
    n = {"i": 0}

    def flaky(event, event_id):
        n["i"] += 1
        if n["i"] == 1:
            raise RuntimeError("upstream")
        return real(event, event_id)

    monkeypatch.setattr(W, "handle", flaky)
    c = TestClient(app, raise_server_exceptions=False)
    b = json.dumps(ev).encode()
    h = _sign(b, mid="msg_retry_once")
    first = c.post("/api/webhooks/whop", content=b, headers=h)
    assert first.status_code >= 500
    assert _plan(tid)[0] != "membership"
    second = c.post("/api/webhooks/whop", content=b, headers=h)
    assert second.status_code == 200 and second.json().get("changed") is True, second.text
    assert _plan(tid)[0] == "membership"
    again = c.post("/api/webhooks/whop", content=b, headers=h)
    assert again.json().get("duplicate") is True and _plan(tid)[0] == "membership"


def test_paid_member_still_needs_onboarding(app, secret):  # noqa: F811
    """A free workspace that just paid keeps full membership and still opens onboarding (business offer is not filled yet)."""
    from operator_ai import member_onboard
    client, tid = owner(app)
    login = tenancy.reg_exec("SELECT username FROM logins WHERE tid=?", (tid,), one=True)["username"]
    assert _post(TestClient(app), _pay(tid=tid, email=login.upper())[0]).json()["tenant"] == tid
    assert _plan(tid)[0] == "membership"
    me = client.get("/api/me").json()
    with tenancy.use(tid):
        st = member_onboard.state({"username": login, "role": me["user"]["role"]})
    assert st["needed"] is True and st["done"] is False
    ret = TestClient(app).get("/checkout/whop/return?status=succeeded&plan=monthly").text
    assert "/#/agent" in ret and "setup" in ret.lower()


def test_unclaimed_purchase_applies_at_next_credits_read(app, secret):  # noqa: F811
    c0, tid = owner(app)
    login = tenancy.reg_exec("SELECT username FROM logins WHERE tid=?", (tid,), one=True)["username"]
    ev, mem = _pay(email="later+" + uuid.uuid4().hex[:6] + "@example.com")
    assert _post(TestClient(app), ev).json().get("unclaimed") is True
    with db.use(db.DB): db.x("UPDATE whop_memberships SET email=? WHERE membership_id=?", (login, mem))   # as if they signed up with it
    j = c0.get("/api/credits").json()
    assert j.get("plan") == "membership" and _plan(tid)[0] == "membership"


# ------------------------------------------------------------------ 5
def test_checkout_page_hidden_until_ready_preview_and_csp(app, monkeypatch):  # noqa: F811
    c = TestClient(app)
    monkeypatch.delenv("WHOP_WEBHOOK_SECRET", raising=False)
    r = c.get("/checkout/whop?plan=monthly")
    assert r.status_code == 200 and "not-open" in r.text and "elements.js" not in r.text
    r = c.get("/checkout/whop?plan=monthly&preview=1")
    assert W.ELEMENTS_JS in r.text and W.PLAN_MONTHLY in r.text and "$297 a month" in r.text
    csp = r.headers["content-security-policy"]
    assert "script-src 'nonce-" in csp and "https://cdn.whop.com" in csp and "unsafe-inline" not in csp.split("script-src")[1].split(";")[0]
    assert "frame-ancestors 'none'" in csp
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", SECRET)
    y = c.get("/checkout/whop?plan=yearly")
    assert W.ELEMENTS_JS in y.text and W.PLAN_YEARLY_DEFAULT in y.text and "$2,497 a year" in y.text
    monkeypatch.setenv("WHOP_PLAN_YEARLY", "plan_yearlyoverride")
    assert "plan_yearlyoverride" in c.get("/checkout/whop?plan=yearly").text
    ok = c.get("/checkout/whop/return?status=succeeded").text
    assert "Payment received" in ok and "/api/credits" in ok and "/#/agent" in ok   # polls, then auto-continues to onboarding
    assert "No money was taken" in c.get("/checkout/whop/return?status=failed").text


def test_stripe_flag_hides_whop(app, secret, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OPERATOR_BILLING_PROVIDER", "stripe")
    assert W.view()["open"] is False and "/checkout/whop" not in TestClient(app).get("/pricing").text
