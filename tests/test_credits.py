"""Credits billing (W6): monthly allowance per plan, metered debits at rate x margin, low/out states, 402 + top-up button, Stripe
Checkout adapter in SETUP/TEST mode (no real charges), webhook credited once in the paying workspace only, owner controls, isolation.
All workspaces here are DEMO test workspaces; no network."""
import json, time
import pytest
from operator_ai import tenancy, db, usage, credits, console
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401

@pytest.fixture(autouse=True)
def _billing_v1(monkeypatch):
    """These tests cover the v1 (cost-plus) credits path that production keeps until billing_v2_enabled is set on the box."""
    monkeypatch.setenv("OPERATOR_BILLING_V2", "0")

@pytest.fixture(autouse=True)
def clean_cfg(monkeypatch):
    for k in ("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", "OPERATOR_CREDITS_STRIPE_LIVE"): monkeypatch.delenv(k, raising=False)
    from operator_ai import oauth_connect; monkeypatch.setattr(oauth_connect, "_secret_file", lambda: {})
    monkeypatch.setattr(console, "_real", lambda: False)
    yield
    try: credits._cfg_path().unlink()
    except OSError: pass
    credits._cc["m"] = None

def test_allowance_rates_and_owner_not_charged(app, boss):
    c, tid = owner(app)
    b = c.get("/api/credits").json()
    assert b["charged"] and b["plan"] == "starter" and b["balance"] == 5000 and not b["low"] and "payments" not in b and b["currency"] == "gbp"   # F-004: no TEST/payments mode for members
    assert b["rates"]["media_render"] == 6 and b["rates"]["tokens"] == 0.0003           # $0.04 x 1.5 / $0.01; $0.002/1k tokens x 1.5
    assert boss.get("/api/credits").json()["charged"] is False                         # the platform owner's own workspace is never charged
    with tenancy.use(tid):
        usage.record("media_render", 1, "DEMO render"); usage.record("tokens", 10000); usage.record("api_action", 1)
        b = credits.balance(); assert b["balance"] == 5000 - 6 - 3 and b["topup_left"] == 0
        h = credits.history(); assert [r["kind"] for r in h][:2] == ["debit", "debit"] and h[-1]["kind"] == "grant"

def test_low_out_402_and_topup_setup_mode(app, boss):
    assert boss.post("/api/owner/credits/config", json={"plans": {"tiny": {"label": "Tiny (TEST)", "monthly_credits": 10}}}).status_code == 200
    c, tid = owner(app)
    assert boss.post(f"/api/owner/credits/{tid}/plan", json={"plan": "tiny"}).json()["allowance"] == 10
    with tenancy.use(tid):
        usage.record("media_render", 1); assert not credits.balance()["low"]           # 4 left of 10 (low threshold is 1)
        usage.record("media_render", 1); b = credits.balance(); assert b["out"] and b["low"] and b["message"].startswith(credits.OUT_MSG)   # F-002 / M-1 wording
        assert db.q("SELECT 1 FROM audit WHERE action='credits_low'", one=True)
        with pytest.raises(usage.OutOfCredits): usage.check("media_render")
        with pytest.raises(usage.UsageLimit): usage.check("browser_page")               # existing handlers catch it too
        usage.check("tool_call")                                                         # free kinds keep working
        from operator_ai import llm; assert llm._meter_over()                            # AI chat falls back (labelled), not silent: header below
    assert c.get("/api/credits").headers.get("X-Credits") == "out"
    boss.post("/api/owner/credits/config", json={"rates": {"api_action": {"credits": 1}}})
    r = c.post("/api/credits/topup", json={"pack": "pack_1k"})                          # a change: costs 1 credit -> refused, clearly
    assert r.status_code == 402 and r.json()["code"] == "out_of_credits" and r.json()["topup"]["button"] == "Top up credits"
    boss.post("/api/owner/credits/config", json={"rates": {"api_action": {"credits": 0}}})
    r = c.post("/api/credits/topup", json={"pack": "pack_1k"}).json()
    assert r["mode"] == "setup" and r["checkout_url"] is None and "nothing was charged" in r["message"]
    assert c.post("/api/credits/topup", json={"pack": "nope"}).status_code == 400
    assert c.post(f"/api/credits/orders/{r['order']}/test-complete").status_code == 403   # launch FINAL A-2: a member can't mint credits
    from operator_ai import credits as _cr
    with tenancy.use(tid): d = _cr.simulate_paid(r["order"], "boss")                       # the owner-side test completion
    assert d["credited"] == 1000 and d["balance"] == 1000 and not d["out"]   # the 2nd render was capped at the 4 left: never below zero
    with tenancy.use(tid): assert db.q("SELECT 1 FROM credit_ledger WHERE detail LIKE '%Not charged: balance was empty, 2 credits%'", one=True)
    with tenancy.use(tid): assert _cr.simulate_paid(r["order"], "boss")["duplicate"]   # credited once
    with tenancy.use(tid): assert "TEST, no charge" in db.q("SELECT detail FROM credit_ledger WHERE kind='topup'", one=True)["detail"]

