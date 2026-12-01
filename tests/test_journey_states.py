"""Journey truth (addendum 12): distinct persisted journey states with explicit transitions and evidence, the typed tracking matrix (consent,
site/account binding, dedupe, objective separation) and the page lifecycle. Two tenants, two different businesses, offline, DEMO data."""
import threading
import pytest
from operator_ai import tenancy, journey as J
from tests.exec_fakes import tenant

PAID = {"verified": True, "payment_id": "pi_demo_1", "amount_minor": 120000, "currency": "GBP"}
CONF = {"signal": "webhook_signature", "verified": True, "event_id": "EV1"}

def test_every_state_is_distinct_persisted_and_evidence_gated():
    t = tenant()
    with tenancy.use(t):
        s = "vsl:clinicLead01"
        J.transition(s, "application_received", {"form": "apply"}, business="DEMO Dental Clinic")
        J.transition(s, "qualified", {"score": 80})
        J.transition(s, "availability_offered", {"slots": 2})
        J.transition(s, "appointment_requested", {"window": "Tue pm"})
        # a requested window is not a booking; neither is a thank-you page, a redirect or a self-report
        assert not J.is_booked(s)
        for bad in ({"kind": "thank_you_page"}, {"kind": "redirect"}, {"signal": "self_reported", "verified": True, "event_id": "x"}, {"signal": "webhook_signature", "verified": False, "event_id": "x"}):
            with pytest.raises(J.MissingEvidence): J.transition(s, "booking_confirmed", bad)
        J.transition(s, "booking_confirmed", CONF); assert J.is_booked(s)
        with pytest.raises(J.MissingEvidence): J.transition(s, "attended", {"source": "browser_dwell"})
        J.transition(s, "attended", {"source": "provider_attendance_report"})
        with pytest.raises(J.IllegalTransition): J.transition(s, "paid", PAID)           # nothing was ordered yet
        J.transition(s, "purchased", {"order_id": "ord_1"})
        with pytest.raises(J.MissingEvidence): J.transition(s, "paid", {"kind": "payment_initiated", **PAID})
        with pytest.raises(J.MissingEvidence): J.transition(s, "paid", {**PAID, "amount_minor": "1200.50"})   # minor units only
        J.transition(s, "paid", PAID)
        with pytest.raises(J.MissingEvidence): J.transition(s, "settled", {"verified": True})
        J.transition(s, "settled", {"verified": True, "payout_id": "po_1"})
        J.transition(s, "refunded", {"verified": True, "refund_id": "re_1"})
        with pytest.raises(J.IllegalTransition): J.transition(s, "paid", PAID)           # terminal
        h = [x["to_state"] for x in J.history(s)]
        assert h == ["application_received", "qualified", "availability_offered", "appointment_requested", "booking_confirmed", "attended", "purchased", "paid", "settled", "refunded"]
        assert len(set(J.JOURNEY_STATES)) == len(J.JOURNEY_STATES) == 15 and J.suppress_future_steps(s) == "refunded"

def test_no_show_cancel_local_and_owner_reported_paths_and_tenant_isolation():
    a, b = tenant(), tenant()
    with tenancy.use(a):
        J.transition("chain:1", "qualified", {}); J.transition("chain:1", "recorded_local", {"local_record": "ev-1"})
        assert not J.is_booked("chain:1")
        with pytest.raises(J.IllegalTransition): J.transition("chain:1", "attended", {"source": "host_marked_after_call"})   # nothing anyone agreed to
        J.transition("chain:1", "owner_reported", {"by": "boss"}); assert not J.is_booked("chain:1")
        J.transition("chain:1", "no_show", {"source": "host_marked_after_call"})
        J.transition("chain:1", "booking_confirmed", CONF); J.transition("chain:1", "canceled", {"why": "lead cancelled"})
        assert J.suppress_future_steps("chain:1") == "canceled"
    with tenancy.use(b):
        assert J.state_of("chain:1") is None and J.history("chain:1") == []           # a second workspace (bookkeeping firm) sees nothing

