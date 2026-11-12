"""Package 28: webinar states. Promises bound to the real run config (mode x staffing x duration), SMS variants (existing ladder + the SOP four-text
contract), attendee / no-show branches, cancellation and revoked approval, replay expiry + per-viewer vs shared offer deadlines, crash/retry and
two-worker idempotency, objection-informed pop-up, automated / on-demand gates with honest labels, and the 28-C/W recurring cold/warm manifest with
an atomic versioned rollover. Offline: no network, no AI, DEMO-labelled fixtures, nothing sent."""
import calendar, datetime as dt, json, re, threading, time
from zoneinfo import ZoneInfo
import pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy, db, llm, workers, webinarrun as W, webinar_system as WS
from tests.exec_fakes import tenant as _tenant, OWNER
def tenant(**k): return _tenant(fund=True, **k)   # builds are billed at their fixed price (Phase 2)

@pytest.fixture(autouse=True)
def _preconfirmed(monkeypatch):   # these tests are about the build itself; the Go ahead step has its own tests
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)


UK = ZoneInfo("Europe/London")

@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    from operator_ai import oauth_connect
    monkeypatch.setattr(oauth_connect, "public_base", lambda r=None: "https://pub.example")
    monkeypatch.setattr(W, "sms_ok", lambda: False)

@pytest.fixture(scope="module")
def client():
    from operator_ai.app import app
    return TestClient(app)

ASK = "run a webinar for busy dads over 35 on losing 10 kg without living in the gym"
LIVE_RX = re.compile(r"live q&a|answer your questions live|ask your own questions live|questions live", re.I)

def _build(text=ASK, **ev):
    t = tenant()
    with tenancy.use(t):
        W._ensure(); m = W.build_for(OWNER, text)
        if ev:
            m["event"].update(ev); W._save(m); m = W.load(m["slug"])
    return t, m

def _public_text(m, mails=()):
    w = m["copy"]["web"]
    return "\n".join([w["sub"], w["why_line"]] + [q["q"] + " " + q["a"] for q in w["faq"]] + [x["say"] for x in m["slides"]] + [a["primary"] for a in m["ads"]] + list(mails))

def _mails(slug):
    return [r["subject"] + "\n" + r["body"] for r in db.q("SELECT subject, body FROM queue WHERE agent='webinar_run' AND kind!='webinar-publish' AND meta LIKE ? ORDER BY id", (f'%"webinar_run": "{slug}"%',))]

# ------------------------------------------------------------------ promises: mode x staffing x duration
def test_promise_matrix_live_qa_only_when_live_and_staffed_and_duration_from_config():
    for mode in W.MODES:
        for staffed in (False, True):
            for dur in (60, 80, 100):
                pr = W.promises({"mode": mode, "qa_staffed": staffed, "duration_min": dur})
                assert pr["live_qa"] == (mode in ("youtube", "zoom") and staffed), (mode, staffed)
                assert pr["duration_min"] == dur and f"about {dur} minutes" in pr["block_line"] and "90" not in pr["block_line"]
                if mode in ("slides", "recording"): assert "live" not in pr["label"].lower()
                if not pr["live_qa"]: assert "live q&a" not in pr["qa_line"].lower()
    assert W.promises({"mode": "slides"})["duration_min"] == W.DURATION == 80          # default is the SOP default, not a typed 90
    assert not W.promises({"mode": "youtube", "qa_staffed": True, "schedule_kind": "on_demand"})["live_qa"]   # on-demand is never live
    assert "live" not in W.promises({"mode": "recording", "schedule_kind": "automated"})["label"].lower()

