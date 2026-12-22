"""Free trial on the monthly Commas membership: card first, nothing charged, then the normal paid path."""
import json
import time
import uuid

import pytest
from operator_ai import commas_billing as C, credits, db, paywall, price_book, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_commas_billing import CHECK, START, buy, deliver, event, iso, merchant, wallet  # noqa: F401

DAY = 86400
LINE = "7 days free, then $297/month. Cancel anytime."


@pytest.fixture
def trial(merchant, monkeypatch):
    monkeypatch.setenv("OPERATOR_COMMAS_TRIAL_DAYS", "7")
    C._TRIAL_CREDITS.clear()
    return merchant


def started(order, buyer=None, email=None, **sub):
    """subscription.created as Commas documents it for a free trial: no payment yet. Each checkout has its own buyer."""
    item, body = order
    buyer, email = buyer or "user_" + item, email or item + "@example.com"
    now = time.time()
    return {"id": str(uuid.uuid4()), "created_at": iso(now), "type": "subscription.created", "data": {
        "payment_id": None, "amount": 0, "currency": "USD", "status": "succeeded", "payment_method": "card",
        "buyer": {"id": buyer, "email": email, "name": "Jane Doe"},
        "item": {"id": item, "title": body["product"]["title"], "type": "subscription"},
        "subscription": {"id": "sub-" + item, "status": "active", "start_date": iso(now), "end_date": iso(now + 7 * DAY),
                         "is_free_trial": True, "payment_frequency": "monthly", **sub},
        "api_metadata": {"data": body["metadata"]}, "event_type": "subscription.created"}}


def charged(order, kind="subscription.renewed", amount=297.0):
    """The first real charge. Commas sends subscription.renewed when the trial ends."""
    item, body = order
    now = time.time()
    return {"id": str(uuid.uuid4()), "created_at": iso(now), "type": kind, "data": {
        "payment_id": "ORD-" + uuid.uuid4().hex, "amount": amount, "currency": "USD", "status": "succeeded",
        "payment_method": "card", "buyer": {"id": "user_1", "email": "jane@example.com", "name": "Jane Doe"},
        "item": {"id": item, "title": body["product"]["title"], "type": "subscription"},
        "subscription": {"id": "sub-" + item, "status": "active", "start_date": iso(now - 7 * DAY),
                         "payment_frequency": "monthly", "renewed_at": iso(now), "auto_renew_count": 1},
        "api_metadata": {"data": body["metadata"]}, "event_type": kind}}


def ended(order, kind):
    item, body = order
    status = {"subscription.canceled": "cancelled", "subscription.past_due": "past_due"}.get(kind, "completed")
    return {"id": str(uuid.uuid4()), "created_at": iso(time.time()), "type": kind, "data": {
        "buyer": {"id": "user_1", "email": "jane@example.com", "name": "Jane Doe"},
        "item": {"id": item, "title": body["product"]["title"], "type": "subscription"},
        "subscription": {"id": "sub-" + item, "status": status, "payment_frequency": "monthly"},
        "api_metadata": {"data": body["metadata"]}, "event_type": kind}}


def age(tid, days):
    """Move this workspace's order and trial into the past, as if the days had gone by."""
    shift = days * DAY
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET created=created-? WHERE tenant=?", (shift, tid))
        db.x("UPDATE commas_trials SET created=created-?,started=started-?,until=until-? WHERE tenant=? AND started>0",
             (shift, shift, shift, tid))
    C._TRIAL_CREDITS.clear()
    paywall.invalidate(tid)


def allowance(tid):
    """(plan, allowance of the cycle, allowance credits left to spend)."""
    with tenancy.use(tid):
        w = credits._wallet()
        left = w["allowance_left"]
        if credits._v2():
            left = db.q("SELECT COALESCE(SUM(remaining),0) s FROM credit_lots WHERE source='allowance'", one=True)["s"]
        return w["plan"], w["allowance"], left


def unlocked(tid):
    paywall.invalidate(tid)
    return paywall.tenant_paid(tenancy.get(tid))


def trials(tid):
    with db.use(db.DB):
        return db.q("SELECT * FROM commas_trials WHERE tenant=? ORDER BY created", (tid,))


