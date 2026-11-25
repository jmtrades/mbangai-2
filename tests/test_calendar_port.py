"""W1.1: one calendar port for every booking flow (Google / GoHighLevel / Demo), booking only on approval.

Frozen clock throughout (every call takes `now`, the apply path reads calendar_port._now). Nothing leaves the process: the Demo
calendar is local, the Google adapter runs against a recorded fake transport."""
import datetime as dt, json, logging, pathlib, re
from zoneinfo import ZoneInfo

import pytest

from operator_ai import db, calendar_port as CP
from operator_ai.live import gcal

UTC = dt.timezone.utc
NOW = dt.datetime(2026, 11, 25, 12, 0, tzinfo=UTC)     # a Wednesday
ROOT = pathlib.Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    db.init()
    CP.init()
    db.x("DELETE FROM calendar_port_bookings")
    db.x("DELETE FROM calendar_events")
    db.x("DELETE FROM queue WHERE agent IN ('calendar_port','test_port')")
    monkeypatch.setattr(CP, "_now", lambda: NOW)
    yield


def _dt(s): return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


# ------------------------------------------------------------------ resolver + labels
def test_resolver_defaults_to_the_demo_calendar_and_says_so():
    cal = CP.for_tenant()
    assert cal.kind == "demo" and cal.demo is True
    assert CP.source_label() == "Demo calendar"
    st = CP.status()
    assert st["kind"] == "demo" and st["demo"] is True and st["label"] == "Demo calendar"
    assert st["note"] == "Demo calendar: bookings are practice only"


def test_resolver_order_google_then_ghl_then_demo(monkeypatch):
    monkeypatch.setattr(CP, "_google_ready", lambda: True)
    monkeypatch.setattr(CP, "_ghl_ready", lambda: True)
    monkeypatch.setattr(CP, "_google_adapter", lambda tenant: CP.GoogleCalendarAdapter(object(), tenant))
    assert CP.for_tenant().kind == "google"
    monkeypatch.setattr(CP, "_google_ready", lambda: False)
    assert CP.for_tenant().kind == "ghl"
    monkeypatch.setattr(CP, "_ghl_ready", lambda: False)
    assert CP.for_tenant().kind == "demo"


# ------------------------------------------------------------------ slots
@pytest.mark.parametrize("tz", ["Europe/London", "America/New_York", "Australia/Sydney"])
def test_slots_keep_the_window_the_zone_weekdays_and_the_demo_busy_blocks(tz):
    z = ZoneInfo(tz)
    slots = CP.free_slots(n=40, duration_min=30, tz=tz, window_days=10, now=NOW)
    assert len(slots) == 40
    cal = CP.for_tenant()
    busy = cal.busy(NOW, NOW + dt.timedelta(days=12), tz=tz)
    assert busy, "the demo calendar has seeded DEMO busy blocks"
    for s in slots:
        assert s.demo is True and s.source == "Demo calendar" and s.tz == tz
        a, b = _dt(s.start).astimezone(z), _dt(s.end).astimezone(z)
        assert a > NOW and (b - a) == dt.timedelta(minutes=30)
        assert a.weekday() < 5, s.label
        assert a.hour >= 9 and (b.hour, b.minute) <= (17, 0) and b.date() == a.date(), s.label
        assert not any(bs < b and be > a for bs, be in busy), f"{s.label} overlaps a busy block"
    assert [s.start for s in slots] == sorted(s.start for s in slots)


def test_slots_skip_times_already_booked():
    first = CP.free_slots(n=1, now=NOW)[0]
    gcal.LocalCalendar().create_event("held1", "Held", "", _dt(first.start), _dt(first.end), first.tz, "a@example.com")
    again = CP.free_slots(n=1, now=NOW)[0]
    assert again.start != first.start


# ------------------------------------------------------------------ approval-only booking
def _propose(**kw):
    slot = kw.pop("slot", None) or CP.free_slots(n=1, now=NOW)[0]
    return slot, CP.propose(slot, kw.pop("attendee", "lead.one@example.com"), kw.pop("title", "Intro call"), agent="test_port", **kw)


def test_propose_queues_a_pending_calendar_book_item_and_books_nothing():
    slot, qid = _propose()
    row = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    assert row["status"] == "pending" and row["kind"] == "calendar-book" and row["channel"] == "Demo calendar"
    assert "placeholder" not in (row["channel"] + row["subject"] + row["body"]).lower()
    assert row["demo"] == 1
    assert db.q("SELECT COUNT(*) c FROM calendar_events", one=True)["c"] == 0
    assert db.q("SELECT COUNT(*) c FROM calendar_port_bookings", one=True)["c"] == 0