class _R:
    def __init__(self, code, j): self.status_code, self._j, self.content = code, j, b"x"
    def json(self): return self._j

def _hook(ev):
    body = json.dumps(ev).encode(); return console.payment_webhook(body, console.sign(body))

def test_stripe_test_mode_checkout_and_webhook_credited_once_in_payer_only(app, monkeypatch):
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", "sk_test_DEMO_not_real")
    a, ta = owner(app); b, tb = owner(app); sent = []
    with tenancy.use(ta):
        co = credits.checkout("pack_5k", "boss", "http://127.0.0.1:8881",
                              transport=lambda m, u, **kw: sent.append((u, kw)) or _R(200, {"id": "cs_test_1", "url": "https://checkout.stripe.com/c/pay/cs_test_1"}))
    assert co["mode"] == "test" and co["checkout_url"].startswith("https://checkout.stripe.com/")
    u, kw = sent[0]; assert u.endswith("/v1/checkout/sessions") and kw["headers"]["Idempotency-Key"] == co["order"]
    assert kw["data"]["metadata[tenant]"] == ta and kw["data"]["line_items[0][price_data][unit_amount]"] == "6500"
    assert "sk_test_DEMO_not_real" not in json.dumps(co)
    ev = {"id": "evt_cr_1", "type": "checkout.session.completed", "data": {"object": {"id": "cs_test_1", "payment_status": "paid",
          "metadata": {"credit_order": co["order"], "tenant": ta}}}}
    with db.use(db.DB):
        assert _hook(ev)["credited"] == 5000 and _hook({**ev, "id": "evt_cr_2"})["duplicate"]
        forged = {**ev, "id": "evt_cr_3", "data": {"object": {**ev["data"]["object"], "metadata": {"credit_order": co["order"], "tenant": tb}}}}
        assert _hook(forged)["error"] == "KeyError"                                        # another workspace can't claim A's order
    assert a.get("/api/credits").json()["topup_left"] == 5000 and b.get("/api/credits").json()["topup_left"] == 0
    assert b.post(f"/api/credits/orders/{co['order']}/test-complete").status_code in (403, 404)   # B can't complete A's orders (A-2: no member can)
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", "sk_live_DEMO_not_real")       # live key, live sales not switched on
    with tenancy.use(ta):
        r = credits.checkout("pack_1k", "boss", "http://x", transport=lambda *a, **k: pytest.fail("must not call Stripe"))
        assert r["mode"] == "blocked" and r["checkout_url"] is None

def test_cycle_refresh_owner_controls_and_isolation(app, boss):
    c, tid = owner(app); c2, tid2 = owner(app)
    with tenancy.use(tid):
        usage.record("media_render", 10); credits.grant(50, "owner-edge", "TEST goodwill")
        w = credits._wallet(); credits._wallet(w["cycle_end"] + 5)
        b = credits.balance(); assert b["allowance_left"] == 5000 and b["topup_left"] == 50         # allowance refreshed, top-ups roll over
        assert db.q("SELECT 1 FROM credit_ledger WHERE kind='expire'", one=True)
    assert c2.get("/api/credits").json()["balance"] == 5000                                         # other workspace untouched
    assert c.get("/api/owner/credits").status_code in (401, 403) and c.post("/api/owner/credits/config", json={"margin": 0}).status_code in (401, 403)
    assert c.post(f"/api/owner/credits/{tid}/grant", json={"amount": 999}).status_code in (401, 403)
    assert boss.post("/api/owner/credits/config", json={"margin": -1}).status_code == 400
    assert boss.post("/api/owner/credits/config", json={"rates": {"bitcoin": {"credits": 1}}}).status_code == 400
    assert boss.post("/api/owner/credits/config", json={"packs": {"pack_x": {"credits": 10, "price_minor": 1, "currency": "gbp"}}}).status_code == 400
    cfg = boss.post("/api/owner/credits/config", json={"margin": 1.0, "packs": {"pack_2k": {"label": "2,000 credits", "credits": 2000, "price_minor": 2600}}}).json()
    assert cfg["rate_credits"]["media_render"] == 8 and "pack_2k" in cfg["packs"]
    ws = {w["tenant"]: w for w in boss.get("/api/owner/credits").json()["workspaces"]}
    assert ws[tid]["topup_left"] == 50 and ws[tid2]["balance"] == 5000
    assert boss.post("/api/owner/credits/nope/plan", json={"plan": "starter"}).status_code == 404

