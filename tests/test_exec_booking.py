"""Calendar booking: freeBusy -> free slots (ungated); events.insert with sendUpdates=all + Meet (gated), conflict re-check at run time."""
import datetime as dt, json, pytest
from zoneinfo import ZoneInfo
from operator_ai import tenancy, exec_hub as hub
from operator_ai.areas import booking as BK
from tests.exec_fakes import net, tenant, OWNER, COACH, Resp  # noqa: F401

CONN = {"client_id": "cid", "client_secret": "csecret", "refresh_token": "rtok", "calendar_id": "bookings@example.com"}
FUT = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=3)).replace(hour=14, minute=0, second=0, microsecond=0)

def test_book_gated_live_shape_and_meet(net):
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "AT"}); net.on("POST", "/freeBusy", {"calendars": {"bookings@example.com": {"busy": []}}})
    net.on("POST", "/events", {"id": "EV1", "htmlLink": "https://cal/ev1", "hangoutLink": "https://meet/x"})
    t = tenant("google_calendar", CONN, live=True, area="booking")
    with tenancy.use(t):
        a = hub.propose("booking", "book", {"email": "sam@example.com", "start": FUT.isoformat(), "minutes": 30, "title": "Discovery call"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["event_id"] == "EV1" and d["result"]["meet"] == "https://meet/x"
    ev = [c for c in net.calls if c["url"].endswith("/events")][0]
    assert ev["url"] == "https://www.googleapis.com/calendar/v3/calendars/bookings@example.com/events"
    assert ev["params"] == {"sendUpdates": "all", "conferenceDataVersion": 1} and ev["headers"]["Authorization"] == "Bearer AT"
    assert ev["json"]["attendees"] == [{"email": "sam@example.com"}] and "AI assistant" in ev["json"]["description"]
    assert ev["json"]["conferenceData"]["createRequest"]["conferenceSolutionKey"]["type"] == "hangoutsMeet"
    assert "rtok" not in json.dumps(d) and "csecret" not in json.dumps(d)

def test_conflict_rechecked_at_run_time(net):
    net.on("POST", "/token", {"access_token": "AT"})
    net.on("POST", "/freeBusy", {"calendars": {"x": {"busy": [{"start": FUT.isoformat(), "end": (FUT + dt.timedelta(hours=1)).isoformat()}]}}})
    t = tenant("google_calendar", CONN, live=True, area="booking")
    with tenancy.use(t): d = hub.decide(hub.propose("booking", "book", {"email": "sam@example.com", "start": FUT.isoformat()}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and "no longer free" in d["error"]["message"] and not [c for c in net.calls if c["url"].endswith("/events")]

def test_free_slots_skip_busy_and_weekends():
    z = ZoneInfo("Europe/London"); mon = dt.datetime(2026, 11, 2, 7, 0, tzinfo=z)
    busy = [(dt.datetime(2026, 11, 2, 9, 0, tzinfo=z), dt.datetime(2026, 11, 2, 10, 0, tzinfo=z))]
    s = BK.free_slots(busy, mon, 6, 30, z, n=40)
    assert s[0] == dt.datetime(2026, 11, 2, 10, 0, tzinfo=z) and all(x.weekday() < 5 for x in s)

def test_parse_when():
    z = ZoneInfo("Europe/London"); now = dt.datetime(2026, 10, 31, 12, 0, tzinfo=z)   # Saturday
    assert BK.parse_when("book sam tomorrow at 3pm", z, now) == dt.datetime(2026, 11, 1, 15, 0, tzinfo=z)
    assert BK.parse_when("call with jo on tuesday at 10:30", z, now) == dt.datetime(2026, 11, 3, 10, 30, tzinfo=z)
    assert BK.parse_when("2026-11-05 09:15 please", z, now) == dt.datetime(2026, 11, 5, 9, 15, tzinfo=z)
    assert BK.parse_when("sometime soon", z, now) is None

def test_coach_cannot_approve_and_bad_email(net):
    t = tenant()
    with tenancy.use(t):
        a = hub.propose("booking", "book", {"email": "sam@example.com", "start": FUT.isoformat()}, COACH)
        with pytest.raises(PermissionError): hub.decide(a["id"], "approved", COACH)
        b = hub.decide(hub.propose("booking", "book", {"email": "nope", "start": FUT.isoformat()}, OWNER)["id"], "approved", OWNER)
    assert b["status"] == "failed" and b["error"]["kind"] == "invalid"

def test_chat_routes_and_practice(net):
    from operator_ai import agent_plus as AP, agent_exec as X
    from tests.test_agent_exec import T
    tool = lambda s: (AP.fast_plan(s, 1, OWNER) or [{"calls": [{"tool": None}]}])[0]["calls"][0]["tool"]
    assert tool("book a discovery call with sam@example.com tomorrow at 3pm") == "booking_book"
    assert tool("when am I free this week?") == "booking_slots"
    assert tool("add sam@example.com to ghl tagged lead") == "ghl_add"
    t = tenant()
    with tenancy.use(t):
        ts = T("show my free slots"); X.TOOLS["booking_slots"](ts, 1, {}, OWNER); assert "Next free" in ts.said[-1] and ts.cards("ex_table")
        tb = T("book a discovery call with sam@example.com tuesday at 10:30"); X.TOOLS["booking_book"](tb, 1, {}, OWNER)
        a = tb.cards("ex_action")[-1]["action"]; assert a["status"] == "awaiting" and a["payload"]["title"] == "Discovery call" and a["payload"]["start"].endswith("10:30:00+00:00") or a["payload"]["start"][11:16] == "10:30"
        d = hub.decide(a["id"], "approved", OWNER); assert d["status"] == "done", d["error"]; assert d["result"]["invited"] == "sam@example.com"
    assert net.calls == []

# ------------------------------------------------------------------ Package 12: account-bound booking state through the hub
import requests
from operator_ai import booking_state as BS, connections
LON = ZoneInfo("Europe/London")

def _live():
    return tenant("google_calendar", CONN, live=True, area="booking")

def _routes(net, busy=()):
    net.on("POST", "oauth2.googleapis.com/token", {"access_token": "AT"})
    net.on("POST", "/freeBusy", {"calendars": {"bookings@example.com": {"busy": [{"start": b[0].isoformat(), "end": b[1].isoformat()} for b in busy]}}})
    net.on("POST", "/events", {"id": "EV1", "status": "confirmed", "htmlLink": "https://cal/ev1", "hangoutLink": "https://meet/x"})

def test_card_says_requested_result_says_confirmed_with_readback(net):
    _routes(net); t = _live()
    with tenancy.use(t):
        a = BK.propose_book({"email": "sam@example.com", "start": FUT.isoformat(), "minutes": 30, "title": "Discovery call"}, OWNER)
        txt = a["summary"]["text"]
        assert a["status"] == "awaiting" and txt.startswith("REQUEST to book") and "Not booked yet" in txt and "CONFIRMED only when Google returns the event" in txt
        assert a["payload"]["account"] == "bookings@example.com" and len(a["payload"]["conn_gen"]) == 16 and "rtok" not in json.dumps(a)
        assert BS.list_bookings() == []                                     # a card is a request for approval: nothing is recorded as held yet
        d = hub.decide(a["id"], "approved", OWNER)
        r = d["result"]; rec = BS.get(r["booking_id"])
        assert d["status"] == "done" and r["state"] == "confirmed" and r["status_word"] == "confirmed" and "CONFIRMED" in r["wording"] and "EV1" in r["wording"]
        assert rec["state"] == "confirmed" and rec["provider_event_id"] == "EV1" and rec["readback"]["id"] == "EV1" and rec["calendar_account"] == "bookings@example.com"
        assert rec["conn_generation"] == a["payload"]["conn_gen"] and rec["attendee"] == "sam@example.com" and rec["mode"] == "live" and rec["action_id"] == a["id"]
        assert BS.reminders_allowed(rec["id"]) and "STATUS:CONFIRMED" in BS.confirmed_ics(rec)
        assert [h["event"] for h in rec["history"]] == ["requested", "confirmed"]
    ev = [c for c in net.calls if c["url"].endswith("/events")]
    assert len(ev) == 1 and ev[0]["json"]["conferenceData"]["createRequest"]["requestId"] == rec["request_id"] == f"opai-{rec['id']}"

def test_own_held_booking_is_a_collision(net):
    _routes(net); t = _live()
    with tenancy.use(t):
        acct, gen = BS.account_fingerprint(connections.get("google_calendar"))
        held = BS.request_window("lead@example.com", FUT, 30, "Europe/London", "Call", account_id=acct, generation=gen, mode="live")   # e.g. a funnel time request
        d = hub.decide(BK.propose_book({"email": "other@example.com", "start": (FUT + dt.timedelta(minutes=15)).isoformat()}, OWNER)["id"], "approved", OWNER)
        assert d["status"] == "failed" and "already holds a requested booking with lead@example.com" in d["error"]["message"]
        assert not [c for c in net.calls if c["url"].endswith("/events")] and BS.get(held["id"])["state"] == "requested"
        # the same guest booking the slot they requested adopts that request instead of colliding
        d2 = hub.decide(BK.propose_book({"email": "lead@example.com", "start": FUT.isoformat()}, OWNER)["id"], "approved", OWNER)
        assert d2["status"] == "done" and d2["result"]["booking_id"] == held["id"] and BS.get(held["id"])["state"] == "confirmed"
        # slots: a held booking is busy time too
        s = hub.propose("booking", "slots", {"now": (FUT - dt.timedelta(hours=5)).isoformat()}, OWNER)["result"]["rows"]
        assert FUT.astimezone(LON).isoformat() not in [r["start"] for r in s] and s

def test_account_swap_between_request_and_run_is_refused(net):
    _routes(net); t = _live()
    with tenancy.use(t):
        a = BK.propose_book({"email": "sam@example.com", "start": FUT.isoformat()}, OWNER)
        connections.save("google_calendar", {"calendar_id": "someone-else@example.com"}, "test")     # a different calendar account than the card was made on
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "failed" and d["error"]["kind"] in ("binding", "gate") and ("connection changed" in d["error"]["message"] or "account changed" in d["error"]["message"])
        assert not [c for c in net.calls if c["url"].endswith("/events")] and BS.list_bookings() == []
        # the hub's binding (Package 41) catches the swap first; the adapter's own account check is the second lock, for payloads that carry the account
        ctx = {"conn": connections.get("google_calendar"), "mode": "live", "action": None}
        with pytest.raises(hub.ExError) as e: BK.run_book(hub.Http("booking", "live"), a["payload"], ctx)
        assert e.value.kind == "gate" and "calendar account changed" in str(e.value) and not [c for c in net.calls if c["url"].endswith("/events")]
        connections.save("google_calendar", {"calendar_id": "bookings@example.com", "refresh_token": "rtok-rotated"}, "test")   # same calendar id, swapped credentials
        with pytest.raises(hub.ExError) as e2: BK.run_book(hub.Http("booking", "live"), a["payload"], {**ctx, "conn": connections.get("google_calendar")})
        assert e2.value.kind == "gate" and BS.list_bookings() == []
        # and a confirmed booking can't be cancelled/moved from a different account than it was confirmed on
        fresh = hub.decide(BK.propose_book({"email": "jo@example.com", "start": FUT.isoformat()}, OWNER)["id"], "approved", OWNER); assert fresh["status"] == "done"
        connections.save("google_calendar", {"refresh_token": "rtok-again"}, "test")
        c = hub.propose("booking", "cancel", {"booking_id": fresh["result"]["booking_id"]}, OWNER)   # no stamp: the hub binding passes (same gen at propose and run) but the record's account doesn't
        c = hub.decide(c["id"], "approved", OWNER)
        assert c["status"] == "failed" and "calendar account changed" in c["error"]["message"] and BS.get(fresh["result"]["booking_id"])["state"] == "confirmed"
        assert not [x for x in net.calls if x["method"] == "DELETE"]

def test_unknown_post_outcome_is_held_and_never_retried(net, monkeypatch):
    _routes(net); t = _live(); posts = []
    def flaky(method, url, **kw):
        if method == "POST" and url.endswith("/events"): posts.append(url); raise requests.ReadTimeout("read timed out")
        return net(method, url, **kw)
    monkeypatch.setattr(requests, "request", flaky)
    with tenancy.use(t):
        a = BK.propose_book({"email": "sam@example.com", "start": FUT.isoformat()}, OWNER); d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "unknown" and d["error"]["kind"] == "unknown" and "unknown whether this went through" in d["error"]["message"] and "held as UNKNOWN" in d["error"]["message"]
        rec = BS.list_bookings()[0]
        assert rec["state"] == "unknown" and rec["request_id"] == f"opai-{rec['id']}" and rec["request_id"] in d["error"]["message"] and not BS.reminders_allowed(rec)
        assert "STATUS:TENTATIVE" in BS.ics(rec) and BS.confirmed_ics(rec) is None and BS.wording(rec)["status_word"] == "unknown"
        assert hub.decide(a["id"], "approved", OWNER)["status"] == "unknown"                       # a second tap on the held card changes nothing
        # asking again (same slot) does not create a second event
        d2 = hub.decide(BK.propose_book({"email": "sam@example.com", "start": FUT.isoformat(), "title": "retry"}, OWNER)["id"], "approved", OWNER)
        assert d2["status"] == "failed" and d2["error"]["kind"] == "invalid" and "unknown outcome" in d2["error"]["message"] and "won't create a second event" in d2["error"]["message"]
        d3 = hub.decide(hub.propose("booking", "book", {"booking_id": rec["id"], "email": "sam@example.com", "start": FUT.isoformat()}, OWNER)["id"], "approved", OWNER)
        assert d3["status"] == "failed" and d3["error"]["kind"] == "held" and "unknown outcome" in d3["error"]["message"]
        # reconcile = GET only. Nothing at Google yet: still unknown. Google shows our event (guest + start match): confirmed from that readback.
        net.on("GET", "/events", {"items": []}, {"items": [{"id": "EVX", "status": "confirmed", "start": {"dateTime": FUT.isoformat()}, "attendees": [{"email": "sam@example.com"}], "htmlLink": "https://cal/evx"}]})
        r1 = hub.reconcile(a["id"], OWNER); assert r1["status"] == "unknown" and r1["readback"] == "not_found" and BS.get(rec["id"])["state"] == "unknown"
        r2 = hub.reconcile(a["id"], OWNER); assert r2["status"] == "done" and r2["readback"] == "found" and r2["result"]["event_id"] == "EVX" and r2["result"]["reconciled"]
        rec = BS.get(rec["id"]); assert rec["state"] == "confirmed" and rec["provider_event_id"] == "EVX" and BS.reminders_allowed(rec) and rec["calendar_account"] == "bookings@example.com"
        gets = [c for c in net.calls if c["method"] == "GET"]; assert len(gets) == 2 and gets[0]["params"]["singleEvents"] == "true" and gets[0]["params"]["q"] == "sam@example.com"
    assert len(posts) == 1

def test_dst_gap_and_overlap_ask_instead_of_guessing(net):
    t = tenant()
    with tenancy.use(t):
        gap = hub.decide(hub.propose("booking", "book", {"email": "sam@example.com", "start": "2026-03-29T01:30", "tz": "Europe/London", "_allow_past": True}, OWNER)["id"], "approved", OWNER)
        assert gap["status"] == "failed" and gap["error"]["kind"] == "clarify" and "doesn't exist" in gap["error"]["message"] and "00:30 or 02:30" in gap["error"]["fix"]
        amb = hub.decide(hub.propose("booking", "book", {"email": "sam@example.com", "start": "2026-10-25T01:30", "tz": "Europe/London", "_allow_past": True}, OWNER)["id"], "approved", OWNER)
        assert amb["status"] == "failed" and amb["error"]["kind"] == "clarify" and "happens twice" in amb["error"]["message"] and "first" in amb["error"]["fix"] and "second" in amb["error"]["fix"]
        us = hub.decide(hub.propose("booking", "book", {"email": "sam@example.com", "start": "2026-03-08T02:30", "tz": "America/New_York", "_allow_past": True}, OWNER)["id"], "approved", OWNER)
        assert us["status"] == "failed" and us["error"]["kind"] == "clarify" and "America/New_York" in us["error"]["message"]
        assert BS.list_bookings() == [] and not [c for c in net.calls]
        ok = hub.decide(hub.propose("booking", "book", {"email": "sam@example.com", "start": "2026-10-25T01:30", "tz": "Europe/London", "fold": 1, "_allow_past": True}, OWNER)["id"], "approved", OWNER)
        assert ok["status"] == "done" and BS.get(ok["result"]["booking_id"])["start_utc"] == "2026-10-25T01:30:00Z" and "PRACTICE" in ok["result"]["wording"]
        # a request on the DST day keeps its wall-clock hour and a real 30-minute length
        day = hub.decide(hub.propose("booking", "book", {"email": "jo@example.com", "start": "2026-03-29T10:00", "tz": "Europe/London", "_allow_past": True}, OWNER)["id"], "approved", OWNER)
        r = BS.get(day["result"]["booking_id"]); assert r["start_utc"] == "2026-03-29T09:00:00Z" and r["end_utc"] == "2026-03-29T09:30:00Z" and day["result"]["when"].endswith("10:00 UK")

def test_free_slots_across_dst_change_have_no_phantom_or_missing_slot():
    start = dt.datetime(2026, 3, 27, 6, 0, tzinfo=LON)          # Friday before the clocks go forward (Sun 29 Mar)
    s = BK.free_slots([], start, 4, 30, LON, n=60)
    mon = [x for x in s if x.date() == dt.date(2026, 3, 30)]
    assert mon[0].strftime("%H:%M %Z") == "09:00 BST" and mon[-1].strftime("%H:%M") == "16:30" and len(mon) == 16
    assert all((b - a) == dt.timedelta(minutes=30) for a, b in zip(mon, mon[1:])) and all(x.utcoffset() == dt.timedelta(hours=1) for x in mon)
    fri = [x for x in s if x.date() == dt.date(2026, 3, 27)]; assert fri and all(x.utcoffset() == dt.timedelta(0) for x in fri)
    oct_ = BK.free_slots([], dt.datetime(2026, 10, 23, 6, 0, tzinfo=LON), 4, 30, LON, n=60)
    assert [x.strftime("%H:%M") for x in oct_ if x.date() == dt.date(2026, 10, 26)][:2] == ["09:00", "09:30"]

def test_cancel_stops_reminders_and_emails_cancellation(net):
    _routes(net); t = _live()
    with tenancy.use(t):
        d = hub.decide(BK.propose_book({"email": "sam@example.com", "start": FUT.isoformat()}, OWNER)["id"], "approved", OWNER); bid = d["result"]["booking_id"]
        assert BS.reminders_allowed(bid)
        net.on("DELETE", "/events/EV1", Resp(204, None))
        c = BK.propose_cancel(bid, OWNER, reason="lead asked")
        assert c["status"] == "awaiting" and c["summary"]["text"].startswith("Cancel the confirmed booking with sam@example.com")
        c = hub.decide(c["id"], "approved", OWNER)
        assert c["status"] == "done" and c["result"]["state"] == "cancelled" and "CANCELLED" in c["result"]["wording"] and "reminders have stopped" in c["result"]["wording"]
        assert not BS.reminders_allowed(bid) and BS.get(bid)["state"] == "cancelled" and "METHOD:CANCEL" in BS.ics(BS.get(bid))
        dl = [x for x in net.calls if x["method"] == "DELETE"]
        assert len(dl) == 1 and dl[0]["url"].endswith("/calendars/bookings@example.com/events/EV1") and dl[0]["params"] == {"sendUpdates": "all"}
        # the slot is free again for someone else
        d2 = hub.decide(BK.propose_book({"email": "jo@example.com", "start": FUT.isoformat()}, OWNER)["id"], "approved", OWNER); assert d2["status"] == "done"

def test_reschedule_rechecks_and_needs_readback(net):
    _routes(net); t = _live(); new = FUT + dt.timedelta(days=1)
    net.on("PATCH", "/events/EV1", {"id": "EV1", "status": "confirmed"})
    with tenancy.use(t):
        bid = hub.decide(BK.propose_book({"email": "sam@example.com", "start": FUT.isoformat()}, OWNER)["id"], "approved", OWNER)["result"]["booking_id"]
        m = BK.propose_reschedule(bid, new, OWNER); assert m["status"] == "awaiting" and "Move the confirmed booking" in m["summary"]["text"]
        m = hub.decide(m["id"], "approved", OWNER)
        assert m["status"] == "done" and m["result"]["state"] == "rescheduled" and "moved" in m["result"]["wording"].lower() and m["result"]["event_id"] == "EV1"
        rec = BS.get(bid); assert rec["start_utc"] == BS.iso_utc(new) and BS.reminders_allowed(rec) and "STATUS:CONFIRMED" in BS.ics(rec)
        pt = [x for x in net.calls if x["method"] == "PATCH"]; assert len(pt) == 1 and pt[0]["params"] == {"sendUpdates": "all"} and pt[0]["json"]["start"]["dateTime"] == new.isoformat()
        # a move onto a busy slot is refused before any PATCH
        net.routes[:] = [r for r in net.routes if "/freeBusy" not in r[1]]
        net.on("POST", "/freeBusy", {"calendars": {"x": {"busy": [{"start": (new + dt.timedelta(days=1)).isoformat(), "end": (new + dt.timedelta(days=1, hours=1)).isoformat()}]}}})
        bad = hub.decide(BK.propose_reschedule(bid, new + dt.timedelta(days=1), OWNER)["id"], "approved", OWNER)
        assert bad["status"] == "failed" and "no longer free" in bad["error"]["message"] and BS.get(bid)["start_utc"] == BS.iso_utc(new) and len([x for x in net.calls if x["method"] == "PATCH"]) == 1

def test_chat_asks_on_dst_gap_and_says_confirmed_only_after_run(net):
    from operator_ai import agent_exec as X
    from tests.test_agent_exec import T
    t = tenant()
    with tenancy.use(t):
        tg = T("book a call with sam@example.com 2026-03-29 01:30"); X.TOOLS["booking_book"](tg, 1, {}, OWNER)
        assert "doesn't exist" in tg.said[-1] and "Nothing has been booked" in tg.said[-1] and not tg.cards("ex_action") and BS.list_bookings() == []
        tb = T("book a discovery call with sam@example.com tuesday at 10:30"); X.TOOLS["booking_book"](tb, 1, {}, OWNER)
        a = tb.cards("ex_action")[-1]["action"]
        assert a["status"] == "awaiting" and "REQUEST to book" in tb.said[-1] and "Nothing has been sent" in tb.said[-1] and a["payload"]["account"] == "practice"
        d = hub.decide(a["id"], "approved", OWNER)
        assert d["status"] == "done" and d["result"]["state"] == "confirmed" and "PRACTICE" in d["result"]["wording"]
    assert net.calls == []

def test_bookings_are_isolated_per_workspace(net):
    a, b = tenant(), tenant()
    with tenancy.use(a):
        d = hub.decide(hub.propose("booking", "book", {"email": "sam@example.com", "start": FUT.isoformat()}, OWNER)["id"], "approved", OWNER); bid = d["result"]["booking_id"]
        assert BS.get(bid)["state"] == "confirmed"
    with tenancy.use(b):
        assert BS.get(bid) is None and BS.list_bookings() == [] and not BS.reminders_allowed(bid)
        x = hub.decide(hub.propose("booking", "cancel", {"booking_id": bid}, OWNER)["id"], "approved", OWNER)
        assert x["status"] == "failed" and x["error"]["kind"] == "not_found"
        assert hub.decide(hub.propose("booking", "book", {"email": "jo@example.com", "start": FUT.isoformat()}, OWNER)["id"], "approved", OWNER)["status"] == "done"   # no cross-tenant collision
    with tenancy.use(a): assert BS.get(bid)["state"] == "confirmed" and len(BS.list_bookings()) == 1
