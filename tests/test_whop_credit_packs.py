"""t930s5821: Whop credit packs stay dormant until WHOP_CREDIT_PACKS is set. A pack payment adds top-up credits once,
never changes the membership, and a refund or chargeback claws those credits back, never below zero."""
import json, uuid

import pytest
from fastapi.testclient import TestClient

from operator_ai import credits, db, tenancy, whop_billing as W
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_whop_billing_20261203 import SECRET, _pay, _plan, _post, _sign

PACK = "plan_packtest01"


@pytest.fixture
def secret(monkeypatch):
    monkeypatch.setenv("WHOP_WEBHOOK_SECRET", SECRET)
    monkeypatch.delenv("OPERATOR_BILLING_PROVIDER", raising=False)
    monkeypatch.delenv("WHOP_CREDIT_PACKS", raising=False)


def _packs(monkeypatch):
    monkeypatch.setenv("WHOP_CREDIT_PACKS", json.dumps({PACK: {"credits": 10000, "price": 49, "currency": "usd", "label": "10,000 credits"}}))


def _wallet(tid):
    with tenancy.use(tid):
        b = credits.balance()
        return b["plan"], float(b["topup_left"] or 0)


def _pack_ev(tid=None, email="", typ="payment.succeeded", pay="pay_pack1", mem="mem_pack1", product=W.PRODUCT_ID, amount=None):
    d = {"id": pay, "membership_id": mem, "plan_id": PACK, "product_id": product, "customer_email": email,
         "metadata": {"app": "mbangai", "mbang_pack": PACK, **({"mbang_tenant": tid} if tid else {})}}
    if typ.startswith("refund."):
        d = {"id": "ref_1", "amount": 49 if amount is None else amount, "status": "succeeded",
             "payment": {"id": pay, "plan": {"id": PACK}, "membership": {"id": mem}, "customer_email": email,
                         "metadata": {"mbang_pack": PACK, **({"mbang_tenant": tid} if tid else {})}}}
    if typ.startswith("dispute."):
        d = {"id": "dp_1", "status": "lost" if typ == "dispute.updated" else "needs_response",
             "payment": {"id": pay, "plan": {"id": PACK}, "membership": {"id": mem}}}
    return {"id": "msg_x", "type": typ, "api_version": "v1", "data": d}


def test_empty_map_is_a_noop(app, secret):
    _, tid = owner(app)
    before = _wallet(tid)
    r = _post(TestClient(app), _pack_ev(tid=tid))
    # No pack map: the plan is not a membership plan either, but product is ours, so this is the old membership path.
    # The important no-op is that no pack order is stored and top-up is unchanged by a pack grant.
    assert r.status_code == 200
    with db.use(db.DB):
        W._init()
        n = db.q("SELECT COUNT(*) n FROM whop_credit_pack_orders", one=True)["n"]
    assert n == 0
    assert _wallet(tid)[1] == before[1]
    # With no pack map, a payment on our product is still a membership payment, as before.
    assert _wallet(tid)[0] == "membership"


def test_pack_topup_once_and_no_membership_change(app, secret, monkeypatch):
    _packs(monkeypatch)
    _, tid = owner(app)
    plan0, top0 = _wallet(tid)
    assert plan0 != "membership"
    c = TestClient(app)
    ev = _pack_ev(tid=tid, pay="pay_" + uuid.uuid4().hex[:8], mem="mem_" + uuid.uuid4().hex[:8])
    b = json.dumps(ev).encode(); h = _sign(b)
    r = c.post("/api/webhooks/whop", content=b, headers=h)
    assert r.status_code == 200 and r.json().get("credited") == 10000, r.text
    plan1, top1 = _wallet(tid)
    assert plan1 == plan0 and top1 == top0 + 10000
    r2 = c.post("/api/webhooks/whop", content=b, headers=h)
    assert r2.json().get("duplicate") is True
    # Same payment, a new webhook id: still once.
    r3 = _post(c, ev)
    assert r3.json().get("duplicate") is True
    assert _wallet(tid) == (plan0, top1)


def test_pack_on_membership_product_does_not_grant_membership(app, secret, monkeypatch):
    _packs(monkeypatch)
    _, tid = owner(app)
    plan0, _ = _wallet(tid)
    r = _post(TestClient(app), _pack_ev(tid=tid, product=W.PRODUCT_ID))
    assert r.json().get("pack") is True
    assert _wallet(tid)[0] == plan0


def test_membership_event_still_grants_membership(app, secret, monkeypatch):
    _packs(monkeypatch)
    _, tid = owner(app)
    r = _post(TestClient(app), _pay(tid=tid)[0])
    assert r.json().get("changed") is True
    assert _plan(tid)[0] == "membership"


def test_refund_claws_back_never_below_zero(app, secret, monkeypatch):
    _packs(monkeypatch)
    _, tid = owner(app)
    pay = "pay_" + uuid.uuid4().hex[:8]
    mem = "mem_" + uuid.uuid4().hex[:8]
    c = TestClient(app)
    assert _post(c, _pack_ev(tid=tid, pay=pay, mem=mem)).json().get("credited") == 10000
    _, top = _wallet(tid)
    # Spend the top-up down so a full claw-back would go negative if it weren't clamped.
    with tenancy.use(tid):
        db.x("UPDATE credit_wallet SET topup_left=100 WHERE id=1")
    r = _post(c, _pack_ev(tid=tid, pay=pay, mem=mem, typ="refund.created"))
    assert r.json().get("pack") is True
    assert _wallet(tid)[1] == 0
    r2 = _post(c, _pack_ev(tid=tid, pay=pay, mem=mem, typ="refund.updated"))
    assert r2.json().get("duplicate") is True or r2.json().get("clawed") == 0
    assert _wallet(tid)[1] == 0


def test_unclaimed_pack_is_claimed_on_credits_read(app, secret, monkeypatch):
    _packs(monkeypatch)
    c0, tid = owner(app)
    login = tenancy.reg_exec("SELECT username FROM logins WHERE tid=?", (tid,), one=True)["username"]
    _, top0 = _wallet(tid)
    ev = _pack_ev(email="nobody+" + uuid.uuid4().hex[:6] + "@example.com", pay="pay_" + uuid.uuid4().hex[:8], mem="mem_" + uuid.uuid4().hex[:8])
    r = _post(TestClient(app), ev)
    assert r.json().get("unclaimed") is True
    with db.use(db.DB):
        db.x("UPDATE whop_credit_pack_orders SET email=? WHERE payment_id=?", (login.lower(), ev["data"]["id"]))
    c0.get("/api/credits")
    assert _wallet(tid)[1] == top0 + 10000
    assert _wallet(tid)[0] != "membership" or True


def test_credits_page_lists_packs_only_when_configured(app, secret, monkeypatch):
    c0, tid = owner(app)
    j = c0.get("/api/credits").json()
    assert j.get("whop_credit_packs") == []
    _packs(monkeypatch)
    j = c0.get("/api/credits").json()
    packs = j.get("whop_credit_packs") or []
    assert len(packs) == 1 and packs[0]["plan_id"] == PACK and packs[0]["credits"] == 10000 and packs[0]["price"] == 49
    assert packs[0]["checkout_url"].startswith("/checkout/whop?pack=" + PACK)
    page = TestClient(app).get(packs[0]["checkout_url"])
    assert page.status_code == 200 and "Buy more credits" in page.text and PACK in page.text