def test_parallel_actions_cannot_overdraw_and_failed_actions_refund(app, boss):
    import threading
    boss.post("/api/owner/credits/config", json={"plans": {"tiny": {"label": "Tiny (TEST)", "monthly_credits": 10}}})
    c, tid = owner(app); boss.post(f"/api/owner/credits/{tid}/plan", json={"plan": "tiny"})
    t = tenancy.get(tid); ok, refused, go = [], [], threading.Barrier(8)
    def worker():
        with tenancy.use(t):
            go.wait()
            try: usage.record("media_render", 1, "DEMO parallel", enforce=True); ok.append(1)
            except usage.OutOfCredits: refused.append(1)
    th = [threading.Thread(target=worker) for _ in range(8)]; [x.start() for x in th]; [x.join() for x in th]
    assert len(ok) == 1 and len(refused) == 7                                         # 10 credits, 6 each: exactly one fits
    with tenancy.use(t):
        assert credits.balance()["balance"] == 4                                      # never below zero
        with pytest.raises(RuntimeError):
            with usage.hold("browser_page", 1, "DEMO failing action"):              # 0.3 credits reserved ...
                b = credits.balance()   # LB-07 part 2: reserved is shown apart and not taken off the visible balance until it is spent
                assert b["balance"] == 4 and b["reserved"] == 0.3 and b["available"] == 3.7
                raise RuntimeError("provider down")
        assert credits.balance()["balance"] == 4 and credits.balance()["reserved"] == 0   # ... and given back
        with usage.hold("browser_page", 1, "DEMO ok"): pass
        assert credits.balance()["balance"] == 3.7
        h = credits.reserve("browser_page", 1)                                         # crashed mid-action: released after HOLD_TTL
        credits._wallet(time.time() + credits.HOLD_TTL + 5); assert credits.balance()["balance"] == 3.7
        assert db.q("SELECT status FROM credit_holds WHERE id=?", (h,), one=True)["status"] == "released"

def _sub(tid, sid, start, end, price="price_growth_TEST", typ="customer.subscription.created", meta=True, status="active"):
    return {"id": f"evt_{typ}_{sid}_{start}", "type": typ, "data": {"object": {"id": sid, "customer": "cus_" + sid, "status": status,
            "metadata": {"tenant": tid} if meta else {}, "items": {"data": [{"price": {"id": price}, "current_period_start": start, "current_period_end": end}]}}}}

def _inv(sid, start, end, eid):
    return {"id": eid, "type": "invoice.paid", "data": {"object": {"id": "in_" + eid, "customer": "cus_" + sid,
            "parent": {"subscription_details": {"subscription": sid}}, "lines": {"data": [{"period": {"start": start, "end": end}, "price": {"id": "price_growth_TEST"}}]}}}}

def test_cycle_follows_subscription_renewal_and_tier(app, boss):
    assert boss.post("/api/owner/credits/config", json={"plan_prices": {"price_growth_TEST": "growth"}}).status_code == 200
    assert boss.post("/api/owner/credits/config", json={"plan_prices": {"price_x": "nope"}}).status_code == 400
    a, ta = owner(app); b, tb = owner(app); now = time.time(); start, end = int(now - 100), int(now + 30 * 86400)
    with tenancy.use(ta): usage.record("media_render", 10)                                     # 60 used before linking
    with db.use(db.DB):
        r = _hook(_sub(ta, "sub_A", start, end)); assert r["plan"] == "growth" and r["cycle_aligned"]
        bal = a.get("/api/credits").json(); assert bal["cycle_end"] == end and bal["allowance_left"] == 20000 - 60 and bal["subscription"]["linked"]
        assert _hook(_inv("sub_A", start, end, "evt_inv_1"))["renewal"] == "already applied"      # first invoice = this period
        nxt = end + 30 * 86400
        r = _hook(_inv("sub_A", end, nxt, "evt_inv_2")); assert r["renewal"] == "applied" and r["allowance"] == 20000
        assert _hook(_inv("sub_A", end, nxt, "evt_inv_2"))["duplicate"]
        _hook({**_sub(tb, "sub_A", end, nxt, typ="customer.subscription.updated"), "id": "evt_forge"})   # metadata names B ...
    assert b.get("/api/credits").json()["subscription"]["linked"] is False                              # ... but sub_A stays A's
    with tenancy.use(ta):
        w = credits._wallet(); assert w["cycle_start"] == end and w["cycle_end"] == nxt and w["allowance_left"] == 20000
        credits._wallet(nxt + 10)                                                                  # period over, no paid renewal
        w = credits._wallet(nxt + 10); assert w["allowance_left"] == 0
        assert db.q("SELECT 1 FROM credit_ledger WHERE detail LIKE 'period ended without a paid renewal%'", one=True)
    with db.use(db.DB):
        r = _hook(_sub(ta, "sub_A", end, nxt, typ="customer.subscription.deleted", meta=False, status="canceled")); assert r["status"] == "canceled"
    assert a.get("/api/credits").json()["topup_left"] == 0

