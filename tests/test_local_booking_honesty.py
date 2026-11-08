"""Addendum 12 / Package 12: a booking on the in-app LOCAL calendar (no calendar provider connected) is 'recorded_local', never booked; an
owner-set time is 'owner_reported', never provider-confirmed. Nothing downstream (reminders, CRM booked stage, Schedule pixel, ICS, reports)
treats either as confirmed. Two tenants (a dental clinic and a B2B bookkeeping firm, DEMO data), offline, nothing sent."""
import datetime as dt, json, time
import pytest
from zoneinfo import ZoneInfo
from operator_ai import tenancy, db, booking_state as BS, journey as J, vslfunnel as V
from tests.exec_fakes import tenant

LON = ZoneInfo("Europe/London")
FUT = dt.datetime.now(LON).replace(microsecond=0, second=0, minute=0) + dt.timedelta(days=9)

def test_record_local_holds_the_slot_but_is_not_a_booking():
    a, b = tenant(), tenant()
    with tenancy.use(a):
        r = BS.record_local("pat.demo@example.com", FUT, 30, "Europe/London", "DEMO Dental check-up call", local_event_id="ev-local-1")
        assert r["state"] == "recorded_local" and r["provider_event_id"] is None and not r["reminders_active"]
        assert not BS.is_confirmed(r) and not BS.reminders_allowed(r) and BS.is_unconfirmed_hold(r) and BS.confirmed_ics(r) is None
        w = BS.wording(r)
        assert w["booked"] is False and "RECORDED LOCALLY" in w["line"] and "nobody was invited" in w["line"] and "confirmed for" not in w["guest_line"]
        ics = BS.ics(r); assert "STATUS:TENTATIVE" in ics and "STATUS:CONFIRMED" not in ics and "X-OPERATOR-BOOKING-STATE:recorded_local" in ics and "no invite was sent" in ics
        with pytest.raises(BS.Collision): BS.request_window("other@example.com", FUT, 30, "Europe/London", account_id="local")   # the slot is held
        # a later authenticated provider signal upgrades it (the local hold had no provider account, so no account-swap refusal)
        c = BS.confirm_from_provider(kind="webhook_signature", verified=True, provider="calendly", event_id="EV-REAL-1", readback={}, attendee="pat.demo@example.com",
                                     start=FUT, account_id="cal-a", generation="g1", booking_id=r["id"])
        assert c["state"] == "confirmed" and BS.is_confirmed(c) and BS.reminders_allowed(c)
        # a self-reported click can never upgrade it
        r2 = BS.record_local("sam.demo@example.com", FUT + dt.timedelta(hours=3), 30, "Europe/London")
        with pytest.raises(BS.NotConfirmed):
            BS.confirm_from_provider(kind="self_reported", verified=True, provider="calendly", event_id="x", readback={}, attendee="sam.demo@example.com",
                                     start=FUT, account_id="cal-a", generation="g1", booking_id=r2["id"])
        assert BS.get(r2["id"])["state"] == "recorded_local"
    with tenancy.use(b):
        assert BS.list_bookings() == []          # the other workspace sees nothing

def test_owner_reported_is_distinct_from_provider_confirmed():
    t = tenant()
    with tenancy.use(t):
        o = BS.record_owner_reported("ava.demo@example.com", FUT, 45, "Europe/London", "DEMO Bookkeeping review", by="boss")
        assert o["state"] == "owner_reported" and not BS.is_confirmed(o) and BS.reminders_allowed(o)   # a neutral time reminder may run
        w = BS.wording(o); assert w["booked"] is False and "REPORTED" in w["line"] and "never as calendar-confirmed" in w["line"]
        ics = BS.ics(o); assert "STATUS:TENTATIVE" in ics and "not calendar-confirmed" in ics and BS.confirmed_ics(o) is None
        # funnel truth for an owner-set time without a record: owner_reported, not booked, Lead but never Schedule
        truth = V.booking_truth({"booked": 1, "booked_at": FUT.replace(tzinfo=None).isoformat(timespec="minutes"), "route": "Q"})
        assert truth["state"] == "owner_reported" and truth["booked"] is False and truth["source"] == "owner_reported" and truth["reminders"] is True
        assert "as arranged with the team" in truth["guest_line"] and "booked" not in truth["guest_line"].lower()
        evs = V.pixel_events("confirm", "Q", truth["state"], {})
        assert "Lead" in evs and "Schedule" not in evs and "CompleteRegistration" not in evs
        assert "Schedule" not in V.pixel_events("confirm", "Q", "recorded_local", {})
        assert "Schedule" in V.pixel_events("confirm", "Q", "confirmed", {})          # only a provider-confirmed booking
        # the ICS for an owner-set time is TENTATIVE and says why
        m = {"slug": "abcdefghijkl", "copy": {"brand": "DEMO Bookkeeping Co", "offer": "monthly close"}}
        body = V.ics(m, {"token": "t" * 16, "booked": 1, "booked_at": FUT.replace(tzinfo=None).isoformat(timespec="minutes")}).body.decode()
        assert "STATUS:TENTATIVE" in body and "STATUS:CONFIRMED" not in body and "not confirmed by a calendar provider" in body

