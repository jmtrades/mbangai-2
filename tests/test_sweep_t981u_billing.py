"""Sweep t981u, billing / credits / Whop. Offline, no keys, no network. Each test fails on the code before the sweep.
- Ending one Whop membership keeps the plan while another membership for the same workspace is active.
- A membership plan the owner set (a comped account) is not revoked by an old Whop membership ending.
- A webhook row left 'processing' by a crash is taken over by Whop's retry after 5 minutes (still exactly once before that).
- A paying member who runs out is not told to "join the paid-plan list".
- v1: a downgrade never leaves a negative allowance that eats paid top-ups.
- A small priced action is refused BEFORE the work when the balance can't cover it."""
import time, uuid

import pytest
from fastapi.testclient import TestClient

from operator_ai import credits, db, tenancy, usage, whop_billing as W
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_whop_billing_20261203 import _pay, _plan, _post, secret  # noqa: F401


def test_cancelling_monthly_keeps_the_plan_while_yearly_is_active(app, secret):  # noqa: F811
    c, tid = owner(app)
    a, mem_a = _pay(tid=tid)
    assert _post(TestClient(app), a).json()["plan"] == "membership"
    b, mem_b = _pay(tid=tid, plan=W.plans()["yearly"] or W.PLAN_MONTHLY)
    assert _post(TestClient(app), b).json()["plan"] == "membership"
    off, _ = _pay(mem=mem_a, typ="membership.deactivated")
    r = _post(TestClient(app), off).json()
    assert r.get("changed") is False and r.get("kept") == "another active membership", r
    assert _plan(tid)[0] == "membership"
    off_b, _ = _pay(mem=mem_b, typ="membership.deactivated")      # the last one ending does downgrade
    assert _post(TestClient(app), off_b).json()["changed"] is True
    assert _plan(tid)[0] != "membership"


def test_owner_comped_membership_survives_an_old_whop_membership_ending(app, secret):  # noqa: F811
    c, tid = owner(app)
    on, mem = _pay(tid=tid)
    assert _post(TestClient(app), on).json()["plan"] == "membership"
    with tenancy.use(tid): credits.set_plan("membership", by="owner")     # the owner comps the workspace (same plan, their decision)
    with tenancy.use(tid): db.audit("owner", "credits_plan_set", "wallet", "membership")   # set_plan is a no-op when unchanged on some engines
    off, _ = _pay(mem=mem, typ="membership.deactivated")
    r = _post(TestClient(app), off).json()
    assert r.get("changed") is False and r.get("kept") == "set by the owner", r
    assert _plan(tid)[0] == "membership"


def test_stuck_processing_webhook_is_retried_after_five_minutes(app, secret):  # noqa: F811
    c, tid = owner(app)
    ev, _ = _pay(tid=tid); mid = "msg_" + uuid.uuid4().hex[:16]
    W._init()
    with db.use(db.DB):   # a delivery whose worker died mid-way: the row says processing and nothing was applied
        db.x("INSERT INTO whop_events(event_id,type,ts,result) VALUES(?,?,?,?)", (mid, "payment.succeeded", time.time(), "processing"))
    fresh = _post(TestClient(app), ev, mid=mid).json()
    assert fresh.get("duplicate") is True and _plan(tid)[0] != "membership"       # in flight elsewhere: not applied twice
    with db.use(db.DB): db.x("UPDATE whop_events SET ts=? WHERE event_id=?", (time.time() - W.STUCK_S - 5, mid))
    retry = _post(TestClient(app), ev, mid=mid).json()
    assert retry.get("plan") == "membership" and _plan(tid)[0] == "membership"
    again = _post(TestClient(app), ev, mid=mid).json()
    assert again.get("duplicate") is True                                         # finished rows stay exactly-once


def test_out_of_credits_button_for_a_paying_member(app, secret, monkeypatch):  # noqa: F811
    monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)
    c, tid = owner(app)
    with tenancy.use(tid):
        before = credits.out_button()
    assert before["label"] == "Join the paid-plan list"            # not a member yet: unchanged
    ev, _ = _pay(tid=tid); _post(TestClient(app), ev)
    with tenancy.use(tid):
        b = credits.out_button()
        from operator_ai import credit_grants
        line = credit_grants.needs_line("funnel_build", 500, 10)
    assert "paid-plan list" not in b["label"] and "open soon" not in (b.get("sub") or "") and b["page"] == "/credits"
    assert "open soon" not in line and "500" in line


def test_v1_downgrade_never_leaves_a_negative_allowance(app, monkeypatch):  # noqa: F811
    monkeypatch.setenv("OPERATOR_BILLING_V2", "0")
    c, tid = owner(app)
    with tenancy.use(tid):
        plans = credits.config()["plans"]
        big = max(plans, key=lambda k: plans[k]["monthly_credits"]); small = min(plans, key=lambda k: plans[k]["monthly_credits"])
        assert plans[big]["monthly_credits"] > plans[small]["monthly_credits"]
        credits._v1_set_plan(big)
        w = credits._wallet()
        db.x("UPDATE credit_wallet SET allowance_left=?, topup_left=? WHERE id=1", (0.0, 1000.0))    # the whole big allowance used; 1,000 paid top-up credits
        credits._v1_set_plan(small)
        w = credits._wallet()
        assert w["allowance_left"] >= 0
        assert w["allowance_left"] + w["topup_left"] >= 1000       # the paid top-up is still spendable


def test_small_action_is_refused_before_the_work_when_short(app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(credits, "_charged", lambda: True); monkeypatch.setattr(credits, "_v2", lambda: True)
    name = next(iter(usage.ACTIONS))
    monkeypatch.setattr(credits, "cost", lambda n, q=1: 45)
    monkeypatch.setattr(credits, "check", lambda n, q=1: None)             # balance is above zero, so the old check passed
    monkeypatch.setattr(credits, "balance", lambda: {"available": 10.0})
    ran = []
    with pytest.raises(usage.OutOfCredits) as e:
        with usage.billed(name):
            ran.append(1)
    assert not ran and e.value.cost == 45 and e.value.balance == 10.0
    monkeypatch.setattr(credits, "balance", lambda: {"available": 45.0})
    monkeypatch.setattr(usage, "record_action", lambda *a, **k: ran.append("charged"))
    with usage.billed(name):
        ran.append("work")
    assert ran == ["work", "charged"]
