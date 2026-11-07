"""booking_state: one account-bound booking model. requested -> confirmed -> rescheduled/cancelled, unknown held; timezone-aware,
DST gaps/overlaps ask instead of guessing; ICS reflects the true state; reminders hook; tenant isolation. Offline, no provider."""
import datetime as dt, pytest
from zoneinfo import ZoneInfo
from operator_ai import tenancy, booking_state as BS
from tests.exec_fakes import tenant

LON, NY, UTC = ZoneInfo("Europe/London"), ZoneInfo("America/New_York"), dt.timezone.utc
ACC = dict(account_id="bookings@example.com", generation="gen-a", mode="live")

@pytest.fixture
def ws():
    t = tenant()
    with tenancy.use(t): yield t

def _req(start=dt.datetime(2026, 11, 17, 10, 0, tzinfo=LON), who="sam@example.com", **kw):
    return BS.request_window(who, start, 30, "Europe/London", "Discovery call", **{**ACC, **kw})

def test_request_is_not_booked_and_ics_is_tentative(ws):
    r = _req()
    assert r["state"] == "requested" and r["provider_event_id"] is None and not r["reminders_active"]
    assert r["start_utc"] == "2026-11-17T10:00:00Z" and r["tz"] == "Europe/London" and r["calendar_account"] == "bookings@example.com" and r["conn_generation"] == "gen-a"
    w = BS.wording(r)
    assert w["status_word"] == "requested" and w["booked"] is False and "REQUESTED" in w["line"] and "not yet" in w["headline"].lower()
    assert "booked" not in w["line"].lower() and "confirmed for" not in w["guest_line"].lower()
    i = BS.ics(r)
    assert "STATUS:TENTATIVE" in i and "SUMMARY:TENTATIVE (not yet confirmed): Discovery call" in i and "DTSTART:20261117T100000Z" in i and "X-OPERATOR-BOOKING-STATE:requested" in i
    assert BS.confirmed_ics(r) is None and not BS.reminders_allowed(r["id"]) and not BS.is_confirmed(r)

def test_confirm_only_with_event_id_and_matching_readback(ws):
    r = _req()
    with pytest.raises(BS.NotConfirmed): BS.confirm(r["id"], None, {}, account_id="bookings@example.com", generation="gen-a")
    with pytest.raises(BS.NotConfirmed): BS.confirm(r["id"], "EV1", {"id": "EV2"}, account_id="bookings@example.com", generation="gen-a")
    assert BS.get(r["id"])["state"] == "requested"
    c = BS.confirm(r["id"], "EV1", {"id": "EV1", "status": "confirmed"}, account_id="bookings@example.com", generation="gen-a", link="https://cal/ev1")
    assert c["state"] == "confirmed" and c["provider_event_id"] == "EV1" and c["readback"]["status"] == "confirmed" and c["reminders_active"]
    w = BS.wording(c); assert w["status_word"] == "confirmed" and w["booked"] and "CONFIRMED" in w["line"] and "EV1" in w["line"]
    i = BS.confirmed_ics(c); assert i and "STATUS:CONFIRMED" in i and "TENTATIVE" not in i and "METHOD:REQUEST" in i
    assert BS.reminders_allowed(c["id"]) and BS.is_confirmed(c["id"])
    assert [h["event"] for h in c["history"]] == ["requested", "confirmed"]

def test_account_swap_refused_on_confirm(ws):
    r = _req()
    with pytest.raises(BS.AccountSwap): BS.confirm(r["id"], "EV1", {"id": "EV1"}, account_id="other@example.com", generation="gen-a")
    with pytest.raises(BS.AccountSwap): BS.confirm(r["id"], "EV1", {"id": "EV1"}, account_id="bookings@example.com", generation="gen-b")   # same calendar id, swapped credentials
    assert BS.get(r["id"])["state"] == "requested"

def test_cancel_stops_reminders_and_ics_cancels(ws):
    c = BS.confirm(_req()["id"], "EV1", {"id": "EV1"}, account_id="bookings@example.com", generation="gen-a")
    assert BS.reminders_allowed(c["id"])
    x = BS.cancel(c["id"], "lead asked", by="owner")
    assert x["state"] == "cancelled" and not x["reminders_active"] and not BS.reminders_allowed(c["id"]) and not BS.is_confirmed(c["id"])
    i = BS.ics(x); assert "METHOD:CANCEL" in i and "STATUS:CANCELLED" in i and "SEQUENCE:1" in i
    assert BS.confirmed_ics(x) is None and BS.wording(x)["status_word"] == "cancelled" and not BS.wording(x)["booked"]
    with pytest.raises(BS.NotConfirmed): BS.confirm(x["id"], "EV1", {"id": "EV1"}, account_id="bookings@example.com", generation="gen-a")
    assert BS.cancel(c["id"])["state"] == "cancelled"   # idempotent