def test_concurrent_transitions_one_winner():
    t = tenant()
    with tenancy.use(t): J.transition("webr:race", "qualified", {})
    res = []
    def go(to, ev):
        with tenancy.use(t): res.append(J.try_transition("webr:race", to, ev, expect="qualified"))
    th = [threading.Thread(target=go, args=("not_qualified", {})), threading.Thread(target=go, args=("canceled", {}))]
    [x.start() for x in th]; [x.join() for x in th]
    assert sorted(r["ok"] for r in res) == [False, True]
    with tenancy.use(t): assert len(J.history("webr:race")) == 2

BIND = dict(site_id="site-clinic", bound_site_id="site-clinic", account_id="act-clinic", bound_account_id="act-clinic")

def test_tracking_matrix_consent_binding_dedupe_and_objectives():
    a, b = tenant(), tenant()
    with tenancy.use(a):
        d = J.tracking_decision("application_received", subject="vsl:1", objective="qualified_call", consent=True, **BIND)
        assert not d["fire"] and "raw application" in d["reason"]                   # raw leads never train the qualified objective
        d = J.tracking_decision("qualified", subject="vsl:1", objective="qualified_call", consent=True, qualification="unknown", **BIND)
        assert not d["fire"] and "held" in d["reason"]
        d = J.tracking_decision("qualified", subject="vsl:1", objective="qualified_call", consent=True, qualification="qualified", **BIND)
        assert d["fire"] and d["event"] == "Lead"
        # refresh / replay / browser + server double-fire / delayed callback with the same id: counted once
        for ch in ("browser", "server"):
            d2 = J.tracking_decision("qualified", subject="vsl:1", objective="qualified_call", consent=True, qualification="qualified", channel=ch, **BIND)
            assert not d2["fire"] and d2["duplicate"]
        for st in ("appointment_requested", "recorded_local", "owner_reported", "purchased", "thank_you_page", "browser_dwell"):
            assert not J.tracking_decision(st, subject="vsl:1", objective="qualified_call", consent=True, qualification="qualified", **BIND)["fire"]
        # a delayed provider confirmation fires Schedule exactly once, later
        assert J.tracking_decision("booking_confirmed", subject="vsl:1", objective="qualified_call", consent=True, qualification="qualified", **BIND)["event"] == "Schedule"
        # objectives never mix: a webinar registration is not a qualified-call event and vice versa
        assert not J.tracking_decision("webinar_registered", subject="webr:9", objective="qualified_call", consent=True, **BIND)["fire"]
        assert J.tracking_decision("webinar_registered", subject="webr:9", objective="registration", consent=True, **BIND)["event"] == "CompleteRegistration"
        assert not J.tracking_decision("booking_confirmed", subject="webr:9", objective="registration", consent=True, qualification="qualified", **BIND)["fire"]
        # revoked / unknown consent, wrong site, wrong ad account
        assert "consent" in J.tracking_decision("paid", subject="vsl:2", objective="purchase", consent="revoked", **BIND)["reason"]
        assert not J.tracking_decision("paid", subject="vsl:2", objective="purchase", consent=None, **BIND)["fire"]
        assert not J.tracking_decision("paid", subject="vsl:2", objective="purchase", consent=True, **{**BIND, "site_id": "site-other"})["fire"]
        assert not J.tracking_decision("paid", subject="vsl:2", objective="purchase", consent=True, **{**BIND, "account_id": "act-other"})["fire"]
        assert J.tracking_decision("paid", subject="vsl:2", objective="purchase", consent=True, **BIND)["event"] == "Purchase"
        assert sorted(x["event"] for x in J.tracked()) == ["CompleteRegistration", "Lead", "Purchase", "Schedule"]
        assert not J.watched({"source": "browser_dwell", "percent": 100}) and J.watched({"source": "player_progress", "percent": 40})
    with tenancy.use(b):
        assert J.tracked() == []
        # ad blocker: the browser pixel never ran; the server-side decision still records once for this (bookkeeping) workspace
        bb = dict(site_id="site-books", bound_site_id="site-books", account_id="act-books", bound_account_id="act-books")
        assert J.tracking_decision("qualified", subject="chain:7", objective="qualified_call", consent=True, qualification="qualified", channel="server", **bb)["fire"]

