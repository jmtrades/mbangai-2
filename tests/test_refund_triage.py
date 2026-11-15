"""Package 56: billing/refund triage state machine (operator_ai/refund_triage.py) + typed/business-hours SLA (operator_ai/support.py).
Offline and CONTROLLED: two sqlite files stand in for two workspaces (tenancy.current() is unbound here so tenant_key() is 'owner' in
both; the file split proves row isolation, and a monkeypatched tenant_key proves the key check). No provider, no send, no executor call."""
import datetime as dt, json, os, re, time
import pytest
from zoneinfo import ZoneInfo
from operator_ai import db, refund_triage as RT, support as S

OWNER = {"username": "boss", "role": "owner"}
COACH = {"username": "coach-a", "role": "coach"}
CLOSER = {"username": "closer-z", "role": "closer"}
MEMBER = {"username": "member-1", "role": "student"}
OTHER = {"username": "member-2", "role": "student"}
TERMS_FULL = {"policy": "full", "window_days": 14, "source": "contract:challenge-2026-01", "agreed_at": 0}
TERMS_NONE = {"policy": "none", "source": "contract:no-refund", "agreed_at": 0}
TERMS_PRORATA = {"policy": "prorata", "term_days": 30, "source": "contract:monthly", "agreed_at": 0}

@pytest.fixture
def ws(tmp_path):
    """Two workspace databases. Yields (bind_a, bind_b) context-manager factories."""
    a, b = tmp_path / "a.db", tmp_path / "b.db"
    for p in (a, b):
        with db.use(p): db.init()
    return (lambda: db.use(a)), (lambda: db.use(b))

def _charge(scope="customer_event", cust="cust-77", ref="ch_1", amt=49700, paid_days_ago=3, product="challenge-vip"):
    return RT.bind_charge(scope, ref, cust, amt, "gbp", contract_ref="contract:challenge-2026-01", product_ref=product, paid_at=time.time() - paid_days_ago * 86400)

def _to_receipt(cid, user=OWNER, scope="customer_event", amount=None):
    """Walk a case assessed under full terms to a native receipt, the long way (propose -> approve -> handoff -> receipt)."""
    c = RT.propose(cid, COACH, scope, amount_minor=amount)
    c = RT.approve(cid, OWNER, scope, confirm=True)
    r = RT.handoff(cid, OWNER, scope)
    assert r["request"]["executed_here"] is False and r["request"]["interface"] == RT.EXECUTOR_INTERFACE
    return r["request"]

# ---------------------------------------------------------------- isolation and roles
def test_cross_tenant_and_cross_scope_cannot_read_ticket_or_charge(ws, monkeypatch):
    A, B = ws
    with A():
        _charge(); _charge(scope="platform_member", cust="member-1", ref="ch_pm", product="programme")
        case = RT.request(OWNER, "customer_event", "cust-77", charge_ref="ch_1", reason="Please refund, the course was not for me")
        pm = RT.request(MEMBER, "platform_member", "member-1", charge_ref="ch_pm")
        with pytest.raises(RT.NotFound): RT.get_case(case["id"], OWNER, "platform_member")      # same tenant, other scope: invisible even to the owner
        with pytest.raises(RT.NotFound): RT.read_charge("platform_member", "ch_1", OWNER)
        with pytest.raises(RT.Forbidden): RT.get_case(pm["id"], OTHER, "platform_member")      # another member of the same workspace
        with pytest.raises(RT.Forbidden): RT.read_charge("platform_member", "ch_pm", OTHER)
        assert RT.get_case(pm["id"], MEMBER, "platform_member")["id"] == pm["id"]
        assert [c["id"] for c in RT.list_cases(MEMBER, "platform_member")] == [pm["id"]]
        assert RT.list_cases(MEMBER, "customer_event") == []
    with B():                                                                                     # another workspace file: nothing there
        with pytest.raises(RT.NotFound): RT.get_case(case["id"], OWNER, "customer_event")
        with pytest.raises(RT.NotFound): RT.read_charge("customer_event", "ch_1", OWNER)
        assert RT.list_cases(OWNER, "customer_event") == []
    with A():                                                                                     # same file, a different bound tenant key: still invisible
        monkeypatch.setattr(RT, "tenant_key", lambda: "someone-else")
        with pytest.raises(RT.NotFound): RT.get_case(case["id"], OWNER, "customer_event")
        with pytest.raises(RT.NotFound): RT.request(OWNER, "customer_event", "cust-77", charge_ref="ch_1")

