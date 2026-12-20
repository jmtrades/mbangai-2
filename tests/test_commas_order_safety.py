"""Fictional workspaces. Exercise delivery and readback through the real handlers."""
from copy import deepcopy
import time
import uuid

import pytest

from operator_ai import commas_billing as billing
from tests.test_commas_billing import (  # noqa: F401
    CHECK, app, buy, deliver, event, iso, merchant, owner, wallet,
)


def next_notice(original, kind):
    return {**deepcopy(original), "type": kind, "id": str(uuid.uuid4())}


def lookup(item, txn, *, when=None, subscription=None):
    def read(method, path, **kwargs):
        assert method == "GET" and path.startswith("checkout-sessions/" + item + "/")
        if path.endswith("/transactions"):
            return {"transactions": [{
                "id": txn, "product": {"id": item}, "amount": 297, "currency": "USD",
                "status": "succeeded", "refunds": [], "transaction_date": iso(when or time.time()),
            }]}
        assert path.endswith("/subscriptions")
        return {"subscriptions": [{
            "subscription_status": "active", "next_renewal_date": iso(time.time()+86400),
            **(subscription or {}),
        }]}
    return read


@pytest.mark.parametrize("notice", ["refund.created", "dispute.created", "dispute.updated"])
def test_replay_cannot_fulfil_held_topup(app, merchant, monkeypatch, notice):
    c, tid = owner(app)
    assert deliver(app, event(buy(c, merchant))) == "paid"
    paid = event(buy(c, merchant, "more"))
    with monkeypatch.context() as patch:
        patch.setattr(billing, "apply", lambda ref: None)  # crash between recording and fulfilment
        assert deliver(app, paid) == "paid"
    reversal = next_notice(paid, notice)
    assert deliver(app, reversal) == "review"
    deliver(app, reversal)
    deliver(app, paid)
    assert wallet(tid)["topup_left"] == 0
    ref = paid["data"]["api_metadata"]["data"]["mbang_order"]
    assert c.post(CHECK, json={"order": ref}).status_code == 409


def test_membership_sync_cannot_grant_a_reversed_pending_order(app, merchant, monkeypatch):
    c, tid = owner(app)
    paid = event(buy(c, merchant))
    with monkeypatch.context() as patch:
        patch.setattr(billing, "apply", lambda ref: None)
        assert deliver(app, paid) == "paid"
    assert deliver(app, next_notice(paid, "refund.created")) == "review"
    billing.sync(tid)
    assert wallet(tid)["plan"] == "free" and not billing.active(tid)


def test_cancel_during_provider_request_blocks_later_payment(app, merchant, monkeypatch):
    c, tid = owner(app)
    order = buy(c, merchant)
    ref = order[1]["metadata"]["mbang_order"]
    earlier = time.time()
    notice = next_notice(event(order), "subscription.canceled")
    notice["created_at"] = iso(earlier)
    before = lookup(order[0], 4091, when=earlier+30)

    def concurrent(method, path, **kwargs):
        if path.endswith("/subscriptions"):
            assert deliver(app, notice) == "closed"
        return before(method, path, **kwargs)

    monkeypatch.setattr(billing, "_api", concurrent)
    assert not c.post(CHECK, json={"order": ref}).json()["confirmed"]
    assert wallet(tid)["plan"] == "free"


def test_one_ledger_transaction_cannot_pay_two_workspaces(app, merchant, monkeypatch):
    first, ta = owner(app)
    second, tb = owner(app)
    a = buy(first, merchant)
    b = buy(second, merchant)
    for client, order, expected in [(first, a, True), (second, b, False)]:
        monkeypatch.setattr(billing, "_api", lookup(order[0], 8256))
        response = client.post(CHECK, json={"order": order[1]["metadata"]["mbang_order"]})
        assert response.status_code == 200 and response.json()["confirmed"] is expected
    assert wallet(ta)["plan"] == "membership" and wallet(tb)["plan"] == "free"


def test_replayed_subscription_id_is_not_transferable(app, merchant):
    first, ta = owner(app)
    second, tb = owner(app)
    a, b = event(buy(first, merchant)), event(buy(second, merchant))
    assert deliver(app, a) == "paid"
    b["data"]["subscription"] = a["data"]["subscription"]
    assert deliver(app, b) == "review"
    assert wallet(ta)["plan"] == "membership" and wallet(tb)["plan"] == "free"


@pytest.mark.parametrize("bad", [True, False, [], {}, " ", -1, "0", 0])
def test_unknown_transaction_cannot_prove_a_purchase(app, merchant, monkeypatch, bad):
    c, tid = owner(app)
    item, body = buy(c, merchant)
    monkeypatch.setattr(billing, "_api", lookup(item, bad))
    assert not c.post(CHECK, json={"order": body["metadata"]["mbang_order"]}).json()["confirmed"]
    assert wallet(tid)["plan"] == "free"


@pytest.mark.parametrize("bad", ["invalid", "2026-01-02", " ", True])
def test_malformed_end_date_cannot_imply_a_full_paid_period(app, merchant, bad):
    c, tid = owner(app)
    payment = event(buy(c, merchant))
    payment["data"]["subscription"]["end_date"] = bad
    assert deliver(app, payment) == "review"
    assert wallet(tid)["plan"] == "free"


def test_incomplete_collection_signals_are_consistent():
    assert not billing.empty_collection(
        {"transactions": [], "has_more": True, "pagination": {"has_more": False}}, "transactions"
    )


@pytest.mark.parametrize("override", [
    {"amount": None}, {"amount": 1}, {"currency": "EUR"}, {"status": None},
    {"status": "pending"}, {"refund_type": "partial"}, {"refund_id": None},
    {"payment_id": "different-order"},
])
def test_incomplete_or_unrelated_refund_does_not_remove_paid_access(app, merchant, override):
    from tests.test_commas_billing import _refund
    client, tid = owner(app)
    order = buy(client, merchant, "monthly")
    assert deliver(app, event(order)) == "paid"
    notice = _refund(order, 297.00)
    notice["data"].update(override)
    assert deliver(app, notice) == "review"
    assert deliver(app, notice) == "duplicate"
    billing.sync(tid)
    assert wallet(tid)["plan"] == "membership"
    assert billing.active(tid)


def test_reversal_retry_after_interrupted_workspace_update(app, merchant, monkeypatch):
    from tests.test_commas_billing import _refund
    client, tid = owner(app)
    order = buy(client, merchant, "monthly")
    assert deliver(app, event(order)) == "paid"
    notice = _refund(order, 297)
    with monkeypatch.context() as patch:
        patch.setattr(billing, "revoke", lambda _: None)
        assert deliver(app, notice) == "refunded"
    assert deliver(app, notice) == "duplicate"
    assert wallet(tid)["plan"] == "free"
    assert not billing.active(tid)


def test_malformed_notification_does_not_change_other_orders(app, merchant):
    client, tid = owner(app)
    order = buy(client, merchant)
    notice = event(order)
    notice["data"]["item"] = ["wrong data type"]
    assert deliver(app, notice) == "ignored"
    assert wallet(tid)["plan"] == "free"
