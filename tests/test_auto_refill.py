"""Billing v2 B7: opt-in auto-refill with a fake Stripe (no network). Opt-in required, cap enforced, concurrent crossings charge once,
the SCA path queues a draft notice, disabling is immediate, the idempotency key is stable, two declines switch it off."""
import json, threading, uuid
import pytest
from operator_ai import tenancy, db, credits, credit_lots as L, auto_refill as AR

PW = "correct-horse-battery-1"
KEY = "sk_test_" + "FAKEFAKEFAKE0000"


class Resp:
    def __init__(self, code, body): self.status_code, self._b, self.content = code, body, json.dumps(body).encode()
    def json(self): return self._b


class Fake:
    def __init__(self, status="succeeded", code=None):
        self.status, self.code, self.calls, self.lock = status, code, [], threading.Lock()
    def __call__(self, method, url, data=None, timeout=None, headers=None, **kw):
        with self.lock: self.calls.append((url, dict(data or {}), dict(headers or {})))
        assert url.endswith("/payment_intents") and data["off_session"] == "true" and data["confirm"] == "true"
        return Resp(200, {"id": "pi_test_" + uuid.uuid4().hex[:6], "status": self.status,
                          "last_payment_error": {"code": self.code} if self.code else None})


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", KEY); monkeypatch.delenv("OPERATOR_CREDITS_STRIPE_LIVE", raising=False)
    monkeypatch.setattr(AR, "maybe_schedule", lambda b, a: None)       # tests call run() directly
    with db.use(db.DB): db.init()
    t = f"ar{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Refill Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        credits._wallet(); db.x("UPDATE credit_wallet SET sub_customer='cus_test_ar' WHERE id=1")
        yield t


def _on(cap=2, threshold=1000):
    return AR.enable("pack_1k", threshold, cap, AR.consent_text("pack_1k", threshold, cap), "203.0.113.9", "pm_test_card", "boss")


def _drain():
    a = credits._wallet()["allowance_left"]
    if a > 0:
        with L.txn() as c: L.consume(c, a, "drain-" + uuid.uuid4().hex[:6])


def test_opt_in_is_required(ws):
    f = Fake(); _drain()
    assert AR.run(transport=f)["skipped"] == "off" and not f.calls
    with pytest.raises(PermissionError): AR.enable("pack_1k", 1000, 2, "Top up automatically, sure", "ip", "pm", "boss")
    a = _on(); assert a["enabled"] and len(a["consent_text_hash"]) == 64 and a["consent_ip"] == "203.0.113.9"


def test_charges_once_grants_a_lot_and_the_cap_is_enforced(ws):
    f = Fake(); _on(cap=2); _drain()
    r1 = AR.run(transport=f); assert r1["charged"] and credits._wallet()["topup_left"] == 1000
    _drain_topup = credits._wallet()["topup_left"]
    with L.txn() as c: L.consume(c, _drain_topup, "drain-topup")
    r2 = AR.run(transport=f); assert r2["charged"]
    left = credits_left()
    with L.txn() as c: L.consume(c, left, "drain-again")
    assert AR.run(transport=f)["skipped"] == "monthly cap reached" and len(f.calls) == 2
    assert L.verify_ledger()["ok"]


def credits_left():
    w = db.q("SELECT allowance_left, topup_left FROM credit_wallet WHERE id=1", one=True)
    return w["allowance_left"] + w["topup_left"]


def test_concurrent_crossings_give_one_charge(ws):
    f = Fake(); _on(cap=5); _drain(); out = []
    t = tenancy.get(ws)

    def go():
        with tenancy.use(t): out.append(AR.run(transport=f))
    ths = [threading.Thread(target=go) for _ in range(8)]
    [x.start() for x in ths]; [x.join() for x in ths]
    assert len(f.calls) == 1 and sum(1 for o in out if o.get("charged")) == 1


def test_sca_path_queues_a_draft_notice_and_charges_nothing(ws):
    f = Fake(status="requires_action"); _on(); _drain()
    r = AR.run(transport=f)
    assert r["sca"] and credits._wallet()["topup_left"] == 0
    assert db.q("SELECT 1 FROM audit WHERE action='auto_refill_sca'", one=True)


def test_disable_is_immediate(ws):
    f = Fake(); _on(); _drain(); AR.disable("boss")
    assert AR.run(transport=f)["skipped"] == "off" and not f.calls


def test_idempotency_key_is_stable(ws):
    f = Fake(status="requires_payment_method", code="card_declined"); _on(cap=3); _drain()
    k1 = AR.run(transport=f)["key"]; assert k1.startswith(f"ar:{ws}:") and k1.endswith(":1")
    assert f.calls[0][2]["Idempotency-Key"] == k1
    k2 = AR.run(transport=f)["key"]; assert k2 == k1                     # a declined attempt is retried under the same key
    assert not AR.get()["enabled"]                                        # two declines in a row: switched off


def test_crossing_detection(ws):
    _on(threshold=1000)
    assert AR.crossed(1200, 900) and not AR.crossed(900, 800) and not AR.crossed(2000, 1500)