def test_unauthorized_roles_are_rejected_per_policy(ws):
    A, _ = ws
    with A():
        _charge()
        with pytest.raises(RT.Forbidden): RT.request(MEMBER, "customer_event", "cust-77", charge_ref="ch_1")     # members don't open event-customer cases
        with pytest.raises(RT.Forbidden): RT.request(MEMBER, "platform_member", "member-2")                        # nor cases for other members
        case = RT.request(CLOSER, "customer_event", "cust-77", charge_ref="ch_1")                                  # the support team may open one
        with pytest.raises(RT.Forbidden): RT.assess(case["id"], CLOSER, "customer_event", TERMS_FULL)             # but not assess
        RT.assess(case["id"], COACH, "customer_event", TERMS_FULL)
        RT.propose(case["id"], COACH, "customer_event")
        with pytest.raises(RT.Forbidden): RT.approve(case["id"], COACH, "customer_event", confirm=True)          # coach proposes, never approves
        with pytest.raises(RT.TriageError): RT.approve(case["id"], OWNER, "customer_event")                      # owner without an explicit confirm
        with pytest.raises(RT.TriageError): RT.approve(case["id"], OWNER, "customer_event", confirm=True, amount_minor=1)   # not the proposed amount
        c = RT.approve(case["id"], OWNER, "customer_event", confirm=True)
        assert c["state"] == "approved" and c["approval"]["amount_minor"] == 49700
        with pytest.raises(RT.Forbidden): RT.handoff(case["id"], COACH, "customer_event")

# ---------------------------------------------------------------- SLA honesty
def test_business_hours_urgency_and_staffing_give_an_honest_sla():
    hrs = S.Hours("Europe/London", days=(0, 1, 2, 3, 4), open_h=9, close_h=17, roster={"billing": "junior"})
    L = ZoneInfo("Europe/London")
    mon_10 = dt.datetime(2026, 3, 30, 10, 0, tzinfo=L).timestamp()        # a staffed Monday (BST)
    fri_1630 = dt.datetime(2026, 4, 3, 16, 30, tzinfo=L).timestamp()      # 30 staffed minutes left in the week
    sat_12 = dt.datetime(2026, 4, 4, 12, 0, tzinfo=L).timestamp()
    s = S.sla_for("billing", "normal", mon_10, hrs, mon_10)
    assert s["state"] == "committed" and s["target_minutes"] == 60 and s["assigned_to"] == "junior" and s["due_at"] == mon_10 + 3600
    assert "within 1 hour" in s["says"]
    s = S.sla_for("technical", "normal", fri_1630, hrs, fri_1630)          # 120 min target: 30 on Friday + 90 on Monday morning
    assert s["state"] == "committed" and dt.datetime.fromtimestamp(s["due_at"], L) == dt.datetime(2026, 4, 6, 10, 30, tzinfo=L)
    s = S.sla_for("billing", "normal", sat_12, hrs, sat_12)
    assert s["state"] == "next_business_open" and dt.datetime.fromtimestamp(s["due_at"], L) == dt.datetime(2026, 4, 6, 10, 0, tzinfo=L)
    assert "closed right now" in s["says"] and "Mon 06 Apr 09:00" in s["says"]
    s = S.sla_for("other", "urgent", mon_10, hrs, mon_10); assert s["target_minutes"] == 30 and s["due_at"] == mon_10 + 1800
    s = S.sla_for("other", "emergency", mon_10, hrs, mon_10); assert s["due_at"] == mon_10 and s["escalate_to"] == "owner"
    s = S.sla_for("other", "emergency", sat_12, hrs, sat_12)
    assert s["state"] == "emergency_unstaffed" and "Nobody is on duty" in s["says"] and S.escalation_for(s, sat_12)["level"] == "owner"
    nobody = S.Hours(staffed=False)
    s = S.sla_for("billing", "normal", mon_10, nobody, mon_10)
    assert s["state"] == "unavailable_staffing" and s["due_at"] is None and "won't promise a time" in s["says"]
    assert S.escalation_for(s, mon_10) == {"level": "owner", "why": "nobody on duty"}
    # DST: the Sunday the clocks go forward, Monday 09:00 local is still 09:00 local (zoneinfo), 08:00 UTC not 09:00 UTC
    sun = dt.datetime(2026, 3, 29, 12, 0, tzinfo=L).timestamp()
    nxt = dt.datetime.fromtimestamp(hrs.next_open(sun), L); assert (nxt.hour, nxt.utcoffset().total_seconds()) == (9, 3600)
    # flat default (no hours configured) keeps the old behaviour: committed from the category target
    flat = S.sla_for("billing", "normal", mon_10, None, mon_10); assert flat["state"] == "committed" and flat["due_at"] == mon_10 + 3600
    assert S.escalation_for(flat, mon_10 + 2 * 3600)["why"] == "first response overdue"