def test_drafts_pages_slides_and_ads_follow_the_run_config():
    t, m = _build()
    with tenancy.use(t):
        tok = W.register(m, {"name": "Demo Reg", "email": "demo.one@example.com"}, {})
        txt = _public_text(m, _mails(m["slug"]))
        assert not LIVE_RX.search(txt), LIVE_RX.search(txt)                 # slides mode, unstaffed: no live Q&A promised anywhere
        assert "about 80 minutes" in txt and "90 minutes" not in txt
        # a live stream alone is not enough: staffing must be confirmed
        st = W.settings_(m["slug"], OWNER, {"stream_url": "https://zoom.us/j/123456789"}); assert not st["errors"] and st["event"]["mode"] == "zoom"
        m = W.load(m["slug"]); assert not W.promises(m["event"])["live_qa"] and not LIVE_RX.search(_public_text(m))
        st = W.settings_(m["slug"], OWNER, {"qa_staffed": True, "duration_min": 60}); assert not st["errors"] and st["promises"]["live_qa"]
        m = W.load(m["slug"]); txt = _public_text(m)
        assert LIVE_RX.search(txt) and "about 60 minutes" in txt and "80 minutes" not in txt
        tok2 = W.register(m, {"name": "Demo Two", "email": "demo.two@example.com"}, {})
        conf = [x for x in _mails(m["slug"]) if "You're in" in x][-1]
        assert "about 60 minutes" in conf and "live Q&A" in conf
        # back to a recording: the live promise disappears again (no stale promise survives a mode change)
        st = W.settings_(m["slug"], OWNER, {"mode": "recording", "stream_url": ""}); m = W.load(m["slug"])
        assert not W.promises(m["event"])["live_qa"] and not LIVE_RX.search(_public_text(m))

def test_two_members_differ_substantively_yet_obey_the_sop():
    A = {"business_name": "Demo Strong Dads Co", "avatar": "busy dads over 35", "offer": "12-week 1:1 fat-loss coaching", "price": 3000, "mechanism": "the 3-meal reset",
         "result": "lose fat without living in the gym", "pain": "late-night snacking", "tone": "blunt and direct", "deliverables": "weekly check-ins, a meal plan"}
    B = {"business_name": "Demo Calm Desk Studio", "avatar": "freelance designers", "offer": "a 6-week pricing mentorship", "price": 900, "mechanism": "value-based proposals",
         "result": "raise your rates with confidence", "pain": "underpricing every project", "tone": "warm and friendly", "deliverables": "proposal templates, two calls a week"}
    out = []
    for prof in (A, B):
        t = tenant()
        with tenancy.use(t):
            workers.init(); workers.put_profile(OWNER["username"], prof, "test", demo=True)
            m = W.build_for(OWNER, "run a webinar for me"); out.append(m)
    ma, mb = out
    sa, sb = ("\n".join(x["say"] for x in ma["slides"]), "\n".join(x["say"] for x in mb["slides"]))
    assert W.similarity(sa, sb) < 0.5 and A["pain"] in sa and B["pain"] not in sa and B["pain"] in sb
    for m in (ma, mb):   # the SOP contract holds for both: 8 segments, offer after the teaching, 45-90 minutes, no counters, no live promise
        assert [s["segment"] for s in W.run_of_show()] == [s for s, _, _ in W.SEGMENTS] and len({x["seg"] for x in m["slides"]}) == 8
        assert next(x for x in m["slides"] if x["seg"] == 4)["at"] >= 42 and 45 <= m["event"]["duration_min"] <= 90
        assert not W.COUNTER_RX.search(_public_text(m)) and not LIVE_RX.search(_public_text(m))

# ------------------------------------------------------------------ SMS variants + late signup
def test_sms_variants_sop_four_text_and_late_signup(monkeypatch):
    monkeypatch.setattr(W, "sms_ok", lambda: True)
    t, m = _build()
    with tenancy.use(t):
        st = m["event"]["starts"]
        assert W.settings_(m["slug"], OWNER, {"sms_variant": "nope"})["errors"]
        assert W.settings_(m["slug"], OWNER, {"sms_variant": "sop4"})["sms_variant"] == "sop4"; m = W.load(m["slug"])
        tok = W.register(m, {"name": "Demo Early", "email": "demo.early@example.com"}, {}); W._rupd(tok, phone="+447700900111", consent=1)
        ids = W.queue_sms(m, W._reg(m, tok), now=st - 5 * 86400)
        rows = [db.q("SELECT * FROM queue WHERE id=?", (i,), one=True) for i in ids]
        tpl = [json.loads(r["meta"])["template"] for r in rows]
        assert tpl == ["sms-early", "sms-daybefore", "sms-1h", "sms-live"]            # two early no-link, two final with the link
        assert all("http" not in r["body"] for r in rows[:2]) and all(f"/s/{m['slug']}/room?r={tok}" in r["body"] for r in rows[2:])
        assert all(r["status"] == "pending" and r["channel"] == "sms" for r in rows) and all("STOP" in r["body"] for r in rows)
        # late signup 30 minutes before: only the steps still in the future
        tok2 = W.register(m, {"name": "Demo Late", "email": "demo.late@example.com"}, {}); W._rupd(tok2, phone="+447700900112", consent=1)
        ids2 = W.queue_sms(m, W._reg(m, tok2), now=st - 1800)
        assert [json.loads(db.q("SELECT meta FROM queue WHERE id=?", (i,), one=True)["meta"])["template"] for i in ids2] == ["sms-live"]
        # the existing ladder stays available as the other variant
        W.settings_(m["slug"], OWNER, {"sms_variant": "ladder"}); m = W.load(m["slug"])
        tok3 = W.register(m, {"name": "Demo Ladder", "email": "demo.ladder@example.com"}, {}); W._rupd(tok3, phone="+447700900113", consent=1)
        ids3 = W.queue_sms(m, W._reg(m, tok3), now=st - 5 * 86400)
        assert [json.loads(db.q("SELECT meta FROM queue WHERE id=?", (i,), one=True)["meta"])["template"] for i in ids3] == ["sms-24h", "sms-1h", "sms-live", "sms-10min"]
        # consent withdrawn: nothing, and pending texts withdrawn
        n = W.opt_out(m, W._reg(m, tok)); assert n >= 4
        assert all(r["status"] == "rejected" for r in (db.q("SELECT status FROM queue WHERE id=?", (i,), one=True) for i in ids))
        assert W.queue_post(m, W._reg(m, tok), now=st + 2 * 3600) == []

