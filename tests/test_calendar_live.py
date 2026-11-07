"""Google Calendar path (operator_ai/live/gcal.py) against a fake Google at the network boundary."""
import datetime as dt, uuid, pytest
from operator_ai import tenancy, settings, connections
from operator_ai.live import gcal, net
from tests.fakes import Wire

NOW = dt.datetime(2026, 10, 26, 8, 0, tzinfo=dt.timezone.utc)      # a Monday
@pytest.fixture
def wire():
    w = Wire().install(); yield w; Wire.uninstall()
def mk(wire, live=True, busy=()):
    t = f"g{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Cal Co")
    rt = f"1//{uuid.uuid4().hex}"; wire.google.add_account(rt, "csecret", busy=busy)
    with tenancy.use(t):
        connections.save("google_calendar", {"client_id": "cid.apps.googleusercontent.com", "client_secret": "csecret", "refresh_token": rt}, "test")
        settings.put("live_calendar_enabled", live, "test")
    return t

def test_default_is_local_and_offline(wire):
    t = f"g{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Off")
    with tenancy.use(t):
        assert gcal.for_tenant().mode == "local" and not gcal.gates()["ok"]
        assert len(gcal.offer_slots(gcal.for_tenant(), n=3, now=NOW)) == 3
    t2 = mk(wire, live=False)
    with tenancy.use(t2): assert gcal.for_tenant().mode == "local"          # creds alone are not enough: switch is OFF
    assert wire.google.requests == []

def test_never_invite_list():
    t = f"g{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Block")
    with tenancy.use(t):
        for e in ("jmtrades1990@gmail.com", "JM.Trades1990+x@gmail.com", "juniorcontentai@googlemail.com", "Junior.ContentAI@gmail.com", "not-an-email"):
            with pytest.raises(gcal.BlockedAttendee): gcal.check_attendee(e)
        settings.put("calendar_blocked_attendees", [], "t")             # even emptied, the hardcoded list holds
        with pytest.raises(gcal.BlockedAttendee): gcal.check_attendee("jmtrades1990@gmail.com")
        settings.put("calendar_blocked_attendees", ["james@example.com"], "t")
        with pytest.raises(gcal.BlockedAttendee): gcal.check_attendee("James@Example.com")
        assert gcal.check_attendee("Lead@Example.org") == "lead@example.org"

def test_slots_skip_busy_and_respect_hours(wire):
    busy = [{"start": "2026-10-27T10:00:00Z", "end": "2026-10-27T12:00:00Z"}]           # Tue 11:00-13:00 UK (BST ended 25 Oct -> UTC)
    t = mk(wire, busy=busy)
    with tenancy.use(t):
        cal = gcal.for_tenant(); assert cal.mode == "google"
        s = gcal.offer_slots(cal, n=4, now=NOW)
    starts = [x["start"] for x in s]
    assert "2026-10-26T10:00:00Z" not in starts                         # < 12h ahead
    assert "2026-10-27T10:00:00Z" not in starts and "2026-10-27T11:00:00Z" not in starts
    assert all(x["label"].endswith("UK") for x in s)
    fb = [r for r in wire.google.requests if r["path"].endswith("/freeBusy")]
    assert len(fb) == 1 and "Authorization" not in str(fb[0])

def test_create_event_sends_invite_once_and_is_idempotent(wire):
    t = mk(wire)
    with tenancy.use(t):
        cal = gcal.for_tenant(); eid = gcal.event_id(t, "booking-1")
        st = dt.datetime(2026, 10, 28, 14, tzinfo=dt.timezone.utc)
        a = cal.create_event(eid, "Call", "d", st, st + dt.timedelta(minutes=30), "Europe/London", "lead@example.org")
        b = cal.create_event(eid, "Call", "d", st, st + dt.timedelta(minutes=30), "Europe/London", "lead@example.org")
    assert a["invite_sent"] and not a["duplicate"] and b["duplicate"] and not b["invite_sent"]
    ins = wire.google.inserts(); assert len(ins) == 2 and all(r["query"]["sendUpdates"] == "all" for r in ins)
    ev = ins[0]["json"]
    assert ev["reminders"]["useDefault"] is False and {"method": "email", "minutes": 1440} in ev["reminders"]["overrides"]
    assert ev["attendees"] == [{"email": "lead@example.org"}] and ev["guestsCanInviteOthers"] is False
    assert len(next(iter(wire.google.accounts.values()))["events"]) == 1