# ---------------------------------------------------------------- cancellation first, terms preserved
def test_cancellation_is_honoured_before_any_retention_and_terms_are_preserved(ws):
    A, _ = ws
    with A():
        _charge(paid_days_ago=3); RT.set_entitlement("customer_event", "cust-77", "challenge-vip", "active", renews=True)
        case = RT.request(OWNER, "customer_event", "cust-77", charge_ref="ch_1", wants_cancel=True, reason="I want to cancel and get my money back")
        e = RT.entitlement("customer_event", "cust-77", "challenge-vip")
        assert case["cancel_status"] == "honoured" and e["status"] == "cancelled" and e["renews"] == 0       # before anything else happened
        ev = [x["event"] for x in RT.events(case["id"])]; assert ev.index("cancel_honoured") < len(ev) and "proposed" not in ev
        terms = dict(TERMS_FULL)
        case = RT.assess(case["id"], OWNER, "customer_event", terms)
        assert case["assessment"]["outcome"] == "eligible_full" and case["assessment"]["amount_minor"] == 49700
        terms["policy"] = "none"                                                                              # the caller mutates its dict afterwards
        assert RT.get_case(case["id"], OWNER, "customer_event")["terms"]["policy"] == "full"                 # the agreed terms stayed frozen on the case
        opts = RT.retention_options(case["id"], OWNER, "customer_event")
        assert opts and all("refund rights" in o["note"] and "cancellation stands" in o["note"] for o in opts)
        with pytest.raises(RT.TriageError) as ei: RT.propose(case["id"], COACH, "customer_event", amount_minor=20000)   # a partial below what terms owe
        assert "can't go below" in str(ei.value)
        with pytest.raises(RT.TriageError): RT.propose(case["id"], COACH, "customer_event", amount_minor=60000)        # or above the charge
        c = RT.propose(case["id"], COACH, "customer_event"); assert c["proposal"]["amount_minor"] == 49700 and c["proposal"]["requires_approval"] is True
        # hardship: no offers, routed to a person, flagged no-pressure, urgency raised
        _charge(ref="ch_h", cust="cust-h", paid_days_ago=40)
        h = RT.request(OWNER, "customer_event", "cust-h", charge_ref="ch_h", hardship=True, wants_cancel=True, reason="Lost my job and my dad is in hospital after a stroke")
        assert h["severity"] == "urgent" and h["cancel_status"] == "honoured"
        assert RT.retention_options(h["id"], OWNER, "customer_event") == []
        h = RT.assess(h["id"], OWNER, "customer_event", TERMS_FULL)
        assert h["state"] == "needs_human" and h["assessment"]["no_pressure"] is True and "no pressure" in " ".join(h["assessment"]["basis"])
        # the customer who said "no offers" gets none even when eligible and not in hardship
        _charge(ref="ch_n", cust="cust-n"); n = RT.request(OWNER, "customer_event", "cust-n", charge_ref="ch_n", no_offers=True)
        assert RT.retention_options(n["id"], OWNER, "customer_event") == []

def test_unknown_terms_and_no_refund_terms(ws):
    A, _ = ws
    with A():
        _charge()
        c = RT.request(OWNER, "customer_event", "cust-77", charge_ref="ch_1")
        c = RT.assess(c["id"], OWNER, "customer_event", None)
        assert c["state"] == "needs_terms" and c["assessment"]["outcome"] == "needs_terms"
        with pytest.raises(RT.TriageError): RT.propose(c["id"], OWNER, "customer_event")                   # nothing is proposed on a guess
        c = RT.assess(c["id"], OWNER, "customer_event", {"policy": "full"})                                 # no source: still incomplete
        assert c["state"] == "needs_terms"
        c = RT.assess(c["id"], OWNER, "customer_event", TERMS_NONE)
        assert c["assessment"]["outcome"] == "not_eligible_under_terms" and c["assessment"]["amount_minor"] == 0
        with pytest.raises(RT.TriageError): RT.propose(c["id"], OWNER, "customer_event")                   # no refund to propose; deny or escalate
        c = RT.deny(c["id"], OWNER, "customer_event", "Outside the agreed terms; cancellation stands"); assert c["state"] == "denied"
        _charge(ref="ch_p", cust="cust-p", paid_days_ago=10)
        p = RT.assess(RT.request(OWNER, "customer_event", "cust-p", charge_ref="ch_p")["id"], OWNER, "customer_event", TERMS_PRORATA)
        assert p["assessment"]["outcome"] == "eligible_partial" and 32000 < p["assessment"]["amount_minor"] < 34000   # 20/30 unused