def test_reschedule_requested_vs_confirmed(ws):
    r = _req()
    m = BS.reschedule(r["id"], dt.datetime(2026, 11, 18, 14, 0, tzinfo=LON))
    assert m["state"] == "requested" and m["start_utc"] == "2026-11-18T14:00:00Z"            # a request just moves; still not booked
    c = BS.confirm(r["id"], "EV1", {"id": "EV1"}, account_id="bookings@example.com", generation="gen-a")
    with pytest.raises(BS.NotConfirmed): BS.reschedule(c["id"], dt.datetime(2026, 11, 19, 9, 0, tzinfo=LON))                  # no provider readback
    with pytest.raises(BS.NotConfirmed): BS.reschedule(c["id"], dt.datetime(2026, 11, 19, 9, 0, tzinfo=LON), readback={"id": "OTHER"}, account_id="bookings@example.com", generation="gen-a")
    with pytest.raises(BS.AccountSwap): BS.reschedule(c["id"], dt.datetime(2026, 11, 19, 9, 0, tzinfo=LON), readback={"id": "EV1"}, account_id="x@example.com", generation="gen-a")
    v = BS.reschedule(c["id"], dt.datetime(2026, 11, 19, 9, 0, tzinfo=LON), readback={"id": "EV1"}, account_id="bookings@example.com", generation="gen-a")
    assert v["state"] == "rescheduled" and v["start_utc"] == "2026-11-19T09:00:00Z" and BS.reminders_allowed(v["id"]) and BS.is_confirmed(v)
    w = BS.wording(v); assert w["status_word"] == "confirmed" and "moved" in w["line"].lower()
    i = BS.ics(v); assert "STATUS:CONFIRMED" in i and "SEQUENCE:2" in i and "DTSTART:20261119T090000Z" in i   # moved twice (once as a request, once confirmed)

def test_dst_boundaries_keep_wall_clock_london_and_us(ws):
    # Europe/London: 29 Mar 2026 clocks forward (GMT -> BST), 25 Oct 2026 clocks back (BST -> GMT)
    pairs = [((2026, 3, 28), "2026-03-28T10:00:00Z"), ((2026, 3, 29), "2026-03-29T09:00:00Z"), ((2026, 10, 24), "2026-10-24T09:00:00Z"), ((2026, 10, 25), "2026-10-25T10:00:00Z")]
    for (y, mo, d), utc in pairs:
        r = BS.request_window(f"p{d}@example.com", dt.datetime(y, mo, d, 10, 0), 30, "Europe/London", "Call", **ACC)   # naive: resolved in the zone, not guessed
        assert r["start_utc"] == utc and BS.local_start(r).strftime("%H:%M") == "10:00" and BS.when_label(r).endswith("10:00 UK")
        assert BS._p(r["end_utc"]) - BS._p(r["start_utc"]) == dt.timedelta(minutes=30)
    # America/New_York: 8 Mar 2026 forward (EST -> EDT), 1 Nov 2026 back
    for (y, mo, d), utc in [((2026, 3, 7), "2026-03-07T15:00:00Z"), ((2026, 3, 8), "2026-03-08T14:00:00Z"), ((2026, 10, 31), "2026-10-31T14:00:00Z"), ((2026, 11, 1), "2026-11-01T15:00:00Z")]:
        r = BS.request_window(f"us{d}@example.com", dt.datetime(y, mo, d, 10, 0), 30, "America/New_York", "Call", **ACC)
        assert r["start_utc"] == utc and BS.local_start(r).strftime("%H:%M") == "10:00" and "America/New_York" in BS.when_label(r)

def test_nonexistent_local_time_asks_instead_of_guessing(ws):
    with pytest.raises(BS.NonexistentLocalTime) as e: BS.resolve_local(dt.datetime(2026, 3, 29, 1, 30), LON)
    assert "doesn't exist" in str(e.value) and e.value.kind == "clarify" and e.value.choices == ["2026-03-29T00:30:00+00:00", "2026-03-29T02:30:00+01:00"]
    with pytest.raises(BS.NonexistentLocalTime): BS.request_window("a@example.com", dt.datetime(2026, 3, 29, 1, 30), 30, "Europe/London", **ACC)
    with pytest.raises(BS.NonexistentLocalTime): BS.request_window("a@example.com", "2026-03-08T02:30", 30, "America/New_York", **ACC)
    assert BS.list_bookings() == []                                                       # nothing was recorded
    assert BS.classify_local(dt.datetime(2026, 3, 29, 1, 30), LON) == "nonexistent" and BS.classify_local(dt.datetime(2026, 3, 29, 3, 30), LON) == "ok"

