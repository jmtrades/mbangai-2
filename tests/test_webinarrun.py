import pytest
"""webrun: the done-for-you webinar MBang AI builds, hosts and RUNS. Intake card -> registration, confirmation, room, replay, slides,
reminder drafts (never sent), attendance -> QA gate -> approval -> the lifecycle tick runs it. Driven through the real routes. No network, no AI."""
import json, re, time, pytest
from fastapi.testclient import TestClient
from operator_ai import tenancy, sites, db, webinarrun as W, vslfunnel as V, llm
from tests.exec_fakes import tenant as _tenant, OWNER
def tenant(**k): return _tenant(fund=True, **k)   # builds are billed at their fixed price (Phase 2)

@pytest.fixture(autouse=True)
def _preconfirmed(monkeypatch):   # these tests are about the build itself; the Go ahead step has its own tests
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)

from tests.test_agent_exec import T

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

ANS = ("Webinar answers\nWhat will people learn?: how busy dads lose 10 kg without living in the gym\nWho is it for?: busy dads over 35\n"
       "When?: next Thursday 7pm\nWhat do you sell at the end?: 12-week 1:1 fat-loss coaching\nIts price: £3,000")

def _build(tid=951):
    t1 = T("run a webinar for me", tid); assert W.chat_turn(t1, tid, OWNER, t1.user_text)
    card = t1.cards("webinar_intake")[0]; assert [f["key"] for f in card["fields"] if f.get("required")] == ["topic", "who"]
    t2 = T(ANS, tid); assert W.chat_turn(t2, tid, OWNER, ANS)
    return t2.cards("webinar_run")[0]["webinar"], t2

def _pub(txt):
    assert not re.search(r"mbang|haynes|guarantee|seats? left|spots? left|last chance|\b\d+ (?:people|others) (?:are )?(?:watching|here)", txt, re.I), re.findall(r"mbang|haynes|guarantee|seats? left|last chance", txt, re.I)

def test_intent():
    assert W.wants_webinar("run a webinar for me") and W.wants_webinar("set up my masterclass") and W.wants_webinar("I need a webinar to sell my coaching")
    assert not W.wants_webinar("review my webinar") and not W.wants_webinar("what is a webinar") and not W.wants_webinar("build my VSL funnel")

def test_build_qa_publish_gate_and_no_bypass():
    t = tenant()
    with tenancy.use(t):
        w, t2 = _build()
        m = sites._meta(w["slug"])
        assert m["kind"] == "webr" and not m.get("published") and w["phase"] == "scheduled"
        assert len({x["seg"] for x in m["slides"]}) == 8 and len(w["run_of_show"]) == 8 and w["event"]["mode"] == "slides"
        assert w["qa"]["can_publish"] and w["qa"]["score"] >= 70, w["qa"]
        assert "Approve" in " ".join(t2.said) and "Nothing is sent" in " ".join(t2.said)
        _pub(json.dumps(m["copy"]["web"]) + json.dumps(m["slides"]))
        with pytest.raises(ValueError): sites.publish_hosted(w["slug"], OWNER, "https://pub.example")
        assert sites.go_live(sites.public(m), OWNER).get("published") in (None, {}) and not sites._meta(w["slug"]).get("published")
        assert W.settings_(w["slug"], OWNER, {"brand": "Jeremy Haynes Coaching"})["errors"]
        assert W.settings_(w["slug"], OWNER, {"headline": "Make £10k a month guaranteed"})["errors"]
        r = W.settings_(w["slug"], OWNER, {"brand": "Dad Strong", "stream_url": "https://example.com/x"}); assert r["errors"] and r["brand"] == "Dad Strong"
        r = W.settings_(w["slug"], OWNER, {"stream_url": "https://zoom.us/j/123456789"}); assert not r["errors"] and r["event"]["mode"] == "zoom"
        r = W.settings_(w["slug"], OWNER, {"mode": "slides", "stream_url": ""}); assert r["event"]["mode"] == "slides"
        st = W.request_publish(w["slug"], OWNER)
        assert st["live_url"].endswith(f"/s/{w['slug']}/register")
        q = db.q("SELECT * FROM queue WHERE kind='webinar-publish'", one=True); assert q["status"] == "approved"

def test_recording_mode_without_video_is_blocked():
    t = tenant()
    with tenancy.use(t):
        w, _ = _build(952)
        r = W.settings_(w["slug"], OWNER, {"mode": "recording"}); assert not r["qa"]["can_publish"]
        with pytest.raises(Exception): W.request_publish(w["slug"], OWNER)

