"""Addendum 13: webinar operations. Explicit variants (a recording is never called live; live Q&A only with confirmed staffing; the duration is
configured, never a template constant), late registrants never get a past-due burst, reschedule / purchase / opt-out / cancellation / expired
approval / revoked account suppress future steps, per-recipient durable claims across workers, real twice-weekly occurrences with DST flags and
an atomic rollover that keeps registrants and old links. Two tenants and two different businesses; offline, DEMO data, nothing sent."""
import datetime as dt, json, re, threading, time
from zoneinfo import ZoneInfo
import pytest
from operator_ai import tenancy, db, webinarrun as W, webinar_system as WS
from tests.exec_fakes import tenant as _tenant, OWNER
def tenant(**k): return _tenant(fund=True, **k)   # builds are billed at their fixed price (Phase 2)

@pytest.fixture(autouse=True)
def _preconfirmed(monkeypatch):   # these tests are about the build itself; the Go ahead step has its own tests
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)

from tests.test_webinar_states import _offline, _build   # noqa: F401  (autouse offline fixture)

LIVE_WORD = re.compile(r"\blive\b", re.I)
CLINIC = "run a webinar on overcoming dental anxiety for nervous adult patients for my offer: sedation-first check-up"
BOOKS = "run a webinar on closing your month in 5 days for independent café owners for my offer: done-for-you bookkeeping"

def _ws_rows(eid):
    return [dict(r) for r in db.q("SELECT id, status, subject, body, meta FROM queue WHERE agent='webinar_system' AND meta LIKE ? ORDER BY id", (f'%"webinar": "{eid}"%',))]

def test_variants_promises_and_configured_duration():
    u = {"role": "owner", "username": "boss"}
    p = WS.plan(CLINIC, u, owner=True)                               # default: the in-app room is a scheduled showing, not live
    assert p["variant"] == "recorded" and p["title"].startswith("Free workshop:") and not p["live_qa"]
    seq = json.dumps(p["sequence"]); slides = json.dumps(p["slides"])
    assert not LIVE_WORD.search(p["title"]) and "go live" not in seq and "free live" not in seq.lower() and "live Q&A" not in slides
    qa = next(s for s in p["run_of_show"] if s["key"] == "qa"); assert "email" in qa["segment"]
    assert "bonus for attending live" not in slides and "Payment options if any" not in slides       # no template-promised bonus / financing
    live_unstaffed = WS.plan(CLINIC, u, owner=True, variant="live", qa_staffed=False)
    assert live_unstaffed["title"].startswith("Free live workshop") and not live_unstaffed["live_qa"] and "live Q&A" not in json.dumps(live_unstaffed["slides"])
    staffed = WS.plan(CLINIC, u, owner=True, variant="live", qa_staffed=True); assert staffed["live_qa"] and "live Q&A" in json.dumps(staffed["slides"])
    for v in ("automated", "on_demand", "replay", "popup"):
        pv = WS.plan(BOOKS, u, owner=True, variant=v, qa_staffed=True)
        assert not pv["live_qa"] and not LIVE_WORD.search(pv["title"]) and pv["variant_label"] and "not live" in WS.VARIANTS[v] or v == "popup"
    d90 = WS.plan(BOOKS, u, owner=True, duration_min=90); assert d90["total_min"] == 90 == sum(s["minutes"] for s in d90["run_of_show"])
    d45 = WS.plan(BOOKS, u, owner=True, duration_min=45); assert d45["total_min"] == 45 and d45["duration_source"] == "configured"
    with pytest.raises(ValueError): WS.plan(BOOKS, u, owner=True, variant="hologram")
    # two businesses get materially different plans under the same method
    a, b = WS.plan(CLINIC, u, owner=True), WS.plan(BOOKS, u, owner=True)
    assert a["topic"] != b["topic"] and a["offer"] != b["offer"] and a["slides"][0]["title"] != b["slides"][0]["title"]