def test_page_lifecycle_needs_evidence_and_local_links_are_never_public():
    m = {}
    J.page_transition(m, "draft"); J.page_transition(m, "preview")
    assert J.robots_for(m) == "noindex"
    with pytest.raises(J.IllegalTransition): J.page_transition(m, "publicly_reachable", {"url": "https://x.example", "status": 200, "checked_by": "external_readback"})
    with pytest.raises(J.MissingEvidence): J.page_transition(m, "reviewed_package", {})
    J.page_transition(m, "reviewed_package", {"qa_score": 82}); J.page_transition(m, "approved_publication", {"approval_id": "q-1"})
    J.page_transition(m, "submitted_deployment", {"deployment_id": "dep-1"})
    for local in ("http://127.0.0.1:8850/s/abc/watch", "https://localhost/s/abc", "https://192.168.1.4/x", "https://shop.test/x"):
        assert J.is_local_url(local)
        with pytest.raises(J.MissingEvidence): J.page_transition(m, "publicly_reachable", {"url": local, "status": 200, "checked_by": "external_readback"})
    with pytest.raises(J.MissingEvidence): J.page_transition(m, "publicly_reachable", {"url": "https://clinic.example", "status": 200, "checked_by": "generated_link"})
    assert J.robots_for(m) == "noindex"                                               # submitted is not public: still noindex
    J.page_transition(m, "publicly_reachable", {"url": "https://clinic.example/watch", "status": 200, "checked_by": "external_readback"})
    with pytest.raises(J.MissingEvidence): J.page_transition(m, "domain_bound", {"url": "https://clinic.example", "dns_ok": True})
    J.page_transition(m, "domain_bound", {"url": "https://clinic.example", "dns_ok": True, "tls_ok": True}); assert J.robots_for(m) == "all"
    J.page_transition(m, "rolled_back", {"to_version": 1}); assert J.robots_for(m) == "noindex"
    assert [h["to"] for h in m["lifecycle"]["history"]] == ["draft", "preview", "reviewed_package", "approved_publication", "submitted_deployment", "publicly_reachable", "domain_bound", "rolled_back"]

def test_sites_hosted_publish_on_a_local_base_is_marked_local_only():
    from operator_ai import sites
    from tests.exec_fakes import OWNER
    t = tenant()
    with tenancy.use(t):
        s = sites.build("vsl", OWNER, "# DEMO Bookkeeping for cafés\n\nMonthly close in 5 days.", "DEMO Bookkeeping")
        from operator_ai import exec_hub as hub   # audit 596 item 1: a publish is an approval card; only the owner's tap on it publishes
        with pytest.raises(sites.NeedsTap): sites.publish_hosted(s["slug"], OWNER, "http://127.0.0.1:8851")
        a = sites.request_change(s["slug"], OWNER, "publish", {"base": "http://127.0.0.1:8851"})
        assert a["status"] == "awaiting" and not sites._meta(s["slug"]).get("published")
        d = hub.decide(a["id"], "approved", OWNER, wait=True); assert d["status"] == "done", d
        url = d["result"]["url"]
        pub =sites._meta(s["slug"])["published"]
        assert url.startswith("http://127.0.0.1") and pub["local_only"] is True and pub["public_verified"] is False
        st = sites.page_state(s["slug"]); assert st["state"] == "preview" and st["robots"] == "noindex"
        st = sites.advance_page(s["slug"], OWNER, "reviewed_package", {"reviewed_by": "boss"}); assert st["state"] == "reviewed_package"
        with pytest.raises(J.MissingEvidence): sites.advance_page(s["slug"], OWNER, "approved_publication", {})
