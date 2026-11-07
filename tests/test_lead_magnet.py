"""Package 52: lead magnets, audience-triggered value and verified fulfilment (operator_ai/lead_magnet.py).
Offline: nothing is sent or fetched. The 'live' integration readbacks below are DEMO fakes passed in explicitly; fulfilment only
ever creates an approval-queue draft. All members, recipients and links are DEMO fixtures."""
import os, tempfile
from operator_ai import tenancy, db, lead_magnet as LM
from tests.exec_fakes import tenant

COACH = {"id": "m-coach", "offer": "DEMO Sales Floor programme", "audience": {"problems": ["reps who freeze on price objections"]},
         "qualifiers": ["Results vary and nothing here is guaranteed."]}
SHOP = {"id": "m-shop", "offer": "DEMO Northlight standing desk", "audience": {"problems": ["back pain from sitting all day"]}}
LIVE = {"available": True, "transport": "live"}        # DEMO fake capability readback (no provider is contacted)
OPT = {"given": True, "text": "Send me the checklist and occasional emails. Unsubscribe any time.", "pre_ticked": False}


def _file(content=b"DEMO checklist"):
    fd, p = tempfile.mkstemp(suffix=".pdf"); os.write(fd, content); os.close(fd); return p


def _setup_coach(url_ok=True):
    p = _file()
    LM.register_asset("m-coach", "objection-checklist", "the price-objection checklist", "quick_resource", p, keyword="training")
    LM.check_asset("m-coach", "objection-checklist")
    LM.register_asset("m-coach", "webinar", "the Sales Floor webinar", "webinar", "https://coach.example/webinar")
    LM.check_asset("m-coach", "webinar", url_check=lambda u: url_ok)   # DEMO readback
    return p


def test_member_specific_ladder_small_resource_to_longer_webinar_with_gaps_not_inventions():
    with tenancy.use(tenant()):
        _setup_coach()
        LM.register_asset("m-shop", "assembly-video", "the 3-minute assembly video", "quick_resource", "https://shop.example/v")
        a, b = LM.ladder(COACH), LM.ladder(SHOP)
        assert [s["tier"] for s in a["steps"]] == ["quick_resource", "free_training", "webinar"]
        assert a["steps"][0]["status"] == "available" and a["steps"][0]["leads_to"] == "free_training"
        assert a["steps"][1]["status"] == "gap" and a["steps"][1]["title"] is None and "price objections" in a["steps"][1]["note"]
        assert a["steps"][2]["status"] == "available"
        assert b["steps"][0]["status"] == "BLOCKED" and b["steps"][2]["status"] == "gap"   # unchecked link is not available
        assert a["topic"] != b["topic"] and a["steps"] != b["steps"]


def test_missing_asset_is_blocked_no_dead_download():
    with tenancy.use(tenant()):
        LM.register_asset("m-coach", "gone", "the deleted guide", "quick_resource", os.path.join(tempfile.gettempdir(), "no-such-demo-file.pdf"), keyword="guide")
        assert LM.check_asset("m-coach", "gone")["status"] == "missing"
        c = LM.capture("m-coach", "gone", "sam@example.com", "opt_in_form", consent=OPT, event_id="f1")
        f = LM.fulfil(c["capture_id"], member=COACH, integration=LIVE)
        assert f["status"] == "BLOCKED" and "not available" in f["message"]
        LM.register_asset("m-coach", "dead-link", "the old webinar", "webinar", "https://coach.example/old")
        assert LM.check_asset("m-coach", "dead-link")["status"] == "unverified"                       # no readback -> not available
        assert LM.magnet_state("m-coach", "dead-link")["state"] == "BLOCKED"
        assert LM.check_asset("m-coach", "dead-link", url_check=lambda u: False)["status"] == "missing"
        assert LM.magnet_state("m-coach", "nope")["state"] == "BLOCKED"
        assert db.q("SELECT COUNT(*) n FROM queue WHERE agent='lead_magnet'", one=True)["n"] == 0


def test_opt_in_must_be_affirmative_and_not_pre_ticked():
    with tenancy.use(tenant()):
        _setup_coach()
        for bad in [{}, {"given": True, "text": "x", "pre_ticked": True}, {"given": True, "text": ""}, {"given": False, "text": "x"}]:
            r = LM.capture("m-coach", "objection-checklist", "sam@example.com", "opt_in_form", consent=bad, event_id="f-bad")
            assert not r["ok"] and r["status"] == "rejected"
        assert LM.capture("m-coach", "objection-checklist", "sam@example.com", "opt_in_form", consent=OPT, event_id="f2")["status"] == "captured"