def test_ambiguous_local_time_asks_unless_fold_given(ws):
    with pytest.raises(BS.AmbiguousLocalTime) as e: BS.resolve_local(dt.datetime(2026, 10, 25, 1, 30), LON)
    assert "twice" in str(e.value) and e.value.choices == ["2026-10-25T01:30:00+01:00", "2026-10-25T01:30:00+00:00"]
    with pytest.raises(BS.AmbiguousLocalTime): BS.request_window("a@example.com", "2026-11-01T01:30", 30, "America/New_York", **ACC)
    first = BS.request_window("a@example.com", "2026-10-25T01:30", 30, "Europe/London", fold=0, **ACC)
    second = BS.request_window("b@example.com", "2026-10-25T01:30", 30, "Europe/London", fold=1, **ACC)
    assert first["start_utc"] == "2026-10-25T00:30:00Z" and second["start_utc"] == "2026-10-25T01:30:00Z"       # the two different instants, one hour apart
    assert BS.resolve_local(dt.datetime(2026, 10, 25, 1, 30, tzinfo=LON), LON).utcoffset() == dt.timedelta(hours=1)   # already aware: left alone

def test_collision_on_held_slots(ws):
    r = _req()
    with pytest.raises(BS.Collision) as e: _req(dt.datetime(2026, 11, 17, 10, 15, tzinfo=LON), "jo@example.com")
    assert "already holds a requested booking" in str(e.value)
    assert _req(dt.datetime(2026, 11, 17, 10, 30, tzinfo=LON), "jo@example.com")["state"] == "requested"     # back-to-back is fine
    BS.confirm(r["id"], "EV1", {"id": "EV1"}, account_id="bookings@example.com", generation="gen-a")
    with pytest.raises(BS.Collision): _req(dt.datetime(2026, 11, 17, 9, 45, tzinfo=LON), "jo@example.com")
    BS.cancel(r["id"])
    assert _req(dt.datetime(2026, 11, 17, 9, 45, tzinfo=LON), "jo@example.com")["state"] == "requested"      # cancelled bookings free the slot
    assert len(BS.holds(dt.datetime(2026, 11, 17, 9, 0, tzinfo=LON), dt.datetime(2026, 11, 17, 12, 0, tzinfo=LON))) == 2

def test_unknown_outcome_is_held_with_request_id(ws):
    r = _req()
    u = BS.mark_unknown(r["id"], "opai-" + r["id"], "ReadTimeout")
    assert u["state"] == "unknown" and u["request_id"] == "opai-" + r["id"] and not BS.reminders_allowed(u)
    w = BS.wording(u); assert w["status_word"] == "unknown" and "UNKNOWN" in w["line"] and u["request_id"] in w["line"] and not w["booked"]
    assert "STATUS:TENTATIVE" in BS.ics(u) and BS.confirmed_ics(u) is None
    with pytest.raises(BS.Collision) as e: _req(who="jo@example.com")
    assert "unknown outcome" in str(e.value) and u["request_id"] in str(e.value)
    c = BS.confirm(u["id"], "EV9", {"id": "EV9"}, account_id="bookings@example.com", generation="gen-a")     # a person checked the calendar: it exists
    assert c["state"] == "confirmed" and BS.reminders_allowed(c)

def test_practice_mode_is_labelled(ws):
    r = BS.request_window("sam@example.com", dt.datetime(2026, 11, 17, 10, 0, tzinfo=LON), 30, "Europe/London", mode="practice")
    assert r["calendar_account"] == "practice" and "PRACTICE" in BS.wording(r)["line"] and "X-OPERATOR-MODE:PRACTICE" in BS.ics(r)
    assert BS.account_fingerprint({"calendar_id": "x", "refresh_token": "secret"}, "practice") == ("practice", "practice")
    a = BS.account_fingerprint({"calendar_id": "x", "client_id": "c", "refresh_token": "tok-1"}); b = BS.account_fingerprint({"calendar_id": "x", "client_id": "c", "refresh_token": "tok-2"})
    assert a[0] == b[0] == "x" and a[1] != b[1] and "tok-1" not in a[1] and len(a[1]) == 16

def test_tenant_isolation_of_bookings():
    a, b = tenant(), tenant()
    with tenancy.use(a): r = _req()
    with tenancy.use(b):
        assert BS.get(r["id"]) is None and BS.list_bookings() == [] and not BS.reminders_allowed(r["id"])
        assert _req()["state"] == "requested"                                              # same slot, other workspace: no collision across tenants
    with tenancy.use(a): assert [x["id"] for x in BS.list_bookings()] == [r["id"]] and BS.list_bookings(attendee="SAM@example.com")[0]["id"] == r["id"]