def test_event_ids_are_valid_and_tenant_specific():
    a, b = gcal.event_id("t-one", "booking-1"), gcal.event_id("t-two", "booking-1")
    assert a != b and set(a) <= set("0123456789abcdefghijklmnopqrstuv") and 5 <= len(a) <= 1024

def test_bad_refresh_token_is_an_error_not_a_leak(wire):
    t = mk(wire)
    with tenancy.use(t):
        connections.save("google_calendar", {"refresh_token": "1//revoked-token-value"}, "t")
        with pytest.raises(net.LiveError) as e: gcal.offer_slots(gcal.for_tenant(), now=NOW)
    assert "revoked-token-value" not in str(e.value)

def test_google_5xx_retried_for_freebusy(wire):
    t = mk(wire)
    with tenancy.use(t):
        cal = gcal.for_tenant(); cal._token()
        wire.google.fail_next = [(503, {"error": {}}, None), (500, {"error": {}}, None)]
        assert gcal.offer_slots(cal, n=1, now=NOW)

def test_local_calendar_conflicts_and_idempotency():
    t = f"g{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Local")
    with tenancy.use(t):
        cal = gcal.for_tenant(); st = dt.datetime(2026, 10, 28, 14, tzinfo=dt.timezone.utc); en = st + dt.timedelta(minutes=30)
        assert gcal.is_free(cal, st, en)
        r1 = cal.create_event("abc12", "s", "d", st, en, "Europe/London", "x@example.org"); r2 = cal.create_event("abc12", "s", "d", st, en, "Europe/London", "x@example.org")
        assert not r1["duplicate"] and r2["duplicate"] and not r1["invite_sent"]
        assert not gcal.is_free(cal, st, en)

def test_cancel_and_move_events_local_and_google(wire):
    t = f"g{uuid.uuid4().hex[:8]}"; tenancy.provision(t, "Local")
    with tenancy.use(t):
        cal = gcal.for_tenant(); st = dt.datetime(2026, 11, 18, 14, tzinfo=dt.timezone.utc); en = st + dt.timedelta(minutes=30)
        cal.create_event("mv123", "s", "d", st, en, "Europe/London", "x@example.org")
        assert not gcal.is_free(cal, st, en)
        m = cal.update_event("mv123", st + dt.timedelta(hours=2), en + dt.timedelta(hours=2), "Europe/London")
        assert m["id"] == "mv123" and gcal.is_free(cal, st, en) and not gcal.is_free(cal, st + dt.timedelta(hours=2), en + dt.timedelta(hours=2))
        c = cal.delete_event("mv123"); assert c["status"] == "cancelled" and not c["already_gone"] and not c["cancel_sent"]
        assert gcal.is_free(cal, st + dt.timedelta(hours=2), en + dt.timedelta(hours=2)) and cal.delete_event("mv123")["already_gone"]
    g = mk(wire)
    with tenancy.use(g):
        cal = gcal.for_tenant(); eid = gcal.event_id(g, "booking-9"); st = dt.datetime(2026, 11, 18, 14, tzinfo=dt.timezone.utc)
        cal.create_event(eid, "Call", "d", st, st + dt.timedelta(minutes=30), "Europe/London", "lead@example.org")
        r = cal.delete_event(eid)
    assert r["status"] == "cancelled" and r["cancel_sent"] and r["mode"] == "google"
    dl = [x for x in wire.google.requests if x["method"] == "DELETE"]
    assert len(dl) == 1 and dl[0]["path"].endswith(f"/events/{eid}") and dl[0]["query"]["sendUpdates"] == "all"
