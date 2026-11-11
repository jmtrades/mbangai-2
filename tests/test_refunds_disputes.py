"""Billing v2 B9: refunds (partial, full, after spend -> overdraft), owner refund policy, disputes (open freezes + claws back, won
restores, lost keeps), subscription-invoice refunds, comps (reason, audit, monthly limit), credit codes (limits, rate limit, welcome
same-day). DEMO client workspaces; no network (setup mode or a fake Stripe)."""
import json, time, uuid
import pytest
from operator_ai import tenancy, db, credits, credit_lots as L, billing_ops as B, usage

PW = "correct-horse-battery-1"


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    monkeypatch.delenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", raising=False)
    with db.use(db.DB): db.init()
    t = f"rd{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Refund Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert credits._v2() and credits.stripe_mode() == "setup"
        yield t


def _paid_pack(ws, pi=None):
    o = credits.checkout("pack_1k", "boss", "https://x.test")["order"]; credits.simulate_paid(o, "boss")
    pi = pi or "pi_test_" + uuid.uuid4().hex[:6]
    db.x("UPDATE credit_orders SET payment_intent=? WHERE id=?", (pi, o)); credits._link("pi:" + pi, ws)
    return o, pi


def _ev(typ, obj): return {"id": "evt_" + uuid.uuid4().hex[:10], "type": typ, "created": int(time.time()), "data": {"object": obj}}


def _top(): return credits._wallet()["topup_left"]


def test_partial_then_full_refund(ws):
    o, pi = _paid_pack(ws); before = _top()
    credits.on_stripe_event(_ev("charge.refunded", {"id": "ch_1", "payment_intent": pi, "amount": 1900, "amount_refunded": 950}))
    assert _top() == before - 500
    credits.on_stripe_event(_ev("charge.refunded", {"id": "ch_1", "payment_intent": pi, "amount": 1900, "amount_refunded": 1900}))
    assert _top() == before - 1000 and db.q("SELECT status FROM credit_orders WHERE id=?", (o,), one=True)["status"] == "refunded"
    assert L.verify_ledger()["ok"]


def test_refund_after_spend_makes_an_overdraft(ws):
    o, pi = _paid_pack(ws)
    a = credits._wallet()["allowance_left"]
    with L.txn() as c: L.consume(c, a + 600, "spend-most")    # allowance + 600 of the pack used
    credits.on_stripe_event(_ev("charge.refunded", {"id": "ch_2", "payment_intent": pi, "amount": 1900, "amount_refunded": 1900}))
    od = db.q("SELECT * FROM credit_lots WHERE source='overdraft'", one=True)
    assert od and abs(od["remaining"] + 600) < 1e-6 and L.verify_ledger()["ok"]


def test_owner_refund_policy(ws):
    o, _ = _paid_pack(ws)
    a = credits._wallet()["allowance_left"]
    with L.txn() as c: L.consume(c, a + 10, "spend-a-bit")
    with pytest.raises(B.PolicyRefused, match="already used"): B.refund_order(ws, o, "owner")
    with pytest.raises(B.PolicyRefused, match="reason"): B.refund_order(ws, o, "owner", override=True)
    r = B.refund_order(ws, o, "owner", "goodwill after a support case", override=True)
    assert r["test"] and db.q("SELECT status FROM credit_orders WHERE id=?", (o,), one=True)["status"] == "refunded"
    a = db.q("SELECT detail FROM audit WHERE action='credits_refund_requested' AND target=? ORDER BY id DESC", (o,), one=True)   # workspace audit
    assert json.loads(a["detail"])["override"] and "goodwill" in a["detail"]


def test_unused_pack_within_14_days_refunds_in_full_but_not_after(ws):
    o, _ = _paid_pack(ws); before = _top()
    assert B.refund_order(ws, o, "owner")["test"] and _top() == before - 1000
    o2, _ = _paid_pack(ws)
    with pytest.raises(B.PolicyRefused, match="14 days"): B.refund_order(ws, o2, "owner", now=time.time() + 15 * 86400)


def test_live_refunds_are_refused(ws, monkeypatch):
    o, _ = _paid_pack(ws)
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", "sk_live_" + "x" * 20)
    with pytest.raises(PermissionError): B.refund_order(ws, o, "owner")


