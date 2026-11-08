"""The refund executor against a fake Stripe that honours idempotency keys and keeps its own money totals, so "no double refund" is measured at the provider.
CONTROLLED: no network, no Stripe account, no money. It says nothing about a real Stripe account."""
import re, time, urllib.parse
import pytest, requests
from operator_ai import tenancy, connections, db, exec_hub as hub, refund_executor as RX, refund_triage as RT
from tests.exec_fakes import tenant, OWNER, COACH, Resp

SCOPE = "customer_event"
TERMS = {"policy": "full", "window_days": 14, "source": "contract:demo", "agreed_at": 0}
KEY = {"secret_key": "rk_test_DEMO"}


class FakeStripe:
    def __init__(self):
        self.charges, self.refunds, self.keys, self.posts = {}, [], {}, []
        self.on_post, self.on_get = None, None
    def charge(self, cid="ch_DEMO1", amount=49700, **k):
        self.charges[cid] = {"id": cid, "object": "charge", "status": "succeeded", "amount": amount, "amount_refunded": 0, "currency": "gbp", "disputed": False, "refunded": False, "livemode": False, **k}
    def moved(self, cid="ch_DEMO1"): return self.charges[cid]["amount_refunded"]
    def __call__(self, method, url, headers=None, json=None, data=None, params=None, auth=None, timeout=None):
        assert url.startswith("https://api.stripe.com/v1/"), url
        path = url.split("/v1")[1]
        if method == "GET":
            if self.on_get: self.on_get(path)
            if path == "/refunds": return Resp(200, {"data": [r for r in self.refunds if r["charge"] == params["charge"]]})
            m = re.fullmatch(r"/refunds/(\w+)", path)
            if m: return Resp(200, next(r for r in self.refunds if r["id"] == m.group(1)))
            m = re.fullmatch(r"/charges/(\w+)", path)
            if m: return Resp(200, self.charges[m.group(1)]) if m.group(1) in self.charges else Resp(404, {"error": {"message": "No such charge"}})
        if method == "POST" and path == "/refunds":
            self.posts.append({"data": data, "key": (headers or {}).get("Idempotency-Key")})
            if self.on_post == "before": raise requests.Timeout("slow")
            k = headers["Idempotency-Key"]
            if k not in self.keys:
                if self.on_post == "decline": return Resp(402, {"error": {"message": "Refund declined by the bank"}})
                ch = self.charges[data["charge"]]
                r = {"id": f"re_DEMO{len(self.refunds) + 1}", "object": "refund", "status": getattr(self, "next_status", "succeeded"), "amount": data["amount"], "currency": ch["currency"], "charge": ch["id"],
                     "metadata": {"case_id": data["metadata[case_id]"], "refund_key": data["metadata[refund_key]"]}}
                self.refunds.append(r); self.keys[k] = r; ch["amount_refunded"] += data["amount"]; ch["refunded"] = ch["amount_refunded"] >= ch["amount"]
            if self.on_post == "after": raise requests.Timeout("slow")
            return Resp(200, self.keys[k])
        return Resp(404, {"error": {"message": "no fake route"}})


@pytest.fixture
def stripe(monkeypatch):
    s = FakeStripe(); s.charge()
    monkeypatch.setattr(requests, "request", s); monkeypatch.setattr(hub, "SYNC", True); monkeypatch.setattr(hub, "SLEEP", lambda x: None)
    return s


def _case(amount=None, charge="ch_DEMO1", charged=49700, terms=TERMS):
    RT.bind_charge(SCOPE, charge, "cust-demo", charged, "gbp", contract_ref="contract:demo", product_ref="demo-programme", paid_at=time.time() - 3 * 86400)
    c = RT.request(OWNER, SCOPE, "cust-demo", charge_ref=charge, reason="Please refund, this was not for me")
    RT.set_entitlement(SCOPE, "cust-demo", "demo-programme")
    RT.assess(c["id"], OWNER, SCOPE, terms)
    RT.propose(c["id"], COACH, SCOPE, amount_minor=amount)
    RT.approve(c["id"], OWNER, SCOPE, confirm=True)
    return c["id"]


def _live(): return tenant("stripe_pay", KEY, live=True, practice=False)


def _run(cid):
    out = RX.start(cid, OWNER, SCOPE)
    assert out["action"]["status"] == "awaiting"
    hub.decide(out["action"]["id"], "approved", OWNER)
    return RX.settle(cid, OWNER, SCOPE)