@pytest.mark.real_guard
def test_apply_without_approval_is_refused():
    slot, qid = _propose()
    with pytest.raises(CP.NotApproved):
        CP.apply(qid, by="owner")
    assert db.q("SELECT COUNT(*) c FROM calendar_events", one=True)["c"] == 0
    db.decide(qid, "rejected", by="owner")
    with pytest.raises(CP.NotApproved):
        CP.apply(qid, by="owner")
    assert db.q("SELECT COUNT(*) c FROM calendar_events", one=True)["c"] == 0


def test_approved_booking_lands_once_even_when_apply_runs_twice_and_cancel_removes_it():
    slot, qid = _propose()
    db.decide(qid, "approved", by="owner")                      # the approval itself applies the booking
    ev = db.q("SELECT * FROM calendar_events WHERE status!='cancelled'")
    assert len(ev) == 1 and ev[0]["start"] == slot.start and ev[0]["attendee"] == "lead.one@example.com"
    b1 = CP.apply(qid, by="owner"); b2 = CP.apply(qid, by="owner")   # retries / double tap
    assert b1["id"] == b2["id"] == ev[0]["id"] and b2["duplicate"] is True
    assert db.q("SELECT COUNT(*) c FROM calendar_events WHERE status!='cancelled'", one=True)["c"] == 1
    assert db.q("SELECT COUNT(*) c FROM audit WHERE action='calendar_booked' AND target=?", (f"queue:{qid}",), one=True)["c"] == 1
    rec = CP.booking_for(qid)
    assert rec["status"] == "booked" and rec["booking_id"] == ev[0]["id"] and rec["demo"] == 1 and rec["invite_sent"] == 0
    meta = json.loads(db.q("SELECT meta FROM queue WHERE id=?", (qid,), one=True)["meta"])
    assert meta["booking_id"] == ev[0]["id"] and meta["rollback"] == "cancel"
    out = CP.cancel_booking(qid, by="owner")
    assert out["status"] == "cancelled"
    assert db.q("SELECT COUNT(*) c FROM calendar_events WHERE status!='cancelled'", one=True)["c"] == 0
    assert CP.booking_for(qid)["status"] == "cancelled"
    assert db.q("SELECT COUNT(*) c FROM audit WHERE action='calendar_cancelled' AND target=?", (f"queue:{qid}",), one=True)["c"] == 1


def test_slot_taken_between_proposal_and_approval_reproposes_and_never_double_books():
    slot, qid = _propose()
    gcal.LocalCalendar().create_event("someone-else", "Other call", "", _dt(slot.start), _dt(slot.end), slot.tz, "other@example.com")
    db.decide(qid, "approved", by="owner")
    with pytest.raises(gcal.SlotTaken):
        CP.apply(qid, by="owner")
    rows = db.q("SELECT * FROM calendar_events WHERE status!='cancelled'")
    assert [r["id"] for r in rows] == ["someone-else"]
    rec = CP.booking_for(qid)
    assert rec["status"] == "slot_taken" and rec["reproposed_queue_id"]
    new = db.q("SELECT * FROM queue WHERE id=?", (rec["reproposed_queue_id"],), one=True)
    assert new["status"] == "pending" and new["kind"] == "calendar-book"
    nm = json.loads(new["meta"])["calendar_port"]
    assert nm["slot"]["start"] != slot.start and nm["attendee"] == "lead.one@example.com"
    assert len(db.q("SELECT id FROM queue WHERE kind='calendar-book' AND status='pending' AND agent='test_port'")) == 1   # one new proposal, not one per retry


def test_same_idempotency_key_is_one_booking_through_the_port():
    slot = CP.free_slots(n=1, now=NOW)[0]
    a = CP.book(None, slot, "lead.two@example.com", "Call", "key-1")
    b = CP.book(None, slot, "lead.two@example.com", "Call", "key-1")
    assert a.id == b.id and a.duplicate is False and b.duplicate is True and a.demo is True and a.invite_sent is False
    assert db.q("SELECT COUNT(*) c FROM calendar_events", one=True)["c"] == 1
    CP.cancel(None, a.id)
    assert db.q("SELECT status FROM calendar_events WHERE id=?", (a.id,), one=True)["status"] == "cancelled"