@pytest.mark.parametrize("value", [None, "", "0", "00", "-7", "7.5", "seven", "31", "365"])
def test_setting_off_keeps_the_paid_checkout_exactly(app, merchant, monkeypatch, value):
    if value is None:
        monkeypatch.delenv("OPERATOR_COMMAS_TRIAL_DAYS", raising=False)
    else:
        monkeypatch.setenv("OPERATOR_COMMAS_TRIAL_DAYS", value)
    assert C.trial_days() == 0 and C.trial_line() == ""
    c, tid = owner(app)
    assert "days free" not in TestClient_text(app, "/pricing") and "free trial" not in c.get("/membership").text.lower()
    assert "days free" not in c.get(C.link("monthly")).text
    item, body = buy(c, merchant)
    ref = body["metadata"]["mbang_order"]
    today = {"type": "subscription", "product": {"title": "MBang AI monthly membership"}, "amount_cents": 29700,
             "metadata": {"mbang_order": ref}, "success_url": "https://qa.example.com/checkout/commas/return?order=" + ref,
             "subscription": {"frequency_days": 30}}
    assert json.dumps(body) == json.dumps(today)
    assert body == C.session_body(C.catalog()["monthly"], ref)
    assert not trials(tid)
    # A trial event on an order that was not opened with a trial grants nothing, as before.
    assert deliver(app, started((item, body))) == "review"
    assert wallet(tid)["plan"] == "free"
    assert deliver(app, event((item, body))) == "paid"
    assert allowance(tid)[:2] == ("membership", 50_000)
    assert "trial" not in c.get("/api/credits/billing").json()


def TestClient_text(app, path):
    from fastapi.testclient import TestClient
    return TestClient(app).get(path).text


def test_trial_is_added_to_the_monthly_checkout_only(app, trial):
    c, tid = owner(app)
    assert LINE in TestClient_text(app, "/pricing")
    page = c.get("/membership").text
    assert "Start your 7-day free trial" in page and LINE in page and "Join yearly: $2,497 a year" in page
    assert LINE in c.get(C.link("monthly")).text and "days free" not in c.get(C.link("yearly")).text
    item, body = buy(c, trial)
    ref = body["metadata"]["mbang_order"]
    assert body["subscription"] == {"frequency_days": 30, "free_trial_days": 7}
    assert body["amount_cents"] == 29700 and body["type"] == "subscription"
    assert {k: v for k, v in body.items() if k != "subscription"} == {
        k: v for k, v in C.session_body(C.catalog()["monthly"], ref).items() if k != "subscription"}
    buy(c, trial)
    assert len(trial) == 1 and [t["days"] for t in trials(tid)] == [7] and not trials(tid)[0]["started"]
    # Opening checkout is not a trial: no card yet, no access.
    assert wallet(tid)["plan"] == "free" and not unlocked(tid)

    other, tid2 = owner(app)
    item2, yearly = buy(other, trial, "yearly")
    ref2 = yearly["metadata"]["mbang_order"]
    assert yearly == {"type": "subscription", "product": {"title": "MBang AI yearly membership"}, "amount_cents": 249700,
                      "metadata": {"mbang_order": ref2}, "success_url": "https://qa.example.com/checkout/commas/return?order=" + ref2,
                      "subscription": {"frequency_days": 365}}
    assert not trials(tid2)
    assert deliver(app, started((item2, yearly), buyer="user_2", email="y@example.com")) == "review"
    assert wallet(tid2)["plan"] == "free"
    assert deliver(app, event((item2, yearly))) == "paid"
    assert allowance(tid2)[:2] == ("membership", 50_000)


def test_trial_start_grants_access_and_trial_credits_once(app, trial):
    c, tid = owner(app)
    order = buy(c, trial)
    ref = order[1]["metadata"]["mbang_order"]
    assert not unlocked(tid)
    ev = started(order)
    assert deliver(app, ev) == "trial"
    assert allowance(tid) == ("membership", 3000, 3000)
    assert unlocked(tid) and C.active(tid)
    # The same delivery again, and the same trial under a new delivery ID, change nothing.
    assert deliver(app, ev) == "duplicate"
    assert deliver(app, {**ev, "id": str(uuid.uuid4())}) == "duplicate"
    assert allowance(tid) == ("membership", 3000, 3000)
    row = trials(tid)[0]
    assert row["until"] == pytest.approx(row["started"] + 7 * DAY) and not row["ended"] and not row["converted"]
    # The return page and the order check treat the trial as a fulfilled order.
    status = c.post(CHECK, json={"order": ref}).json()
    assert status["confirmed"] is True and status["next_url"] == "/#/agent"
    assert c.get("/membership", follow_redirects=False).headers["location"] == "/#/agent"
    assert c.get("/api/membership").json()["active"] is True
    billing_view = c.get("/api/credits/billing").json()
    ends = time.strftime("%d %b %Y", time.gmtime(row["until"]))
    assert billing_view["trial"]["line"] == f"Free trial, ends {ends}, then $297/month"
    assert billing_view["allowance"] == 3000 and billing_view["plan"] == "membership"
    assert c.post(START, json={"item": "monthly"}).status_code == 409
    with db.use(db.DB):
        assert db.q("SELECT paid FROM commas_orders WHERE ref=?", (ref,), one=True)["paid"] is None


