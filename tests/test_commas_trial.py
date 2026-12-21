"""Seven-day Commas membership trial: checkout payload, start, conversion, cancel, and replay."""
import time
import uuid

import pytest
from operator_ai import commas_billing as C, db, price_book
from tests.test_commas_billing import (  # noqa: F401
    CHECK, DAY, HOOK, START, app, buy, deliver, event, iso, merchant, owner, wallet,
)


def trial_event(order, *, payment_id=None, amount=0, status="trialing", kind="subscription.created"):
    item, body = order
    data = {"item": {"id": item}, "amount": amount, "payment_type": "subscription", "currency": "USD",
            "status": "succeeded", "api_metadata": {"data": body["metadata"]},
            "subscription": {"id": "sub-" + item, "status": status, "is_free_trial": True,
                             "start_date": iso(time.time()),
                             "end_date": iso(time.time() + 7 * DAY)}}
    if payment_id is not None:
        data["payment_id"] = payment_id
    return {"id": str(uuid.uuid4()), "created_at": iso(time.time()), "type": kind, "data": data}


def renewal_event(order, sku="monthly"):
    ev = event(order)
    ev["type"] = "subscription.renewed"
    days = 365 if sku == "yearly" else 30
    ev["data"]["subscription"]["end_date"] = iso(time.time() + days * DAY)
    ev["data"]["subscription"].pop("is_free_trial", None)
    return ev


@pytest.mark.parametrize("sku,cents,days", [("monthly", 29700, 30), ("yearly", 249700, 365)])
def test_first_membership_checkout_includes_seven_day_trial(app, merchant, sku, cents, days):
    c, _ = owner(app)
    item, body = buy(c, merchant, sku)
    assert body["amount_cents"] == cents
    assert body["subscription"] == {"frequency_days": days, "free_trial_days": 7}
    page = c.get(C.link(sku)).text
    assert "7-day free trial" in page and "Card required" in page
    assert "5,000 credits during the free trial" in page
    assert "Continue to Commas" in page


def test_topups_and_repeat_members_are_not_trial_checkouts(app, merchant):
    c, tid = owner(app)
    monthly = buy(c, merchant, "monthly")
    assert deliver(app, trial_event(monthly)) == "trial"
    assert c.post(START, json={"item": "monthly"}).status_code == 409
    for sku in ("more", "studio"):
        _, body = buy(c, merchant, sku)
        assert body["type"] == "onetime_non_reusable"
        assert "subscription" not in body
        assert "free_trial_days" not in str(body)
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET paid_until=? WHERE tenant=? AND kind='membership'", (time.time() - 10, tid))
    C.sync(tid)
    assert wallet(tid)["plan"] == "free"
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET created=? WHERE tenant=? AND kind='membership'", (time.time() - 1000, tid))
    _, again = buy(c, merchant, "yearly")
    assert again["subscription"] == {"frequency_days": 365}
    assert "free_trial_days" not in again["subscription"]
    page = c.get(C.link("yearly")).text
    assert "7-day free trial" not in page
    assert "USD $2,497.00 every 365 days until canceled" in page


@pytest.mark.parametrize("sku", ["monthly", "yearly"])
@pytest.mark.parametrize("payment_id", [None, "", "ORD-TRIAL-1"])
def test_trial_start_webhook_grants_trial_credits_and_onboarding(app, merchant, sku, payment_id):
    c, tid = owner(app)
    order = buy(c, merchant, sku)
    ref = order[1]["metadata"]["mbang_order"]
    pid = None if payment_id is None else ("" if payment_id == "" else f"{payment_id}-{sku}-{uuid.uuid4().hex[:8]}")
    ev = trial_event(order, payment_id=pid)
    if payment_id == "":
        ev["data"]["payment_id"] = None
    assert deliver(app, ev) == "trial"
    assert deliver(app, ev) == "duplicate"
    w = wallet(tid)
    assert w["plan"] == "membership"
    assert w["allowance"] == w["allowance_left"] == 5_000
    assert C.active(tid)
    status = c.post(CHECK, json={"order": ref}).json()
    assert status["confirmed"] is True and status["next_url"] == "/#/agent"
    assert "href='/#/agent'>Open workspace</a>" in c.get("/checkout/commas/return?order=" + ref).text
    assert c.get("/api/tenant/onboard").status_code == 200
    billing = c.get("/api/credits/billing").json()
    assert billing["subscription"]["status"] == "trialing"
    assert billing["membership"]["trial_line"] == price_book.membership_trial_line()


def test_trial_return_reconciles_without_a_paid_transaction(app, merchant, monkeypatch):
    c, tid = owner(app)
    item, data = buy(c, merchant, "monthly")
    ref = data["metadata"]["mbang_order"]
    started = int(time.time()) - 5
    end = started + 7 * DAY

    def api(verb, path, **kw):
        assert verb == "GET"
        if path.endswith("/transactions"):
            return {"transactions": []}
        return {"subscriptions": [{"id": "sub-" + item, "subscription_status": "trialing",
                                   "created_at": iso(started), "next_renewal_date": iso(end)}]}

    monkeypatch.setattr(C, "_api", api)
    result = c.post(CHECK, json={"order": ref})
    assert result.status_code == 200 and result.json()["confirmed"] is True
    assert result.json()["next_url"] == "/#/agent"
    w = wallet(tid)
    assert (w["plan"], w["allowance_left"]) == ("membership", 5_000)
    assert c.post(CHECK, json={"order": ref}).json()["confirmed"] is True
    assert wallet(tid)["allowance_left"] == 5_000