# ------------------------------------------------------------------ attendee vs no-show, exclusive; crash / retry; two workers
def test_attendee_and_noshow_branches_are_exclusive_and_idempotent():
    t, m = _build()
    with tenancy.use(t):
        m["published"] = {"at": time.time(), "url": "x"}; W._save(m); m = W.load(m["slug"]); st = m["event"]["starts"]
        a = W.register(m, {"name": "Demo Attended", "email": "demo.att@example.com"}, {}); n = W.register(m, {"name": "Demo Noshow", "email": "demo.ns@example.com"}, {})
        W.ping(m, W._reg(m, a), "room", now=st + 600); W.ping(m, W._reg(m, a), "room", now=st + 630)
        assert W.run_one(m, now=st + 81 * 60) >= 1
        def tpls(tok): return sorted(json.loads(x["meta"])["template"] for x in db.q("SELECT meta FROM queue WHERE kind='webinar-followup' AND meta LIKE ?", (f'%"registrant": "{tok}"%',)))
        ta, tn = tpls(a), tpls(n)
        assert ta and all(x.startswith(("attended-", "replay-")) for x in ta) and tn and all(x.startswith(("noshow-", "replay-")) for x in tn)
        assert not {x for x in ta if x.startswith("attended")} & set(tn) and not {x for x in tn if x.startswith("noshow")} & set(ta)
        rows = {r["email"]: r["status"] for r in W.regs(W.load(m["slug"]))}; assert rows == {"demo.att@example.com": "attended", "demo.ns@example.com": "no-show"}
        # crash before the drafts flag was written -> retry must not draft twice
        W._rupd(n, drafts={}); W.queue_post(W.load(m["slug"]), W._reg(m, n), now=st + 81 * 60); assert tpls(n) == tn
        # two workers racing the pre-registration drafts for one new registrant
        m2 = W.load(m["slug"]); m2["run"] = {"log": []}; m2["event"]["starts"] = time.time() + 5 * 86400; W._save(m2); m2 = W.load(m["slug"])
        tok = W._newtok(); db.x("INSERT INTO web_regs(token,slug,lead_id,name,email,phone,consent,created,utm,demo) VALUES(?,?,?,?,?,?,?,?,?,?)",
                                (tok, m2["slug"], None, "Demo Race", "demo.race@example.com", "", 0, time.time(), "{}", 0))
        errs = []
        def go():
            try:
                with tenancy.use(t): W.queue_pre(m2, W._reg(m2, tok))
            except Exception as ex: errs.append(ex)
        th = [threading.Thread(target=go) for _ in range(2)]; [x.start() for x in th]; [x.join() for x in th]
        assert not errs
        kinds = [json.loads(x["meta"])["template"] for x in db.q("SELECT meta FROM queue WHERE meta LIKE ?", (f'%"registrant": "{tok}"%',))]
        assert len(kinds) == len(set(kinds)), kinds

