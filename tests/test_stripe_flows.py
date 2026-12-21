"""Billing v2 B6: Checkout with price ids + Stripe Tax, subscriptions, the portal and the platform webhook. Stripe is a fake
transport (no network); events are signed with a TEST secret. DEMO client workspaces only."""
import hashlib, hmac, json, threading, time, uuid
import pytest
from operator_ai import tenancy, db, credits, credit_lots as L, price_book

PW = "correct-horse-battery-1"
KEY = "sk_test_" + "FAKEFAKEFAKE0000"
WHSEC = "whsec_" + "testtesttest"


class Resp:
    def __init__(self, code, body): self.status_code, self._b, self.content = code, body, json.dumps(body).encode()
    def json(self): return self._b


class Fake:
    def __init__(self): self.calls = []
    def __call__(self, method, url, data=None, timeout=None, headers=None, **kw):
        self.calls.append((method, url, dict(data or {}), dict(headers or {})))
        if url.endswith("/customers"): return Resp(200, {"id": "cus_test_1"})
        if url.endswith("/checkout/sessions"): return Resp(200, {"id": "cs_test_" + uuid.uuid4().hex[:6], "url": "https://checkout.stripe.test/s"})
        if url.endswith("/billing_portal/sessions"): return Resp(200, {"url": "https://billing.stripe.test/p"})
        if "/subscriptions/" in url: return Resp(200, {"id": url.rsplit("/", 1)[1], "status": "active", "customer": "cus_test_1"})
        raise AssertionError("unexpected " + url)


IDS = {"opai_pack_1k_usd": "price_pack1k", "opai_pack_1k_gbp": "price_pack1k",   # F-004: packs are sold in pounds
       "opai_starter_m_usd": "price_st_m", "opai_growth_m_usd": "price_gr_m",
       "opai_growth_founding_m_usd": "price_gr_fm"}


@pytest.fixture
def ws(monkeypatch, tmp_path):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", KEY); monkeypatch.delenv("OPERATOR_CREDITS_STRIPE_LIVE", raising=False)
    monkeypatch.setattr(price_book, "_path", lambda: tmp_path / "price_book.json"); price_book._cache["m"] = None
    with db.use(db.DB):
        db.init()
        price_book.publish(price_book.draft_from_current("pb-flow-" + uuid.uuid4().hex[:6], plan_prices=IDS), "test", "test ids")
    t = f"sf{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Flows Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert credits._v2() and credits.stripe_mode() == "test"
        yield t
    price_book._cache["m"] = None


def _sid(order): return db.q("SELECT session_id FROM credit_orders WHERE id=?", (order,), one=True)["session_id"]


def _ev(typ, obj, eid=None, created=None):
    return {"id": eid or "evt_" + uuid.uuid4().hex[:10], "type": typ, "created": created or int(time.time()), "data": {"object": obj}}


def test_pack_checkout_uses_price_id_customer_tax_and_metadata(ws):
    f = Fake(); credits.set_plan("starter")
    r = credits.checkout("pack_1k", "boss", "https://x.test", transport=f)
    assert r["checkout_url"] and r["mode"] == "test"
    data = [c for c in f.calls if c[1].endswith("/checkout/sessions")][0][2]
    assert data["line_items[0][price]"] == "price_pack1k" and not any(k.startswith("line_items[0][price_data]") for k in data)
    assert data["customer"] == "cus_test_1" and data["automatic_tax[enabled]"] == "true" and data["tax_id_collection[enabled]"] == "true"
    assert data["billing_address_collection"] == "required" and data["customer_update[address]"] == "auto"
    assert data["metadata[tenant]"] == ws and data["metadata[price_book_version]"].startswith("pb-flow-") and data["metadata[lot_type]"] == "topup"
    assert data["discounts[0][coupon]"] == "PLAN_MEMBER_15"                    # plan members get 15% off packs
    assert all(c[3].get("Idempotency-Key") for c in f.calls if c[0] == "POST")
    credits.checkout("pack_1k", "boss", "https://x.test", transport=f)
    assert len([c for c in f.calls if c[1].endswith("/customers")]) == 1       # one customer per workspace


