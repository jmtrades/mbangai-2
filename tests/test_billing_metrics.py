"""Billing v2 B4 + B13: fixed fixtures give exact revenue / margin numbers, the 80% margin alert and the $25/day tenant alert fire,
and the MBang statement nets refunds that land in a later period and executes nothing. DEMO client workspaces; no network."""
import time, uuid
import pytest
from operator_ai import tenancy, db, credits, credit_lots as L, billing_metrics as M

PW = "correct-horse-battery-1"
DAY = 86400


@pytest.fixture(autouse=True)
def env(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    monkeypatch.delenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", raising=False)
    with db.use(db.DB): db.init()


def _ws():
    t = f"bm{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Metrics Co (TEST)", "client", owner_username="boss", owner_password=PW)
    return t


def _spend(n, action, cost):
    with L.txn() as c: L.consume(c, n, "sp-" + uuid.uuid4().hex[:8], action=action, provider_cost_usd=cost)


def test_allowance_revenue_uses_the_collected_subscription_price():
    tid = _ws(); now = time.time()
    M.record("evt_sub_" + tid, tid, "subscription", 29700, 0, "usd", now - 60, "in_1")   # $297 collected for Growth
    with tenancy.use(tenancy.get(tid)):
        credits.set_plan("growth"); _spend(1000, "image", 0.5)
    a = M.tenant(tid, now - DAY, now + DAY)["by_action"]["image"]
    assert a["credits"] == 1000 and a["revenue"] == pytest.approx(7.425) and a["provider_cost"] == 0.5
    assert a["margin"] == pytest.approx(6.925) and a["margin_pct"] == pytest.approx(93.27, abs=0.01)
    assert M.alerts(now + 60, notify=False, tenants=[tid]) == []


def test_pack_revenue_and_the_80_percent_alert():
    tid = _ws(); now = time.time()
    with tenancy.use(tenancy.get(tid)):
        o = credits.checkout("pack_1k", "boss", "https://x.test")["order"]; credits.simulate_paid(o, "boss")
        _spend(30_000, "free_stuff", 0.0)                                     # the Free allowance: no revenue
        _spend(1000, "video_4k", 10.0)                                     # from the pack: 1000 x $0.019 = $19.00
    acts = M.actions(now - DAY, now + DAY, [tid])
    assert acts["free_stuff"]["revenue"] == 0 and acts["video_4k"]["revenue"] == pytest.approx(19.0)
    assert acts["video_4k"]["margin_pct"] == pytest.approx(47.37, abs=0.01)
    al = M.alerts(now + 60, notify=False, tenants=[tid])
    assert any(x["kind"] == "margin" and x["action"] == "video_4k" for x in al)


def test_tenant_daily_provider_cost_alert():
    tid = _ws(); now = time.time()
    with tenancy.use(tenancy.get(tid)):
        o = credits.checkout("pack_5k", "boss", "https://x.test")["order"]; credits.simulate_paid(o, "boss")
        _spend(500, "a", 0.0); _spend(4000, "browser_minute", 30.0)
    assert any(x["kind"] == "tenant_cost" and x["tenant"] == tid for x in M.alerts(now + 60, notify=False, tenants=[tid]))


def test_record_event_from_stripe_shapes_and_refunds_net_once():
    tid = _ws()
    M.record_event({"id": "evt_inv_" + tid, "created": time.time()}, "renewal", tid, {"id": "in_r", "amount_paid": 12000, "tax": 2000, "currency": "gbp"})
    ch = {"id": "ch_" + tid, "amount": 12000, "amount_refunded": 6000, "tax": 2000, "currency": "gbp"}
    M.record_event({"id": "evt_rf1_" + tid}, "refund", tid, ch); M.record_event({"id": "evt_rf1b_" + tid}, "refund", tid, ch)   # replay: no extra
    with db.use(db.DB):
        rows = {r["kind"]: (r["gross_minor"], r["tax_minor"], r["net_minor"]) for r in db.q("SELECT * FROM billing_revenue WHERE tenant=?", (tid,))}
        n = db.q("SELECT COUNT(*) n FROM billing_revenue WHERE tenant=? AND kind='refund'", (tid,), one=True)["n"]
    assert rows["subscription"] == (12000, 2000, 10000) and rows["refund"] == (-6000, -1000, -5000) and n == 1


