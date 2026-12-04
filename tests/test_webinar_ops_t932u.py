"""OAB-57 P1 (t932u): webinar attendee tracking, leavers, no-show triage and rebook drafts through chat. Offline; nothing is sent."""
import secrets, time

import pytest
from fastapi.testclient import TestClient

from operator_ai import db, tenancy, webinar_ops as O, webinar_system as W
from tests.test_api_exec import app, owner  # noqa: F401


def _user(tid):
    with tenancy.use(tid):
        r = db.q("SELECT username FROM users WHERE role='owner' ORDER BY id LIMIT 1", one=True)
    return {"username": r["username"], "role": "owner"}


def _event(tid, user, starts, total_min=60, demo=False, auto_rejoin=False):
    eid = secrets.token_hex(7)
    ev = {"id": eid, "tenant": tid, "username": user["username"], "created": time.time(),
          "plan": {"title": "Practice webinar", "total_min": total_min, "sequence": {"reminders": [], "followup": {"no_show": [], "attended": [], "bought": []}}},
          "when": {"starts": starts, "tz": "Europe/London", "label": "test", "picked": True}, "site": None, "status": "scheduled", "demo": demo,
          "template": "classic", "variant": "recorded", "queued": [], "adapters": {}, "label": "", "auto_rejoin": auto_rejoin}
    with tenancy.use(tid):
        W.save(ev)
        W._save_people(eid, {})
    return eid


def _person(tid, eid, name, email, phone="", **kw):
    with tenancy.use(tid):
        p = W.people(eid)
        r = {"name": name, "email": email, "phone": phone, "source": "form", "demo": kw.get("demo", False), "registered": time.time(),
             "token": secrets.token_urlsafe(9), "attended": kw.get("attended", False), "watch_s": kw.get("watch_s", 0), "offer_click": False,
             "bought": kw.get("bought", False), "tags": [], "opted_out": kw.get("opted_out", False)}
        if kw.get("last_seen"): r["last_seen"] = kw["last_seen"]
        p[email] = r
        W._save_people(eid, p)
    return r


def _queue(tid):
    with tenancy.use(tid):
        return db.q("SELECT id, kind, channel, recipient, subject, status, meta FROM queue WHERE agent='webinar_ops' ORDER BY id") or []


def test_chat_intent_detection():
    assert O.wants_stats("How many people registered and attended my webinar?")
    assert O.wants_stats("Track my webinar attendance")
    assert O.wants_stats("who left my webinar early")
    assert O.wants_triage("Triage the no-shows from my webinar")
    assert O.wants_triage("follow up with everyone who left early")
    assert O.wants_triage("rebook my webinar no-shows")
    assert not O.wants_stats("Build me a webinar for new coaches")
    assert not O.wants_triage("Run a webinar on show-up rates")
    assert not O.wants_stats("How many clients should I sign this month?")


def test_finished_webinar_statuses_and_report(app):
    _, tid = owner(app); u = _user(tid)
    now = time.time(); eid = _event(tid, u, now - 3 * 3600, total_min=60)
    _person(tid, eid, "Ana Full", "ana@example.com", attended=True, watch_s=3500)
    _person(tid, eid, "Ben Short", "ben@example.com", attended=True, watch_s=600)
    _person(tid, eid, "Cy Absent", "cy@example.com")
    _person(tid, eid, "Di Buyer", "di@example.com", attended=True, watch_s=3600, bought=True)
    _person(tid, eid, "DEMO Ed", "ed@example.com", demo=True)
    with tenancy.use(tid):
        evs = O.collect(u, now)
    ev = next(e for e in evs if e["id"] == eid)
    st = {p["name"]: p["status"] for p in ev["people"]}
    assert st == {"Ana Full": "attended", "Ben Short": "left_early", "Cy Absent": "no_show", "Di Buyer": "bought", "DEMO Ed": "no_show"}
    c = O.counts(ev)
    assert (c["registered"], c["attended"], c["no_show"], c["left_early"], c["bought"], c["demo"]) == (5, 3, 2, 1, 1, 1)
    txt = O.report_text([ev])
    assert "5 registered" in txt and "60% show rate" in txt and "Cy Absent: didn't show" in txt and "Ben Short: left early" in txt


def test_live_leaver_detected_only_after_quiet_period(app):
    _, tid = owner(app); u = _user(tid)
    now = time.time(); eid = _event(tid, u, now - 600, total_min=60)
    _person(tid, eid, "Gone Gail", "gail@example.com", "+447700900123", attended=True, watch_s=300, last_seen=now - 200)
    _person(tid, eid, "Here Hal", "hal@example.com", attended=True, watch_s=300, last_seen=now - 10)
    with tenancy.use(tid):
        ev = next(e for e in O.collect(u, now) if e["id"] == eid)
    st = {p["name"]: p["status"] for p in ev["people"]}
    assert ev["live"] and st == {"Gone Gail": "left_live", "Here Hal": "attended"}


