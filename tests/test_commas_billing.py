"""Exercise the hosted payment flow through the app with signed sandbox fixtures."""
from datetime import datetime, timezone
import hashlib
import hmac
import json
import secrets
import time
import uuid

from fastapi.testclient import TestClient
import pytest
from operator_ai import commas_billing as C, credits, db, paywall, studio_video, tenancy, whop_billing
from tests.test_api_exec import app, owner  # noqa: F401

START = "/api/billing/commas/checkout"
CHECK = "/api/billing/commas/status"
HOOK = "/api/webhooks/commas"


@pytest.fixture
def merchant(monkeypatch):
    for k, v in {"OPERATOR_BILLING_PROVIDER": "commas", "OPERATOR_PUBLIC_URL": "https://qa.example.com",
                 "OPERATOR_COMMAS_API_KEY": secrets.token_hex(24), "OPERATOR_COMMAS_WEBHOOK_SECRET": secrets.token_hex(24),
                 "OPERATOR_COMMAS_MODE": "sandbox", "OPERATOR_COMMAS_ADDONS": json.dumps({
                     "studio": {"kind": "video", "units": 2, "amount_cents": 3900},
                     "more": {"kind": "credits", "units": 5000, "amount_cents": 2900}})}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(paywall, "enforced", lambda: True)
    orders = []

    def api(method, path, **kw):
        if (method, path) == ("GET", "webhook-subscriptions"):
            return [{"webhook_url": C.origin() + HOOK, "is_active": True, "event_types": [
                "payment.succeeded", "subscription.created", "subscription.renewed", "subscription.recovered",
                "subscription.canceled", "subscription.completed", "subscription.past_due", "refund.created",
                "dispute.created", "dispute.updated"]}]
        assert (method, path) == ("POST", "checkout-sessions")
        item = uuid.uuid4().hex[:10]
        orders.append((item, kw["json"]))
        return {"id": item, "checkout_session_id": 198, "payment_link": f"https://sandbox.commas.net/agency-checkout/shop/{item}"}
    monkeypatch.setattr(C, "_api", api)
    return orders


def buy(c, merchant, sku="monthly"):
    r = c.post(START, json={"item": sku, "amount_cents": 1, "tenant": "ignored"})
    assert r.status_code == 200, r.text[:190]
    item, body = merchant[-1]
    assert r.json()["checkout_url"].endswith("/" + item)
    return item, body


