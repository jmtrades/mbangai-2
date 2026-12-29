"""Billing v2 B11: each billing notice is queued once per trigger, nothing is sent directly (email drafts in the approval queue), and
the guardrail still applies. DEMO client workspaces; no network."""
import json, time, uuid
import pytest
from operator_ai import tenancy, db, credits, credit_lots as L, billing_notices as N, billing_state as BS

PW = "correct-horse-battery-1"
DAY = 86400


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    monkeypatch.delenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", raising=False)
    with db.use(db.DB): db.init()
    t = f"bn{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Notice Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        credits._wallet(); yield t


def _n(cat):
    N._init(); return db.q("SELECT COUNT(*) n FROM billing_notices WHERE category=?", (cat,), one=True)["n"]


def _drafts(): return db.q("SELECT kind, channel, status, meta FROM queue WHERE agent='billing'")


def test_low_balance_25_and_10_then_out_of_credits_once_per_cycle(ws, monkeypatch):
    monkeypatch.setattr(credits, "cost", lambda kind, qty=1: float(qty))
    assert credits._wallet()["allowance_left"] == 30_000                      # Free: marks at 7,500 and 3,000
    credits._v2_debit("t", 22_501); assert _n("low_balance") == 1                 # 30,000 -> 7,499
    credits._v2_debit("t", 5); assert _n("low_balance") == 1                   # still under 7,500: not again
    credits._v2_debit("t", 4_495); assert _n("low_balance") == 2                 # 7,494 -> 2,999 crosses 3,000
    credits._v2_debit("t", 2_999); assert _n("out_of_credits") == 1
    for d in _drafts():
        assert d["kind"] == "email (draft)" and d["channel"] == "email" and d["status"] in ("pending", "blocked_guardrail")
        assert "guardrail" in json.loads(d["meta"])


def test_payment_failed_once_per_retry(ws):
    credits._link(f"cus:cus_test_{ws}", ws)
    ev = lambda a: {"id": "evt_" + uuid.uuid4().hex[:10], "type": "invoice.payment_failed", "created": int(time.time()),
                    "data": {"object": {"id": "in_x" + ws, "customer": f"cus_test_{ws}", "attempt_count": a}}}
    credits.on_stripe_event(ev(1)); credits.on_stripe_event(ev(2)); credits.on_stripe_event(ev(2))
    assert _n("payment_failed") == 2


def test_expiring_credits_and_annual_renewal_reminder(ws):
    now = time.time()
    with L.txn() as c: L.grant(c, "topup", 600, now + 5 * DAY, "exp-test-" + ws, kind="topup")
    N.tick(now); N.tick(now + 60)
    assert _n("credits_expiring") == 1
    db.x("UPDATE credit_wallet SET interval='y', term_end=? WHERE id=1", (now + 10 * DAY,))
    N.tick(now); N.tick(now)
    assert _n("renewal_reminder") == 1


def test_small_expiring_amounts_are_not_noticed(ws):
    with L.txn() as c: L.grant(c, "topup", 100, time.time() + 3 * DAY, "exp-small-" + ws, kind="topup")
    N.tick(); assert _n("credits_expiring") == 0


def test_price_change_needs_30_days_and_cooling_off_once(ws):
    with pytest.raises(ValueError): N.price_change("pb-x", time.time() + 10 * DAY, "Growth goes up.")
    N.price_change("pb-y", time.time() + 31 * DAY, "Growth goes from $297 to $347 a month.")
    N.price_change("pb-y", time.time() + 31 * DAY, "Growth goes from $297 to $347 a month.")
    assert _n("price_change") == 1
    N.cooling_off("sub_1"); N.cooling_off("sub_1"); assert _n("cooling_off") == 1


def test_guardrail_still_applies(ws, monkeypatch):
    from operator_ai import guardrails
    orig = guardrails.check_item
    monkeypatch.setattr(guardrails, "check_item", lambda meta, s, b: {**orig(meta, s, b), "blocked": True})
    N.notice("sca_needed", "o1", "Your card needs a quick check", "Open Billing to confirm.")
    d = db.q("SELECT status FROM queue WHERE agent='billing' ORDER BY id DESC LIMIT 1", one=True)
    assert d["status"] == "blocked_guardrail"


def test_preapproved_category_is_marked_but_still_queued(ws, monkeypatch):
    from operator_ai import settings
    orig = settings.get
    monkeypatch.setattr(settings, "get", lambda k, d=None: ["auto_refill_receipt"] if k == "billing_mail_preapproved" else orig(k, d))
    N.auto_refill_receipt("co_1", "1,000 credits", "$19.00")
    d = db.q("SELECT status, meta FROM queue WHERE agent='billing' ORDER BY id DESC LIMIT 1", one=True)
    assert json.loads(d["meta"])["preapproved_category"] and d["status"] in ("pending", "blocked_guardrail")
    from operator_ai import settings as S
    assert "billing_mail_preapproved" in S.BOX_ONLY


def test_plan_status_changes_queue_one_notice_each(ws):
    BS.transition("past_due", "test"); BS.transition("past_due", "again")
    assert _n("plan_status") == 1