# ---------------------------------------------------------------- reconciliation cases
def test_full_refund_reconciles_once_and_ends_access(ws):
    A, _ = ws
    with A():
        _charge(); RT.set_entitlement("customer_event", "cust-77", "challenge-vip", "active")
        c = RT.request(OWNER, "customer_event", "cust-77", charge_ref="ch_1")
        RT.assess(c["id"], OWNER, "customer_event", TERMS_FULL)
        req = _to_receipt(c["id"])
        assert req["idempotency_key"] and req["amount_minor"] == 49700 and req["requires_native_receipt"] is True
        c = RT.record_receipt(c["id"], OWNER, "customer_event", {"object": "refund", "id": "re_1", "status": "succeeded", "amount": 49700, "currency": "gbp", "charge": "ch_1"})
        assert c["state"] == "receipt"
        out = RT.reconcile(c["id"], OWNER, "customer_event")
        assert out["result"] == "full_refund_settled" and out["ledger_posted"] == ["re_1"] and out["entitlement"]["status"] == "ended"
        again = RT.reconcile(c["id"], OWNER, "customer_event")                                              # second pass: nothing posts twice
        assert again["result"] == "already_reconciled" and again["ledger_posted"] == [] and again["ledger_skipped"] == ["re_1"]
        assert len(RT.ledger("ch_1")) == 1 and RT.get_case(c["id"], OWNER, "customer_event")["state"] == "reconciled"
        with pytest.raises(RT.TransitionError): RT.propose(c["id"], OWNER, "customer_event")               # a settled case takes nothing more

def test_partial_refund_keeps_access_and_never_raises_an_entitlement(ws):
    A, _ = ws
    with A():
        _charge(paid_days_ago=10); RT.set_entitlement("customer_event", "cust-77", "challenge-vip", "active")
        c = RT.request(OWNER, "customer_event", "cust-77", charge_ref="ch_1")
        RT.assess(c["id"], OWNER, "customer_event", TERMS_PRORATA)
        amt = RT.get_case(c["id"], OWNER, "customer_event")["assessment"]["amount_minor"]
        _to_receipt(c["id"], amount=amt)
        RT.record_receipt(c["id"], OWNER, "customer_event", {"object": "refund", "id": "re_p", "status": "succeeded", "amount": amt, "charge": "ch_1"})
        out = RT.reconcile(c["id"], OWNER, "customer_event")
        assert out["result"] == "partial_refund_settled" and out["entitlement"]["status"] == "active"
        # an ended entitlement never comes back through reconciliation, whatever is asked
        RT.set_entitlement("customer_event", "cust-77", "challenge-vip", "ended", renews=False)
        assert RT._lower_entitlement("customer_event", "cust-77", "challenge-vip", "active")["status"] == "ended"

def test_already_refunded_readback_blocks_a_second_refund(ws):
    A, _ = ws
    with A():
        _charge(); c = RT.request(OWNER, "customer_event", "cust-77", charge_ref="ch_1")
        RT.assess(c["id"], OWNER, "customer_event", TERMS_FULL)
        rb = {"object": "charge", "id": "ch_1", "status": "succeeded", "refunded": True, "amount_refunded": 49700,
              "refunds": {"data": [{"object": "refund", "id": "re_old", "status": "succeeded", "amount": 49700, "charge": "ch_1"}]}}
        c = RT.record_readback(c["id"], OWNER, "customer_event", rb)
        assert c["state"] == "already_refunded" and c["readback"]["is_executor"] is False
        with pytest.raises(RT.TriageError): RT.propose(c["id"], OWNER, "customer_event")                   # no second proposal
        out = RT.reconcile(c["id"], OWNER, "customer_event")
        assert out["result"] == "full_refund_settled" and out["ledger_posted"] == ["re_old"]
        # a bare refunded:true label with no refund object is recorded, not acted on
        _charge(ref="ch_2", cust="cust-2"); d = RT.request(OWNER, "customer_event", "cust-2", charge_ref="ch_2")
        d = RT.record_readback(d["id"], OWNER, "customer_event", {"object": "charge", "id": "ch_2", "refunded": True})
        assert d["state"] == "already_refunded" and d["readback"]["refund_ids"] == [] and d.get("receipt") is None
        with pytest.raises(RT.TriageError): RT.reconcile(d["id"], OWNER, "customer_event")                 # no settled receipt -> no ledger line
        with pytest.raises(RT.TriageError): RT.record_receipt(d["id"], OWNER, "customer_event", {"status": "refunded"})   # a label is not a receipt
        assert RT.ledger("ch_2") == []