def test_comment_keyword_capture_exact_recipient_and_negation():
    with tenancy.use(tenant()):
        _setup_coach()
        ok = LM.capture("m-coach", "objection-checklist", "@demo_jo", "comment_keyword", comment="TRAINING please!", commenter="@demo_jo", event_id="ig-c-1")
        assert ok["status"] == "captured"
        assert db.q("SELECT channel FROM lm_captures WHERE id=?", (ok["capture_id"],), one=True)["channel"] == "dm"
        # someone else mentioned in the comment is not the recipient
        r = LM.capture("m-coach", "objection-checklist", "@demo_friend", "comment_keyword", comment="training @demo_friend", commenter="@demo_jo", event_id="ig-c-2")
        assert not r["ok"] and any("exactly the person" in x for x in r["reasons"])
        assert not LM.capture("m-coach", "objection-checklist", "@demo_al", "comment_keyword", comment="don't send me training", commenter="@demo_al", event_id="ig-c-3")["ok"]
        assert not LM.capture("m-coach", "objection-checklist", "@demo_al", "comment_keyword", comment="retraining is hard", commenter="@demo_al", event_id="ig-c-4")["ok"]
        assert not LM.capture("m-coach", "objection-checklist", "@demo_al", "comment_keyword", comment="training", commenter="@demo_al")["ok"]   # no event id
        # fulfilment refuses a different recipient than the one captured
        assert LM.fulfil(ok["capture_id"], recipient="@demo_friend", integration=LIVE)["status"] == "rejected"


def test_duplicate_events_are_deduped():
    with tenancy.use(tenant()):
        _setup_coach()
        a = LM.capture("m-coach", "objection-checklist", "@demo_jo", "comment_keyword", comment="training", commenter="@demo_jo", event_id="ig-c-9")
        b = LM.capture("m-coach", "objection-checklist", "@demo_jo", "comment_keyword", comment="training", commenter="@demo_jo", event_id="ig-c-9")
        assert b["duplicate"] and b["capture_id"] == a["capture_id"]
        LM.approve_path("m-coach", "objection-checklist", "dm", "owner")
        f1 = LM.fulfil(a["capture_id"], member=COACH, integration=LIVE); f2 = LM.fulfil(a["capture_id"], member=COACH, integration=LIVE)
        assert f1["status"] == "draft_pending_approval" and f2.get("duplicate") and f2["queue_id"] == f1["queue_id"]
        assert db.q("SELECT COUNT(*) n FROM lm_captures", one=True)["n"] == 1
        assert db.q("SELECT COUNT(*) n FROM queue WHERE agent='lead_magnet'", one=True)["n"] == 1


def test_withdrawn_consent_suppresses_capture_and_cancels_pending_fulfilment():
    with tenancy.use(tenant()):
        _setup_coach(); LM.approve_path("m-coach", "objection-checklist", "email", "owner")
        c = LM.capture("m-coach", "objection-checklist", "sam@example.com", "opt_in_form", consent=OPT, event_id="f3")
        f = LM.fulfil(c["capture_id"], member=COACH, integration=LIVE)
        assert f["status"] == "draft_pending_approval"
        w = LM.withdraw("m-coach", "sam@example.com")
        assert w["captures_withdrawn"] == 1 and w["fulfilments_cancelled"] == 1
        assert db.q("SELECT status FROM queue WHERE id=?", (f["queue_id"],), one=True)["status"] == "rejected"
        again = LM.capture("m-coach", "objection-checklist", "sam@example.com", "opt_in_form", consent=OPT, event_id="f4")
        assert again["status"] == "suppressed" and not again["ok"]
        assert LM.fulfil(again["capture_id"], integration=LIVE)["status"] == "suppressed"
        assert LM.status(c["capture_id"])["capture"] == "withdrawn"