def test_subscribe_has_automatic_tax_and_metadata(ws):
    f = Fake(); r = credits.subscribe("growth", "m", "usd", False, "boss", "https://x.test", transport=f)
    d = [c for c in f.calls if c[1].endswith("/checkout/sessions")][0][2]
    assert r["checkout_url"] and d["mode"] == "subscription" and d["line_items[0][price]"] == "price_gr_m"
    assert d["automatic_tax[enabled]"] == "true" and d["allow_promotion_codes"] == "true"
    assert d["subscription_data[metadata][tenant]"] == ws and d["subscription_data[metadata][plan]"] == "growth"
    assert d["subscription_data[metadata][founding]"] == "false" and d["subscription_data[metadata][price_book_version]"]
    assert d["success_url"] == "https://x.test/preview/#/agent?plan=growth&subscribed=1"


def test_founding_is_refused_outside_the_window(ws):
    f = Fake()
    with pytest.raises(PermissionError): credits.subscribe("growth", "m", "usd", True, "boss", "https://x.test", transport=f)
    assert not credits.founding_eligible() and not f.calls


def test_live_key_stays_blocked_and_charges_nothing(ws, monkeypatch):
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", "sk_live_" + "x" * 20)
    f = Fake(); assert credits.stripe_mode() == "blocked"
    r = credits.subscribe("growth", "m", "usd", False, "boss", "https://x.test", transport=f)
    assert r["checkout_url"] is None and not f.calls


def test_pack_paid_event_applies_once_even_replayed_concurrently(ws):
    f = Fake(); r = credits.checkout("pack_1k", "boss", "https://x.test", transport=f)
    before = credits._wallet()["topup_left"]
    ev = _ev("checkout.session.completed", {"id": _sid(r["order"]), "payment_status": "paid", "payment_intent": "pi_test_1",
                                            "metadata": {"credit_order": r["order"], "tenant": ws}})
    out = []
    ths = [threading.Thread(target=lambda: out.append(credits.on_stripe_event(ev))) for _ in range(5)]
    [t.start() for t in ths]; [t.join() for t in ths]
    assert credits._wallet()["topup_left"] == before + 1000, out
    assert sum(1 for o in out if not o.get("duplicate")) == 1, out
    assert db.q("SELECT result FROM credit_events WHERE event_id=?", (ev["id"],), one=True)["result"] != "processing"
    assert L.verify_ledger()["ok"]


def test_invoice_paid_before_subscription_created(ws):
    now = time.time(); end = now + 30 * 86400
    inv = {"id": "in_test_ooo", "customer": "cus_test_9", "subscription": "sub_test_9",
           "subscription_details": {"metadata": {"tenant": ws, "plan": "growth"}},
           "lines": {"data": [{"period": {"start": now, "end": end}, "price": {"id": "price_gr_m", "lookup_key": "opai_growth_m_usd"}}]}}
    r1 = credits.on_stripe_event(_ev("invoice.paid", inv))
    assert r1["renewal"] == "applied" and credits._wallet()["plan"] == "growth"
    sub = {"id": "sub_test_9", "customer": "cus_test_9", "status": "active", "metadata": {"tenant": ws, "plan": "growth"},
           "items": {"data": [{"current_period_start": now, "current_period_end": end, "price": {"id": "price_gr_m", "lookup_key": "opai_growth_m_usd"}}]}}
    r2 = credits.on_stripe_event(_ev("customer.subscription.created", sub))
    assert r2["plan"] == "growth" and credits._wallet()["allowance_left"] == 40000
    assert credits.on_stripe_event(_ev("invoice.paid", inv))["renewal"] == "already applied"
    assert L.verify_ledger()["ok"]