def test_nothing_reaches_stripe_before_the_card_is_approved_and_then_it_settles_from_the_native_receipt(stripe):
    with tenancy.use(_live()):
        cid = _case()
        out = RX.start(cid, OWNER, SCOPE)
        assert out["state"] == "authorized" and out["action"]["status"] == "awaiting" and stripe.posts == [] and stripe.moved() == 0
        assert RX.settle(cid, OWNER, SCOPE)["state"] == "authorized"
        hub.decide(out["action"]["id"], "approved", OWNER)
        assert len(stripe.posts) == 1 and stripe.moved() == 49700
        s = RX.settle(cid, OWNER, SCOPE)
        assert s["state"] == "reconciled" and s["reconciliation"]["result"] == "full_refund_settled" and s["provider_mode"] == "test"
        rec = s["case"]["receipt"]
        assert rec["source"] == "executor_stripe_test_mode" and rec["refunds"][0]["id"] == "re_DEMO1"     # a test-mode key is labelled, not passed off as real money
        assert [r["provider_refund_id"] for r in RT.ledger("ch_DEMO1")] == ["re_DEMO1"]
        assert RX.settle(cid, OWNER, SCOPE)["state"] == "reconciled" and len(RT.ledger("ch_DEMO1")) == 1   # settling again posts nothing


def test_the_refund_carries_the_cases_stable_key_and_metadata(stripe):
    with tenancy.use(_live()):
        cid = _case(); _run(cid)
        p = stripe.posts[0]; want = RT.get_case(cid, OWNER, SCOPE)["executor"]["request"]["idempotency_key"]
        assert p["key"] == want and p["data"] == {"charge": "ch_DEMO1", "amount": 49700, "metadata[case_id]": cid, "metadata[refund_key]": want}


def test_a_live_mode_charge_is_labelled_as_executor_receipt(stripe):
    stripe.charges["ch_DEMO1"]["livemode"] = True
    with tenancy.use(_live()):
        s = _run(_case())
        assert s["provider_mode"] == "live" and s["case"]["receipt"]["source"] == "executor"


def test_asking_twice_is_one_card_and_one_refund(stripe):
    with tenancy.use(_live()):
        cid = _case()
        a, b = RX.start(cid, OWNER, SCOPE), RX.start(cid, OWNER, SCOPE)
        assert b["action"]["id"] == a["action"]["id"] and b["action"].get("duplicate") is True
        hub.decide(a["action"]["id"], "approved", OWNER); hub.decide(a["action"]["id"], "approved", OWNER)
        assert len(stripe.posts) == 1 and stripe.moved() == 49700


def test_a_new_action_after_the_dedupe_window_returns_the_held_refund_and_posts_nothing(stripe):
    with tenancy.use(_live()):
        cid = _case()
        a = RX.start(cid, OWNER, SCOPE); hub.decide(a["action"]["id"], "approved", OWNER)
        db.x("UPDATE ex_actions SET created=? WHERE id=?", (time.time() - hub.IDEM_WINDOW - 5, a["action"]["id"]))
        b = RX.start(cid, OWNER, SCOPE); assert b["action"]["id"] != a["action"]["id"]
        hub.decide(b["action"]["id"], "approved", OWNER)
        assert len(stripe.posts) == 1 and stripe.moved() == 49700 and hub.public(b["action"]["id"])["result"]["replayed"] is True


def test_timeout_after_the_write_holds_then_finds_the_refund_without_resending(stripe):
    stripe.on_post = "after"
    with tenancy.use(_live()):
        cid = _case()
        a = RX.start(cid, OWNER, SCOPE); hub.decide(a["action"]["id"], "approved", OWNER)
        assert hub.public(a["action"]["id"])["status"] == "unknown" and len(stripe.posts) == 1
        stripe.on_post = None
        s = RX.settle(cid, OWNER, SCOPE)
        assert s["state"] == "reconciled" and len(stripe.posts) == 1 and stripe.moved() == 49700
        assert s["case"]["receipt"]["refunds"][0]["id"] == "re_DEMO1"


def test_timeout_before_the_write_can_be_presented_again_with_the_same_key_on_a_new_card(stripe):
    stripe.on_post = "before"
    with tenancy.use(_live()):
        cid = _case()
        a = RX.start(cid, OWNER, SCOPE); hub.decide(a["action"]["id"], "approved", OWNER)
        stripe.on_post = None
        s = RX.settle(cid, OWNER, SCOPE)
        assert s["state"] == "authorized" and s["retryable"] is True and stripe.moved() == 0 and len(stripe.posts) == 1      # readback didn't re-send
        b = RX.start(cid, OWNER, SCOPE)
        assert b["action"]["id"] != a["action"]["id"] and b["action"]["status"] == "awaiting" and len(stripe.posts) == 1     # a person taps again
        hub.decide(b["action"]["id"], "approved", OWNER)
        assert stripe.posts[0]["key"] == stripe.posts[1]["key"] and stripe.moved() == 49700
        assert RX.settle(cid, OWNER, SCOPE)["state"] == "reconciled"