def test_trial_event_must_match_the_trial_order(app, trial):
    c, tid = owner(app)
    order = buy(c, trial)
    for change in ({"quantity": 2}, {"currency": "CAD"}, {"payment_method": ""}, {"payment_method": None},
                   {"api_metadata": {"data": {"mbang_order": "another"}}}):
        ev = started(order)
        ev["data"].update(change)
        assert deliver(app, ev) == "review"
    for status in ("cancelled", "past_due", "completed"):
        assert deliver(app, started(order, status=status)) == "review"
    missing = started(order)
    missing["data"]["subscription"]["id"] = ""
    assert deliver(app, missing) == "review"
    # A payment notice during the trial cannot stand in for the first charge.
    assert deliver(app, charged(order, "payment.succeeded", amount=0)) == "review"
    assert deliver(app, charged(order)) == "review"
    assert wallet(tid)["plan"] == "free" and not unlocked(tid)
    assert deliver(app, started(order)) == "trial"
    assert deliver(app, charged(order)) == "review"
    assert allowance(tid) == ("membership", 3000, 3000)


def test_first_charge_converts_to_the_normal_allowance(app, trial):
    c, tid = owner(app)
    order = buy(c, trial)
    ref = order[1]["metadata"]["mbang_order"]
    assert deliver(app, started(order)) == "trial"
    age(tid, 7)
    assert unlocked(tid) and allowance(tid) == ("membership", 3000, 3000)
    # The exact-amount check still guards the paid path.
    for wrong in (charged(order, amount=1), charged(order, amount=296.99), charged(order, amount=0)):
        assert deliver(app, wrong) == "review"
    assert allowance(tid) == ("membership", 3000, 3000)
    pay = charged(order)
    assert deliver(app, pay) == "paid"
    assert allowance(tid) == ("membership", 50_000, 50_000)
    assert C.trial(tid) is None and unlocked(tid)
    row = trials(tid)[0]
    assert row["converted"] and not row["ended"]
    with db.use(db.DB):
        paid = db.q("SELECT paid,paid_until,applied FROM commas_orders WHERE ref=?", (ref,), one=True)
    assert paid["paid"] == pay["data"]["payment_id"] and paid["applied"] == 1
    assert paid["paid_until"] == pytest.approx(time.time() + 30 * DAY, abs=120)
    # Replays and the twin payment.succeeded notice never grant a second allowance.
    assert deliver(app, pay) == "duplicate"
    assert deliver(app, {**pay, "id": str(uuid.uuid4()), "type": "payment.succeeded"}) == "duplicate"
    assert allowance(tid) == ("membership", 50_000, 50_000)
    view = c.get("/api/credits/billing").json()
    assert "trial" not in view and view["allowance"] == 50_000 and view["state"] == "active"
    assert c.post(CHECK, json={"order": ref}).json()["confirmed"] is True


def test_trial_usage_carries_into_the_first_paid_cycle(app, trial):
    c, tid = owner(app)
    order = buy(c, trial)
    assert deliver(app, started(order)) == "trial"
    with tenancy.use(tid):
        credits.debit("media_render", 1, "trial test")
    spent = 3000 - allowance(tid)[2]
    assert 0 < spent < 3000
    age(tid, 7)
    assert deliver(app, charged(order)) == "paid"
    plan, cycle, left = allowance(tid)
    assert (plan, cycle) == ("membership", 50_000) and left == pytest.approx(50_000 - spent)