def test_full_run_register_room_chat_offer_apply_replay(client):
    t = tenant()
    with tenancy.use(t):
        w, _ = _build(953); slug = w["slug"]
        pv = client.get(f"/s/{slug}/register"); assert pv.status_code == 200
        W.request_publish(slug, OWNER); m = W.load(slug); hk = m["host_key"]
    reg = client.get(f"/s/{slug}/register?utm_source=fb")
    assert reg.status_code == 200 and "UK time" in reg.text and "Preview" not in reg.text
    form = reg.text.split('id="register"', 1)[1].split("</form>", 1)[0]
    assert set(re.findall(r'<input type="(?:text|email|tel)" name="(\w+)"', form)) == {"name", "email"}
    _pub(reg.text)
    r = client.post(f"/s/{slug}/submit", data={"_page": "register", "name": "Demo Registrant", "email": "demo.webinar@example.com", "utm_source": "fb"}, follow_redirects=False)
    assert r.status_code == 303 and "/registered" in r.headers["location"]
    tok = re.search(r"[?&]r=([^&]+)", r.headers["location"]).group(1)
    c = client.get(r.headers["location"]); assert c.status_code == 200 and "/ics?r=" in c.text and "calendar" in c.text.lower()
    ics = client.get(f"/s/{slug}/ics?r={tok}"); assert ics.status_code == 200 and "BEGIN:VCALENDAR" in ics.text and "VALARM" in ics.text
    client.post(f"/s/{slug}/submit", data={"_page": "survey", "r": tok, "sv1": "Losing the last 5 kg", "sv2": "", "sv3": ""})
    client.post(f"/s/{slug}/submit", data={"_page": "sms", "r": tok, "phone": "+447700900123", "consent": "1"})
    # duplicate registration keeps one registrant
    r2 = client.post(f"/s/{slug}/submit", data={"_page": "register", "name": "Demo Registrant", "email": "DEMO.webinar@example.com"}, follow_redirects=False)
    assert tok in r2.headers["location"]
    with tenancy.use(t):
        qs = db.q("SELECT * FROM queue WHERE agent='webinar_run' AND kind!='webinar-publish'")
        assert qs and all(x["status"] == "pending" for x in qs), [(x["kind"], x["status"]) for x in qs]
        assert {x["channel"] for x in qs} == {"email"}   # no SMS sender: texts held, never drafted
        assert any(x["kind"] == "webinar-confirmation" for x in qs) and any(x["kind"] == "webinar-reminder" for x in qs)
        rr = W._reg(W.load(slug), tok); assert rr["drafts"].get("sms_held") and rr["survey"][0] == "Losing the last 5 kg"
        lead = db.q("SELECT * FROM leads WHERE source=?", (f"webinar:{slug}",), one=True); assert lead and "registered" in lead["message"].lower()
    # before start: room shows the countdown, chat closed
    room = client.get(f"/s/{slug}/room?r={tok}"); assert room.status_code == 200 and 'id="cd"' in room.text and "/x/room.js" in room.text
    assert "badge live" not in room.text and "Waiting room" in room.text
    assert "script-src 'self'" in room.headers["content-security-policy"]
    assert client.post(f"/s/{slug}/x/chat?r={tok}", json={"text": "hi"}).json().get("error")
    assert client.get(f"/s/{slug}/x/state").status_code == 403
    # host starts it (simulated clock)
    assert client.post(f"/s/{slug}/x/host", json={"action": "start"}).status_code == 403
    st = client.post(f"/s/{slug}/x/host?k={hk}", json={"action": "start"}).json(); assert st["phase"] == "live" and st["counts"]["registered"] == 1
    s = client.get(f"/s/{slug}/x/state?r={tok}").json(); assert s["phase"] == "live" and not s["offer"] and "counts" not in s
    lr = client.get(f"/s/{slug}/room?r={tok}").text; assert "badge live" not in lr and "Slide presentation" in lr and "seats" not in lr.lower() and "recorded training" not in lr   # never called live; no counters
    assert client.post(f"/s/{slug}/x/ping?r={tok}", json={"view": "room"}).json()["ok"]
    assert client.post(f"/s/{slug}/x/chat?r={tok}", json={"text": "Great point, see https://spam.example"}).json()["ok"]
    assert client.post(f"/s/{slug}/x/chat?r={tok}", json={"text": "again"}).json().get("error")   # rate limit
    chat = client.get(f"/s/{slug}/x/state?r={tok}").json()["chat"]; assert chat[-1]["text"].endswith("[link removed]") and chat[-1]["name"] == "Demo"
    client.post(f"/s/{slug}/x/host?k={hk}", json={"action": "next"})
    st = client.post(f"/s/{slug}/x/host?k={hk}", json={"action": "offer"}).json(); assert st["offer"]
    assert client.get(f"/s/{slug}/x/state?r={tok}").json()["offer"]
    assert client.post(f"/s/{slug}/x/offer?r={tok}").json()["ok"]
    a = client.get(f"/s/{slug}/apply?w={tok}", follow_redirects=False); assert a.status_code == 303 and "apply?t=" in a.headers["location"]
    assert client.get(a.headers["location"]).status_code == 200
    with tenancy.use(t):
        mm = W.load(slug); assert W.phase(mm) == "live" and mm["run"].get("live_at")
    st = client.post(f"/s/{slug}/x/host?k={hk}", json={"action": "end"}).json(); assert st["phase"] == "replay"
    rp = client.get(f"/s/{slug}/replay?r={tok}"); assert rp.status_code == 200 and "Replay available until" in rp.text; _pub(rp.text)
    assert client.get(f"/s/{slug}/replay").status_code == 200   # email gate for strangers
    assert client.post(f"/s/{slug}/x/ping?r={tok}", json={"view": "replay"}).json()["ok"]
    with tenancy.use(t):
        mm = W.load(slug); rows = W.regs(mm)
        assert len(rows) == 1 and rows[0]["status"] == "attended" and rows[0]["offer_click"] and rows[0]["applied"]
        assert mm["run"]["summary"] == {"registered": 1, "attended": 1, "show_rate": 100}
        post = db.q("SELECT * FROM queue WHERE kind='webinar-followup'"); assert post and all(x["status"] == "pending" for x in post)
        assert any("attended" in json.loads(x["meta"])["template"] for x in post)
        lead = db.q("SELECT * FROM leads WHERE source=?", (f"webinar:{slug}",), one=True); assert "attended" in lead["message"].lower()
        csv = W.regs_csv(mm); assert "demo.webinar@example.com" in csv and "attended" in csv
        sts = W.state(mm)["stats"]; assert sts["show_rate"] == 100 and "call_requests" in sts and "watched_replay" in sts
    client.post(f"/s/{slug}/x/host?k={hk}", json={"action": "close_replay"})
    cl = client.get(f"/s/{slug}/replay?r={tok}"); assert "replay has closed" in cl.text.lower()
    with tenancy.use(t): assert W.load(slug)["run"].get("closed_at")

