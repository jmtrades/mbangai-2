"""Package 13: pre-call nurture, confirmation and show-rate stack. Request vs confirmed wording across page / drafts / ICS / pixel / CRM
note (booking_truth reads operator_ai.booking_state), the explicit pixel event matrix, reminder order and due times in the attendee's
timezone, past-due steps skipped (never a catch-up burst), cancellation stops reminders, opt-out suppressed before each step, missing
assets BLOCKED (never phantom recordings), personal video only when real and consented, two members differ, tenant isolation, no
show-rate promises. Offline: no provider, no sends; every draft is a pending approval-queue row. Fixture data is DEMO."""
import datetime as dt, json, re, pytest
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from operator_ai import tenancy, sites, db, llm, vslfunnel as V, booking_state as BS, reminder_ladder as RL
from tests.exec_fakes import tenant, OWNER
from tests.test_vslfunnel import _build

@pytest.fixture(autouse=True)
def _preconfirmed(monkeypatch):   # these tests are about the built pages; the cost card / Go ahead step has its own tests (test_phase2_pause_resume)
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)


LON, NY, UTC = ZoneInfo("Europe/London"), ZoneInfo("America/New_York"), dt.timezone.utc
ACC = dict(account_id="bookings@example.com", generation="gen-a", mode="live")
START = dt.datetime(2026, 11, 20, 15, 0, tzinfo=NY)          # 20:00 UTC
BOOKED = re.compile(r"your call is booked|thanks for booking|congratulations|congrats|you're booked|see you on the call", re.I)

FROZEN = dt.datetime(2026, 11, 1, 12, 0, tzinfo=dt.timezone.utc).timestamp()   # the ladder's clock is frozen before START (was the real clock: a time bomb from 20 Nov 2026)


@pytest.fixture(autouse=True)
def _frozen_clock(monkeypatch):
    import types, time as _t
    fake = types.SimpleNamespace(**{**{k: getattr(_t, k) for k in dir(_t) if not k.startswith("_")}, "time": lambda: FROZEN})
    for mod in (RL, V, BS):   # vslfunnel / booking_state pass their own time.time() into the ladder (20 Nov evening: past START)
        if getattr(mod, "time", None) is _t: monkeypatch.setattr(mod, "time", fake)


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    from operator_ai import oauth_connect
    monkeypatch.setattr(oauth_connect, "public_base", lambda r=None: "https://pub.example")

def _funnel(tid, pixel=True):
    f, _ = _build(tid); slug = f["slug"]
    if pixel: V.settings_(slug, OWNER, {"pixel": "123456789012345"})
    V.request_publish(slug, OWNER)
    return V.load(slug)

def _lead(m, email, name="Demo Lead", consent=False, phone=""):
    V._ensure(); tok = V._new_lead(m, {"name": name, "email": email, "phone": phone, "consent": consent}, {})
    V._upd(tok, route="Q", score=90, partial=0, step=6, answers={"q2": "Yes, that's me", "q3": "I keep restarting diets", "q4": "Now", "q5": "Yes", "q6": "Yes"})
    lead = V._lead(m, tok); V._sync_leads_row(lead); return lead

def _queue(kind=None, tok=None):
    rows = db.q("SELECT * FROM queue WHERE agent='vsl_funnel'" + (" AND kind=?" if kind else ""), ((kind,) if kind else ())) or []
    out = []
    for r in rows:
        r = dict(r); r["meta"] = json.loads(r.get("meta") or "{}")
        if tok and r["meta"].get("lead") != tok: continue
        out.append(r)
    return out

def _confirmed(email, start=START, tz="America/New_York"):
    r = BS.request_window(email, start, 30, tz, "Discovery call", **ACC, check_collision=False)   # several DEMO leads share a slot in one test
    return BS.confirm(r["id"], "EV1", {"id": "EV1", "status": "confirmed"}, account_id=ACC["account_id"], generation=ACC["generation"], link="https://meet.example/ev1")