@pytest.mark.parametrize("kind", ["subscription.past_due", "subscription.canceled", "subscription.completed"])
def test_failed_charge_or_cancel_returns_the_workspace_to_free(app, trial, kind):
    c, tid = owner(app)
    before = allowance(tid)
    order = buy(c, trial)
    assert deliver(app, started(order)) == "trial" and unlocked(tid)
    age(tid, 7)
    stop = ended(order, kind)
    assert deliver(app, stop) == "trial_ended"
    assert deliver(app, stop) == "duplicate"
    assert allowance(tid)[:2] == before[:2] == ("free", before[1])
    assert not unlocked(tid) and not C.active(tid) and C.trial(tid) is None
    assert c.get("/api/membership").json()["active"] is False
    # The workspace and its records stay. Only the plan changes.
    assert tenancy.get(tid)["status"] == "active"
    row = trials(tid)[0]
    assert row["ended"] and row["started"] and not row["converted"]
    if kind == "subscription.past_due":
        # A later successful retry is a real payment and opens the membership through the paid path.
        assert deliver(app, charged(order)) == "paid"
        assert allowance(tid) == ("membership", 50_000, 50_000) and unlocked(tid)
    else:
        assert deliver(app, charged(order)) == "review"
        assert wallet(tid)["plan"] == "free"


def test_trial_without_any_event_ends_after_its_last_day(app, trial):
    c, tid = owner(app)
    before = allowance(tid)
    assert deliver(app, started(buy(c, trial))) == "trial"
    age(tid, 7)
    assert unlocked(tid)  # the provider's first charge may still be on its way
    with db.use(db.DB):
        db.x("UPDATE commas_trials SET until=? WHERE tenant=?", (time.time() - C.TRIAL_GRACE - 5, tid))
    C._TRIAL_CREDITS.clear()
    assert not unlocked(tid)
    assert allowance(tid)[:2] == before[:2] and before[0] == "free"


def test_second_trial_is_refused_for_the_workspace(app, trial):
    c, tid = owner(app)
    first = buy(c, trial)
    assert first[1]["subscription"].get("free_trial_days") == 7
    assert deliver(app, started(first)) == "trial"
    assert deliver(app, ended(first, "subscription.canceled")) == "trial_ended"
    assert wallet(tid)["plan"] == "free"
    page = c.get("/membership").text
    assert "free trial" not in page.lower() and "Join monthly: $297 a month" in page
    assert "days free" not in c.get(C.link("monthly")).text
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET created=created-1000 WHERE tenant=?", (tid,))
    item, again = buy(c, trial)
    assert len(trial) == 2 and again["subscription"] == {"frequency_days": 30}
    assert len(trials(tid)) == 1
    # The normal paid checkout works for that workspace.
    assert deliver(app, started((item, again))) == "review"
    assert deliver(app, event((item, again))) == "paid"
    assert allowance(tid) == ("membership", 50_000, 50_000)


def test_second_trial_is_refused_for_the_same_buyer(app, trial, monkeypatch):
    c, tid = owner(app)
    assert deliver(app, started(buy(c, trial), buyer="user_1", email="jane@example.com")) == "trial"
    calls, base = [], C._api

    def api(method, path, **kw):
        if method == "GET" and path.endswith("/subscriptions"):
            return {"subscriptions": [{"id": 111388, "user_id": "5yWjR", "subscription_status": "active"}]}
        if method == "DELETE":
            calls.append(path)
            return {"id": 111388, "subscription_status": "cancelled"}
        return base(method, path, **kw)
    monkeypatch.setattr(C, "_api", api)

    for who in ({"buyer": "user_1", "email": "other@example.com"}, {"buyer": "user_9", "email": " Jane@Example.com "}):
        other, tid2 = owner(app)
        item, body = buy(other, trial)
        ref = body["metadata"]["mbang_order"]
        assert body["subscription"]["free_trial_days"] == 7
        calls.clear()
        assert deliver(app, started((item, body), **who)) == "trial_refused"
        assert wallet(tid2)["plan"] == "free" and not unlocked(tid2)
        # The refused subscription is stopped before it can charge, and the buyer is told why.
        assert calls == [f"checkout-sessions/{item}/subscriptions/111388"]
        check = other.post(CHECK, json={"order": ref})
        assert check.status_code == 409 and "already been used" in check.json()["detail"]
        assert C.recover_pending() == 0 and len(calls) == 1
        assert "free trial" not in other.get("/membership").text.lower()
        item2, normal = buy(other, trial)
        assert item2 != item and normal["subscription"] == {"frequency_days": 30}
        assert deliver(app, event((item2, normal))) == "paid"
        assert allowance(tid2)[:2] == ("membership", 50_000)
    # The first workspace keeps its own trial.
    assert allowance(tid) == ("membership", 3000, 3000)

    fresh, tid3 = owner(app)
    assert deliver(app, started(buy(fresh, trial), buyer="user_3", email="new@example.com")) == "trial"
    assert allowance(tid3) == ("membership", 3000, 3000)