def test_late_registrant_no_burst_and_per_recipient_claims_across_workers():
    t = tenant()
    with tenancy.use(t):
        ev = WS.create(CLINIC, OWNER, starts=time.time() + 2 * 3600)
        r = WS.register(ev["id"], "DEMO Late Patient", "late.demo@example.com", "+447700900123")
        n = WS.queue_person(ev["id"], r, base="https://pub.example")
        whens = sorted(json.loads(x["meta"])["when"] for x in _ws_rows(ev["id"]))
        assert "24h before" not in whens and "confirm" in whens and n == len(whens)   # 24 h step had passed: skipped, never sent late
        # two workers + a retry for the same registrant: no duplicate draft
        errs = []
        def go():
            try:
                with tenancy.use(t): WS.queue_person(ev["id"], r, base="https://pub.example")
            except Exception as e: errs.append(e)
        th = [threading.Thread(target=go) for _ in range(3)]; [x.start() for x in th]; [x.join() for x in th]
        assert not errs and len(_ws_rows(ev["id"])) == n

def test_reschedule_purchase_opt_out_cancel_expired_and_revoked_suppress():
    clinic, _books = tenant(), tenant()
    with tenancy.use(clinic):
        ev = WS.create(CLINIC, OWNER, starts=time.time() + 5 * 86400)
        a = WS.register(ev["id"], "DEMO Ana", "ana.demo@example.com"); b = WS.register(ev["id"], "DEMO Ben", "ben.demo@example.com")
        WS.queue_person(ev["id"], a); WS.queue_person(ev["id"], b)
        before = [x for x in _ws_rows(ev["id"]) if x["status"] == "pending"]; assert before
        new_start = time.time() + 7 * 86400
        res = WS.reschedule(ev["id"], new_start, by="boss")
        rows = _ws_rows(ev["id"])
        assert res["withdrawn"] == len(before) and all(x["status"] == "rejected" for x in rows if x["id"] in {y["id"] for y in before})
        fresh = [x for x in rows if x["status"] == "pending"]
        assert fresh and all(abs(json.loads(x["meta"])["send_at"] - (new_start - 24 * 3600)) < 5 for x in fresh if json.loads(x["meta"])["when"] == "24h before")
        e2 = WS.load(ev["id"]); assert e2["schedule_version"] == 1 and len(WS.people(ev["id"])) == 2 and e2["schedule_history"][0]["to"]["starts"] == new_start
        # purchase withdraws Ana's pending pitches; buyers never sit in the no-show segment
        WS.mark(ev["id"], a["token"], bought=True)
        assert not [x for x in _ws_rows(ev["id"]) if x["status"] == "pending" and a["token"] in x["meta"]]
        assert a["email"] not in [r["email"] for r in WS.segments(ev["id"])["no_show"]] and WS.suppress_reason(WS.load(ev["id"]), WS.people(ev["id"])[a["email"]]) == "purchased"
        # opt-out withdraws Ben's and blocks re-drafting
        assert WS.opt_out(ev["id"], b["token"]) >= 1 and WS.queue_person(ev["id"], WS.people(ev["id"])[b["email"]]) == 0
        e3 = WS.load(ev["id"]); e3["approval_expires"] = time.time() - 1
        assert WS.suppress_reason(e3, {"token": "x"}) == "approval expired"
        e3.pop("approval_expires"); e3["account_revoked"] = True; assert WS.suppress_reason(e3, {"token": "x"}) == "sending account revoked"
        e3["status"] = "cancelled"; assert WS.suppress_reason(e3, {"token": "x"}) == "event cancelled"
    # webinarrun (hosted, done-for-you) for a second business in a second tenant
    t2, m = _build(BOOKS)
    with tenancy.use(t2):
        W.settings_(m["slug"], OWNER, {"starts": (dt.datetime.now(ZoneInfo("Europe/London")) + dt.timedelta(days=5)).strftime("%Y-%m-%dT%H:%M")})
        W.request_publish(m["slug"], OWNER); m = W.load(m["slug"])
        tok = W.register(m, {"name": "DEMO Café Owner", "email": "cafe.demo@example.com"}, {})
        mine = lambda: [dict(x) for x in db.q("SELECT id, status, meta FROM queue WHERE agent='webinar_run' AND meta LIKE ?", (f'%"registrant": "{tok}"%',))]
        old = [x for x in mine() if x["status"] == "pending"]; assert old
        target = (dt.datetime.now(ZoneInfo("Europe/London")) + dt.timedelta(days=6)).replace(second=0, microsecond=0)
        W.settings_(m["slug"], OWNER, {"starts": target.strftime("%Y-%m-%dT%H:%M")}); m = W.load(m["slug"])
        assert m["event"]["schedule_version"] == 1 and abs(m["event"]["starts"] - target.timestamp()) < 61
        rows = mine(); assert all(x["status"] == "rejected" for x in rows if x["id"] in {o["id"] for o in old})
        new = [json.loads(x["meta"]) for x in rows if x["status"] == "pending"]
        assert new and any(x["template"] == "reminder-24h" and abs(x["send_at"] - (m["event"]["starts"] - 86400)) < 5 for x in new)
        assert W.mark_purchased(m, W._reg(m, tok), order_id="ord-demo") >= 1 and not [x for x in mine() if x["status"] == "pending"]
        assert W.step_block(m, W._reg(m, tok)) == "registrant already purchased" and W.queue_post(m, W._reg(m, tok), now=m["event"]["starts"] + 4 * 3600) == []
        m2 = dict(m); m2["published"] = {**m["published"], "expires": time.time() - 1}; assert W.suppressed(m2)
        m3 = dict(m); m3["account_revoked"] = True; assert W.suppressed(m3)
    with tenancy.use(clinic):
        assert not db.q("SELECT 1 FROM queue WHERE meta LIKE ?", (f'%"registrant": "{tok}"%',), one=True)   # tenants never see each other's drafts