# ------------------------------------------------------------------ request vs confirmed, everywhere
def test_request_never_says_booked_then_confirmed_does():
    t = tenant()
    with tenancy.use(t):
        m = _funnel(911); slug = m["slug"]; lead = _lead(m, "demo.req@example.com")
        ws = V.windows(m["copy"])[:2]; V._upd(lead["token"], windows=ws); lead = V._lead(m, lead["token"]); V._sync_leads_row(lead)   # as submit() does
        tr = V.booking_truth(lead)
        assert tr["state"] == "requested" and tr["booked"] is False and tr["requested"] and "booked until" in tr["guest_line"]
        # public page
        h = V.render_page({**m, "published": {"url": "https://example.test/demo"}}, "confirm", {"lead": lead, "utm": {}, "tracking_consent": True})
        assert "Request received" in h and not BOOKED.search(h) and "nothing is booked until then" in h.lower()
        assert "ev=Schedule" not in h and "ev=CompleteRegistration" not in h and "ev=Lead" in h and "/ics" not in h
        # every draft
        V._queue_finish(m, lead, tr); lead = V._lead(m, lead["token"])
        kinds = {q["kind"] for q in _queue(tok=lead["token"])}
        assert "vsl-request-received" in kinds and "vsl-confirmation" not in kinds and "vsl-selfie-prompt" not in kinds
        for q in _queue(tok=lead["token"]):
            assert q["status"] in ("pending", "blocked_guardrail") and not BOOKED.search(q["subject"] + " " + q["body"]), q["kind"]
        req = _queue("vsl-request-received", lead["token"])[0]; assert "Nothing is booked yet" in req["body"] and "; ".join(ws) in req["body"]
        # reminders: nothing for a request
        res = V._queue_reminders(m, lead); assert res["stopped"] and res["drafted"] == [] and not _queue("vsl-reminder", lead["token"])
        # ICS: a request is on no calendar
        with pytest.raises(HTTPException) as ex: V.ics(m, lead)
        assert ex.value.status_code == 404
        # CRM note
        row = db.q("SELECT message FROM leads WHERE id=?", (lead["lead_id"],), one=True); assert "requested, not yet confirmed" in row["message"]
        # a second finish call drafts nothing new (idempotent)
        n = len(_queue(tok=lead["token"])); V._queue_finish(m, V._lead(m, lead["token"])); assert len(_queue(tok=lead["token"])) == n

        # the owner links the real booking (Package 12): requested record first -> still a request
        r = BS.request_window("demo.req@example.com", START, 30, "America/New_York", "Discovery call", **ACC)
        V.set_lead(slug, lead["token"], OWNER, {"booking_id": r["id"]}); lead = V._lead(m, lead["token"])
        tr = V.booking_truth(lead); assert tr["state"] == "requested" and not tr["booked"] and not lead.get("booked")
        i = V.ics(m, lead).body.decode(); assert "STATUS:TENTATIVE" in i and "not yet confirmed" in i
        assert not _queue("vsl-reminder", lead["token"]) and not _queue("vsl-confirmation", lead["token"])
        # provider readback -> confirmed
        BS.confirm(r["id"], "EV1", {"id": "EV1"}, account_id=ACC["account_id"], generation=ACC["generation"], link="https://meet.example/ev1")
        V.set_lead(slug, lead["token"], OWNER, {"booking_id": r["id"]}); lead = V._lead(m, lead["token"])
        tr = V.booking_truth(lead); assert tr["state"] == "confirmed" and tr["booked"] and tr["tz"] == "America/New_York" and lead["booked"] == 1 and lead["status"] == "Booked"
        h = V.render_page({**m, "published": {"url": "https://example.test/demo"}}, "confirm", {"lead": lead, "utm": {}, "tracking_consent": True})
        assert "Your call is booked" in h and "Request received" not in h and "ev=Schedule" in h and "ev=CompleteRegistration" not in h and "/ics?t=" in h
        assert "confirmed for Fri 20 Nov 2026 15:00 EST" in h   # the attendee's own clock
        i = V.ics(m, lead).body.decode(); assert "STATUS:CONFIRMED" in i and "TENTATIVE" not in i and "DTSTART:20261120T200000Z" in i
        kinds = {q["kind"] for q in _queue(tok=lead["token"])}; assert {"vsl-confirmation", "vsl-selfie-prompt", "vsl-reminder"} <= kinds
        assert len(_queue("vsl-quadrant-email", lead["token"])) == 4   # value emails once, not again on confirmation
        row = db.q("SELECT message FROM leads WHERE id=?", (lead["lead_id"],), one=True); assert "call confirmed" in row["message"]