def test_triage_queues_held_drafts_once_and_skips_buyers_optouts_demo(app):
    _, tid = owner(app); u = _user(tid)
    now = time.time(); eid = _event(tid, u, now - 3 * 3600)
    _person(tid, eid, "Cy Absent", "cy@example.com")
    _person(tid, eid, "Ben Short", "ben@example.com", attended=True, watch_s=600)
    _person(tid, eid, "Di Buyer", "di@example.com", bought=True)
    _person(tid, eid, "Oz Out", "oz@example.com", opted_out=True)
    _person(tid, eid, "DEMO Ed", "ed@example.com", demo=True)
    with tenancy.use(tid):
        res = O.triage(u, O.collect(u, now), now=now, base="https://example.test")
    assert sorted(x["name"] for x in res["queued"]) == ["Ben Short", "Cy Absent"]
    assert [x["name"] for x in res["practice"]] == ["DEMO Ed"]
    assert ("Oz Out", "opted out") in res["skipped"]
    rows = _queue(tid)
    assert len(rows) == 2 and all(r["status"] in ("pending", "blocked_guardrail") for r in rows)
    assert {r["recipient"] for r in rows} == {"cy@example.com", "ben@example.com"}
    assert all("STOP" in (d["body"]) for d in res["queued"])
    with tenancy.use(tid):
        res2 = O.triage(u, O.collect(u, now), now=now, base="https://example.test")
    assert not res2["queued"] and len(_queue(tid)) == 2
    assert all(w == "already drafted" for n, w in res2["skipped"] if n in ("Cy Absent", "Ben Short"))


def test_live_leaver_gets_rejoin_draft_and_callback_task_for_member(app):
    _, tid = owner(app); u = _user(tid)
    now = time.time(); eid = _event(tid, u, now - 600)
    _person(tid, eid, "Gone Gail", "gail@example.com", "+447700900123", attended=True, watch_s=300, last_seen=now - 200)
    with tenancy.use(tid):
        res = O.triage(u, O.collect(u, now), now=now, base="https://example.test")
    assert res["queued"][0]["kind"] == "rejoin" and "jump straight back in" in res["queued"][0]["body"]
    assert len(res["tasks"]) == 1 and "+447700900123" in res["tasks"][0]["text"] and "AI assistant" in res["tasks"][0]["text"]
    rows = _queue(tid)
    assert {r["channel"] for r in rows} == {"email", "task"}
    task = next(r for r in rows if r["channel"] == "task")
    assert task["recipient"] == "you" and '"prospect_facing": false' in task["meta"]


def test_calling_hours_window():
    import datetime as dt
    from zoneinfo import ZoneInfo
    z = ZoneInfo("Europe/London")
    late = dt.datetime(2026, 12, 4, 22, 30, tzinfo=z).timestamp()
    ok, local, nxt = O.calling_hours_ok("Europe/London", late)
    assert not ok and dt.datetime.fromtimestamp(nxt, z).hour == 8 and dt.datetime.fromtimestamp(nxt, z).day == 5
    noon = dt.datetime(2026, 12, 4, 12, 0, tzinfo=z).timestamp()
    assert O.calling_hours_ok("Europe/London", noon)[0]
    ny = dt.datetime(2026, 12, 4, 14, 0, tzinfo=z).timestamp()   # 09:00 in New York
    assert O.calling_hours_ok("America/New_York", ny)[0]
    assert not O.calling_hours_ok("America/Los_Angeles", ny)[0]   # 06:00 in Los Angeles


class _Turn:
    def __init__(self): self.said = []; self.events = []
    def emit(self, e): self.events.append(e)
    def step(self, *a, **k): pass
    def say(self, t): self.said.append(t)


def test_chat_turn_stats_and_named_practice(app):
    _, tid = owner(app); u = _user(tid)
    now = time.time(); eid = _event(tid, u, now - 3 * 3600)
    _person(tid, eid, "Cy Absent", "cy@example.com")
    with tenancy.use(tid):
        t = _Turn(); assert O.chat_turn(t, None, u, "How many people registered and attended my webinar?")
        assert "1 registered" in t.said[0] and "Cy Absent" in t.said[0]
        t2 = _Turn(); assert O.chat_turn(t2, None, u, "Triage the no-shows from my webinar. Draft a rebook for a fictional no-show called DEMO Casey Ng.")
        assert "Casey" in t2.said[0] and "not queued" in t2.said[0] and "Nothing has been sent" in t2.said[0]
        assert not O.chat_turn(_Turn(), None, u, "Build me a webinar for new coaches")
    assert not any(r["recipient"] == "" for r in _queue(tid))