def _chain_lead(name, email):
    from operator_ai import chain
    chain.init()
    return db.x("INSERT INTO chain_leads(leadgen_id,name,email,answers,stage,created,updated) VALUES(?,?,?,?,?,?,?)",
                (f"lg-{time.time_ns()}", name, email, json.dumps({"revenue": "20000", "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "low show-up rate on booked sales calls", "asked": ["revenue", "capital", "timeline", "decision"]}), "replied", time.time(), time.time()))

def test_chain_local_calendar_invite_is_recorded_local_not_booked():
    from operator_ai import chain
    from operator_ai.live import gcal
    clinic, books = tenant(), tenant()
    out = {}
    for t, who, mail in ((clinic, "DEMO Nervous Patient", "patient.demo@example.com"), (books, "DEMO Café Owner", "cafe.demo@example.com")):
        with tenancy.use(t):
            lid = _chain_lead(who, mail)
            chain.qualify(lid); assert J.state_of(f"chain:{lid}") == "qualified"
            assert gcal.for_tenant().mode == "local"                                 # no calendar provider connected in either workspace
            slot = gcal.offer_slots(gcal.for_tenant(), n=1)[0]
            p = chain.propose_booking(lid, slot["start"], mail, by="setter")
            db.x("UPDATE queue SET status='approved' WHERE id=?", (p["queue_id"],))
            b = chain.execute_booking(p["booking_id"], by="boss", queue_id=p["queue_id"])
            assert b["status"] == "recorded_local" and "not confirmed" in b["error"]
            assert chain.is_booked(lid) is False and chain.booking_state(lid)["booked"] is False and chain.booking_state(lid)["recorded_local"] == 1
            stage = db.q("SELECT stage FROM chain_leads WHERE id=?", (lid,), one=True)["stage"]; assert stage == "recorded_local"
            assert not db.q("SELECT 1 FROM chain_events WHERE lead_id=? AND step='show_up_ladder'", (lid,), one=True)   # no "you're booked" ladder
            with pytest.raises(ValueError, match="confirmed booking"): chain.mark_outcome(lid, "showed")
            rep = chain.report(); assert rep["booked_leads"] == 0 and rep["recorded_local_leads"] == 1 and rep["external_sends"] == 0
            holds = BS.list_bookings(state="recorded_local"); assert len(holds) == 1 and holds[0]["attendee"] == mail
            assert J.state_of(f"chain:{lid}") == "recorded_local" and not J.is_booked(f"chain:{lid}")
            # a double tap stays idempotent: still one hold, still not booked
            assert chain.execute_booking(p["booking_id"], by="boss", queue_id=p["queue_id"])["status"] == "recorded_local" and len(BS.list_bookings()) == 1
            out[t] = lid
    with tenancy.use(clinic):
        assert [r["attendee"] for r in BS.list_bookings()] == ["patient.demo@example.com"]   # isolation: the clinic never sees the bookkeeping lead

def test_mock_ghl_book_in_a_real_workspace_is_recorded_local():
    from operator_ai.adapters import ghl
    t = tenant()
    with tenancy.use(t):
        a = ghl.MockGHL(); assert a.real
        c = a.create_contact("DEMO", "Lead", "ghl.demo@example.com")
        s = (FUT).isoformat(); e = (FUT + dt.timedelta(minutes=30)).isoformat()
        res = a.book("cal_x", c["id"], s, e, "Strategy call")
        assert res["status"] == "recorded_local" and res["confirmed"] is False and res["invite_sent"] is False and "not confirmed" in res["note"]
        assert db.q("SELECT status FROM ghl_appts WHERE id=?", (res["id"],), one=True)["status"] == "recorded_local"
        assert db.q("SELECT stage_id FROM ghl_opps WHERE contact_id=?", (c["id"],), one=True)["stage_id"] != "stg_booked"   # CRM booked stage untouched
