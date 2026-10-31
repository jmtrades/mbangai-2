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