def test_workspace_that_paid_before_gets_no_trial(app, merchant, monkeypatch):
    c, tid = owner(app)
    order = buy(c, merchant)
    assert deliver(app, event(order)) == "paid"
    with db.use(db.DB):
        db.x("UPDATE commas_orders SET paid_until=?,created=created-? WHERE tenant=?", (time.time() - 10, 40 * DAY, tid))
    C.sync(tid)
    assert wallet(tid)["plan"] == "free"
    monkeypatch.setenv("OPERATOR_COMMAS_TRIAL_DAYS", "7")
    assert C.trial_offer(tid) == 0
    assert buy(c, merchant)[1]["subscription"] == {"frequency_days": 30}


def test_lost_trial_event_is_recovered_from_the_provider(app, trial, monkeypatch):
    c, tid = owner(app)
    item, body = buy(c, trial)
    ref = body["metadata"]["mbang_order"]
    now = time.time()
    state = {"subs": []}

    def api(verb, path, **kw):
        assert verb == "GET" and path.startswith("checkout-sessions/" + item + "/")
        if path.endswith("/transactions"):
            return {"transactions": []}
        return {"subscriptions": state["subs"]}
    monkeypatch.setattr(C, "_api", api)

    def check():
        with db.use(db.DB):
            db.x("UPDATE commas_orders SET last_check=0 WHERE ref=?", (ref,))
        return c.post(CHECK, json={"order": ref}).json()["confirmed"]
    sub = {"id": 111388, "user_id": "hash-" + item, "email": item + "@example.com", "subscription_status": "active",
           "created_at": iso(now), "next_renewal_date": iso(now + 7 * DAY)}
    for wrong in ([], [sub, sub], [{**sub, "subscription_status": "cancelled"}], [{**sub, "next_renewal_date": iso(now + 30 * DAY)}],
                  [{**sub, "next_renewal_date": iso(now + DAY)}], [{**sub, "created_at": iso(now - 2 * DAY)}],
                  [{k: v for k, v in sub.items() if k != "next_renewal_date"}]):
        state["subs"] = wrong
        assert check() is False
        assert wallet(tid)["plan"] == "free"
    state["subs"] = [sub]
    assert check() is True
    assert allowance(tid) == ("membership", 3000, 3000) and unlocked(tid)
    assert check() is True
    # The signed event may still arrive afterwards. It is the same trial.
    assert deliver(app, started((item, body))) == "duplicate"
    assert allowance(tid) == ("membership", 3000, 3000)


def test_recovery_loop_finds_the_first_charge_after_the_trial(app, trial, monkeypatch):
    c, tid = owner(app)
    item, body = buy(c, trial)
    assert deliver(app, started((item, body))) == "trial"
    age(tid, 7)
    with db.use(db.DB):
        db.x("UPDATE commas_trials SET until=? WHERE tenant=?", (time.time() - 60, tid))

    def api(verb, path, **kw):
        assert verb == "GET" and path.startswith("checkout-sessions/" + item + "/")
        if path.endswith("/transactions"):
            return {"transactions": [{"id": 919049, "product": {"id": item}, "amount": 297, "refunds": [],
                                      "fan": {"id": "5yWjR"}, "transaction_date": iso(time.time() - 30)}]}
        return {"subscriptions": [{"id": 111388, "user_id": "5yWjR", "subscription_status": "active",
                                   "next_renewal_date": iso(time.time() + 30 * DAY)}]}
    monkeypatch.setattr(C, "_api", api)
    assert C.recover_pending() == 1
    assert allowance(tid) == ("membership", 50_000, 50_000)
    assert trials(tid)[0]["converted"]


def test_new_credit_cycle_during_a_trial_keeps_the_trial_allowance(app, trial):
    c, tid = owner(app)
    order = buy(c, trial)
    assert deliver(app, started(order)) == "trial"
    with tenancy.use(tid):
        end = credits._wallet()["cycle_end"]
        C._TRIAL_CREDITS.clear()
        rolled = credits._wallet(end + 10)
        assert rolled["plan"] == "membership" and rolled["allowance"] == 3000 and rolled["cycle_start"] == end
    assert allowance(tid)[2] <= 3000 * 2
    age(tid, 7)
    assert deliver(app, charged(order)) == "paid"
    assert allowance(tid)[:2] == ("membership", 50_000)