def test_event_matrix_qualified_and_confirmed_only():
    E = V.pixel_events
    assert E("confirm", "Q", "confirmed") == ["PageView", "Lead", "Schedule"]   # CompleteRegistration belongs to the registration objective
    assert E("confirm", "Q", "requested") == ["PageView", "Lead"] and E("confirm", "Q", "unknown") == ["PageView", "Lead"] and E("confirm", "Q", "cancelled") == ["PageView"]
    for route in ("S", "H", ""):
        for st in ("none", "requested", "confirmed", "cancelled"):
            assert E("confirm", route, st) == ["PageView"] and E("received", route, st) == ["PageView"]
    assert E("received", "Q", "confirmed") == ["PageView"] and E("watch", "Q", "confirmed") == ["PageView"]
    assert E("confirm", "Q", "confirmed", {"lead": 1}) == ["PageView", "Schedule"]
    assert E("confirm", "Q", "confirmed", {"lead": 1, "sched": 1}) == ["PageView"]
    assert set(V.EVENT_MATRIX) == {"watch", "apply", "book", "confirm", "received"}
    t = tenant()
    with tenancy.use(t):
        m = {**_funnel(912), "published": {"url": "https://example.test/demo"}}
        rec = _confirmed("demo.px@example.com")
        for route, st, want in (("H", "none", False), ("S", "none", False), ("Q", "none", True)):
            h = V.render_page(m, "received", {"lead": {"route": route, "px": {}, "token": "t" * 16, "answers": {}}, "utm": {}, "tracking_consent": True})
            assert ("ev=Lead" in h) is False and "ev=Schedule" not in h            # received: PageView only, whatever the route
        h = V.render_page(m, "confirm", {"lead": {"route": "S", "px": {}, "token": "t" * 16, "answers": {}, "booked": 1}, "utm": {}, "tracking_consent": True})
        assert "ev=Lead" not in h and "ev=Schedule" not in h                        # soft fail is not a qualified conversion
        h = V.render_page(m, "confirm", {"lead": {"route": "Q", "px": {}, "token": "t" * 16, "answers": {}, "booking_id": rec["id"]}, "utm": {}, "tracking_consent": True})
        assert "ev=Schedule" in h
        x = BS.cancel(rec["id"], "lead asked")
        h = V.render_page(m, "confirm", {"lead": {"route": "Q", "px": {}, "token": "t" * 16, "answers": {}, "booking_id": rec["id"]}, "utm": {}, "tracking_consent": True})
        assert "cancelled" in h.lower() and "ev=Schedule" not in h and "ev=Lead" not in h and not BOOKED.search(h)


# ------------------------------------------------------------------ the ladder
def test_plan_order_due_times_attendee_tz_and_past_due_skipped():
    now = dt.datetime(2026, 11, 17, 12, 0, tzinfo=UTC)
    p = RL.plan(START, now=now, tz="America/New_York")
    assert [s["label"] for s in p] == ["24h", "2h", "10min"] and [s["status"] for s in p] == ["scheduled"] * 3
    assert p[0]["due_utc"] == "2026-11-19T20:00:00Z" and p[0]["due_local"] == "2026-11-19T15:00:00-05:00"
    assert p[1]["due_local"] == "2026-11-20T13:00:00-05:00" and p[2]["due_local"] == "2026-11-20T14:50:00-05:00"
    assert p[0]["due_ts"] < p[1]["due_ts"] < p[2]["due_ts"] < START.timestamp()
    # the 24 h step is already behind us: skipped with a note, the later two still run; nothing is bundled
    late = RL.plan(START, now=dt.datetime(2026, 11, 20, 12, 0, tzinfo=NY), tz="America/New_York")
    assert [s["status"] for s in late] == ["skipped_past_due", "scheduled", "scheduled"] and "not sent late" in late[0]["note"] and "not bundled" in late[0]["note"]
    assert "15:00 EST" in late[0]["note"]
    # call already started: everything skipped, nothing fires
    gone = RL.plan(START, now=START + dt.timedelta(minutes=1), tz="America/New_York")
    assert all(s["status"] == "skipped_past_due" for s in gone)
    # the pre-education buffer is an option, only when the call is far enough out; not a universal delay
    assert [s["label"] for s in RL.plan(START, now=now, tz="America/New_York", pre_education=True)] == ["24h", "2h", "10min"]   # 3 days out: no room for a 72 h prep step
    far = RL.plan(START + dt.timedelta(days=7), now=now, tz="America/New_York", pre_education=True)
    assert [s["label"] for s in far] == ["prep", "24h", "2h", "10min"] and far[0]["due_utc"] == "2026-11-24T20:00:00Z"
    assert [s["label"] for s in RL.plan(START + dt.timedelta(days=7), now=now, tz="America/New_York")] == ["24h", "2h", "10min"]
    # not a live booking: stopped, never scheduled
    assert {s["status"] for s in RL.plan(START, now=now, allowed=False)} == {"stopped"}
    # the same instant reads in the attendee's zone, not the member's
    assert RL.plan(START, now=now, tz="Europe/London")[0]["due_local"] == "2026-11-19T20:00:00+00:00"