def test_disputed_charge_freezes_execution_and_holds_entitlement(ws):
    A, _ = ws
    with A():
        _charge(); RT.set_entitlement("customer_event", "cust-77", "challenge-vip", "active")
        c = RT.request(OWNER, "customer_event", "cust-77", charge_ref="ch_1")
        RT.assess(c["id"], OWNER, "customer_event", TERMS_FULL); RT.propose(c["id"], COACH, "customer_event"); RT.approve(c["id"], OWNER, "customer_event", confirm=True)
        c = RT.record_readback(c["id"], OWNER, "customer_event", {"object": "charge", "id": "ch_1", "status": "succeeded", "disputed": True})
        assert c["state"] == "disputed"
        with pytest.raises(RT.TransitionError): RT.handoff(c["id"], OWNER, "customer_event")                # no executor request while disputed
        out = RT.reconcile(c["id"], OWNER, "customer_event")
        assert out["result"] == "disputed_hold" and out["entitlement"]["status"] == "hold" and out["ledger_posted"] == [] and RT.ledger("ch_1") == []

def test_ambiguous_timeout_requires_readback_and_never_duplicates(ws):
    A, _ = ws
    with A():
        _charge(); c = RT.request(OWNER, "customer_event", "cust-77", charge_ref="ch_1")
        RT.assess(c["id"], OWNER, "customer_event", TERMS_FULL)
        req1 = _to_receipt(c["id"])
        c = RT.executor_timed_out(c["id"], OWNER, "customer_event"); assert c["state"] == "ambiguous_timeout"
        with pytest.raises(RT.TriageError) as ei: RT.handoff(c["id"], OWNER, "customer_event")              # no blind retry
        assert ei.value.code == "readback_first"
        # (a) provider shows nothing landed: the SAME request is re-presented (same idempotency key), not a second refund
        c = RT.record_readback(c["id"], OWNER, "customer_event", {"object": "charge", "id": "ch_1", "status": "succeeded", "refunded": False, "refunds": {"data": []}})
        assert c["state"] == "authorized"
        with pytest.raises(RT.TransitionError): RT.handoff(c["id"], OWNER, "customer_event")                # already authorized: nothing to hand off again
        c = RT.executor_timed_out(c["id"], OWNER, "customer_event")
        c = RT.record_readback(c["id"], OWNER, "customer_event", {"object": "charge", "id": "ch_1", "refunded": False})
        with pytest.raises(RT.TransitionError): RT.handoff(c["id"], OWNER, "customer_event")
        assert RT.get_case(c["id"], OWNER, "customer_event")["executor"]["request"]["idempotency_key"] == req1["idempotency_key"]
        # (b) provider shows the first attempt DID land: it becomes the receipt, reconciled once
        c = RT.executor_timed_out(c["id"], OWNER, "customer_event")
        c = RT.record_readback(c["id"], OWNER, "customer_event", {"object": "charge", "id": "ch_1", "refunded": True,
                                                                  "refunds": {"data": [{"object": "refund", "id": "re_t", "status": "succeeded", "amount": 49700, "charge": "ch_1"}]}})
        assert c["state"] == "receipt" and c["receipt"]["source"] == "readback"
        out = RT.reconcile(c["id"], OWNER, "customer_event"); assert out["ledger_posted"] == ["re_t"] and out["duplicate_payment"] is False
        RT.record_receipt(c["id"], OWNER, "customer_event", {"object": "refund", "id": "re_t", "status": "succeeded", "amount": 49700, "charge": "ch_1"})   # executor answers late
        assert RT.reconcile(c["id"], OWNER, "customer_event")["result"] == "already_reconciled" and len(RT.ledger("ch_1")) == 1