# ------------------------------------------------------------------ cancellation / revoked approval suppress everything
def test_cancellation_and_revoked_approval_suppress(client):
    t, m = _build()
    with tenancy.use(t):
        W.request_publish(m["slug"], OWNER); m = W.load(m["slug"]); slug = m["slug"]
        tok = W.register(m, {"name": "Demo Cancel", "email": "demo.cancel@example.com"}, {})
        assert db.q("SELECT COUNT(*) n FROM queue WHERE status='pending' AND meta LIKE ?", (f'%"webinar_run": "{slug}"%',), one=True)["n"] >= 2
        W.cancel(m, OWNER["username"], "host unwell"); m = W.load(slug)
        assert m["cancelled"]["withdrawn_drafts"] >= 2 and db.q("SELECT COUNT(*) n FROM queue WHERE status='pending' AND kind!='webinar-publish' AND meta LIKE ?", (f'%"webinar_run": "{slug}"%',), one=True)["n"] == 0
        assert W.run_one(m, now=m["event"]["starts"] + 600) == 0 and W.queue_post(m, W._reg(m, tok), now=m["event"]["starts"] + 7200) == []
        assert W.register(m, {"name": "Demo After", "email": "demo.after@example.com"}, {})   # the row exists but no drafts follow
        assert not db.q("SELECT id FROM queue WHERE status='pending' AND meta LIKE ?", ('%demo.after%',), one=True)
    for pg in ("register", f"room?r={tok}", f"replay?r={tok}"):
        h = client.get(f"/s/{slug}/{pg}").text; assert "cancelled" in h.lower() and "badge live" not in h and "Starts in" not in h
    r = client.post(f"/s/{slug}/submit", data={"_page": "register", "name": "Demo X", "email": "demo.x@example.com"}, follow_redirects=False)
    assert r.status_code == 303 and "r=" not in r.headers["location"]
    # revoked approval: back to a private preview, nothing runs, pending drafts withdrawn
    t2, m2 = _build()
    with tenancy.use(t2):
        W.request_publish(m2["slug"], OWNER); m2 = W.load(m2["slug"])
        W.register(m2, {"name": "Demo Rev", "email": "demo.rev@example.com"}, {})
        W.revoke_publish(m2, OWNER["username"], "approval revoked"); m2 = W.load(m2["slug"])
        assert not m2.get("published") and m2["unpublished"]["withdrawn_drafts"] >= 1 and W.suppressed(m2)
        assert W.lifecycle_tick(m2["event"]["starts"] + 600) == 0 and not W.load(m2["slug"])["run"].get("live_at")
        st = W.state(W.load(m2["slug"])); assert st["unpublished"] and st["published"] is None

# ------------------------------------------------------------------ replay expiry (preserved) + per-viewer vs shared offer deadline
def test_replay_expiry_preserved_and_offer_deadline_honest():
    t, m = _build()
    with tenancy.use(t):
        st = m["event"]["starts"]; end = st + 80 * 60
        assert W.phase(m, end + 71 * 3600) == "replay" and W.phase(m, end + 73 * 3600) == "closed"   # server-enforced 72 h window
        tok = W.register(m, {"name": "Demo Dead", "email": "demo.dead@example.com"}, {}); r = W._reg(m, tok)
        assert W.offer_deadline(m, r) is None                                                    # no expiry configured: no invented deadline
        assert W.settings_(m["slug"], OWNER, {"offer_expiry": {"kind": "bogus"}})["errors"]
        W.settings_(m["slug"], OWNER, {"offer_expiry": {"kind": "per_viewer", "hours": 48}}); m = W.load(m["slug"])
        assert W.offer_deadline(m, W._reg(m, tok)) is None                                       # per-viewer asked for, but no durable tz/anchor yet and no shared fallback: show nothing
        W.settings_(m["slug"], OWNER, {"offer_expiry": {"kind": "per_viewer", "hours": 48, "shared_at": end + 72 * 3600}}); m = W.load(m["slug"])
        d = W.offer_deadline(m, W._reg(m, tok)); assert d["kind"] == "shared" and "fallback" in d
        W.ping(m, W._reg(m, tok), "room", now=st + 60, tz="Not/AZone"); assert not W._reg(m, tok).get("tz")
        W.ping(m, W._reg(m, tok), "room", now=st + 60, tz="America/New_York"); assert W._reg(m, tok)["tz"] == "America/New_York"
        m["published"] = {"at": 1, "url": "x"}; m["run"]["offer_shown"] = True; m["event"]["starts"] = time.time() - 50 * 60; W._save(m); m = W.load(m["slug"])
        s1 = W.room_state(m, W._reg(m, tok)); assert s1["offer"] and s1["offer_deadline"]["kind"] == "per_viewer"
        anchor = W._reg(m, tok)["offer_anchor"]; assert anchor
        time.sleep(0.01); W.room_state(m, W._reg(m, tok)); assert W._reg(m, tok)["offer_anchor"] == anchor      # never resets on a revisit
        d = W.offer_deadline(m, W._reg(m, tok)); assert d["kind"] == "per_viewer" and abs(d["at"] - (anchor + 48 * 3600)) < 1 and "New York" in d["label"] and not d["expired"]
        assert W.offer_deadline(m, W._reg(m, tok), now=anchor + 49 * 3600)["expired"]
        W.ping(m, W._reg(m, tok), "room", tz="Europe/Paris"); assert W._reg(m, tok)["tz"] == "America/New_York"   # the zone is durable, not flipped by a later visit
        W.settings_(m["slug"], OWNER, {"offer_expiry": {"kind": "shared", "at": end + 48 * 3600}}); m = W.load(m["slug"])
        assert W.offer_deadline(m, W._reg(m, tok))["kind"] == "shared" == W.offer_deadline(m, None)["kind"]

