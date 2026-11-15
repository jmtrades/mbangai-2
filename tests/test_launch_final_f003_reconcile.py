"""F-003 (CLAUDE_LAUNCH_FINAL): a paid Stripe TEST checkout credits the member exactly once, whether the webhook arrives, never
arrives, or arrives after the member is back on Credits (return-reconcile) or after the sweep. Unpaid or mismatched sessions credit
nothing. CONTROLLED: a fake Stripe transport (no network, no real key), DEMO test workspaces."""
import time
import pytest
from operator_ai import credits, db, tenancy, ops_worker
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401


class FakeStripe:
    """Answers GET /v1/checkout/sessions/<id> with the session we set; counts calls."""
    def __init__(self): self.sessions, self.calls = {}, []
    def __call__(self, method, url, data=None, timeout=None, headers=None):
        self.calls.append((method, url)); sid = url.rsplit("/", 1)[-1]
        s = self.sessions.get(sid)
        class R:
            status_code = 200 if s else 404
            content = b"x"
            def json(self_inner): return s or {"error": {"message": "No such checkout.session"}}
        return R()


@pytest.fixture
def ws(app, boss, monkeypatch):
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", "sk_test_FAKE_NOT_A_KEY")
    monkeypatch.delenv("OPERATOR_CREDITS_STRIPE_LIVE", raising=False)
    c, tid = owner(app)
    fake = FakeStripe()
    real = credits._stripe
    monkeypatch.setattr(credits, "_stripe", lambda m, p, data=None, transport=None, idem=None: real(m, p, data, transport or fake, idem))
    return c, tid, fake


def _order(tid, fake, paid=True, oid=None, sid=None, age=60, ref=None):
    oid = oid or "co_" + str(time.time_ns())[-12:]; sid = sid or "cs_test_" + oid[3:]
    with tenancy.use(tid):
        credits._init()
        db.x("INSERT INTO credit_orders(id,pack,credits,price_minor,currency,mode,status,session_id,username,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
             (oid, "pack_1k", 1000, 1500, "gbp", "test", "open", sid, "TEST DELETE ME", time.time() - age))
    fake.sessions[sid] = {"id": sid, "payment_status": "paid" if paid else "unpaid", "status": "complete" if paid else "open",
                          "client_reference_id": ref or oid, "metadata": {"credit_order": ref or oid, "tenant": tid}, "payment_intent": "pi_" + oid[3:]}
    return oid, sid


def _bal(tid):
    with tenancy.use(tid): return credits.balance()["balance"]


def test_return_reconcile_credits_once_without_any_webhook(ws):
    c, tid, fake = ws
    b0 = _bal(tid); oid, _ = _order(tid, fake)
    r = c.post(f"/api/credits/orders/{oid}/reconcile").json()
    assert r["status"] == "paid" and r["message"] == "Payment received: 1,000 credits added." and _bal(tid) == b0 + 1000
    for _ in range(3):   # the page polls again, a second tab, a refresh: never a second credit
        assert c.post(f"/api/credits/orders/{oid}/reconcile").json()["status"] == "paid"
    assert _bal(tid) == b0 + 1000


def test_webhook_after_reconcile_does_not_double_credit(ws):
    c, tid, fake = ws
    b0 = _bal(tid); oid, sid = _order(tid, fake)
    c.post(f"/api/credits/orders/{oid}/reconcile")
    ev = {"id": "evt_" + oid, "type": "checkout.session.completed",
          "data": {"object": {"id": sid, "payment_status": "paid", "client_reference_id": oid, "metadata": {"credit_order": oid, "tenant": tid}}}}
    for i in range(3): credits.on_stripe_event({**ev, "id": f"evt_{oid}_{i}"})   # replayed, even with fresh event ids
    assert _bal(tid) == b0 + 1000


def test_unpaid_session_credits_nothing_and_says_pending(ws):
    c, tid, fake = ws
    b0 = _bal(tid); oid, _ = _order(tid, fake, paid=False)
    r = c.post(f"/api/credits/orders/{oid}/reconcile").json()
    assert r["status"] == "pending" and "confirming your payment" in r["message"] and _bal(tid) == b0


def test_session_for_another_order_is_refused(ws):
    c, tid, fake = ws
    b0 = _bal(tid); oid, _ = _order(tid, fake, ref="co_someoneelse")
    assert c.post(f"/api/credits/orders/{oid}/reconcile").json()["status"] == "open" and _bal(tid) == b0


def test_other_workspace_cannot_reconcile_my_order(ws, app):
    c, tid, fake = ws
    oid, _ = _order(tid, fake)
    other, _ = owner(app)
    assert other.post(f"/api/credits/orders/{oid}/reconcile").status_code == 404


def test_sweep_credits_an_open_paid_order(ws):
    c, tid, fake = ws
    b0 = _bal(tid); oid, _ = _order(tid, fake)
    with tenancy.use(tid): out = ops_worker.tick_here()
    assert out["orders_reconciled"] == 1 and _bal(tid) == b0 + 1000
    with tenancy.use(tid): assert ops_worker.tick_here()["orders_reconciled"] == 0


def test_sweep_skips_too_new_and_too_old_orders(ws):
    c, tid, fake = ws
    b0 = _bal(tid)
    _order(tid, fake, age=5)                                   # the member is probably still on Stripe's page
    _order(tid, fake, age=credits.RECONCILE_MAX_AGE + 60)      # too old: the owner looks at it
    with tenancy.use(tid): assert credits.reconcile_open_orders() == 0
    assert _bal(tid) == b0


def test_setup_mode_never_calls_stripe(ws, monkeypatch):
    c, tid, fake = ws
    monkeypatch.delenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY")
    oid, _ = _order(tid, fake)
    with tenancy.use(tid): assert credits.reconcile_open_orders() == 0
    assert not fake.calls