# ------------------------------------------------------------------ show-up kit
def test_show_up_kit_is_four_pending_drafts_and_nothing_is_sent():
    lead = {"name": "Dana Example", "email": "dana@example.com", "answers": {"goal": "Ten new clients a month", "blocker": "No consistent lead flow"},
            "grade": "A", "grade_quotes": ["Ten new clients a month"], "crm_notes": ["Asked about onboarding time"]}
    slot, qid = _propose(attendee="dana@example.com", lead=lead)
    assert db.q("SELECT COUNT(*) c FROM queue WHERE agent='calendar_port'", one=True)["c"] == 0       # nothing before approval
    db.decide(qid, "approved", by="owner")
    kit = db.q("SELECT * FROM queue WHERE agent='calendar_port' ORDER BY id")
    assert len(kit) == 4 and all(k["status"] == "pending" for k in kit), [(k["kind"], k["status"]) for k in kit]
    kinds = [k["kind"] for k in kit]
    assert kinds == ["show-up reminder (24h)", "show-up reminder (1h)", "pre-call dossier", "proposal draft"]
    assert all(json.loads(k["meta"])["booking_queue_id"] == qid for k in kit)
    dossier = kit[2]["body"]
    assert "Ten new clients a month" in dossier and "Grade: A" in dossier and "Asked about onboarding time" in dossier
    prop = kit[3]["body"]
    assert "Payment link: added by the owner" in prop and "http" not in prop.lower()
    send_at = [json.loads(k["meta"]).get("send_at") for k in kit[:2]]
    assert _dt(slot.start) - _dt(send_at[0]) == dt.timedelta(hours=24) and _dt(slot.start) - _dt(send_at[1]) == dt.timedelta(hours=1)
    CP.apply(qid, by="owner")                                                                       # a retry queues no second kit
    assert db.q("SELECT COUNT(*) c FROM queue WHERE agent='calendar_port'", one=True)["c"] == 4
    assert db.q("SELECT COUNT(*) c FROM queue WHERE agent='calendar_port' AND status NOT IN ('pending')", one=True)["c"] == 0


# ------------------------------------------------------------------ Google adapter on a fake transport
class _Resp:
    def __init__(self, j): self._j = j
    def json(self): return self._j


def test_google_adapter_sends_the_right_bodies_and_never_logs_the_token(monkeypatch, caplog):
    calls = []
    SECRET_BITS = ("test_dummy_refresh", "test_dummy_secret", "test_dummy_access")
    busy_start = dt.datetime(2026, 11, 26, 9, 0, tzinfo=UTC)

    def fake(method, url, **kw):
        calls.append({"method": method, "url": url, **kw})
        if url == gcal.TOKEN_URL: return _Resp({"access_token": "test_dummy_access", "expires_in": 3600})
        if url.endswith("/freeBusy"):
            return _Resp({"calendars": {"primary": {"busy": [{"start": gcal._iso(busy_start), "end": gcal._iso(busy_start + dt.timedelta(hours=3))}]}}})
        if url.endswith("/events") and method == "POST": return _Resp({"id": kw["json"]["id"], "status": "confirmed", "htmlLink": "https://calendar.example.com/e/1"})
        return _Resp({})

    monkeypatch.setattr(gcal.net, "request", fake)
    caplog.set_level(logging.DEBUG)
    g = gcal.GoogleCalendar({"refresh_token": "test_dummy_refresh", "client_secret": "test_dummy_secret", "client_id": "cid"}, tenant="t1")
    ad = CP.GoogleCalendarAdapter(g, "t1")
    assert ad.kind == "google" and ad.demo is False and ad.source_label() == "Google Calendar"
    slots = ad.free_slots(n=3, duration_min=30, tz="Europe/London", window_days=5, now=NOW)
    fb = [c for c in calls if c["url"].endswith("/freeBusy")][0]
    assert fb["method"] == "POST" and fb["json"]["items"] == [{"id": "primary"}]
    assert _dt(fb["json"]["timeMin"]) == NOW and _dt(fb["json"]["timeMax"]) > NOW + dt.timedelta(days=5)
    assert fb["headers"]["Authorization"] == "Bearer test_dummy_access"
    assert all(not (busy_start < _dt(s.end) and busy_start + dt.timedelta(hours=3) > _dt(s.start)) for s in slots)
    assert _dt(slots[0].start) == dt.datetime(2026, 11, 26, 12, 0, tzinfo=UTC) and slots[0].demo is False
    with pytest.raises(CP.NotApproved):                                   # a live calendar never books without an approved item
        ad.book(slots[0], "lead.three@example.com", "Intro call", "q-77")
    pend = db.enqueue(None, "test_port", "calendar-book", "Google Calendar", "lead.three@example.com", "Book: Intro call", "Intro call", {"prospect_facing": False})
    with pytest.raises(CP.NotApproved):
        ad.book(slots[0], "lead.three@example.com", "Intro call", "q-77", approval=pend)          # pending is not approved
    assert [c for c in calls if c["url"].endswith("/events")] == []
    db.x("UPDATE queue SET status='approved' WHERE id=?", (pend,))
    bk = ad.book(slots[0], "lead.three@example.com", "Intro call", "q-77", approval=pend)
    ins = [c for c in calls if c["url"].endswith("/events") and c["method"] == "POST"][0]
    body = ins["json"]
    assert body["id"] == gcal.event_id("t1", "q-77") and body["summary"] == "Intro call"
    assert body["attendees"] == [{"email": "lead.three@example.com"}]
    assert body["start"] == {"dateTime": slots[0].start, "timeZone": "Europe/London"} and body["end"]["dateTime"] == slots[0].end
    assert ins["params"] == {"sendUpdates": "all"} and ins["idempotent"] is True
    assert bk.id == body["id"] and bk.invite_sent is True and bk.demo is False and bk.source == "Google Calendar"
    ad.cancel(bk.id)
    dele = [c for c in calls if c["method"] == "DELETE"][0]
    assert dele["url"].endswith("/events/" + bk.id)
    seen = caplog.text + repr(bk) + repr(slots)
    assert not any(s in seen for s in SECRET_BITS)
    with pytest.raises(gcal.BlockedAttendee):
        ad.book(slots[1], "not-an-email", "Intro call", "q-78", approval=pend)