def test_draft_ladder_due_times_past_due_skipped_cancel_stops_and_moved_booking_redrafts():
    t = tenant()
    with tenancy.use(t):
        m = _funnel(913); slug = m["slug"]
        lead = _lead(m, "demo.lad@example.com", consent=True, phone="+447700900001")
        rec = _confirmed("demo.lad@example.com")
        V.set_lead(slug, lead["token"], OWNER, {"booking_id": rec["id"]})   # drafts the ladder with now = real clock, far before Nov 2026
        lead = V._lead(m, lead["token"]); rems = _queue("vsl-reminder", lead["token"])
        assert len(rems) == 3 and all(r["status"] == "pending" and r["channel"] == "sms" and r["meta"]["send_at"] for r in rems)
        by = {r["meta"]["template"]: r for r in rems}
        assert by["reminder-24h"]["meta"]["send_at"] == dt.datetime(2026, 11, 19, 20, 0, tzinfo=UTC).timestamp()
        assert by["reminder-2h"]["meta"]["send_at"] < by["reminder-10min"]["meta"]["send_at"] < START.timestamp()
        assert "Fri 20 Nov 2026 15:00 EST (America/New_York)" in by["reminder-24h"]["body"] and "Reply STOP" in by["reminder-24h"]["body"]
        assert "recorded a short video" not in by["reminder-24h"]["body"]   # no real personal video exists: none is mentioned
        for r in rems: assert not RL.NO_PROMISE.search(r["body"]) and not RL.NO_PROMISE.search(r["subject"])
        # idempotent: calling again drafts nothing new
        again = V._queue_reminders(m, V._lead(m, lead["token"])); assert again["drafted"] == [r["id"] for r in rems] and len(_queue("vsl-reminder", lead["token"])) == 3
        # a second lead whose 24 h slot already passed: that step is skipped and noted, two are drafted, nothing is sent late
        lead2 = _lead(m, "demo.late@example.com"); rec2 = _confirmed("demo.late@example.com")
        V._upd(lead2["token"], booking_id=rec2["id"], booked=1); lead2 = V._lead(m, lead2["token"])
        res = RL.draft_ladder(m, lead2, now=dt.datetime(2026, 11, 20, 12, 0, tzinfo=NY).timestamp())
        assert len(res["drafted"]) == 2 and [s["label"] for s in res["skipped"]] == ["24h"] and res["skipped"][0]["status"] == "skipped_past_due"
        assert {r["meta"]["template"] for r in _queue("vsl-reminder", lead2["token"])} == {"reminder-2h", "reminder-10min"}
        assert V._lead(m, lead2["token"])["drafts"]["rem_skipped"][0]["label"] == "24h"
        # cancellation stops reminders: pending drafts withdrawn, nothing new
        BS.cancel(rec["id"], "lead asked", by="owner")
        assert not BS.reminders_allowed(rec["id"])
        res = V._queue_reminders(m, V._lead(m, lead["token"]))
        assert res["stopped"] and "cancelled" in res["stopped"] and res["withdrawn"] == 3
        assert {r["status"] for r in _queue("vsl-reminder", lead["token"])} == {"rejected"} and all("withdrawn" in (r["note"] or "") for r in _queue("vsl-reminder", lead["token"]))
        h = V.render_page(m, "confirm", {"lead": V._lead(m, lead["token"]), "utm": {}}); assert "cancelled" in h.lower() and not BOOKED.search(h)
        # moved booking (confirmed -> rescheduled by provider readback): old pending reminders withdrawn, new ones follow the new time
        lead3 = _lead(m, "demo.move@example.com"); rec3 = _confirmed("demo.move@example.com")
        V.set_lead(slug, lead3["token"], OWNER, {"booking_id": rec3["id"]}); first = [r["id"] for r in _queue("vsl-reminder", lead3["token"])]
        BS.reschedule(rec3["id"], START + dt.timedelta(days=1), readback={"id": "EV1"}, account_id=ACC["account_id"], generation=ACC["generation"])
        res = V._queue_reminders(m, V._lead(m, lead3["token"]))
        assert res["withdrawn"] == 3 and len(res["drafted"]) == 3 and set(res["drafted"]).isdisjoint(first)
        live = [r for r in _queue("vsl-reminder", lead3["token"]) if r["status"] == "pending"]
        assert len(live) == 3 and min(r["meta"]["send_at"] for r in live) == (START + dt.timedelta(days=1) - dt.timedelta(hours=24)).timestamp()
        assert "Sat 21 Nov 2026 15:00 EST" in live[0]["body"] and "new time" in V.booking_truth(V._lead(m, lead3["token"]))["guest_line"]


