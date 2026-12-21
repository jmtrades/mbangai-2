"""DEMO accounts only. No test in this module uses a real transport."""
import datetime as dt

import pytest

from operator_ai import booking_state, exec_hub as hub, member_booking, tenancy
from operator_ai.areas import booking, email_send
from tests.exec_fakes import OWNER, net, tenant  # noqa: F401

CAL = {"client_id": "demo", "client_secret": "demo", "refresh_token": "demo", "calendar_id": "primary"}
MAIL = {**CAL, "provider": "gmail", "from_email": "sender@example.invalid"}
START = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=4)).replace(microsecond=0)
GUEST = {"email": "guest@example.invalid", "start": START.isoformat(), "notify": False}
FREE = {"calendars": {"primary": {"busy": []}}}
G = "https://www.googleapis.com/auth/"


class Wire:
    mode = "live"

    def __init__(self, reply, token=None):
        self.token = {"access_token": "demo"} if token is None else token
        self.reply = reply
        self.calls = []

    def req(self, method, url, **kw):
        self.calls.append(url)
        if url.endswith("/token"):
            return self.token
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


@pytest.mark.parametrize("reply", [
    {}, {"calendars": {}}, {"calendars": {"other": {"busy": []}}},
    {"calendars": {"primary": {}}}, {"calendars": {"primary": {"busy": None}}},
    {"calendars": {"primary": {"busy": [], "errors": [{"reason": "private-diagnostic"}]}}},
    {"error": "private-diagnostic", **FREE},
    {"calendars": {"primary": {"busy": [{"start": START.isoformat(), "end": START.isoformat()}]}}},
    {"calendars": {"primary": {"busy": [{"start": "2026-01-01", "end": "2026-01-02"}]}}},
])
def test_unconfirmed_availability_blocks_connection_and_offer(monkeypatch, reply):
    wire = Wire(reply)
    monkeypatch.setattr(hub, "Http", lambda *a: wire)
    ok, note = booking._t(CAL)
    assert not ok and "private-diagnostic" not in note
    with pytest.raises(hub.ExError):
        booking.busy(wire, {"mode": "live", "conn": CAL}, {}, START, START + dt.timedelta(minutes=30))


def test_approval_is_not_permission_to_guess_a_free_slot(net):
    net.on("POST", "/token", {"access_token": "demo"})
    net.on("POST", "/freeBusy", {"calendars": {}})
    net.on("POST", "/events", {"id": "should-never-run"})
    with tenancy.use(tenant("google_calendar", CAL, live=True, area="booking")):
        card = booking.propose_book(GUEST, OWNER)
        assert card["status"] == "awaiting" and not net.calls
        outcome = hub.decide(card["id"], "approved", OWNER)
        assert not any(url.endswith("/events") for url in net.urls())
        assert outcome["status"] == "failed"
        assert not any(booking_state.reminders_allowed(b) for b in booking_state.list_bookings())


@pytest.mark.parametrize("reply", [
    {}, {"email": MAIL["from_email"], "email_verified": False}, {"email": "private@example.invalid"},
    {"error": "private-diagnostic", "email": MAIL["from_email"]}, hub.ExError("private-diagnostic"),
])
def test_failed_mailbox_lookup_does_not_verify_sender(monkeypatch, reply):
    wire = Wire(reply)
    monkeypatch.setattr(hub, "Http", lambda *a: wire)
    ok, note = email_send._t_email(MAIL)
    assert not ok and "private" not in note and "@" not in note
    assert len(wire.calls) == 2 and wire.calls[-1].endswith("/userinfo")


@pytest.mark.parametrize("token", [
    {}, {"access_token": True}, {"access_token": "  "}, {"access_token": "bad\nvalue"},
    {"access_token": "demo", "error": "private-diagnostic"},
    {"access_token": "demo", "expires_in": 0}, {"access_token": "demo", "expires_in": -1},
    {"access_token": "demo", "scope": "openid email " + G + "drive.file"},
])
@pytest.mark.parametrize("adapter", [booking._tok, email_send._gmail_headers])
def test_unusable_token_stops_before_account_request(adapter, token):
    wire = Wire({}, token)
    with pytest.raises(hub.ExError) as err:
        adapter(wire, MAIL)
    assert err.value.kind in {"auth", "permission"} and len(wire.calls) == 1