# ------------------------------------------------------------------ objection-informed pop-up
def test_popup_needs_real_objections_and_teaches_them():
    t, m = _build()
    with tenancy.use(t):
        pop = W.popup_for(m); assert not pop["available"] and "replay" in pop["why"].lower() and pop["segments"] == []
        assert W.queue_popup(m) == 0 and not db.q("SELECT id FROM queue WHERE kind='webinar-popup'", one=True)
        a = W.register(m, {"name": "Demo Asker", "email": "demo.asker@example.com"}, {}); b = W.register(m, {"name": "Demo Applied", "email": "demo.applied@example.com"}, {})
        W._rupd(a, survey=["I don't have time in the evenings", "a meal app", ""])
        m["published"] = {"at": 1, "url": "x"}; m["event"]["starts"] = time.time() - 600; W._save(m); m = W.load(m["slug"])
        assert W.post_chat(m, W._reg(m, a), "Is it worth it if I travel every week?")["ok"]
        W.settings_(m["slug"], OWNER, {"objections": ["My partner does the cooking", "I tried keto before"]}); m = W.load(m["slug"])
        W._rupd(b, applied="x")
        pop = W.popup_for(m)
        assert pop["available"] and pop["kind"] == "popup" and "Not a replay" in pop["label"]
        srcs = {o["source"] for o in pop["objections"]}
        assert any("member" in s for s in srcs) and any("survey" in s for s in srcs) and any("chat" in s for s in srcs)
        texts = [o["text"] for o in pop["objections"]]
        assert "My partner does the cooking" in texts and "I don't have time in the evenings" in texts and any("travel every week" in x for x in texts)
        assert pop["needs_host_answers"] == len(pop["objections"]) and pop["teaching_min"] > pop["total_min"] / 2   # no answers invented: the host fills them
        assert all(seg.get("needs_host_answer") for seg in pop["segments"] if seg["segment"].startswith("Question:"))
        n = W.queue_popup(m); assert n == 1   # the applicant is not re-pitched
        rows = db.q("SELECT recipient, status FROM queue WHERE kind='webinar-popup'"); assert [(r["recipient"], r["status"]) for r in rows] == [("demo.asker@example.com", "pending")]
        assert W.queue_popup(W.load(m["slug"])) == 1 and len(db.q("SELECT id FROM queue WHERE kind='webinar-popup'")) == 1   # idempotent
        assert W.state(W.load(m["slug"]))["popup"]["available"]