@pytest.mark.parametrize("sku,amount,days,interval", [("monthly", 297, 30, "m"), ("yearly", 2497, 365, "y")])
def test_day_seven_renewal_unlocks_full_membership(app, merchant, sku, amount, days, interval):
    c, tid = owner(app)
    order = buy(c, merchant, sku)
    assert deliver(app, trial_event(order)) == "trial"
    assert wallet(tid)["allowance_left"] == 5_000
    paid = renewal_event(order, sku)
    paid["data"]["amount"] = amount
    end = int(time.time()) + days * DAY
    paid["data"]["subscription"]["end_date"] = iso(end)
    paid["data"]["paid_at"] = iso(int(time.time()) - 2)
    assert deliver(app, paid) == "paid"
    assert deliver(app, paid) == "duplicate"
    assert deliver(app, {**paid, "id": str(uuid.uuid4())}) == "duplicate"
    w = wallet(tid)
    assert (w["plan"], w["allowance"], w["allowance_left"]) == ("membership", 50_000, 50_000)
    assert (w["interval"], w["term_end"]) == (interval, end if interval == "y" else None)
    assert C._access(tid)["expires"] == end
    billing = c.get("/api/credits/billing").json()
    assert billing["state"] == "active" and billing["interval"] == interval


def test_trial_cancel_keeps_access_until_trial_end_then_revokes(app, merchant):
    c, tid = owner(app)
    order = buy(c, merchant, "monthly")
    started = trial_event(order)
    assert deliver(app, started) == "trial"
    cancel = {**started, "id": str(uuid.uuid4()), "type": "subscription.canceled"}
    assert deliver(app, cancel) == "closed"
    assert wallet(tid)["plan"] == "membership"
    assert wallet(tid)["allowance_left"] == 5_000
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET paid_until=? WHERE tenant=?", (time.time() - 5, tid))
    C.sync(tid)
    assert not C.active(tid)
    assert wallet(tid)["plan"] == "free"


def test_failed_day_seven_payment_revokes_when_trial_ends(app, merchant):
    c, tid = owner(app)
    order = buy(c, merchant, "yearly")
    started = trial_event(order)
    assert deliver(app, started) == "trial"
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET paid_until=? WHERE tenant=?", (time.time() - 5, tid))
    past_due = {**started, "id": str(uuid.uuid4()), "type": "subscription.past_due"}
    assert deliver(app, past_due) == "expired"
    assert not C.active(tid)
    assert wallet(tid)["plan"] == "free"


def test_trial_dispute_revokes_access(app, merchant):
    c, tid = owner(app)
    order = buy(c, merchant, "monthly")
    assert deliver(app, trial_event(order, payment_id="ORD-TRIAL-D-" + uuid.uuid4().hex[:8])) == "trial"
    dispute = {"id": str(uuid.uuid4()), "created_at": iso(time.time()), "type": "dispute.created",
               "data": {"item": {"id": order[0]}, "status": "needs_response"}}
    assert deliver(app, dispute) == "refunded"
    assert wallet(tid)["plan"] == "free"


def test_forged_or_mismatched_trial_events_do_not_unlock(app, merchant):
    c, tid = owner(app)
    order = buy(c, merchant, "monthly")
    public = __import__("fastapi.testclient", fromlist=["TestClient"]).TestClient(app)
    ev = trial_event(order)
    assert public.post(HOOK, json=ev).status_code == 401
    for invalid in ({"amount": 297}, {"currency": "CAD"}, {"quantity": 2},
                    {"api_metadata": {"data": {"mbang_order": "another"}}},
                    {"subscription": {**ev["data"]["subscription"], "is_free_trial": True, "status": "canceled"}}):
        bad = trial_event(order)
        bad["data"].update(invalid)
        assert deliver(app, bad) == "review"
    assert c.post(START, json={"item": "more"}).status_code == 403
    assert wallet(tid)["plan"] == "free"


def test_zero_amount_without_an_offered_trial_requires_review(app, merchant):
    c, tid = owner(app)
    order = buy(c, merchant, "monthly")
    assert deliver(app, trial_event(order)) == "trial"
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET paid_until=? WHERE tenant=?", (time.time() - 10, tid))
    C.sync(tid)
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET created=? WHERE tenant=?", (time.time() - 1000, tid))
    again = buy(c, merchant, "monthly")
    assert "free_trial_days" not in again[1]["subscription"]
    assert deliver(app, trial_event(again)) == "review"
    assert wallet(tid)["plan"] == "free"


def test_member_copy_states_the_trial_without_internal_names(app, merchant):
    from pathlib import Path
    public = __import__("fastapi.testclient", fromlist=["TestClient"]).TestClient(app)
    pages = [public.get(p).text for p in ("/pricing", "/terms", "/refunds")]
    blob = "\n".join(pages)
    assert "7-day free trial" in blob and "$297" in blob and "$2,497" in blob
    assert "5,000" in blob and "50,000" in blob
    banned = ("Higgsfield", "Kling", "Claude", "GPT", "Grok", "Anthropic", "OpenAI", "xAI",
              "GoHighLevel", "HighLevel", "GHL", "Jeremy Haynes", "Haynes", "programme library")
    land = Path("web/src/door/Landing.tsx").read_text(encoding="utf-8")
    door = Path("web/src/door/Door.tsx").read_text(encoding="utf-8")
    for text in (blob, land, door):
        for word in banned:
            assert word not in text
    assert "7-day free trial" in land and "Card required" in land
    assert "Start free" not in land and "no card needed" not in land
