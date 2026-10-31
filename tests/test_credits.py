"""Credits billing (W6): monthly allowance per plan, metered debits at rate x margin, low/out states, 402 + top-up button, Stripe
Checkout adapter in SETUP/TEST mode (no real charges), webhook credited once in the paying workspace only, owner controls, isolation.
All workspaces here are DEMO test workspaces; no network."""
import json, time
import pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy, db, usage, credits, console
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401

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
    assert b["charged"] and b["plan"] == "starter" and b["balance"] == 5000 and not b["low"] and b["payments"] == "setup"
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
        usage.record("media_render", 1); b = credits.balance(); assert b["out"] and b["low"] and "out of credits" in b["message"]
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
    d = c.post(f"/api/credits/orders/{r['order']}/test-complete").json()
    assert d["credited"] == 1000 and d["balance"] == 998 and not d["out"]
    assert c.post(f"/api/credits/orders/{r['order']}/test-complete").json()["duplicate"]   # credited once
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
        wrong = {**ev, "id": "evt_cr_4", "data": {"object": {**ev["data"]["object"], "id": "cs_other"}}}
    assert a.get("/api/credits").json()["topup_left"] == 5000 and b.get("/api/credits").json()["topup_left"] == 0
    assert b.post(f"/api/credits/orders/{co['order']}/test-complete").status_code == 404   # B can't see A's orders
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