def test_revshare_statement_nets_later_refunds_and_executes_nothing():
    tid = _ws()
    s1, e1 = M.period_bounds("2031-03"); s2, _ = M.period_bounds("2031-04")
    M.record("evt_rs_a_" + tid, tid, "subscription", 29700, 0, "usd", s1 + DAY, "in_a")
    M.record("evt_rs_b_" + tid, tid, "pack", 1900, 0, "usd", s1 + 2 * DAY, "cs_b")
    M.record("evt_rs_c_" + tid, tid, "refund", -1900, 0, "usd", s2 + DAY, "ch_b")       # refunded the following month
    M.record("evt_rs_d_" + tid, tid, "subscription", 29700, 0, "usd", s2 + 2 * DAY, "in_d", dfy=True)
    mar = M.revshare("2031-03"); apr = M.revshare("2031-04")
    mine = lambda st: st                                                          # periods are far in the future: only this test's rows
    assert mine(mar)["statements"]["member_net"]["net_revenue"] == 316.0 and mar["partner_total"] == pytest.approx(94.8)
    assert apr["statements"]["member_net"]["net_revenue"] == -19.0 and apr["statements"]["dfy"]["partner_share"] == pytest.approx(237.6)
    for r in (mar, apr):
        assert r["executed"] is False and r["owner_approval_required"] is True
        assert all(s["statement"]["executed"] is False for s in r["statements"].values())
    assert "2031-03,member_net,316.00,30,94.80,false" in M.revshare_csv("2031-03")


def test_invoice_paid_event_records_collected_revenue_once():
    tid = _ws(); now = time.time()
    inv = {"id": "in_ev_" + tid, "customer": "cus_ev_" + tid, "subscription": "sub_ev_" + tid, "amount_paid": 29700, "tax": 0, "currency": "usd",
           "metadata": {"tenant": tid, "plan": "growth"}, "subscription_details": {"metadata": {"tenant": tid, "plan": "growth"}},
           "lines": {"data": [{"period": {"start": now, "end": now + 30 * DAY}, "price": {"id": "price_x"}}]}}
    ev = {"id": "evt_ev_" + tid, "type": "invoice.paid", "created": int(now), "data": {"object": inv}}
    credits.on_stripe_event(ev); credits.on_stripe_event(ev)
    with db.use(db.DB):
        rows = db.q("SELECT net_minor FROM billing_revenue WHERE tenant=?", (tid,))
    assert [r["net_minor"] for r in rows] == [29700]


def test_admin_actions_need_a_reason_and_are_audited():
    from operator_ai import billing_ops as B, billing_state as BS
    tid = _ws()
    with pytest.raises(ValueError, match="reason"): B.admin_action(tid, "unfreeze", "admin1", "")
    with tenancy.use(tenancy.get(tid)):
        credits._wallet(); db.x("UPDATE credit_wallet SET frozen=1 WHERE id=1")
    assert B.admin_action(tid, "unfreeze", "admin1", "dispute withdrawn")["frozen"] is False
    with pytest.raises(B.PolicyRefused): B.admin_action(tid, "extend_grace", "admin1", "asked nicely")
    with tenancy.use(tenancy.get(tid)):
        BS.transition("past_due", "test"); since = BS.state()["since"]
    B.admin_action(tid, "extend_grace", "admin1", "card on its way", days=5)
    with tenancy.use(tenancy.get(tid)):
        assert BS.state()["since"] == pytest.approx(since + 5 * DAY) and not credits._wallet()["frozen"]
    r = B.admin_action(tid, "welcome_override", "admin1", "verified on a call")
    assert r["credits"] == 2000
    with pytest.raises(B.PolicyRefused): B.admin_action(tid, "welcome_override", "admin1", "again")
    B.admin_action(tid, "change_plan", "admin1", "moving to starter", plan="starter")
    with tenancy.use(tenancy.get(tid)): assert credits._wallet()["plan"] == "starter"
    with db.use(db.DB):
        acts = {r["action"] for r in db.q("SELECT action FROM audit WHERE target=? AND action LIKE 'billing_admin_%'", (tid,))}
    assert acts == {"billing_admin_unfreeze", "billing_admin_extend_grace", "billing_admin_welcome_override", "billing_admin_change_plan"}