def test_dispute_open_freezes_and_claws_then_won_restores(ws):
    o, pi = _paid_pack(ws); before = _top()
    r = credits.on_stripe_event(_ev("charge.dispute.created", {"id": "dp_w", "payment_intent": pi, "amount": 1900, "status": "needs_response"}))
    assert r["frozen"] and _top() == before - 1000
    with pytest.raises(usage.PaymentsFrozen): credits.reserve_action("image", 1)
    r = credits.on_stripe_event(_ev("charge.dispute.closed", {"id": "dp_w", "payment_intent": pi, "amount": 1900, "status": "won"}))
    assert r["won"] and r["restored"] == 1000 and _top() == before
    assert credits.reserve_action("image", 1) and L.verify_ledger()["ok"]


def test_dispute_lost_keeps_the_clawback_and_records_the_fee(ws):
    o, pi = _paid_pack(ws); before = _top()
    credits.on_stripe_event(_ev("charge.dispute.created", {"id": "dp_l", "payment_intent": pi, "amount": 1900, "status": "needs_response"}))
    r = credits.on_stripe_event(_ev("charge.dispute.closed", {"id": "dp_l", "payment_intent": pi, "amount": 1900, "status": "lost",
                                                              "balance_transactions": [{"fee": 1500}]}))
    assert r["lost"] and r["fee_minor"] == 1500 and _top() == before - 1000 and not credits._wallet()["frozen"]


def test_subscription_invoice_refund_takes_back_allowance_share(ws):
    credits.set_plan("starter"); credits._link("cus:cus_test_sr", ws)
    left = credits._wallet()["allowance_left"]
    credits.on_stripe_event(_ev("charge.refunded", {"id": "ch_s", "customer": "cus_test_sr", "invoice": "in_1", "payment_intent": "pi_sub",
                                                     "amount": 9700, "amount_refunded": 4850}))
    assert abs(credits._wallet()["allowance_left"] - left / 2) < 1 and L.verify_ledger()["ok"]


def test_comp_needs_a_reason_is_audited_and_capped(ws, monkeypatch):
    with pytest.raises(ValueError): B.comp(ws, 100, "", "admin1")
    r = B.comp(ws, 300, "service outage credit", "admin1"); assert r["comped"] == 300
    with tenancy.use(ws): assert db.q("SELECT 1 FROM credit_lots WHERE source='comp' AND granted=300", one=True)
    with db.use(db.DB): assert db.q("SELECT 1 FROM audit WHERE action='credits_comp' AND target=?", (ws,), one=True)
    monkeypatch.setattr(B, "COMP_MONTHLY_LIMIT", 500)
    with pytest.raises(B.PolicyRefused, match="limit"): B.comp(ws, 250, "again", "admin1")


def test_credit_codes_limits_and_rate_limit(ws):
    code = "TEST-" + uuid.uuid4().hex[:6].upper()
    B.create_code(code, 200, "owner", max_redemptions=1, per_tenant_limit=1)
    r = B.redeem(code, "boss"); assert r["credits"] == 200
    with pytest.raises(B.PolicyRefused, match="already used|used up"): B.redeem(code, "boss")
    with pytest.raises(B.PolicyRefused, match="isn't valid"): B.redeem("NOPE-123", "boss")
    for _ in range(5):
        try: B.redeem("NOPE-123", "boss")
        except B.PolicyRefused as e: last = str(e)
    assert "Too many" in last


def test_code_not_on_the_welcome_grant_day(ws):
    code = "WEL-" + uuid.uuid4().hex[:6].upper(); B.create_code(code, 100, "owner")
    credits._wallet()
    with L.txn() as c: L.grant(c, "welcome", 2000, time.time() + 30 * 86400, "welcome-test")
    with pytest.raises(B.PolicyRefused, match="same day"): B.redeem(code, "boss")
    exp = time.time() - 10
    code2 = "OLD-" + uuid.uuid4().hex[:6].upper(); B.create_code(code2, 100, "owner", expires_at=exp)
    with pytest.raises(B.PolicyRefused, match="isn't valid"): B.redeem(code2, "boss", now=time.time() + 86400 * 2)