def test_trial_credits_setting(app, trial, monkeypatch):
    monkeypatch.setenv("OPERATOR_COMMAS_TRIAL_CREDITS", "1500")
    c, tid = owner(app)
    order = buy(c, trial)
    monkeypatch.setenv("OPERATOR_COMMAS_TRIAL_CREDITS", "9000")  # the allowance is fixed when checkout opens
    assert deliver(app, started(order)) == "trial"
    assert allowance(tid) == ("membership", 1500, 1500)
    monkeypatch.setenv("OPERATOR_COMMAS_TRIAL_CREDITS", "lots")
    assert C.trial_allowance() == 3000
    assert price_book.MEMBERSHIP["included_credits"] == 50_000
    # Workspaces that are not on trial still see the normal membership allowance.
    _, other = owner(app)
    with tenancy.use(other):
        assert credits.config()["plans"]["membership"]["monthly_credits"] == 50_000
    assert credits.config()["plans"]["membership"]["monthly_credits"] == 50_000


@pytest.mark.parametrize("flag", [1, True, "1"])
def test_zero_amount_trial_flag_starts_once(app, trial, flag):
    c, tid = owner(app)
    order = buy(c, trial)
    ev = started(order, is_free_trial=flag)
    assert ev["type"] == "subscription.created" and ev["data"]["amount"] == 0
    assert ev["data"]["subscription"]["status"] == "active"
    assert deliver(app, ev) == "trial"
    assert deliver(app, ev) == "duplicate"
    assert unlocked(tid) and allowance(tid) == ("membership", 3000, 3000)


@pytest.mark.parametrize("flag", [1, True, "1", 1.0, "yes"])
def test_trial_or_unknown_flag_cannot_confirm_payment(app, merchant, flag):
    c, tid = owner(app)
    ev = event(buy(c, merchant))
    ev["data"]["subscription"]["is_free_trial"] = flag
    assert deliver(app, ev) == "review"
    assert not unlocked(tid)


@pytest.mark.parametrize("flag", [0, False, "0"])
def test_nontrial_flag_allows_verified_payment(app, merchant, flag):
    c, tid = owner(app)
    ev = event(buy(c, merchant))
    ev["data"]["subscription"]["is_free_trial"] = flag
    assert deliver(app, ev) == "paid"
    assert unlocked(tid)


def test_pending_trial_with_one_zero_transaction(app, trial, monkeypatch):
    c, tid = owner(app)
    item, body = buy(c, trial)
    ref = body["metadata"]["mbang_order"]
    now = time.time()
    sub = {"user_id": "buyer", "subscription_status": "active", "created_at": iso(now),
           "next_renewal_date": iso(now + 7 * DAY)}
    # A prior webhook marked for review cannot be replayed with the same event ID.
    with C._store() as conn:
        conn.execute("INSERT INTO commas_events VALUES(?,?,?,?,?,?)",
                     ("review-" + ref, ref, "subscription.created", "", now, "review"))
    assert c.get("/api/membership").json()["active"] is False
    zero = {"amount": 0, "fan": {"id": "buyer"}, "product": {"id": item}}
    rows = [zero]

    def api(verb, path, **kw):
        assert verb == "GET"
        if path == f"checkout-sessions/{item}/transactions":
            return {"transactions": rows}
        assert path == f"checkout-sessions/{item}/subscriptions"
        return {"subscriptions": [sub]}

    monkeypatch.setattr(C, "_api", api)

    def check():
        with db.use(db.DB):
            db.x("UPDATE commas_orders SET last_check=0 WHERE ref=?", (ref,))
        return c.post(CHECK, json={"order": ref}).json()["confirmed"]

    for bad in ({"amount": None}, {"amount": 1}, {"refunds": [{}]}, {"status": "failed"},
                {"fan": {"id": "other"}}, {"product": {"id": "other"}}, {"currency": "CAD"}):
        rows = [{**zero, **bad}]
        assert not check() and not unlocked(tid)
    rows = [zero, zero]
    assert not check()
    rows = [zero]
    sub["subscription_status"] = "cancelled"
    assert not check() and not unlocked(tid)
    sub["subscription_status"] = "active"
    assert check() and unlocked(tid)
    assert c.get("/api/membership").json()["active"] is True
    assert C.trial(tid) and allowance(tid) == ("membership", 3000, 3000)
    assert deliver(app, started((item, body), is_free_trial=1)) == "duplicate"
    assert allowance(tid) == ("membership", 3000, 3000)
