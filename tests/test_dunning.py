"""Billing v2 B8: the dunning timeline with a frozen clock (past_due -> grace -> downgraded -> paused -> retention review), the
Stripe final-failure shortcut, voluntary cancel, and payment restoring everything. DEMO client workspaces; no network."""
import time, uuid
import pytest
from operator_ai import tenancy, db, credits, credit_lots as L, billing_state as BS

PW = "correct-horse-battery-1"
DAY = 86400


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    monkeypatch.delenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", raising=False)
    with db.use(db.DB): db.init()
    t = f"dn{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Dunning Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert credits._v2()
        yield t


def _ev(typ, obj): return {"id": "evt_" + uuid.uuid4().hex[:10], "type": typ, "created": int(time.time()), "data": {"object": obj}}


def _sub(ws, status="active", **kw):
    now = time.time()
    return {"id": f"sub_test_{ws}", "customer": f"cus_test_{ws}", "status": status, "metadata": {"tenant": ws, "plan": "growth"},
            "items": {"data": [{"current_period_start": now, "current_period_end": now + 30 * DAY}]}, **kw}


def _paid(ws, inv_id="in_test_dn1"):
    now = time.time()
    inv = {"id": inv_id + ws, "metadata": {"tenant": ws, "plan": "growth"}, "customer": f"cus_test_{ws}", "subscription": f"sub_test_{ws}",
           "subscription_details": {"metadata": {"tenant": ws, "plan": "growth"}},
           "lines": {"data": [{"period": {"start": now, "end": now + 30 * DAY}, "price": {"id": "price_x"}}]}}
    return credits.on_stripe_event(_ev("invoice.paid", inv))


def _subscribed(ws):
    _paid(ws); credits.on_stripe_event(_ev("customer.subscription.created", _sub(ws)))
    credits._link(f"cus:cus_test_{ws}", ws)
    assert BS.state()["state"] == "active" and credits._wallet()["plan"] == "growth"


def _moves(): return [r["target"] for r in db.q("SELECT target FROM audit WHERE action='billing_state' ORDER BY id")]


def test_full_timeline_with_a_frozen_clock_then_payment_restores(ws):
    _subscribed(ws)
    r = credits.on_stripe_event(_ev("invoice.payment_failed", {"id": "in_f1" + ws, "customer": f"cus_test_{ws}"}))
    assert r["billing_state"] == "past_due"; t0 = time.time()
    # a retried failure doesn't reset the clock; credits keep working; no new allowance while past due
    credits.on_stripe_event(_ev("invoice.payment_failed", {"id": "in_f2" + ws, "customer": f"cus_test_{ws}"}))
    assert abs(BS.state()["since"] - t0) < 5
    assert credits.reserve_action("image", 1)
    lots = db.q("SELECT COUNT(*) n FROM credit_lots WHERE source='allowance'", one=True)["n"]
    credits._v2_wallet(now=t0 + 40 * DAY)
    assert db.q("SELECT COUNT(*) n FROM credit_lots WHERE source='allowance'", one=True)["n"] == lots

    assert BS.tick(t0 + 13 * DAY)["state"] == "past_due"
    assert BS.tick(t0 + 14 * DAY + 1)["state"] == "grace"
    g = t0 + 14 * DAY + 1
    assert BS.tick(g + 6 * DAY)["state"] == "grace"
    assert BS.tick(g + 7 * DAY)["state"] == "downgraded"
    w = credits._wallet(); assert w["plan"] == "free" and not w["sub_id"] and not BS.funnels_paused()
    d = g + 7 * DAY
    assert BS.tick(d + 29 * DAY)["state"] == "downgraded"
    assert BS.tick(d + 30 * DAY)["state"] == "paused" and BS.funnels_paused()
    assert BS.tick(d + 90 * DAY).get("retention_due")
    assert db.q("SELECT 1 FROM audit WHERE action='billing_retention_due'", one=True)
    assert not BS.tick(d + 91 * DAY).get("retention_due")                    # flagged once; nothing is deleted
    assert db.q("SELECT COUNT(*) n FROM credit_lots", one=True)["n"] > 0

    _paid(ws, "in_test_dn2")                                                   # paying restores everything
    assert BS.state()["state"] == "active" and not BS.funnels_paused() and credits._wallet()["plan"] == "growth"
    assert _moves() == ["active->past_due", "past_due->grace", "grace->downgraded", "downgraded->paused", "paused->active"]
    states = [r["once_key"].split("|")[1] for r in db.q("SELECT once_key FROM billing_notices WHERE category='plan_status' ORDER BY ts")]
    assert states == ["past_due", "grace", "downgraded", "paused", "active"]
    drafts = db.q("SELECT kind, status FROM queue WHERE agent='billing'")
    assert drafts and all(d["kind"] == "email (draft)" and d["status"] in ("pending", "blocked_guardrail") for d in drafts)   # nothing sent
    assert L.verify_ledger()["ok"]


def test_stripe_final_failure_downgrades_straight_away(ws):
    _subscribed(ws)
    credits.on_stripe_event(_ev("invoice.payment_failed", {"id": "in_f" + ws, "customer": f"cus_test_{ws}"}))
    credits.on_stripe_event(_ev("customer.subscription.updated", _sub(ws, "unpaid")))
    assert BS.state()["state"] == "downgraded" and credits._wallet()["plan"] == "free"
    ro = db.q("SELECT COALESCE(SUM(remaining),0) s FROM credit_lots WHERE source='rollover' AND remaining>0", one=True)["s"]
    assert 0 < ro <= 0.5 * 40000                                             # the paid cycle's unused allowance rolls over once, as usual
    assert credits._wallet()["allowance_left"] == credits._plan_allow("free") + ro and L.verify_ledger()["ok"]


def test_voluntary_cancel_goes_free_and_never_pauses_funnels(ws):
    _subscribed(ws)
    credits.on_stripe_event(_ev("customer.subscription.updated", _sub(ws, cancel_at_period_end=True)))
    assert BS.state()["state"] == "canceled_pending" and credits._wallet()["plan"] == "growth"
    credits.on_stripe_event(_ev("customer.subscription.deleted", _sub(ws, "canceled")))
    assert BS.state()["state"] == "free" and credits._wallet()["plan"] == "free"
    assert BS.tick(time.time() + 40 * DAY)["state"] == "free" and not BS.funnels_paused()


def test_paused_funnel_page_is_served(ws, monkeypatch):
    from operator_ai import sites
    monkeypatch.setattr(sites, "_meta", lambda slug: {"kind": "lead", "pages": ["register"]})
    monkeypatch.setattr(BS, "funnels_paused", lambda: True)
    r = sites.site_page("x", "register", request=None)
    assert r.status_code == 503 and b"This page is paused" in r.body


def test_the_owner_workspace_is_never_in_the_machine():
    with db.use(db.DB):
        assert BS.tick(time.time())["skipped"] and not BS.funnels_paused()