# ------------------------------------------------------------------ automated / on-demand: proven-live gate + honest schedule + labels
def test_automation_gate_showings_and_on_demand_labels(client):
    t, m = _build()
    with tenancy.use(t):
        slug = m["slug"]
        st = W.settings_(slug, OWNER, {"schedule_kind": "automated"}); assert st["errors"] and st["schedule_kind"] == "single" and not st["automation"]["ok"]
        st = W.settings_(slug, OWNER, {"proven_live": {"live_runs": 2, "attended": 40, "buyers": 4, "confirmed": False, "source": "DEMO: Oct live runs"}}); assert not st["automation"]["ok"]
        st = W.settings_(slug, OWNER, {"proven_live": {"live_runs": 2, "attended": 40, "buyers": 4, "confirmed": True, "source": "DEMO: Oct live runs"}})
        assert st["automation"]["ok"] and st["automation"]["attendee_to_buyer_pct"] == 10.0 and "not a" in st["automation"]["guidance"].lower()
        st = W.settings_(slug, OWNER, {"stream_url": "https://zoom.us/j/123456789", "schedule_kind": "automated"}); assert st["errors"]   # a live stream can't be automated
        st = W.settings_(slug, OWNER, {"mode": "slides", "stream_url": "", "schedule_kind": "automated", "showings": {"weekdays": [1, 3], "time": "15:00"}})
        assert not st["errors"] and st["schedule_kind"] == "automated" and "live" not in st["promises"]["label"].lower()
        m = W.load(slug); tue = dt.datetime(2026, 11, 10, 15, 0, tzinfo=UK).timestamp()
        assert W.next_showing(m, tue - 3600) == tue
        thu = dt.datetime(2026, 11, 12, 15, 0, tzinfo=UK).timestamp()
        assert W.next_showing(m, tue + 30 * 60) == thu                                   # mid-showing: never 'Tuesday 3pm' again
        assert W.next_showing(m, tue + 2 * 3600) == thu
        m["event"]["starts"] = tue; W._save(m); m = W.load(slug)
        assert W.roll_showing(m, tue + 30 * 60) == 0 and W.roll_showing(m, tue + 90 * 60) == 1
        m = W.load(slug); assert m["event"]["starts"] == thu and m["event"]["showings_done"][0]["starts"] == tue and not m["run"].get("live_at")
        assert not LIVE_RX.search(_public_text(m))
        # on-demand: the viewer's own clock, honest labels, no countdown, no replay window
        st = W.settings_(slug, OWNER, {"schedule_kind": "on_demand"}); assert not st["errors"] and st["schedule_kind"] == "on_demand"
        m = W.load(slug); assert W.phase(m) == "live" and "watch any time" in W._tz_line(m)
        W.request_publish(slug, OWNER); m = W.load(slug)
        tok = W.register(m, {"name": "Demo OD", "email": "demo.od@example.com"}, {})
        r = W._reg(m, tok); assert W.queue_post(m, r) == []
        W.ping(m, r, "room", now=time.time() - 50 * 60); r = W._reg(m, tok)
        s = W.room_state(m, r); assert abs(s["starts"] - r["first_seen"]) < 1 and s["offer"] and "demand" in s["label"].lower()
    h = client.get(f"/s/{slug}/room?r={tok}").text
    assert "On-demand recording" in h and "badge live" not in h and 'id="waitbox" hidden' in h and "Starts in" not in h.split('id="waitbox"')[0]
    reg = client.get(f"/s/{slug}/register").text; assert "watch any time" in reg and not re.search(r"\bLIVE\b", reg)