@pytest.mark.parametrize("reply", [{}, {"id": "  "}, {"id": False}, {"id": "m", "error": {}}])
def test_missing_mail_receipt_is_unknown_never_resent(monkeypatch, reply):
    wire = Wire(reply)
    monkeypatch.setattr(email_send, "_https_unsub", lambda *a: "")
    with pytest.raises(hub.ExError) as err:
        email_send.send_one(wire, MAIL, "live", GUEST["email"], "DEMO", "DEMO")
    assert err.value.kind == "unknown" and not err.value.retry
    assert wire.calls.count(email_send.GM) == 1


@pytest.mark.parametrize("answer", [
    {"status": "done", "mode": "practice", "result": {"rows": [{"when": "demo", "start": "demo"}]}},
    {"status": "failed", "error": {"message": "private-diagnostic"}},
])
def test_member_falls_back_to_own_link_without_internal_errors(monkeypatch, answer):
    monkeypatch.setattr(member_booking, "calendar_live", lambda: True)
    monkeypatch.setattr(member_booking, "booking_link", lambda *a: "https://example.invalid/book")
    monkeypatch.setattr(hub, "propose", lambda *a: answer)
    result = member_booking.offer(user=OWNER)
    assert result["mode"] == "link" and not result["slots"]
    assert "private" not in result["note"] and "isn't connected" not in result["note"]
    assert result["link"] in member_booking.lead_ask(result)


def test_refresh_grants_and_identity_are_enough_for_read_only_check(monkeypatch):
    grants = {"access_token": "demo", "scope": f"openid email {G}gmail.send"}
    wire = Wire({"email": MAIL["from_email"].upper(), "email_verified": True}, grants)
    monkeypatch.setattr(hub, "Http", lambda *a: wire)
    assert email_send._t_email(MAIL)[0]
    assert not any(url.endswith("/send") for url in wire.calls)
    cal = Wire(FREE, {"access_token": "demo", "scope": f"{G}calendar.freebusy {G}calendar.events.owned"})
    monkeypatch.setattr(hub, "Http", lambda *a: cal)
    assert booking._t(CAL)[0]
    assert not any(url.endswith("/events") for url in cal.calls)


@pytest.mark.parametrize("reply", [
    {"id": "event", "status": "cancelled"}, {"id": "event", "status": "tentative"},
    {"id": "event", "attendees": [{"email": "wrong@example.invalid"}]},
    {"id": "event", "start": {"dateTime": (START + dt.timedelta(days=1)).isoformat()}},
    {"id": "event", "end": {"dateTime": START.isoformat()}},
    {"id": "event", "error": "private-diagnostic"}, [], {"id": " "},
])
def test_conflicting_receipt_holds_booking_without_reminders(net, reply):
    net.on("POST", "/token", {"access_token": "demo"})
    net.on("POST", "/freeBusy", FREE)
    net.on("POST", "/events", reply)
    with tenancy.use(tenant("google_calendar", CAL, live=True, area="booking")):
        card = booking.propose_book(GUEST, OWNER)
        assert card["status"] == "awaiting" and not net.calls
        outcome = hub.decide(card["id"], "approved", OWNER)
        assert outcome["status"] == "unknown"
        row, = booking_state.list_bookings()
        assert row["state"] == "unknown" and not booking_state.reminders_allowed(row)
        assert booking_state.confirmed_ics(row) is None
        assert len([url for url in net.urls() if url.endswith("/events")]) == 1


def test_no_notification_choice_survives_move_and_cancel(net):
    net.on("POST", "/token", {"access_token": "demo"})
    net.on("POST", "/freeBusy", FREE)
    net.on("POST", "/events", {"id": "event", "status": "confirmed"})
    net.on("PATCH", "/events/event", {"id": "event", "status": "confirmed"})
    net.on("DELETE", "/events/event", {})
    with tenancy.use(tenant("google_calendar", CAL, live=True, area="booking")):
        card = booking.propose_book(GUEST, OWNER)
        result = hub.decide(card["id"], "approved", OWNER)
        bid = result["result"]["booking_id"]
        move = booking.propose_reschedule(bid, START + dt.timedelta(days=1), OWNER, notify=False)
        assert move["status"] == "awaiting" and not net.urls("PATCH")
        assert "Nobody is notified" in move["summary"]["text"]
        assert hub.decide(move["id"], "approved", OWNER)["status"] == "done"
        cancel = booking.propose_cancel(bid, OWNER, notify=False)
        assert cancel["status"] == "awaiting" and not net.urls("DELETE")
        assert "Nobody is notified" in cancel["summary"]["text"]
        assert hub.decide(cancel["id"], "approved", OWNER)["status"] == "done"
        writes = [c for c in net.calls if "/events" in c["url"]]
        assert [c["method"] for c in writes] == ["POST", "PATCH", "DELETE"]
        assert all(c["params"]["sendUpdates"] == "none" for c in writes)