def test_older_subscription_event_is_refetched(ws):
    sub = {"id": "sub_test_old", "customer": "cus_test_1", "status": "active", "metadata": {"tenant": ws}, "items": {"data": [{}]}}
    credits.on_stripe_event(_ev("customer.subscription.updated", sub, created=2_000_000_000))
    called = []
    orig = credits._refetch_subscription
    credits._refetch_subscription = lambda o, transport=None: called.append(o["id"]) or {**o, "status": "active"}
    try: credits.on_stripe_event(_ev("customer.subscription.updated", {**sub, "status": "past_due"}, created=1_900_000_000))
    finally: credits._refetch_subscription = orig
    assert called == ["sub_test_old"]


def test_upgrade_is_pro_rata_and_downgrade_waits(ws):
    credits.set_plan("starter"); w = credits._wallet(); before = w["allowance_left"]
    mid = {**w, "cycle_start": time.time() - 15 * 86400, "cycle_end": time.time() + 15 * 86400}
    credits._v2_plan_change("growth", mid, {"id": "sub_up"})
    added = credits._wallet()["allowance_left"] - before
    assert 13000 < added < 15000 and credits._wallet()["plan"] == "growth"         # ~half of (40,000 - 12,000)
    credits._v2_plan_change("starter", credits._wallet(), {"id": "sub_down"})
    assert credits._wallet()["plan"] == "growth"                                   # downgrade applies at the period end


def test_dunning_and_lost_dispute(ws):
    credits._link("cus:cus_test_d", ws)
    r = credits.on_stripe_event(_ev("invoice.payment_failed", {"id": "in_f", "customer": "cus_test_d"}))
    assert r["billing_state"] == "past_due" and credits._wallet()["billing_state"] == "past_due"
    f = Fake(); o = credits.checkout("pack_1k", "boss", "https://x.test", transport=f)["order"]
    credits.on_stripe_event(_ev("checkout.session.completed", {"id": _sid(o), "payment_status": "paid", "payment_intent": "pi_test_d",
                                                               "metadata": {"credit_order": o, "tenant": ws}}))
    before = credits._wallet()["topup_left"]
    d = {"id": "dp_1", "payment_intent": "pi_test_d", "amount": 1615, "status": "lost"}
    assert credits.on_stripe_event(_ev("charge.dispute.created", {**d, "status": "needs_response"}))["status"] == "needs_response"
    r = credits.on_stripe_event(_ev("charge.dispute.closed", d))
    assert r["lost"] and credits._wallet()["topup_left"] == before - 1000 and L.verify_ledger()["ok"]


def test_portal_needs_a_customer_then_opens(ws):
    f = Fake()
    with pytest.raises(ValueError): credits.portal("https://x.test/back", transport=f)
    credits.checkout("pack_1k", "boss", "https://x.test", transport=f)
    assert credits.portal("https://x.test/back", transport=f)["url"].startswith("https://billing.stripe.test")


def _sign(body, secret=WHSEC, ts=None):
    ts = ts or int(time.time())
    return f"t={ts},v1=" + hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()


def test_webhook_route_verifies_the_raw_body(ws, monkeypatch):
    from fastapi.testclient import TestClient
    from operator_ai import app as A
    c = TestClient(A.app)
    body = json.dumps(_ev("tax_id.created", {"id": "txi_1", "customer": "cus_x"})).encode()
    monkeypatch.delenv("OPERATOR_STRIPE_PLATFORM_WEBHOOK_SECRET", raising=False)
    from operator_ai import connections
    monkeypatch.setattr(connections, "get", lambda *a, **k: None)
    assert c.post("/api/billing/stripe/webhook", content=body, headers={"stripe-signature": _sign(body)}).status_code == 503
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_WEBHOOK_SECRET", WHSEC)
    assert c.post("/api/billing/stripe/webhook", content=body, headers={"stripe-signature": _sign(body, "whsec_wrong")}).status_code == 400
    assert c.post("/api/billing/stripe/webhook", content=body, headers={"stripe-signature": _sign(body, ts=int(time.time()) - 600)}).status_code == 400
    r = c.post("/api/billing/stripe/webhook", content=body, headers={"stripe-signature": _sign(body)})
    assert r.status_code == 200 and r.json()["received"]