# ------------------------------------------------------------------ 28-C/W: cold vs warm manifests, counts, cohorts, templates, timezone honesty
def test_recurring_manifest_cold_vs_warm_counts_and_cohort_flags():
    spec = {"warm": {"weekday": 6, "week_of_month": 2, "time": "18:00", "tz": "Europe/London"},
            "cold": {"cadence": "twice_weekly", "weekdays": [2, 6], "time": "18:00", "tz": "Europe/Berlin"}, "exclusions_capability": True, "exclusions_consent": False}
    man = WS.recurring_manifest(spec, 2026, 11)
    cold, warm = man["series"]["cold"], man["series"]["warm"]
    want = sum(1 for d in range(1, 31) if dt.date(2026, 11, d).weekday() in (2, 6))
    assert cold["count_this_month"] == want == 9 and warm["count_this_month"] == 1 and man["total_this_month"] == 10   # counted, not "five a month"
    assert warm["occurrences"][0]["starts"] == dt.datetime(2026, 11, 8, 18, 0, tzinfo=UK).timestamp()
    assert cold["cohort"]["status"] == "exclusions_unavailable" and cold["cohort"]["exclude"] == [] and "audience consent" in cold["cohort"]["missing"]
    man2 = WS.recurring_manifest({**spec, "exclusions_consent": True}, 2026, 11)
    assert man2["series"]["cold"]["cohort"]["status"] == "excluded" and "email list" in man2["series"]["cold"]["cohort"]["exclude"]
    assert not re.search(r"@|\+44", json.dumps(man2))                                # categories only: no list ever leaves the workspace
    weekly = WS.recurring_manifest({"cold": {"cadence": "weekly", "weekdays": [2], "time": "18:00", "tz": "Europe/Berlin"}}, 2026, 11)
    assert weekly["series"]["cold"]["count_this_month"] == 4 and weekly["total_this_month"] == 4
    assert man["expected_attendees"] is None and not W.COUNTER_RX.search(json.dumps(man)) and "No planted questions" in man["audience_rule"]
    with pytest.raises(ValueError): WS.recurring_manifest({"cold": {"cadence": "daily", "tz": "Europe/Berlin"}}, 2026, 11)
    # 'CET' is a question, not a conversion
    amb = WS.recurring_manifest({"cold": {"cadence": "weekly", "weekdays": [2], "time": "18:00", "tz": "CET"}}, 2026, 11)
    assert "cold" not in amb["series"] and amb["questions"][0]["needs_clarification"] and "Europe/Berlin" in amb["questions"][0]["options"]
    assert WS.tz_clarify("Europe/London")["ok"] and not WS.tz_clarify("")["ok"]
    new = WS.recurring_manifest({**spec, "presenter_experience": "new"}, 2026, 11); assert any("rehearse" in q.get("advice", "") for q in new["questions"])

def test_dst_gap_and_fold_are_flagged_not_converted():
    gap = WS.local_time_flags(dt.date(2026, 3, 29), 1, 30, UK); assert gap["nonexistent"] and not gap["ambiguous"]
    fold = WS.local_time_flags(dt.date(2026, 10, 25), 1, 30, UK); assert fold["ambiguous"] and not fold["nonexistent"]
    ok = WS.local_time_flags(dt.date(2026, 11, 4), 18, 0, UK); assert not ok["ambiguous"] and not ok["nonexistent"]
    man = WS.recurring_manifest({"cold": {"cadence": "weekly", "weekdays": [6], "time": "01:30", "tz": "Europe/London"}}, 2026, 10)
    assert any(q.get("starts") == fold["starts"] for q in man["questions"])

def test_cold_and_warm_run_of_show_distinct_classic_kept():
    u = {"role": "owner", "username": "boss"}; req = "run a webinar on getting booked calls from Instagram for my offer Client Engine Coaching $2,000 on Thursday at 7pm"
    classic = WS.plan(req, u, owner=True); cold = WS.plan(req, u, owner=True, template="cold"); warm = WS.plan(req, u, owner=True, template="warm")
    assert [s["key"] for s in classic["run_of_show"]] == ["intro", "story", "content", "beliefs", "offer", "close", "qa"] and classic["template"] == "classic"
    ck = [s["key"] for s in cold["run_of_show"]]
    assert ck == ["intro", "content", "pitch1", "content2", "pitch2", "examples", "pitch3"]
    p1 = next(s for s in cold["run_of_show"] if s["key"] == "pitch1"); assert p1["start_min"] == 20 and p1["permission"] and p1["minutes"] <= 5
    assert ck.count("pitch1") + ck.count("pitch2") + ck.count("pitch3") == 3 and ck.index("examples") > ck.index("pitch2")
    wk = [s["key"] for s in warm["run_of_show"]]; assert wk != ck and wk != [s["key"] for s in classic["run_of_show"]] and wk.count("offer") == 1 and "pitch1" not in wk
    for p in (classic, cold, warm):
        assert p["total_min"] == sum(s["minutes"] for s in p["run_of_show"]) and all(sl["notes"] for sl in p["slides"])
        j = json.dumps(p); assert not W.COUNTER_RX.search(j) and "No planted questions" in j and not re.search(r"plant someone|implant", j, re.I)
        assert not p["live_qa"] and "live Q&A" not in json.dumps(p["slides"])    # the in-app room is an automated showing
    assert "live Q&A" in json.dumps(WS.plan(req, u, owner=True, live_qa=True)["slides"])
    with pytest.raises(ValueError): WS.plan(req, u, owner=True, template="hot")
    assert WS.room_html(WS.create(req, u), now=time.time() + 10 ** 6).count("NOW SHOWING") == 1