def test_partial_batch_never_replays_confirmed_message(monkeypatch):
    recipients = ["one@example.invalid", "two@example.invalid", "three@example.invalid"]
    calls = []

    def deliver(h, c, mode, to, subject, body):
        calls.append(to)
        if len(calls) == 2:
            raise hub.ExError("interrupted", kind="network", retry=True)
        return "accepted"

    monkeypatch.setattr(email_send, "suppressed", set)
    monkeypatch.setattr(email_send, "footer", lambda *a: "")
    monkeypatch.setattr(email_send, "send_one", deliver)
    with pytest.raises(hub.ExError) as err:
        email_send._send_batch(None, {"to": recipients}, {"mode": "live", "conn": MAIL}, "DEMO", "DEMO")
    assert calls == recipients[:2]
    assert err.value.kind == "unknown" and not err.value.retry
    assert "1 of 3" in str(err.value) and "@" not in str(err.value)


def test_unstamped_calendar_response_cannot_supply_slots(monkeypatch):
    result = {"status": "done", "result": {"rows": [{"when": "demo", "start": "demo"}]}}
    monkeypatch.setattr(hub, "propose", lambda *a: result)
    with pytest.raises(RuntimeError):
        member_booking.read_slots(user=OWNER)


def test_never_invite_is_rechecked_at_approval_before_calendar_access(net):
    from operator_ai import settings

    with tenancy.use(tenant("google_calendar", CAL, live=True, area="booking")):
        card = booking.propose_book({**GUEST, "notify": True}, OWNER)
        assert card["status"] == "awaiting"
        settings.put("calendar_blocked_attendees", [GUEST["email"].upper()], OWNER["username"])
        refused = hub.decide(card["id"], "approved", OWNER)
        assert refused["status"] == "failed" and refused["error"]["kind"] == "permission"
        assert not net.calls and not booking_state.list_bookings()


def test_member_offer_requires_real_live_execution_and_reads_only(net):
    net.on("POST", "/token", {"access_token": "demo"})
    net.on("POST", "/freeBusy", FREE)
    with tenancy.use(tenant("google_calendar", CAL, live=True, area="booking")):
        result = member_booking.offer(n=2, user=OWNER["username"])
        assert result["mode"] == "calendar" and len(result["slots"]) == 2
        assert len(set(result["starts"])) == 2
        assert not booking_state.list_bookings()
        assert len(net.calls) == 2 and net.urls()[-1].endswith("/freeBusy")


def test_uncertain_move_never_confirms_a_conflicting_slot(net):
    net.on("POST", "/token", {"access_token": "demo"})
    net.on("POST", "/freeBusy", FREE)
    net.on("POST", "/events", {"id": "event", "status": "confirmed"})
    net.on("PATCH", "/events/event", {"id": "event", "start": {"dateTime": START.isoformat()}})
    with tenancy.use(tenant("google_calendar", CAL, live=True, area="booking")):
        card = booking.propose_book(GUEST, OWNER)
        bid = hub.decide(card["id"], "approved", OWNER)["result"]["booking_id"]
        move = booking.propose_reschedule(bid, START + dt.timedelta(days=1), OWNER, notify=False)
        assert hub.decide(move["id"], "approved", OWNER)["status"] == "unknown"
        assert booking_state.get(bid)["state"] == "unknown"
        assert not booking_state.reminders_allowed(bid)
        assert len(net.urls("PATCH")) == 1


def test_unconfirmed_cancellation_does_not_report_cancelled_or_send_again(net):
    net.on("POST", "/token", {"access_token": "demo"})
    net.on("POST", "/freeBusy", FREE)
    net.on("POST", "/events", {"id": "event", "status": "confirmed"})
    net.on("DELETE", "/events/event", {"error": "private-diagnostic"})
    with tenancy.use(tenant("google_calendar", CAL, live=True, area="booking")):
        card = booking.propose_book(GUEST, OWNER)
        bid = hub.decide(card["id"], "approved", OWNER)["result"]["booking_id"]
        cancel = booking.propose_cancel(bid, OWNER, notify=False)
        for _ in range(2):
            assert hub.decide(cancel["id"], "approved", OWNER)["status"] == "unknown"
        assert booking_state.get(bid)["state"] == "unknown"
        assert not booking_state.reminders_allowed(bid)
        assert len(net.urls("DELETE")) == 1