def test_twice_weekly_real_occurrences_dst_flags_and_rollover_keeps_registrants(monkeypatch):
    se = {"type": "cold", "tz": "Europe/London", "time": "19:00", "cadence": "twice_weekly", "weekdays": [1, 5]}
    nov = WS.occurrences(se, 2026, 11); feb = WS.occurrences(se, 2026, 2)
    assert len(nov) == 8 and len(feb) == 8 and len(WS.occurrences(se, 2026, 3)) == 9    # counted from the calendar, never "8 a month"
    gap = WS.occurrences({**se, "time": "01:30", "weekdays": [6]}, 2026, 3)              # 29 Mar 2026: clocks go forward at 01:00
    assert any(o["nonexistent"] for o in gap) and sum(o["nonexistent"] for o in gap) == 1
    fold = WS.occurrences({**se, "time": "01:30", "weekdays": [6]}, 2026, 10)            # 25 Oct 2026: 01:30 happens twice
    assert sum(o["ambiguous"] for o in fold) == 1
    # due times are absolute: 19:00 London is 19:00 UTC in winter and 18:00 UTC in summer
    assert dt.datetime.fromtimestamp(nov[0]["starts"], dt.timezone.utc).hour == 19 and dt.datetime.fromtimestamp(WS.occurrences(se, 2026, 6)[0]["starts"], dt.timezone.utc).hour == 18
    t = tenant()
    with tenancy.use(t):
        now = time.time()
        sr = WS.series_create(CLINIC, OWNER, {**se, "template": "cold"}, now=now)
        cur = sr["current"]; reg = WS.register(cur["id"], "DEMO Series Patient", "series.demo@example.com")
        sr2 = WS.rollover(sr["id"], now=cur["starts"] + 60); sr3 = WS.rollover(sr["id"], now=cur["starts"] + 61)
        assert sr2["version"] == sr3["version"] == 2 and sr2["current"]["id"] != cur["id"]
        old = WS.load(cur["id"]); assert old["status"] == "superseded" and old["next_event"] == sr2["current"]["id"]
        assert WS.people(cur["id"])[reg["email"]]["token"] == reg["token"]           # registrants + their room links kept on the old event
        assert "This showing has finished" in WS.room_html(old, reg["token"]) and "NOW SHOWING" not in WS.room_html(old, reg["token"])
        assert [h["id"] for h in sr2["history"]] == [cur["id"]]