def test_missing_email_integration_is_honest_saved_to_leads_never_phantom():
    with tenancy.use(tenant(practice=False)):   # real workspace, nothing connected
        _setup_coach()
        c = LM.capture("m-coach", "objection-checklist", "sam@example.com", "opt_in_form", consent=OPT, event_id="f5")
        p = LM.delivery_path("m-coach", "objection-checklist", "email")
        assert p["state"] == "not_connected" and p["message"] == LM.NOT_DELIVERED
        f = LM.fulfil(c["capture_id"], member=COACH)
        assert f["status"] == "saved_to_leads" and f["message"] == "Not delivered automatically; saved to leads." and f["delivered"] is False
        assert LM.status(c["capture_id"]) == {"capture": "captured", "fulfilment": "saved_to_leads", "deliveries": [], "delivered": False}
        assert db.q("SELECT COUNT(*) n FROM queue WHERE agent='lead_magnet'", one=True)["n"] == 0
    with tenancy.use(tenant()):                 # practice (simulated) transport is not delivery either
        _setup_coach()
        assert LM.delivery_path("m-coach", "objection-checklist", "email")["state"] == "practice_only"
        # connected but not approved for this magnet -> still not delivered
        assert LM.delivery_path("m-coach", "objection-checklist", "email", integration=LIVE)["state"] == "connected_unapproved"


def test_no_outgoing_without_approval_and_delivery_readback_recorded_separately():
    with tenancy.use(tenant()):
        _setup_coach(); LM.approve_path("m-coach", "objection-checklist", "email", "owner")
        c = LM.capture("m-coach", "objection-checklist", "sam@example.com", "opt_in_form", consent=OPT, event_id="f6")
        f = LM.fulfil(c["capture_id"], member=COACH, integration=LIVE)
        q = db.q("SELECT * FROM queue WHERE id=?", (f["queue_id"],), one=True)
        assert q["status"] in db.OPEN and q["recipient"] == "sam@example.com"          # a draft waiting for a person, nothing sent
        assert "guaranteed" in q["body"]                                                # member qualifier kept
        assert LM.status(c["capture_id"])["delivered"] is False
        assert LM.record_delivery(f["fulfilment_id"], "delivered")["status"] == "unconfirmed"   # no provider ref / readback
        assert LM.status(c["capture_id"])["delivered"] is False
        LM.record_delivery(f["fulfilment_id"], "delivered", provider_ref="DEMO-msg-1", readback={"provider_status": "delivered"})
        s = LM.status(c["capture_id"])
        assert s["capture"] == "captured" and s["delivered"] is True and s["deliveries"] == ["unconfirmed", "delivered"]
        blocked = LM.capture("m-coach", "webinar", "x@example.com", "opt_in_form", consent=OPT, event_id="f7")
        sv = LM.fulfil(blocked["capture_id"], integration={"available": False, "transport": "setup"})
        try: LM.record_delivery(sv["fulfilment_id"], "delivered", provider_ref="p", readback={"x": 1}); assert False
        except ValueError: pass


def test_cadence_validator_keeps_weekly_cta_and_value_emails_not_daily_sales():
    daily_sales = [{"day": d, "channel": "email", "kind": "sales", "cta": "book_call"} for d in range(7)]
    r = LM.cadence_check(daily_sales)
    assert not r["ok"] and any("ONE booking CTA per week" in v for v in r["violations"]) and any("daily sales" in v for v in r["violations"])
    value_week = [{"day": d, "channel": "email", "kind": "value", "cta": "book_call" if d == 6 else None, "resource": "video"} for d in range(7)]
    assert LM.cadence_check(value_week)["ok"]
    assert not LM.cadence_check(value_week + [{"day": 7, "channel": "email", "kind": "value"}])["ok"]   # 8 emails
    kw_every_day = [{"day": d, "channel": "content", "kind": "value", "cta": "dm_keyword"} for d in range(7)]
    assert not LM.cadence_check(kw_every_day)["ok"]
    with tenancy.use(tenant()):
        _setup_coach()
        wp = LM.weekly_plan(COACH, emails_per_week=7)
        assert wp["check"]["ok"] and wp["check"]["counts"]["email_sales_ctas"] == 1 and wp["check"]["counts"]["emails"] == 7
        assert LM.weekly_plan(COACH, emails_per_week=30)["check"]["counts"]["emails"] == 7
        shop = LM.weekly_plan(SHOP)
        assert shop["check"]["ok"] and shop["plan"] != wp["plan"] and all(p["cta"] != "dm_keyword" for p in shop["plan"])