# ------------------------------------------------------------------ no placeholder slot source left
def test_no_calendar_placeholder_left_in_the_code():
    rx = re.compile(r"calendar \(placeholder\)|Calendar PLACEHOLDER|\"calendar\": \"placeholder\"|placeholder \(\{type\(e\)")
    hits = []
    for p in (ROOT / "operator_ai").rglob("*.py"):
        for i, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if rx.search(line): hits.append(f"{p.relative_to(ROOT)}:{i}")
    assert hits == []


def test_every_old_slot_source_now_reads_the_port(monkeypatch):
    from operator_ai.agents import common
    from operator_ai import voice_agent, goals
    seen = []
    real = CP.free_slots
    def spy(*a, **k):
        seen.append(k.get("n") or (a[1] if len(a) > 1 else None)); return real(*a, **k)
    monkeypatch.setattr(CP, "free_slots", spy)
    labels = common.next_slots(2)
    assert len(labels) == 2 and all(isinstance(x, str) for x in labels)
    vs = voice_agent._slots()
    assert len(vs) == 2 and all(s["label"] and s["start"] for s in vs)
    gs, src = goals._slots()
    assert len(gs) == 2 and src == "calendar:demo"
    assert len(seen) == 3


# ------------------------------------------------------------------ HTTP: owner-only approval, the calendar in use, cancel
def test_http_owner_only_approval_names_the_calendar_and_cancel_is_the_rollback():
    from tests.test_parity_v3 import client
    o = client("owner")
    st = o.get("/api/calendar/port").json()
    assert st["kind"] == "demo" and st["note"] == "Demo calendar: bookings are practice only" and st["practice"] is True and "demo" not in st
    assert len(st["slots"]) == 2 and all(s["practice"] is True and "demo" not in s and s["source"] == "Demo calendar" for s in st["slots"])
    slot, qid = _propose()
    assert client("setter").post(f"/api/queue/{qid}/decide", json={"decision": "approved"}).status_code == 403
    assert client("setter").post(f"/api/queue/{qid}/cancel-booking").status_code == 403
    assert o.post(f"/api/queue/{qid}/cancel-booking").status_code == 409                    # nothing booked yet
    d = o.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}).json()
    assert d["status"] == "approved" and "Demo calendar" in d["delivery"] and "practice" in d["delivery"] and "nobody was invited" in d["delivery"].lower()
    assert db.q("SELECT COUNT(*) c FROM calendar_events WHERE status!='cancelled'", one=True)["c"] == 1
    c = o.post(f"/api/queue/{qid}/cancel-booking").json()
    assert c["ok"] is True and c["status"] == "cancelled"
    assert db.q("SELECT COUNT(*) c FROM calendar_events WHERE status!='cancelled'", one=True)["c"] == 0
    assert o.post("/api/queue/999999/cancel-booking").status_code == 404


def test_http_slot_taken_on_approval_says_so_and_points_at_the_new_proposal():
    from tests.test_parity_v3 import client
    o = client("owner")
    slot, qid = _propose()
    gcal.LocalCalendar().create_event("someone-else", "Other call", "", _dt(slot.start), _dt(slot.end), slot.tz, "other@example.com")
    d = o.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}).json()
    assert d["delivery_ok"] is False and "no longer free" in d["delivery"] and "new time is waiting" in d["delivery"]
    assert db.q("SELECT COUNT(*) c FROM calendar_events WHERE status!='cancelled'", one=True)["c"] == 1