def test_opt_out_suppressed_before_each_step(monkeypatch):
    t = tenant()
    with tenancy.use(t):
        m = _funnel(914); slug = m["slug"]
        # opted out before anything: no finish drafts, no reminders, stopped with the reason
        lead = _lead(m, "demo.stop@example.com"); rec = _confirmed("demo.stop@example.com")
        V.set_lead(slug, lead["token"], OWNER, {"opted_out": True}); lead = V._lead(m, lead["token"])
        assert lead["opted_out"] == 1 and lead["status"] == "Opted out" and RL.suppression_reason(lead) == "opted_out"
        V._upd(lead["token"], booking_id=rec["id"], booked=1); lead = V._lead(m, lead["token"])
        V._queue_finish(m, lead); res = RL.draft_ladder(m, lead)
        assert res["stopped"] == "suppressed (opted_out)" and not _queue(tok=lead["token"])
        # STOP arrives between steps: the first draft exists, the remaining steps stop (re-checked before each one)
        lead2 = _lead(m, "demo.mid@example.com"); rec2 = _confirmed("demo.mid@example.com")
        V._upd(lead2["token"], booking_id=rec2["id"], booked=1); lead2 = V._lead(m, lead2["token"])
        real_q = V._q
        def q_then_stop(m_, lead_, kind, *a, **kw):
            qid = real_q(m_, lead_, kind, *a, **kw)
            if kind == "vsl-reminder": V._upd(lead_["token"], opted_out=1, status="Opted out")
            return qid
        monkeypatch.setattr(V, "_q", q_then_stop)
        res = RL.draft_ladder(m, lead2)
        assert len(res["drafted"]) == 1 and res["stopped"] == "suppressed (opted_out)" and [s["status"] for s in res["skipped"]] == ["stopped", "stopped"]
        monkeypatch.setattr(V, "_q", real_q)   # not undo(): that also unfroze the clock (time bomb after 20 Nov 2026 20:00 UTC)
        # an opt-out after drafting withdraws what is pending
        lead3 = _lead(m, "demo.after@example.com"); rec3 = _confirmed("demo.after@example.com")
        V.set_lead(slug, lead3["token"], OWNER, {"booking_id": rec3["id"]}); assert len([r for r in _queue(tok=lead3["token"]) if r["status"] == "pending"]) >= 3
        V.set_lead(slug, lead3["token"], OWNER, {"status": "Opted out"})
        assert {r["status"] for r in _queue("vsl-reminder", lead3["token"])} == {"rejected"}
        # CRM-row opt-out and the email suppression list are honoured too
        lead4 = _lead(m, "demo.crm@example.com"); db.x("UPDATE leads SET status='unsubscribed' WHERE id=?", (lead4["lead_id"],))
        assert RL.suppression_reason(V._lead(m, lead4["token"])) == "opted_out"
        from operator_ai import settings; settings.put("ex_email_suppress", ["Demo.Sup@example.com"])
        assert RL.suppression_reason({"email": "demo.sup@example.com"}) == "unsubscribed" and RL.suppression_reason({"email": "demo.ok@example.com"}) is None
        # a no-show re-book draft is not written for an opted-out lead either
        V.set_lead(slug, lead["token"], OWNER, {"status": "No-show"}); assert not _queue("vsl-noshow", lead["token"])