# ------------------------------------------------------------------ 28-C/W: atomic versioned rollover
def test_rollover_two_workers_crash_retry_and_old_links(monkeypatch):
    u = {"role": "owner", "username": "boss"}
    se = {"type": "cold", "cadence": "weekly", "weekdays": [2], "time": "18:00", "tz": "Europe/Berlin", "template": "cold"}
    now = dt.datetime(2026, 11, 2, 12, 0, tzinfo=ZoneInfo("Europe/Berlin")).timestamp()
    sr = WS.series_create("run a cold webinar on booked calls for my offer Client Engine Coaching", u, se, now=now, demo=True)
    first = sr["current"]; assert sr["version"] == 1 and first["starts"] == dt.datetime(2026, 11, 4, 18, 0, tzinfo=ZoneInfo("Europe/Berlin")).timestamp()
    ev1 = WS.load(first["id"]); assert ev1["plan"]["template"] == "cold" and ev1["status"] == "scheduled"
    WS.register(first["id"], "Demo Reg (DEMO)", "demo.roll@example.test", demo=True); tok = next(iter(WS.people(first["id"]).values()))["token"]
    assert WS.rollover(sr["id"], now + 3600)["version"] == 1                               # before the start: nothing changes
    # the event starts: two workers roll at once -> exactly one next event, one version bump
    t0 = first["starts"] + 1; out = []
    th = [threading.Thread(target=lambda: out.append(WS.rollover(sr["id"], t0))) for _ in range(2)]; [x.start() for x in th]; [x.join() for x in th]
    assert len(out) == 2 and all(o["version"] == 2 for o in out) and out[0]["current"]["id"] == out[1]["current"]["id"] != first["id"]
    cur = out[0]["current"]; assert cur["starts"] == dt.datetime(2026, 11, 11, 18, 0, tzinfo=ZoneInfo("Europe/Berlin")).timestamp()
    old = WS.load(first["id"]); assert old["status"] == "superseded" and old["next_event"] == cur["id"] and old["when"]["starts"] == first["starts"]   # timing + room preserved
    assert WS.people(first["id"])[ "demo.roll@example.test"]["token"] == tok and WS.people(cur["id"]) == {}                                   # registrants stay on their event
    h = WS.room_html(old, token=tok, now=t0 + 60); assert "finished" in h and f"/w/{cur['id']}/room" in h and "NOW SHOWING" not in h and not re.search(r"\bLIVE\b", h)
    assert "NOW SHOWING" not in WS.room_html(WS.load(cur["id"]), now=t0 + 60) and "STARTS SOON" in WS.room_html(WS.load(cur["id"]), now=t0 + 60)
    # crash after the event file is written but before the manifest is saved -> the retry reuses the same event, no duplicate
    t1 = cur["starts"] + 1; real = WS._series_save; boom = {"n": 0}
    def flaky(sr_):
        if sr_.get("version") == 3 and boom["n"] == 0: boom["n"] += 1; raise OSError("disk went away (simulated)")
        return real(sr_)
    monkeypatch.setattr(WS, "_series_save", flaky)
    with pytest.raises(OSError): WS.rollover(sr["id"], t1)
    sr3 = WS.rollover(sr["id"], t1); assert sr3["version"] == 3 and sr3["current"]["id"] != cur["id"]
    mine = [d.name for d in WS.root().iterdir() if (d / "event.json").is_file() and json.loads((d / "event.json").read_text()).get("series") == sr["id"]]
    assert sorted(mine) == sorted({first["id"], cur["id"], sr3["current"]["id"]}) and len(sr3["history"]) == 2
    assert WS.series_tick(t1) == 0                                                            # already rolled: the tick is a no-op
    assert not W.COUNTER_RX.search(json.dumps(sr3)) and "attendees" not in json.dumps(sr3["current"])

def test_portable_labels_have_no_windows_only_directives():
    assert re.fullmatch(r"[A-Z][a-z]{2} \d{1,2} [A-Z][a-z]{2}, \d{2}:\d{2} UK time", W.reg_label(1793000000))
    assert "Europe/Berlin" not in W.reg_label(1793000000, "Europe/Berlin") and W.reg_label(1793000000, "Europe/Berlin").endswith("Berlin time")
    lab = WS.when_obj(1793000000, "Europe/London")["label"]; assert re.match(r"[A-Z][a-z]+day \d{1,2} [A-Z][a-z]+ 2026, \d{1,2}:\d{2}(am|pm) ", lab) and not lab.startswith("0")