def iso(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat()


def event(order):
    item, body = order
    sub = body["type"] == "subscription"
    data = {"item": {"id": item}, "payment_id": "ORD-" + uuid.uuid4().hex, "amount": body["amount_cents"] / 100,
            "payment_type": "subscription" if sub else "onetime", "currency": "USD", "status": "succeeded",
            "api_metadata": {"data": body["metadata"]}}
    if sub:
        data["subscription"] = {"id": "sub-" + item, "status": "active",
                                "end_date": iso(time.time() + body["subscription"]["frequency_days"] * 86400)}
    return {"id": str(uuid.uuid4()), "created_at": iso(time.time()), "type": "payment.succeeded", "data": data}


def deliver(app, ev):
    b = json.dumps(ev, indent=1).encode()
    sig = hmac.new(C._env("COMMAS_WEBHOOK_SECRET").encode(), b, hashlib.sha256).hexdigest()
    r = TestClient(app).post(HOOK, content=b, headers={"x-webhook-signature": sig})
    assert r.status_code == 200, r.text[:150]
    return r.json()["result"]


def wallet(tid):
    with tenancy.use(tid):
        return credits._wallet()


@pytest.mark.parametrize("sku,cents,days", [("monthly", 29700, 30), ("yearly", 249700, 365)])
def test_membership_checkout(app, merchant, sku, cents, days):
    c, tid = owner(app)
    public = TestClient(app)
    assert "Commas" in public.get("/pricing").text
    assert public.post(START, json={"item": sku}).status_code in (401, 403)
    assert c.post(START, json={"item": "studio"}).status_code == 403
    assert f"/checkout/commas?item={sku}" in c.get("/membership").text
    assert "Continue to Commas" in c.get(C.link(sku)).text
    item, order = buy(c, merchant, sku)
    buy(c, merchant, sku)
    assert len(merchant) == 1
    assert order["amount_cents"] == cents and order["subscription"]["frequency_days"] == days
    assert tid not in str(order)
    ref = order["metadata"]["mbang_order"]
    assert "Check your payment" in c.get("/checkout/commas/return?order=" + ref).text
    assert wallet(tid)["plan"] == "free"
    ev = event(merchant[0])
    assert public.post(HOOK, json=ev).status_code == 401
    assert deliver(app, ev) == "paid"
    assert deliver(app, ev) == "duplicate"
    assert deliver(app, {**ev, "id": "evt-" + item, "type": "subscription.created"}) == "duplicate"
    assert wallet(tid)["plan"] == "membership"
    status = c.post(CHECK, json={"order": ref}).json()
    assert status["confirmed"] and status["next_url"] == "/#/agent"
    assert "href='/#/agent'>Open workspace</a>" in c.get("/checkout/commas/return?order=" + ref).text
    assert c.post(START, json={"item": sku}).status_code == 409
    assert c.get("/api/credits").json()["membership"]["checkout"]["provider"] == "commas"
    assert c.get("/api/credits").json()["studio_video"]["buy_url"] == C.link("studio")


def test_closed_means_no_alternate_payment_route(app, merchant, monkeypatch):
    c, _ = owner(app)
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", secrets.token_hex())
    monkeypatch.setenv("OPERATOR_PAID_PLANS_OPEN", "1")
    monkeypatch.delenv("OPERATOR_COMMAS_WEBHOOK_SECRET")
    assert not whop_billing.view()["open"] and not credits.paid_open()
    assert not whop_billing.pack_view() and not whop_billing.video_offer()["open"]
    assert c.post(START, json={"item": "monthly"}).status_code == 503
    assert c.get("/checkout/whop?preview=1", follow_redirects=False).status_code == 303
    assert not merchant


def test_wrong_amount_and_wrong_workspaces_do_not_unlock(app, merchant):
    c, tid = owner(app)
    other, tid2 = owner(app)
    order = buy(c, merchant)
    ref = order[1]["metadata"]["mbang_order"]
    assert other.post(CHECK, json={"order": ref}).status_code == 404
    for invalid in ({"amount": 1}, {"currency": "CAD"}, {"quantity": 2}, {"status": "pending"},
                    {"api_metadata": {"data": {"mbang_order": "another"}}}, {"payment_id": ""}):
        ev = event(order)
        ev["data"].update(invalid)
        assert deliver(app, ev) == "review"
    assert wallet(tid)["plan"] == wallet(tid2)["plan"] == "free"


def test_one_time_grants_are_durable(app, merchant):
    c, tid = owner(app)
    assert deliver(app, event(buy(c, merchant))) == "paid"
    for sku in ("more", "studio"):
        ev = event(buy(c, merchant, sku))
        assert deliver(app, ev) == "paid"
        with db.use(db.DB):
            db.x("UPDATE commas_orders SET applied=0 WHERE tenant=? AND sku=?", (tid, sku))
        assert deliver(app, ev) == "duplicate"
        assert deliver(app, {**ev, "id": str(uuid.uuid4())}) == "duplicate"
    assert wallet(tid)["topup_left"] == 5000
    assert studio_video.balance(tid)["purchased"] == 2


def test_confirmed_membership_opens_setup_and_topups_return_to_credits(app, merchant):
    c, tid = owner(app)
    member = buy(c, merchant, "monthly")
    member_ref = member[1]["metadata"]["mbang_order"]
    pending = c.get("/checkout/commas/return?order=" + member_ref)
    assert "href='/#/agent'>Open workspace</a>" in pending.text
    assert deliver(app, event(member)) == "paid"
    status = c.post(CHECK, json={"order": member_ref}).json()
    assert status["confirmed"] is True and status["next_url"] == "/#/agent"
    assert "href='/#/agent'>Open workspace</a>" in c.get("/checkout/commas/return?order=" + member_ref).text
    other, _ = owner(app)
    assert "href='/#/credits'>Open workspace</a>" in other.get("/checkout/commas/return?order=" + member_ref).text
    for sku in ("more", "studio"):
        order = buy(c, merchant, sku)
        ref = order[1]["metadata"]["mbang_order"]
        assert "href='/#/credits'>Open workspace</a>" in c.get("/checkout/commas/return?order=" + ref).text
        assert deliver(app, event(order)) == "paid"
        status = c.post(CHECK, json={"order": ref}).json()
        assert status["confirmed"] is True and status["next_url"] == "/#/credits"
        assert "href='/#/credits'>Open workspace</a>" in c.get("/checkout/commas/return?order=" + ref).text
    assert wallet(tid)["plan"] == "membership"


def test_cancellation_preserves_paid_period(app, merchant):
    c, tid = owner(app)
    payment = event(buy(c, merchant))
    assert deliver(app, payment) == "paid"
    assert deliver(app, {**payment, "type": "subscription.canceled", "id": str(uuid.uuid4())}) == "closed"
    assert wallet(tid)["plan"] == "membership"
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET paid_until=? WHERE tenant=?", (time.time()-10, tid))
    C.sync(tid)
    assert wallet(tid)["plan"] == "free"


def test_recover_missing_payment_from_provider(app, merchant, monkeypatch):
    c, tid = owner(app)
    item, data = buy(c, merchant)
    ref = data["metadata"]["mbang_order"]
    def api(verb, path, **kw):
        assert verb == "GET" and path.startswith("checkout-sessions/" + item + "/")
        if path.endswith("/transactions"):
            return {"transactions": [{"id": 472, "product": {"id": item}, "amount": 297,
                                      "refunds": [], "transaction_date": iso(time.time())}]}
        return {"subscriptions": [{"subscription_status": "active", "next_renewal_date": iso(time.time()+86400)}]}
    monkeypatch.setattr(C, "_api", api)
    assert c.post(CHECK, json={"order": ref}).json()["confirmed"]
    assert wallet(tid)["plan"] == "membership"


def test_missing_confirmation_hook_blocks_checkout(app, merchant, monkeypatch):
    c, _ = owner(app)
    calls = []
    def api(method, path, **kw):
        calls.append((method, path))
        return [{"webhook_url": C.origin() + HOOK, "event_types": ["payment.succeeded"], "is_active": True}]
    monkeypatch.setattr(C, "_api", api)
    assert c.post(START, json={"item": "monthly"}).status_code == 503
    assert calls == [("GET", "webhook-subscriptions")]


def test_renewals_and_replayed_events(app, merchant):
    c, tid = owner(app)
    item = buy(c, merchant)
    assert "Verify your Commas order" in c.get("/membership").text
    ev = event(item)
    assert deliver(app, ev) == "paid"
    first = C._access(tid)["expires"]
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET paid_until=? WHERE tenant=?", (time.time()-1, tid))
    C.sync(tid)
    assert wallet(tid)["plan"] == "free"
    renewal = event(item)
    renewal["type"] = "subscription.renewed"
    renewal["data"]["subscription"].pop("end_date")
    assert deliver(app, renewal) == "paid"
    assert C._access(tid)["expires"] >= first
    assert wallet(tid)["plan"] == "membership"
    assert deliver(app, ev) == "duplicate"
    assert C._access(tid)["expires"] >= first
    assert not whop_billing._set(tid, False, "prior subscription ended")["changed"]


def _refund(order, amount):
    item, body = order
    return {"id": str(uuid.uuid4()), "created_at": iso(time.time()), "type": "refund.created",
            "data": {"item": {"id": item}, "amount": amount, "status": "success", "refund_type": "full",
                     "refund_id": "rf-" + item, "reason": "requested_by_customer"}}


def test_signed_payment_grants_access_and_full_refund_revokes_it(app, merchant):
    c, tid = owner(app)
    order = buy(c, merchant, "monthly")
    assert wallet(tid)["plan"] == "free"
    assert deliver(app, event(order)) == "paid"
    assert wallet(tid)["plan"] == "membership"
    refund = _refund(order, 297.00)
    assert deliver(app, refund) == "refunded"
    assert wallet(tid)["plan"] == "free"
    assert deliver(app, refund) == "duplicate"
    assert wallet(tid)["plan"] == "free"
    assert deliver(app, event(order)) == "review"


def test_signed_credit_and_video_refunds_take_back_unused_grants(app, merchant):
    c, tid = owner(app)
    assert deliver(app, event(buy(c, merchant, "monthly"))) == "paid"
    credits_order = buy(c, merchant, "more")
    video_order = buy(c, merchant, "studio")
    assert deliver(app, event(credits_order)) == "paid"
    assert deliver(app, event(video_order)) == "paid"
    assert wallet(tid)["topup_left"] == 5000
    assert studio_video.balance(tid)["purchased"] == 2
    assert deliver(app, _refund(credits_order, 29.00)) == "refunded"
    assert deliver(app, _refund(video_order, 39.00)) == "refunded"
    assert wallet(tid)["topup_left"] == 0
    assert studio_video.balance(tid)["purchased"] == 0


def test_reversal_before_success_requires_review(app, merchant):
    c, tid = owner(app)
    item = buy(c, merchant)
    refund = event(item)
    refund["type"] = "refund.created"
    assert deliver(app, refund) == "review"
    assert deliver(app, event(item)) == "review"
    assert wallet(tid)["plan"] == "free"
    assert c.post(CHECK, json={"order": item[1]["metadata"]["mbang_order"]}).status_code == 409


def test_production_rejects_sandbox_and_wrong_checkout_host(app, merchant, monkeypatch):
    c, _ = owner(app)
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")
    assert not C.ready()
    monkeypatch.setenv("OPERATOR_COMMAS_MODE", "production")
    assert C.ready()
    assert c.post(START, json={"item": "monthly"}).status_code == 502


@pytest.mark.parametrize("mode", ["sandbox", "production"])
def test_request_uses_selected_environment_and_no_redirects(merchant, monkeypatch, mode):
    import requests
    monkeypatch.setenv("OPERATOR_COMMAS_MODE", mode)
    class Reply:
        status_code = 200
        def json(self):
            return {"status": "success", "data": []}
    def request(method, url, **kwargs):
        assert method == "GET"
        assert url == C.BASES[mode]+"/public-api/webhook-subscriptions"
        assert kwargs["allow_redirects"] is False
        assert "x-api-key" in kwargs["headers"]
        return Reply()
    monkeypatch.setattr(requests, "request", request)
    assert REAL_API("GET", "webhook-subscriptions") == []


REAL_API = C._api


def test_invalid_input_rejected_before_provider_setup(app, merchant, monkeypatch):
    client, _ = owner(app)
    monkeypatch.delenv("OPERATOR_COMMAS_WEBHOOK_SECRET")
    for value in (None, False, 123, ["monthly"], {"order": 1}, "", "z" * 100):
        assert client.post(CHECK, json={"order": value}).status_code == 422
        assert client.post(START, json={"item": value}).status_code == 422
    public = TestClient(app)
    assert public.post(HOOK, json={}).status_code == 401
    assert public.post(HOOK, json={}, headers={"x-webhook-signature": "invalid"}).status_code == 401
    assert client.post(CHECK, json={"order": "a" * 32}).status_code == 503
    assert not merchant


LIVE = "https://commas.com/checkout/Q9L57bIK98G4Op3i"


@pytest.mark.parametrize("url,item", [
    (LIVE, "Q9L57"), ("https://www.commas.com/checkout/Q9L57bIK98G4Op3i", "Q9L57"), ("https://commas.com/checkout/Q9L57", "Q9L57"),
    ("https://www.fanbasis.com/agency-checkout/shop/Q9L57", "Q9L57"), ("https://commas.com/agency-checkout/shop/Q9L57/", "Q9L57")])
def test_production_checkout_link_formats_accepted(monkeypatch, url, item):
    monkeypatch.setenv("OPERATOR_COMMAS_MODE", "production")
    assert C._valid_link(url, item)


@pytest.mark.parametrize("url,item", [
    ("http://commas.com/checkout/Q9L57bIK98G4Op3i", "Q9L57"),                 # not https
    ("https://commas.com.evil.example/checkout/Q9L57bIK98G4Op3i", "Q9L57"),    # other hosts
    ("https://evil.example/checkout/Q9L57bIK98G4Op3i", "Q9L57"),
    ("https://commas.com@evil.example/checkout/Q9L57bIK98G4Op3i", "Q9L57"),
    ("https://commas.com:8443/checkout/Q9L57bIK98G4Op3i", "Q9L57"),
    ("https://pay.commas.com/checkout/Q9L57bIK98G4Op3i", "Q9L57"),
    ("https://www.fanbasis.com/checkout/Q9L57bIK98G4Op3i", "Q9L57"),          # the token form is only issued on commas.com
    ("https://sandbox.commas.net/checkout/Q9L57bIK98G4Op3i", "Q9L57"),
    ("https://commas.com/checkout/X9L57bIK98G4Op3i", "Q9L57"),                 # wrong id prefix
    ("https://commas.com/checkout/bIK98G4Op3iQ9L57", "Q9L57"),
    ("https://commas.com/checkout/q9l57bIK98G4Op3i", "Q9L57"),
    ("https://commas.com/checkout/Q9L57bIK98G4Op3i", ""),
    ("https://commas.com/checkout/Q9L57bIK98G4Op3i", None),
    ("https://commas.com/checkout/Q9L57bIK98G4Op3i#Q9L57", "Q9L57"),           # fragments
    ("https://commas.com/agency-checkout/shop/Q9L57#x", "Q9L57"),
    ("https://commas.com/checkout/Q9L57bIK98G4Op3i/extra", "Q9L57"),           # extra path segments
    ("https://commas.com/checkout/Q9L57bIK98G4Op3i/", "Q9L57"),
    ("https://commas.com/x/checkout/Q9L57bIK98G4Op3i", "Q9L57"),
    ("https://commas.com/checkout/shop/Q9L57bIK98G4Op3i", "Q9L57"),
    ("https://commas.com/checkout//Q9L57bIK98G4Op3i", "Q9L57"),
    ("https://commas.com/checkout/Q9L57bIK98G4Op3i?next=https://evil.example", "Q9L57"),
    ("https://commas.com/checkout/Q9L57bIK98G4Op3i;x", "Q9L57"),
    ("https://commas.com/checkout/Q9L57-IK98G4Op3i", "Q9L57"),                 # the token is letters and digits only
    ("https://commas.com/checkout/Q9L57" + "a" * 92, "Q9L57"),                 # 97 characters
    ("https://commas.com/checkout/", "Q9L57"), ("https://commas.com/checkout", "Q9L57"), (None, "Q9L57")])
def test_production_checkout_link_lookalikes_rejected(monkeypatch, url, item):
    monkeypatch.setenv("OPERATOR_COMMAS_MODE", "production")
    assert not C._valid_link(url, item)


def test_token_link_is_not_accepted_in_sandbox(monkeypatch):
    monkeypatch.setenv("OPERATOR_COMMAS_MODE", "sandbox")
    assert not C._valid_link(LIVE, "Q9L57")
    assert C._valid_link("https://sandbox.commas.net/agency-checkout/shop/Q9L57", "Q9L57")


@pytest.mark.parametrize("flag", ["", "1"])
def test_live_token_link_opens_the_hosted_checkout(app, merchant, monkeypatch, flag):
    c, _ = owner(app)
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")
    monkeypatch.setenv("OPERATOR_COMMAS_MODE", "production")
    monkeypatch.setenv("OPERATOR_COMMAS_EMBED", flag)
    hosted, calls = C._api, []
    item = "Q9" + uuid.uuid4().hex[:6]      # one order per session id in the shared test database
    live = f"https://commas.com/checkout/{item}bIK98G4Op3i"

    def api(method, path, **kw):
        calls.append((method, path))
        if (method, path) == ("POST", "checkout-sessions"):
            return {"id": item, "checkout_session_id": 198, "payment_link": live}
        return hosted(method, path, **kw)
    monkeypatch.setattr(C, "_api", api)
    for _ in range(2):      # the second tap reuses the stored link
        r = c.post(START, json={"item": "monthly"})
        assert r.status_code == 200 and r.json() == {"checkout_url": live}
    # This link has no creator handle, so the in-page form is not attempted and the buyer pays on the hosted page.
    assert calls.count(("POST", "checkout-sessions")) == 1 and ("POST", "checkout-sessions/embedded") not in calls


DAY = 86400


@pytest.mark.parametrize("sku,days,interval", [("monthly", 30, "m"), ("yearly", 365, "y")])
@pytest.mark.parametrize("dated", [True, False])
def test_commas_paid_interval_and_notice(app, merchant, sku, days, interval, dated):
    """The very first grant must carry too. A second delivery must not refill it."""
    from operator_ai import billing_notices

    c, tid = owner(app)
    order = buy(c, merchant, sku)
    ev = event(order)
    paid = int(time.time()) - 5
    ev["data"]["paid_at"] = iso(paid)
    end = paid + days * DAY
    sub = ev["data"]["subscription"]
    if dated:
        sub["end_date"] = iso(end)
    else:
        sub.pop("end_date")
    assert deliver(app, ev) == "paid"
    assert deliver(app, ev) == "duplicate"
    assert C.active(tid) and C._access(tid)["expires"] == end
    w = wallet(tid)
    assert (w["plan"], w["interval"], w["term_end"]) == ("membership", interval, end if interval == "y" else None)
    assert w["allowance"] == w["allowance_left"] == 50_000
    view = c.get("/api/credits/billing").json()
    assert view["membership"]["checkout"]["provider"] == "commas"
    assert (view["interval"], view["term_end"], view["state"]) == (interval, w["term_end"], "active")
    assert view["subscription"]["renews"] == end
    with tenancy.use(tid):
        billing_notices._init()

        def reminders():
            return db.q("SELECT once_key FROM billing_notices WHERE category='renewal_reminder'")

        billing_notices.tick(end - 14 * DAY - 1)
        assert reminders() == []
        billing_notices.tick(end - 14 * DAY)
        billing_notices.tick(end - 14 * DAY + 1)
        if interval == "y":
            assert reminders() == [{"once_key": f"renewal_reminder|{end}"}]
            allowance = db.q("SELECT expires_at FROM credit_lots WHERE source='allowance' AND remaining>0")
            assert allowance and all(lot["expires_at"] == end for lot in allowance)
            later = credits._wallet(w["cycle_end"] + 1)
            assert later["allowance_left"] == 100_000
            assert credits._wallet(later["cycle_end"] + 1)["allowance_left"] == 150_000
        else:
            assert reminders() == []


@pytest.mark.parametrize("date_field", ["end_date", "next_renewal_date", None, "invalid", "overlong"])
def test_yearly_return_reconciles_verified_payment(app, merchant, monkeypatch, date_field):
    c, tid = owner(app)
    item, data = buy(c, merchant, "yearly")
    ref = data["metadata"]["mbang_order"]
    paid = int(time.time()) - 10
    end = paid + 365 * DAY
    sub = {"subscription_status": "active"}
    if date_field in ("end_date", "next_renewal_date"):
        sub[date_field] = iso(end + 3600)
        end += 3600
    elif date_field:
        sub["end_date"] = "invalid" if date_field == "invalid" else iso(end + 9 * DAY)
    assert "Check your payment" in c.get("/checkout/commas/return?order=" + ref).text
    assert wallet(tid)["plan"] == "free"

    def api(verb, path, **kw):
        assert verb == "GET"
        if path == f"checkout-sessions/{item}/transactions":
            return {"transactions": [{"id": "DEMO-" + item, "product": {"id": item}, "amount": 2497, "refunds": [],
                                     "paid_at": iso(paid), "transaction_date": iso(paid + 5)}]}
        assert path == f"checkout-sessions/{item}/subscriptions"
        return {"subscriptions": [sub]}

    monkeypatch.setattr(C, "_api", api)
    result = c.post(CHECK, json={"order": ref})
    assert result.status_code == 200
    if date_field in ("invalid", "overlong"):
        assert not result.json()["confirmed"]
        assert not C.active(tid) and wallet(tid)["plan"] == "free"
        return
    assert result.json()["confirmed"] and C._access(tid)["expires"] == end
    assert c.post(CHECK, json={"order": ref}).json()["confirmed"]
    w = wallet(tid)
    assert (w["interval"], w["term_end"], w["allowance_left"]) == ("y", end, 50_000)


def test_repair_and_switch_intervals_preserve_spend_and_packs(app, merchant):
    from operator_ai import credit_lots

    c, tid = owner(app)
    yearly = buy(c, merchant, "yearly")
    assert deliver(app, event(yearly)) == "paid"
    end = C._access(tid)["expires"]
    assert deliver(app, event(buy(c, merchant, "more"))) == "paid"
    with tenancy.use(tid):
        with credit_lots.txn() as conn:
            assert credit_lots.consume(conn, 1200, "DEMO-spend")["taken"] == 1200
        db.x("UPDATE credit_wallet SET interval='m', term_end=NULL WHERE id=1")
        db.x("UPDATE credit_lots SET expires_at=(SELECT cycle_end FROM credit_wallet WHERE id=1) WHERE source='allowance'")
        topups = db.q("SELECT lot_id, remaining, expires_at FROM credit_lots WHERE source='topup'")
        assert topups
    ref = yearly[1]["metadata"]["mbang_order"]
    assert c.post(CHECK, json={"order": ref}).json()["confirmed"]
    for sku, days in [("yearly", 365), ("monthly", 30), ("yearly", 365)]:
        deadline = end if sku == "yearly" else time.time() + 30 * DAY
        with db.use(db.DB):
            db.x("UPDATE commas_orders SET sku=?,units=?,paid_until=? WHERE ref=?", (sku, days, deadline, ref))
        C.sync(tid)
        C.sync(tid)
        w = wallet(tid)
        assert (w["interval"], w["term_end"]) == (("y", end) if sku == "yearly" else ("m", None))
        assert w["allowance_left"] == 48_800 and w["topup_left"] == 5000
        with tenancy.use(tid):
            assert db.q("SELECT lot_id, remaining, expires_at FROM credit_lots WHERE source='topup'") == topups
            expiry = end if sku == "yearly" else w["cycle_end"]
            assert db.q("SELECT DISTINCT expires_at FROM credit_lots WHERE source='allowance' AND remaining>0") == [{"expires_at": expiry}]


def test_production_store_never_uses_legacy_checkout(app, merchant, monkeypatch):
    from operator_ai import api_credits
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.com")
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", secrets.token_hex())
    for provider in ("", "whop", "commas"):
        monkeypatch.setenv("OPERATOR_BILLING_PROVIDER", provider)
        assert whop_billing.provider() == "commas"
        assert not whop_billing.fulfilment_ready()
    for path, expected in (("/checkout/whop/return?status=failed", "/membership"),
                           ("/checkout/whop/return?status=succeeded&pack=1", "/#/credits")):
        response = TestClient(app).get(path, follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == expected
    monkeypatch.setattr(whop_billing, "view", lambda *_: 1 / 0)
    closed = api_credits._whop_view()
    assert closed["provider"] == "commas" and not closed["open"]
    assert closed["monthly_url"] is closed["yearly_url"] is None


def test_duplicate_provider_receipt_cannot_pay_for_a_second_workspace(app, merchant, monkeypatch):
    orders = []
    for _ in range(2):
        c, tid = owner(app)
        item, data = buy(c, merchant, "yearly")
        orders.append((c, tid, item, data["metadata"]["mbang_order"]))
    paid = iso(time.time())
    transaction = "DEMO-" + uuid.uuid4().hex

    def api(verb, path, **kw):
        assert verb == "GET"
        if path.endswith("/transactions"):
            return {"transactions": [{"id": transaction, "product": {"id": path.split("/")[1]}, "amount": 2497,
                                       "refunds": [], "paid_at": paid}]}
        return {"subscriptions": [{"subscription_status": "active"}]}

    monkeypatch.setattr(C, "_api", api)
    for index, (c, tid, _, ref) in enumerate(orders):
        result = c.post(CHECK, json={"order": ref})
        assert result.status_code == 200 and result.json()["confirmed"] == (index == 0)
        assert C.active(tid) == (index == 0)
        assert wallet(tid)["plan"] == ("membership" if index == 0 else "free")


def test_annual_commercial_period_in_legacy_credit_wallet(app, merchant, monkeypatch):
    _, tid = owner(app)
    monkeypatch.setenv("OPERATOR_BILLING_V2", "0")
    ref, paid = uuid.uuid4().hex, time.time()
    end = paid + 365 * DAY
    with C._store() as conn:
        conn.execute("""INSERT INTO commas_orders(ref,tenant,env,sku,kind,units,cents,created,paid,paid_until)
                        VALUES(?,?,?,'yearly','membership',365,249700,?,?,?)""",
                     (ref, tid, C.mode(), paid, "DEMO-" + ref, end))
    C.sync(tid)
    with tenancy.use(tid):
        w = credits._wallet()
        assert w["interval"] == "y" and w["term_end"] == end
        assert w["allowance_left"] == 50_000
        assert credits._wallet(w["cycle_end"] + 10)["allowance_left"] == 100_000


def test_scheduled_notice_repairs_pre_upgrade_annual_wallet_without_checkout(app, merchant, monkeypatch):
    from operator_ai import billing_state

    c, tid = owner(app)
    purchase = buy(c, merchant, "yearly")
    assert deliver(app, event(purchase)) == "paid"
    end = C._access(tid)["expires"]
    monkeypatch.setattr(C, "_api", lambda *_args, **_kwargs: pytest.fail("unexpected merchant call"))
    with tenancy.use(tid):
        db.x("UPDATE credit_wallet SET interval='m',term_end=NULL WHERE id=1")
        billing_state.tick(end - 14 * DAY)
        billing_state.tick(end - 13 * DAY)
        w = credits._wallet()
        assert (w["interval"], w["term_end"], w["allowance_left"]) == ("y", end, 50_000)
        assert db.q("SELECT once_key FROM billing_notices WHERE category='renewal_reminder'") == [
            {"once_key": f"renewal_reminder|{int(end)}"}
        ]


@pytest.mark.parametrize("sku", ["monthly", "yearly"])
def test_combined_return_setup_and_finished_member(app, merchant, sku):
    from tests.test_onboarding_whop_1214 import THIN, _onb, _save
    c, tid = owner(app)
    order = buy(c, merchant, sku)
    ref = order[1]["metadata"]["mbang_order"]
    assert c.get("/api/tenant/onboard").status_code == 402
    assert deliver(app, event(order)) == "paid"
    expected = {"confirmed": True, "next_url": "/#/agent"}
    assert c.post(CHECK, json={"order": ref}).json() == expected
    assert C.order_next_url(tid, ref) == "/#/agent"
    assert "href='/#/agent'>Open workspace" in c.get("/checkout/commas/return?order=" + ref).text
    assert _onb(c)["needed"] is True
    for step, data in THIN.items():
        _save(c, step, data)
    assert _save(c, "done")["done"]
    assert c.post(CHECK, json={"order": ref}).json() == expected
    assert _onb(c)["needed"] is False
    before = wallet(tid)
    for item in ("more", "studio"):
        pack = buy(c, merchant, item)
        key = pack[1]["metadata"]["mbang_order"]
        assert deliver(app, event(pack)) == "paid"
        assert c.post(CHECK, json={"order": key}).json() == {"confirmed": True, "next_url": "/#/credits"}
    assert _onb(c)["needed"] is False
    after = wallet(tid)
    for field in ("allowance_left", "term_end", "interval"):
        assert after[field] == before[field]
    assert after["topup_left"] == before["topup_left"] + 5000


def test_annual_new_receipt_same_subscription_after_expiry(app, merchant):
    c, tid = owner(app)
    order = buy(c, merchant, "yearly")
    first = event(order)
    assert deliver(app, first) == "paid"
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET paid_until=? WHERE tenant=?", (time.time()-1, tid))
    C.sync(tid)
    assert not C.active(tid)
    renewal = event(order)
    renewal["type"] = "subscription.renewed"
    end = int(time.time()) + 365 * DAY
    renewal["data"]["subscription"]["end_date"] = iso(end)
    assert first["data"]["subscription"]["id"] == renewal["data"]["subscription"]["id"]
    assert deliver(app, renewal) == "paid"
    assert deliver(app, {**renewal, "id": str(uuid.uuid4())}) == "duplicate"
    assert wallet(tid)["term_end"] == end
    assert wallet(tid)["allowance_left"] == 50_000
    assert c.get("/api/credits/billing").json()["interval"] == "y"