def test_readback_failure_keeps_the_hold_and_sends_nothing(stripe):
    stripe.on_post = "before"
    with tenancy.use(_live()):
        cid = _case()
        a = RX.start(cid, OWNER, SCOPE); hub.decide(a["action"]["id"], "approved", OWNER)
        def down(path): raise requests.ConnectionError("down")
        stripe.on_get = down; stripe.on_post = None
        s = RX.settle(cid, OWNER, SCOPE)
        assert s["state"] == "ambiguous_timeout" and hub.public(a["action"]["id"])["status"] == "unknown" and len(stripe.posts) == 1


def test_a_partial_refund_keeps_access_and_says_partial(stripe):
    with tenancy.use(_live()):
        s = _run(_case(terms={"policy": "prorata", "term_days": 30, "source": "contract:monthly", "agreed_at": 0}))
        amt = s["case"]["approval"]["amount_minor"]
        assert 0 < amt < 49700 and stripe.moved() == amt and s["reconciliation"]["refunded_total_minor"] == amt
        assert s["reconciliation"]["result"] == "partial_refund_settled" and s["reconciliation"]["entitlement"]["status"] == "active"


def test_more_than_is_left_on_the_charge_is_not_attempted(stripe):
    stripe.charges["ch_DEMO1"]["amount_refunded"] = 49000
    with tenancy.use(_live()):
        s = _run(_case())
        assert s["state"] == "needs_human" and stripe.posts == [] and "left to refund" in s["note"] and not s["case"].get("receipt")


def test_an_already_refunded_charge_is_not_refunded_again(stripe):
    stripe.charges["ch_DEMO1"].update(amount_refunded=49700, refunded=True)
    with tenancy.use(_live()):
        s = _run(_case())
        assert s["state"] == "needs_human" and stripe.posts == [] and stripe.moved() == 49700


def test_a_disputed_charge_is_not_refunded_and_holds_access(stripe):
    stripe.charges["ch_DEMO1"]["disputed"] = True
    with tenancy.use(_live()):
        s = _run(_case())
        assert s["state"] == "disputed" and stripe.posts == [] and not RT.ledger("ch_DEMO1")
        assert RT.entitlement(SCOPE, "cust-demo", "demo-programme")["status"] == "hold"


def test_a_provider_refusal_goes_back_to_a_person_and_a_new_approval_gets_a_new_key(stripe):
    stripe.on_post = "decline"
    with tenancy.use(_live()):
        cid = _case()
        s = _run(cid)
        assert s["state"] == "needs_human" and stripe.moved() == 0 and "declined" in s["note"]
        stripe.on_post = None
        RT.propose(cid, COACH, SCOPE); RT.approve(cid, OWNER, SCOPE, confirm=True)
        s2 = _run(cid)
        assert s2["state"] == "reconciled" and stripe.posts[0]["key"] != stripe.posts[1]["key"] and stripe.moved() == 49700


def test_a_pending_refund_is_not_settled_until_stripe_says_so(stripe):
    stripe.next_status = "pending"
    with tenancy.use(_live()):
        cid = _case()
        s = _run(cid)
        assert s["state"] == "authorized" and "still pending" in s["note"] and not RT.ledger("ch_DEMO1")
        stripe.refunds[0]["status"] = "succeeded"
        assert RX.settle(cid, OWNER, SCOPE)["state"] == "reconciled" and len(stripe.posts) == 1


def test_a_refund_stripe_reports_failed_is_no_receipt(stripe):
    stripe.next_status = "failed"
    with tenancy.use(_live()):
        s = _run(_case())
        assert s["state"] == "needs_human" and not RT.ledger("ch_DEMO1")


def test_an_amount_stripe_changed_is_no_receipt(stripe):
    with tenancy.use(_live()):
        cid = _case(); a = RX.start(cid, OWNER, SCOPE); hub.decide(a["action"]["id"], "approved", OWNER)
        res = hub.public(a["action"]["id"])["result"]; res["refund"]["amount"] = 1; res["refund"]["status"] = "succeeded"
        import json; db.x("UPDATE ex_actions SET result=? WHERE id=?", (json.dumps(res), a["action"]["id"]))
        s = RX.settle(cid, OWNER, SCOPE)
        assert s["mismatch"] is True and s["state"] == "authorized" and not RT.ledger("ch_DEMO1")


def test_disconnect_between_preflight_and_write_stops_the_write(stripe):
    with tenancy.use(_live()):
        cid = _case(); a = RX.start(cid, OWNER, SCOPE)
        stripe.on_get = lambda p: connections.clear("stripe_pay", "boss") if p == "/refunds" else None
        hub.decide(a["action"]["id"], "approved", OWNER)
        stripe.on_get = None
        assert stripe.posts == [] and stripe.moved() == 0
        s = RX.settle(cid, OWNER, SCOPE)
        assert s["state"] == "integration_revoked" and not RT.ledger("ch_DEMO1")