# ------------------------------------------------------------------ assets: real or BLOCKED
def test_missing_assets_are_blocked_not_phantom_and_personal_video_needs_real_consented_file():
    t = tenant()
    with tenancy.use(t):
        m = _funnel(915); slug = m["slug"]
        A = {a["slot"]: a for a in RL.confirmation_assets(m)}
        assert A["welcome_video"]["status"] == "BLOCKED" and "No welcome video" in A["welcome_video"]["missing"] and A["welcome_video"]["link"] is None
        assert all(A[f"breakout_{i}"]["status"] == "ready" and A[f"breakout_{i}"]["text"] for i in range(1, 5))   # written answers exist (test_build asserts that)
        assert A["research"]["status"] == "BLOCKED" and "Nothing is invented" in A["research"]["missing"]
        assert A["proof_range"]["status"] == "BLOCKED" and "hidden" in A["proof_range"]["missing"]
        assert RL.ready_links(RL.confirmation_assets(m)) == []   # no video anywhere: a prep reminder has nothing real to link
        lead = _lead(m, "demo.asset@example.com"); rec = _confirmed("demo.asset@example.com", START + dt.timedelta(days=10))
        V._upd(lead["token"], booking_id=rec["id"], booked=1); lead = V._lead(m, lead["token"])
        res = RL.draft_ladder(m, lead, now=START.timestamp(), pre_education=True)
        assert [s["label"] for s in res["skipped"]] == ["prep"] and res["skipped"][0]["status"] == "skipped_no_asset" and len(res["drafted"]) == 3
        # the member adds a real video and research links: slots turn ready with the real links, the prep step can now send one
        V.settings_(slug, OWNER, {"confirm_video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "research": [{"label": "Reviews", "url": "https://reviews.example/dad-strong"}]})
        m = V.load(slug); A = {a["slot"]: a for a in RL.confirmation_assets(m)}
        assert A["welcome_video"]["status"] == "ready" and A["welcome_video"]["link"] == "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"
        assert A["research"]["status"] == "ready" and A["research"]["link"] == ["https://reviews.example/dad-strong"]
        assert RL.ready_links(RL.confirmation_assets(m))[0] == "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"
        lead2 = _lead(m, "demo.asset2@example.com"); rec2 = _confirmed("demo.asset2@example.com", START + dt.timedelta(days=10))
        V._upd(lead2["token"], booking_id=rec2["id"], booked=1)
        res = RL.draft_ladder(m, V._lead(m, lead2["token"]), now=START.timestamp(), pre_education=True)
        prep = [r for r in _queue("vsl-reminder", lead2["token"]) if r["meta"]["template"] == "reminder-prep"]
        assert len(res["drafted"]) == 4 and len(prep) == 1 and "youtube-nocookie.com/embed/dQw4w9WgXcQ" in prep[0]["body"]
        # personal video: refused without consent or a real https link; mentioned only once attached
        assert RL.personal_video(lead) is None and RL.personal_video({"personal_video": {"url": "https://v.example/x.mp4"}}) is None
        with pytest.raises(HTTPException): V.set_lead(slug, lead["token"], OWNER, {"personal_video": {"url": "https://v.example/x.mp4"}})
        with pytest.raises(HTTPException): V.set_lead(slug, lead["token"], OWNER, {"personal_video": {"url": "http://v.example/x.mp4", "consent": True}})
        assert RL.personal_video(V._lead(m, lead["token"])) is None
        lead3 = _lead(m, "demo.pv@example.com"); rec3 = _confirmed("demo.pv@example.com", START + dt.timedelta(days=20))
        V.set_lead(slug, lead3["token"], OWNER, {"personal_video": {"url": "https://v.example/hello-demo.mp4", "consent": True}, "booking_id": rec3["id"]})
        r24 = [r for r in _queue("vsl-reminder", lead3["token"]) if r["meta"]["template"] == "reminder-24h"][0]
        assert "I recorded a short video for you: https://v.example/hello-demo.mp4" in r24["body"]
        # the selfie prompt to the member says no message mentions a video until a real one exists
        sp = _queue("vsl-selfie-prompt", lead3["token"])[0]; assert sp["meta"].get("internal") and "Until a real video exists" in sp["body"]


def test_two_members_differ_and_tenants_are_isolated():
    ta, tb = tenant(), tenant()
    with tenancy.use(ta):
        ma = _funnel(916); V.settings_(ma["slug"], OWNER, {"confirm_video_url": "https://vimeo.com/123456789"}); ma = V.load(ma["slug"])
        la = _lead(ma, "demo.a@example.com", name="Demo Alpha"); ra = _confirmed("demo.a@example.com")
        V.set_lead(ma["slug"], la["token"], OWNER, {"booking_id": ra["id"]})
        qa = _queue(tok=la["token"]); assert qa and all("Demo Alpha".split()[0] in r["body"] or r["meta"].get("internal") for r in qa if r["kind"] != "vsl-quadrant-email")
        Aa = {a["slot"]: a["status"] for a in RL.confirmation_assets(ma)}
    with tenancy.use(tb):
        mb = _funnel(917)
        lb = _lead(mb, "demo.b@example.com", name="Demo Bravo", consent=True, phone="+447700900002")
        rb = _confirmed("demo.b@example.com", dt.datetime(2026, 12, 1, 9, 30, tzinfo=LON), "Europe/London")
        V.set_lead(mb["slug"], lb["token"], OWNER, {"booking_id": rb["id"]})
        qb = _queue(tok=lb["token"]); Ab = {a["slot"]: a["status"] for a in RL.confirmation_assets(mb)}
        assert Ab["welcome_video"] == "BLOCKED" and Aa["welcome_video"] == "ready"           # member-specific assets
        r24 = [r for r in qb if r["meta"].get("template") == "reminder-24h"][0]
        assert r24["channel"] == "sms" and "Tue 01 Dec 2026 09:30 UK" in r24["body"] and "Hi Demo," in r24["body"]
        assert not any("Alpha" in (r["body"] or "") for r in db.q("SELECT body FROM queue")), "another workspace's lead leaked"
        assert not _queue(tok=la["token"]) and BS.get(ra["id"]) is None and V._lead(mb, la["token"]) is None
        with pytest.raises(HTTPException) as ex: V.set_lead(mb["slug"], lb["token"], OWNER, {"booking_id": ra["id"]})
        assert ex.value.status_code == 404
    with tenancy.use(ta):
        assert not any("Bravo" in (r["body"] or "") for r in db.q("SELECT body FROM queue")) and not _queue(tok=lb["token"])
        a24 = [r for r in _queue("vsl-reminder", la["token"]) if r["meta"]["template"] == "reminder-24h"][0]
        assert a24["channel"] == "email" and "EST" in a24["body"] and "Reply STOP" not in a24["body"]


def test_no_show_rate_or_outcome_promises_in_any_copy():
    for bad in ("our show rate is 90%", "80% of people show up", "I guarantee you'll love it", "you will definitely show up", "this will double your revenue"):
        assert RL.NO_PROMISE.search(bad), bad
    for ok in ("our call is in about 2 hours", "Reply STOP to opt out", "here's the link to join", "quick answers to the questions people ask most"):
        assert not RL.NO_PROMISE.search(ok), ok
    t = tenant()
    with tenancy.use(t):
        m = _funnel(918); lead = _lead(m, "demo.copy@example.com"); rec = _confirmed("demo.copy@example.com")
        V.set_lead(m["slug"], lead["token"], OWNER, {"booking_id": rec["id"]})
        rows = _queue(tok=lead["token"]); assert len(rows) >= 9
        for r in rows:
            assert not RL.NO_PROMISE.search(r["subject"] or "") and not RL.NO_PROMISE.search(r["body"] or ""), r["kind"]
            assert r["status"] in ("pending", "blocked_guardrail") and "Nothing is sent automatically" in r["meta"]["note"]
        assert not any(r["status"] == "approved" or r["status"] == "sent" for r in rows)