def test_lifecycle_tick_runs_on_the_clock_and_noshow_followups(client):
    t = tenant()
    with tenancy.use(t):
        w, _ = _build(954); slug = w["slug"]
        W.request_publish(slug, OWNER); m = W.load(slug)
        f = W.register(m, {"name": "Demo Noshow", "email": "demo.noshow@example.com"}, {})
        st = m["event"]["starts"]
        assert W.lifecycle_tick(st - 60) >= 1 and W.load(slug)["run"].get("opened_at")
        W.lifecycle_tick(st + 600); assert W.load(slug)["run"].get("live_at")
        W.lifecycle_tick(st + 81 * 60); mm = W.load(slug); assert mm["run"]["summary"]["attended"] == 0
        post = [json.loads(x["meta"])["template"] for x in db.q("SELECT meta FROM queue WHERE kind='webinar-followup'")]
        assert "noshow-1h" in post and "replay-final" in post
        W.lifecycle_tick(st + 80 * 60 + 73 * 3600); assert W.load(slug)["run"].get("closed_at")
        assert W.regs(W.load(slug))[0]["status"] == "no-show"

def test_unpublished_never_runs_and_previews(client):
    t = tenant()
    with tenancy.use(t):
        w, _ = _build(955); slug = w["slug"]; st = W.load(slug)["event"]["starts"]
        assert W.lifecycle_tick(st + 600) == 0
    for pv in ("live", "live-offer", "replay", "closed"):
        assert client.get(f"/s/{slug}/room?preview={pv}").status_code == 200
    assert client.get(f"/s/{slug}/replay?preview=replay").status_code == 200

def test_recording_upload_and_live_label(client):
    t = tenant()
    with tenancy.use(t):
        w, _ = _build(956); slug = w["slug"]
        r = W.settings_(slug, OWNER, {"stream_url": "https://www.youtube.com/live/abcdefghijk"}); assert r["event"]["mode"] == "youtube"
        W.request_publish(slug, OWNER); m = W.load(slug)
        W.host_action(m, "start")
    reg = client.post(f"/s/{slug}/submit", data={"_page": "register", "name": "Demo Live", "email": "demo.live@example.com", "next": "room"}, follow_redirects=False)
    assert "/room?" in reg.headers["location"]
    room = client.get(reg.headers["location"]); assert "LIVE" in room.text and "youtube" in room.text

def test_start_ask_and_goal_routing(monkeypatch):
    t = tenant()
    with tenancy.use(t):
        m = W.build_for(OWNER, "build and run a webinar for busy dads over 35 on losing 10 kg"); assert m["kind"] == "webr" and not m.get("published")
        v = V.build_for(OWNER, "build my VSL funnel for my £3,000 coaching for busy dads"); assert v["kind"] == "vslf" and not v.get("published")