def test_credit_pack_refund_claws_back(app, monkeypatch):
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", "sk_test_DEMO_not_real")
    a, ta = owner(app); b, tb = owner(app)
    with tenancy.use(ta):
        co = credits.checkout("pack_5k", "boss", "http://127.0.0.1:8881", transport=lambda *x, **k: _R(200, {"id": "cs_rf", "url": "https://checkout.stripe.com/x"}))
    ev = {"id": "evt_rf_paid", "type": "checkout.session.completed", "data": {"object": {"id": "cs_rf", "payment_status": "paid",
          "payment_intent": "pi_rf_TEST", "metadata": {"credit_order": co["order"], "tenant": ta}}}}
    ch = lambda eid, refunded, full: {"id": eid, "type": "charge.refunded", "data": {"object": {"id": "ch_rf", "payment_intent": "pi_rf_TEST",
          "amount": 6500, "amount_refunded": refunded, "refunded": full, "billing_details": {"email": "x@example.invalid"}}}}
    with db.use(db.DB):
        assert _hook(ev)["credited"] == 5000
        r = _hook(ch("evt_rf_1", 3250, False)); assert r["clawed"] == 2500 and r["topup_left"] == 2500
        assert _hook(ch("evt_rf_1", 3250, False))["duplicate"]
        with tenancy.use(ta): usage.record("media_render", 1000)                                    # spends 6000 (all allowance + 1000 top-up)
        r = _hook(ch("evt_rf_2", 6500, True)); assert r["clawed"] == 2500 and r["topup_left"] == -1000 and r["out"]
        assert _hook(ch("evt_rf_3", 6500, True))["duplicate"]                                         # nothing more to take
        other = _hook({**ch("evt_member", 6500, True), "data": {"object": {"payment_intent": "pi_unrelated", "refunded": True, "billing_details": {"email": "nobody@example.invalid"}}}})
        assert "credits_event" not in other                                                           # member refunds still go to console
    with tenancy.use(ta):
        assert db.q("SELECT status FROM credit_orders WHERE id=?", (co["order"],), one=True)["status"] == "refunded"
    assert b.get("/api/credits").json()["balance"] == 5000


def test_yearly_membership_grants_50000_each_month(app):
    """Junior t890s5547: a yearly membership grants 50,000 credits at the start of the term and again each month inside it."""
    c, tid = owner(app)
    start = int(time.time())
    term = start + 365 * 86400
    inv = {"id": "in_mem_y", "customer": "cus_mem_y",
           "parent": {"subscription_details": {"subscription": "sub_mem_y"}},
           "lines": {"data": [{"period": {"start": start, "end": term},
                               "price": {"lookup_key": "opai_membership_y_usd", "metadata": {"plan": "membership"}}}]}}
    with tenancy.use(tid):
        r = credits.renew(inv)
        assert r["annual"] and r["renewal"] == "applied" and r["plan"] == "membership" and r["allowance"] == 50000
        w = credits._wallet()
        assert w["plan"] == "membership" and w["interval"] == "y" and w["term_end"] == term
        assert w["allowance_left"] == 50000 and w["cycle_end"] == r["cycle_end"]
        assert 20 * 86400 < (w["cycle_end"] - w["cycle_start"]) < 40 * 86400   # one month, not the whole year
        assert credits.renew(inv)["renewal"] == "already applied"
        later = w["cycle_end"] + 10
        w2 = credits._wallet(later)
        assert w2["allowance_left"] == 100000 and w2["cycle_start"] == w["cycle_end"]