def test_leaver_tick_only_with_auto_rejoin(app):
    _, tid = owner(app); u = _user(tid)
    now = time.time()
    e_off = _event(tid, u, now - 600)
    e_on = _event(tid, u, now - 600, auto_rejoin=True)
    for e in (e_off, e_on):
        _person(tid, e, "Gone " + e[:4], f"g{e}@example.com", attended=True, watch_s=300, last_seen=now - 300)
    with tenancy.use(tid):
        n = O.leaver_tick(now)
    rows = _queue(tid)
    assert n == 1 and len(rows) == 1 and e_on in rows[0]["meta"]


def test_api_attendance_is_member_scoped_and_allowed(app):
    from operator_ai import app as A
    assert A.client_path_ok("/api/webinar/ops/attendance") and A.client_path_ok("/api/webinar/ops/triage")
    c, tid = owner(app); u = _user(tid)
    eid = _event(tid, u, time.time() - 3 * 3600)
    _person(tid, eid, "Cy Absent", "cy@example.com")
    j = c.get("/api/webinar/ops/attendance").json()
    w = next(x for x in j["webinars"] if x["id"] == eid)
    assert w["counts"]["no_show"] == 1 and "email" not in w["people"][0]
    c2, _ = owner(app)
    assert all(x["id"] != eid for x in c2.get("/api/webinar/ops/attendance").json()["webinars"])
    r = c.post("/api/webinar/ops/triage", json={})
    assert r.status_code == 200 and r.json()["sent"] == 0 and len(r.json()["queued"]) == 1
    assert c2.post(f"/api/webinar/ops/{eid}/auto", json={"auto_rejoin": True}).status_code == 404
    assert c.post(f"/api/webinar/ops/{eid}/auto", json={"auto_rejoin": True}).json()["auto_rejoin"] is True


def test_real_chat_routes_attendance_and_triage_before_webinar_builder(app, monkeypatch):
    """Through run_turn: the live misroutes at 0421bc0a ('track my webinar' got coaching, 'triage no-shows' got the builder)."""
    from operator_ai import exec_hub as hub
    from tests import sbx_kit as K
    monkeypatch.setattr(hub, "SYNC", True)
    c, tid = owner(app); u = _user(tid)
    eid = _event(tid, u, time.time() - 3 * 3600)
    _person(tid, eid, "Cy Absent", "cy@example.com")
    _, m = K.turn(c, "How many people registered and attended my webinar? Who didn't show?")
    assert "1 registered" in m["text"] and "Cy Absent" in m["text"], m["text"]
    _, m = K.turn(c, "Triage the no-shows from my webinar")
    assert "Nothing has been sent" in m["text"] and "Cy Absent" in m["text"], m["text"]
    assert len(_queue(tid)) == 1


def test_api_triage_one_webinar_only_and_attendance_auto_flags(app):
    c, tid = owner(app); u = _user(tid)
    now = time.time()
    e1 = _event(tid, u, now - 3 * 3600); e2 = _event(tid, u, now - 4 * 3600)
    _person(tid, e1, "One No", f"one{e1}@example.com"); _person(tid, e2, "Two No", f"two{e2}@example.com")
    r = c.post("/api/webinar/ops/triage", json={"id": e1}).json()
    assert [x["name"] for x in r["queued"]] == ["One No"] and r["sent"] == 0
    assert {x["recipient"] for x in _queue(tid)} == {f"one{e1}@example.com"}
    assert c.post("/api/webinar/ops/triage", json={"id": secrets.token_hex(7)}).status_code == 404
    assert c.post(f"/api/webinar/ops/{e1}/auto", json={"auto_rejoin": True, "auto_noshow": True}).status_code == 200
    w = next(x for x in c.get("/api/webinar/ops/attendance").json()["webinars"] if x["id"] == e1)
    assert w["auto_rejoin"] is True and w["auto_noshow"] is True
    w2 = next(x for x in c.get("/api/webinar/ops/attendance").json()["webinars"] if x["id"] == e2)
    assert w2["auto_rejoin"] is False and w2["source"] == "webinar"


def test_webinar_page_has_attendance_card():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "web" / "src"
    card = (root / "components" / "WebinarAttendance.tsx").read_text()
    page = (root / "views" / "WebinarOps.tsx").read_text()
    assert "<WebinarAttendance />" in page and 'from "@/components/WebinarAttendance"' in page
    for path in ("/api/webinar/ops/attendance", "/api/webinar/ops/triage", "/auto"):
        assert path in card
    assert "Triage no-shows" in card and "auto_rejoin" in card and "Nothing has been sent" in card