def test_revoked_integration_produces_no_request_and_leaves_entitlement_alone(ws):
    A, _ = ws
    with A():
        _charge(); RT.set_entitlement("customer_event", "cust-77", "challenge-vip", "active")
        c = RT.request(OWNER, "customer_event", "cust-77", charge_ref="ch_1")
        RT.assess(c["id"], OWNER, "customer_event", TERMS_FULL); RT.propose(c["id"], COACH, "customer_event"); RT.approve(c["id"], OWNER, "customer_event", confirm=True)
        r = RT.handoff(c["id"], OWNER, "customer_event", integration_status="revoked")
        assert r["request"] is None and r["state"] == "integration_revoked" and "No refund was attempted" in r["note"]
        assert RT.entitlement("customer_event", "cust-77", "challenge-vip")["status"] == "active" and RT.ledger("ch_1") == []
        r = RT.handoff(c["id"], OWNER, "customer_event", integration_status="connected")                     # reconnected: one request, same approval
        assert r["request"]["amount_minor"] == 49700 and RT.get_case(c["id"], OWNER, "customer_event")["state"] == "authorized"

# ---------------------------------------------------------------- outgoing + redaction
def test_pending_reply_is_not_delivery_proof(ws):
    A, _ = ws
    with A():
        _charge(); c = RT.request(OWNER, "customer_event", "cust-77", charge_ref="ch_1")
        item = RT.queue_reply(c["id"], COACH, "customer_event", "Hi, your cancellation is done and the refund is being reviewed under your agreed terms.")
        assert item["status"] in ("pending", "blocked_guardrail") and item["delivered"] is False and item["delivery_proof"] is None
        row = db.q("SELECT * FROM queue WHERE id=?", (item["queue_id"],), one=True)
        assert row["status"] in db.OPEN and row["channel"] == "in_app" and json.loads(row["meta"])["case_id"] == c["id"]
        assert RT.is_delivered(row) is False
        assert RT.is_delivered({**row, "status": "approved"}) is False                                       # approved still isn't delivered
        assert RT.is_delivered({**row, "status": "sent", "delivery_proof": {"id": "msg_1"}}) is True
        with pytest.raises(RT.Forbidden): RT.queue_reply(c["id"], CLOSER, "customer_event", "hello")

def test_logs_and_artifacts_are_redacted():
    raw = ("Card 4242 4242 4242 4242 exp 12/27 cvv 123, key sk_live_ABCDEFGHIJKLMNOP, Bearer eyJhbGciOiJIUzI1NiJ9.abc, "
           "IBAN GB29 NWBK 6016 1331 9268 19, call me on +44 7700 900123 or jane.doe@example.com. "
           "I was diagnosed with cancer in March and had surgery. I still want to cancel.")
    s = RT.scrub(raw)
    for bad in ("4242", "sk_live", "eyJhbGci", "GB29", "7700 900123", "jane.doe@", "cancer", "surgery", "diagnosed"): assert bad not in s, (bad, s)
    assert "[medical detail withheld]" in s and "I still want to cancel." in s and "[card]" in s and "[key]" in s
    assert RT.scrub("Refund of £497 please, order 1234") == "Refund of £497 please, order 1234"              # ordinary numbers survive

def test_case_log_and_export_hold_no_secrets_or_medical_detail(ws):
    A, _ = ws
    with A():
        _charge()
        c = RT.request(OWNER, "customer_event", "cust-77", charge_ref="ch_1", hardship=True,
                       reason="My therapist says my depression got worse; card ending 4242 4242 4242 4242, email cust77@example.com")
        RT.log(c["id"], "note", {"text": "token sk_test_ZZZZZZZZZZZZ seen in chat; patient had chemo last week"}, OWNER)
        blob = json.dumps(RT.events(c["id"])) + json.dumps(RT.export(c["id"], OWNER, "customer_event")) + json.dumps(RT.get_case(c["id"], OWNER, "customer_event"))
        # epoch timestamps in the log (e.g. 1794754242.04) can contain 4242 by chance: drop them before looking for card digits
        blob = re.sub(r"\b\d{9,11}\.\d+\b", "<ts>", blob)
        for bad in ("4242", "cust77@", "sk_test_ZZZ", "therapist", "depression", "chemo"): assert bad not in blob, bad
        ex = RT.export(c["id"], OWNER, "customer_event")
        assert ex["customer_ref"].startswith("cust:") and "cust-77" not in json.dumps(ex) and ex["hardship"] is True