def test_a_swapped_account_after_the_card_stops_the_refund(stripe):
    with tenancy.use(_live()):
        cid = _case(); a = RX.start(cid, OWNER, SCOPE)
        connections.save("stripe_pay", {"secret_key": "rk_test_OTHER_ACCOUNT"}, "boss")
        out = hub.decide(a["action"]["id"], "approved", OWNER)
        assert out["status"] in ("failed", "rejected") and stripe.posts == []


def test_not_connected_produces_no_request_and_no_call(stripe):
    with tenancy.use(tenant(practice=False)):
        cid = _case()
        s = RX.start(cid, OWNER, SCOPE)
        assert s["state"] == "integration_revoked" and s["action"] is None and stripe.posts == []


def test_practice_is_a_rehearsal_and_never_a_receipt(stripe):
    with tenancy.use(tenant()):
        cid = _case()
        out = RX.start(cid, OWNER, SCOPE)
        assert out["rehearsal"] is True and out["state"] == "approved"
        hub.decide(out["action"]["id"], "approved", OWNER)
        res = hub.public(out["action"]["id"])["result"]
        assert res["receipt"] == "practice" and res["refund_id"].startswith("practice_") and stripe.posts == []
        s = RX.settle(cid, OWNER, SCOPE)
        assert s["rehearsal"] is True and s["state"] == "approved" and not RT.ledger("ch_DEMO1")
        with pytest.raises(RT.TriageError, match="practice"): RT.record_receipt(cid, OWNER, SCOPE, res["refund"])


@pytest.mark.parametrize("state_fn,why", [(lambda cid: RT.deny(cid, OWNER, SCOPE, "no"), "denied")], ids=["denied"])
def test_a_closed_case_cannot_run(stripe, state_fn, why):
    with tenancy.use(_live()):
        RT.bind_charge(SCOPE, "ch_DEMO1", "cust-demo", 49700, "gbp", contract_ref="contract:demo", product_ref="demo-programme", paid_at=time.time())
        c = RT.request(OWNER, SCOPE, "cust-demo", charge_ref="ch_DEMO1"); RT.assess(c["id"], OWNER, SCOPE, TERMS); state_fn(c["id"])
        with pytest.raises(RT.TransitionError): RX.start(c["id"], OWNER, SCOPE)
        assert stripe.posts == []


def test_unapproved_case_cannot_run(stripe):
    with tenancy.use(_live()):
        RT.bind_charge(SCOPE, "ch_DEMO1", "cust-demo", 49700, "gbp", contract_ref="contract:demo", product_ref="demo-programme", paid_at=time.time())
        c = RT.request(OWNER, SCOPE, "cust-demo", charge_ref="ch_DEMO1"); RT.assess(c["id"], OWNER, SCOPE, TERMS); RT.propose(c["id"], COACH, SCOPE)
        with pytest.raises(RT.TransitionError): RX.start(c["id"], OWNER, SCOPE)
        assert hub.recent("stripe_pay") == [] and stripe.posts == []


def test_only_the_owner_runs_or_settles_and_other_workspaces_cant_see_it(stripe):
    ta, tb = _live(), _live()
    with tenancy.use(ta): cid = _case()
    with tenancy.use(ta):
        with pytest.raises(RT.Forbidden): RX.start(cid, COACH, SCOPE)
        with pytest.raises(RT.Forbidden): RX.settle(cid, COACH, SCOPE)
    with tenancy.use(tb):
        with pytest.raises(RT.NotFound): RX.start(cid, OWNER, SCOPE)
    assert stripe.posts == []


def test_a_charge_that_isnt_a_stripe_charge_id_is_refused_before_any_call(stripe):
    with tenancy.use(_live()):
        cid = _case(charge="legacy-ref-7")
        out = RX.start(cid, OWNER, SCOPE)
        assert out["action"]["status"] == "failed" and stripe.posts == []


def test_the_routes_require_the_owner_and_start_nothing_on_their_own(stripe):
    from operator_ai.api_ops import rf_act
    with tenancy.use(_live()):
        cid = _case()
        r = rf_act(cid, "execute", {"scope": SCOPE}, OWNER)
        assert r["action"]["status"] == "awaiting" and stripe.posts == []
        assert rf_act(cid, "settle", {"scope": SCOPE}, OWNER)["state"] == "authorized"
        with pytest.raises(Exception) as e: rf_act(cid, "execute", {"scope": SCOPE}, COACH)
        assert getattr(e.value, "status_code", None) == 403
