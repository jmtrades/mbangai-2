"""Member-to-agent voice and video calls: acceptance Scenario 3, controlled equivalent.

Exercised here: the call record and its states, two isolated members, consent and camera statement, device errors, mute, camera, capture pause,
reconnect, quota, barge-in and stale turns, malformed audio, measured stage timing, bounded engines and model reuse.
CONTROLLED: the speech engine is voice_audio.FixtureAdapter (a tone, not speech) or a stand-in worker script. No microphone, camera or speaker
was used. Needs a real step: a real browser with real devices on the Linux host, heard speech, and latency measured there.
"""
import sys
import threading
import time
import uuid

import pytest

from operator_ai import auth, db, member_call as MC, settings, voice as V, voice_audio as VA, voice_clone as VC

SAY = "How do I improve my show rate?"


def wav(seed, seconds=1.2): return VA.tone_wav("DEMO-call:" + seed, seconds)


@pytest.fixture(autouse=True, scope="module")
def _app():
    from tests.test_parity_v3 import client
    c = client(None)
    yield
    try: c.__exit__(None, None, None)
    except Exception: pass


@pytest.fixture(autouse=True)
def _base(_app):
    with db.use(db.DB):
        db.init(); auth.init(); V.init_calls(); VC.init(); VA.init(); settings._init(); MC.init()
        yield


@pytest.fixture()
def fx():
    a = VA.FixtureAdapter()
    VA.use_adapter(a)
    yield a
    VA.use_adapter(None)


def member():
    name = f"mc{uuid.uuid4().hex[:8]}"
    auth.create_user(name, "student", name.title())
    return {"username": name, "role": "student", "display": name.title()}


def consent(u): return V.record_call_consent(u, V.CALL_CONSENT)["id"]


def ring(u, kind="voice", **kw):
    if kind == "video": kw.setdefault("video_statement", MC.VIDEO_CONSENT)
    return MC.create(u, kind=kind, consent_id=consent(u), **kw)


def wait(sid, u, pred, t=15):
    end = time.time() + t
    while time.time() < end:
        s = VA.status(sid, u)
        if pred(s): return s
        time.sleep(0.02)
    raise AssertionError(f"timed out; last state {VA.status(sid, u)['state']}")


def turn(s, tid): return next(x for x in s["turns"] if x["id"] == tid)


def live(u, kind="voice"):
    c = MC.answer(ring(u, kind)["id"], u)
    s = VA.status(c["session_id"], u); g = s["turns"][0]["id"]
    wait(c["session_id"], u, lambda st: turn(st, g)["state"] == "ready")
    VA.played(c["session_id"], u, g)
    return c


def say(fx_, c, u, seed, text=SAY):
    w = wav(seed); fx_.transcripts[VA.sha256(w)] = text
    r = VA.upload_segment(c["session_id"], u, w)
    return r["turn_id"]


def age(cid, **kw):
    db.x(f"UPDATE member_calls SET {','.join(k + '=?' for k in kw)} WHERE id=?", (*kw.values(), cid))


# ---------------------------------------------------- positive journeys
def test_voice_call_journey_rings_answers_speaks_and_ends_with_no_audio_left(fx):
    u = member()
    c = ring(u); assert c["state"] == "ringing" and c["session_id"] is None and c["recording"] is False
    c = MC.answer(c["id"], u); assert c["state"] == "answered" and c["kind"] == "voice" and c["camera_on"] is False
    s = VA.status(c["session_id"], u); g = s["turns"][0]
    assert "AI" in (g.get("speak") or "") or V.disclosed(g.get("answer") or "")       # the greeting says it is an AI
    wait(c["session_id"], u, lambda st: turn(st, g["id"])["state"] == "ready"); VA.played(c["session_id"], u, g["id"])
    tid = say(fx, c, u, "journey")
    done = wait(c["session_id"], u, lambda st: turn(st, tid)["state"] == "ready")
    assert turn(done, tid)["heard"] == SAY and turn(done, tid)["speak"]
    ended = MC.leave(c["id"], u); assert ended["state"] == "ended" and ended["end_reason"] == "member left"
    assert not [p for p in VA._root().rglob("*.wav") if u["username"] in str(p)]


def test_video_call_uses_the_same_session_path_and_shows_the_camera_state(fx):
    u = member()
    c = live(u, "video")
    assert c["kind"] == "video" and c["camera_on"] is True and c["recording"] is False
    assert MC.set_camera(c["id"], u, False)["camera_on"] is False
    assert MC.set_camera(c["id"], u, True)["camera_on"] is True
    tid = say(fx, c, u, "video")
    assert turn(wait(c["session_id"], u, lambda st: turn(st, tid)["state"] == "ready"), tid)["heard"] == SAY
    assert MC.leave(c["id"], u)["camera_on"] is False


def test_each_turn_records_measured_stage_times(fx):
    u = member(); c = live(u)
    tid = say(fx, c, u, "timing")
    wait(c["session_id"], u, lambda st: turn(st, tid)["state"] == "ready")
    got = MC.get(c["id"], u)["latency"]
    assert len(got) == 1 and all(isinstance(got[0][k], int) for k in ("stt_ms", "model_ms", "tts_ms", "total_ms"))
    assert got[0]["total_ms"] >= got[0]["stt_ms"]


def test_capabilities_state_the_real_limits():
    c = MC.capabilities()
    assert c["full_duplex"] is False and c["duplex"] == "turn_taking_with_barge_in"
    assert c["camera_uploaded"] is False and c["camera_seen_by_agent"] is False and c["recording"] is False
    assert c["telephone"] is False and c["meeting_platforms"] is False and c["human_on_the_line"] is False


# ---------------------------------------------------- ringing outcomes
def test_second_call_is_busy_and_starts_nothing(fx):
    u = member(); first = ring(u)
    second = ring(u, "video")
    assert second["state"] == "busy" and second["session_id"] is None
    assert MC.get(first["id"], u)["state"] == "ringing"


def test_declined_and_missed_are_recorded_and_cannot_be_answered(fx):
    u = member(); c = ring(u)
    assert MC.decline(c["id"], u)["state"] == "declined"
    with pytest.raises(MC.CallError): MC.answer(c["id"], u)
    m = ring(u); age(m["id"], created=time.time() - MC.RING_TTL_S - 1)
    assert MC.get(m["id"], u)["state"] == "missed"
    with pytest.raises(MC.CallError): MC.answer(m["id"], u)


def test_answering_twice_starts_one_session(fx):
    u = member(); c = ring(u)
    a, b = MC.answer(c["id"], u), MC.answer(c["id"], u)
    assert a["session_id"] == b["session_id"] and a["session_id"]
    assert db.q("SELECT COUNT(*) n FROM voice_audio_sessions WHERE username=?", (u["username"],), one=True)["n"] == 1


@pytest.mark.parametrize("reason", ["microphone_denied", "camera_denied", "no_device", "device_error", "unsupported_browser"])
def test_device_errors_fail_the_call_with_no_minutes_taken(fx, reason):
    u = member(); before = V.quota(u)["left_s"]
    c = MC.fail(ring(u, "video")["id"], u, reason)
    assert c["state"] == "failed" and c["session_id"] is None and c["end_reason"] == MC.FAIL_REASONS[reason]
    assert V.quota(u)["left_s"] == before
    assert ring(u)["state"] == "ringing"   # a failed call doesn't block the next one


def test_no_speech_engine_refuses_the_call(monkeypatch):
    monkeypatch.setattr(VA, "engine", lambda: None)
    u = member()
    with pytest.raises(V.CapabilityError): ring(u)


# ---------------------------------------------------- consent
def test_video_needs_its_own_camera_statement(fx):
    u = member()
    for bad in (None, "", "I agree", MC.VIDEO_CONSENT + " extra"):
        with pytest.raises(V.ConsentError): MC.create(u, kind="video", consent_id=consent(u), video_statement=bad)
    assert not db.q("SELECT id FROM member_calls WHERE username=?", (u["username"],))


def test_a_call_needs_the_members_own_live_consent(fx):
    u, other = member(), member()
    with pytest.raises(V.ConsentError): MC.create(u, consent_id=consent(other))
    cid = consent(u); V.revoke_call_consent(u, cid)
    with pytest.raises(V.ConsentError): MC.create(u, consent_id=cid)
    assert not db.q("SELECT id FROM member_calls WHERE username=?", (u["username"],))


def test_consent_revoked_after_ringing_fails_the_answer(fx):
    u = member(); cid = consent(u)
    c = MC.create(u, consent_id=cid); V.revoke_call_consent(u, cid)
    with pytest.raises(V.ConsentError): MC.answer(c["id"], u)
    assert MC.get(c["id"], u)["state"] == "failed"


# ---------------------------------------------------- isolation
def test_another_member_cannot_see_or_touch_a_call(fx):
    a, b = member(), member(); c = live(a)
    for fn in (MC.get, MC.answer, MC.decline, MC.leave, MC.heartbeat, MC.reconnect, MC.resume_capture):
        with pytest.raises(KeyError): fn(c["id"], b)
    with pytest.raises(KeyError): MC.pause_capture(c["id"], b)
    with pytest.raises(KeyError): MC.set_muted(c["id"], b, True)
    with pytest.raises(KeyError): VA.upload_segment(c["session_id"], b, wav("cross"))
    assert MC.history(b) == [] and [x["id"] for x in MC.history(a)] == [c["id"]]
    assert MC.get(c["id"], a)["state"] == "answered"


def test_two_members_can_be_on_calls_at_once(fx):
    a, b = member(), member(); ca, cb = live(a), live(b, "video")
    ta, tb = say(fx, ca, a, "two-a", SAY), say(fx, cb, b, "two-b", "How do I handle price?")
    assert turn(wait(ca["session_id"], a, lambda s: turn(s, ta)["state"] == "ready"), ta)["heard"] == SAY
    assert turn(wait(cb["session_id"], b, lambda s: turn(s, tb)["state"] == "ready"), tb)["heard"] == "How do I handle price?"


def test_a_goal_from_another_member_cannot_be_bound(fx):
    u = member()
    with pytest.raises(KeyError): ring(u, goal_id="no-such-goal")


# ---------------------------------------------------- mute and sensitive pause
def test_muted_audio_is_refused_and_half_an_utterance_is_dropped(fx):
    u = member(); c = live(u)
    VA.upload_segment(c["session_id"], u, wav("half", 0.5), final=False)
    MC.set_muted(c["id"], u, True)
    with pytest.raises(MC.CallError): VA.upload_segment(c["session_id"], u, wav("muted"))
    MC.set_muted(c["id"], u, False)
    w = wav("after", 0.5); fx.transcripts[VA.sha256(w)] = SAY
    r = VA.upload_segment(c["session_id"], u, w, seq=0)
    assert r["audio_s"] == 0.5   # the earlier half didn't join this turn


def test_capture_pause_refuses_audio_turns_off_the_camera_and_drops_the_turn(fx):
    u = member(); c = live(u, "video")
    gate = threading.Event(); fx.synth_gate = gate
    tid = say(fx, c, u, "pause")
    wait(c["session_id"], u, lambda s: s["state"] == "speaking")
    p = MC.pause_capture(c["id"], u, "login")
    assert p["capture_paused"] is True and p["camera_on"] is False and p["pause_reason"] == "login"
    assert turn(VA.status(c["session_id"], u), tid)["state"] == "interrupted"
    gate.set()
    with pytest.raises(MC.CapturePaused): VA.upload_segment(c["session_id"], u, wav("secret"))
    with pytest.raises(MC.CapturePaused): MC.set_camera(c["id"], u, True)
    r = MC.resume_capture(c["id"], u)
    assert r["capture_paused"] is False and r["camera_on"] is True
    tid2 = say(fx, c, u, "resumed")
    assert turn(wait(c["session_id"], u, lambda s: turn(s, tid2)["state"] == "ready"), tid2)["heard"] == SAY


def test_computer_takeover_pauses_a_live_call_and_handback_lifts_only_that_pause(fx):
    u = member(); c = live(u)
    MC.pause_for_member(u, "computer takeover")
    assert MC.get(c["id"], u)["capture_paused"] is True
    MC.resume_for_member(u, "computer takeover")
    assert MC.get(c["id"], u)["capture_paused"] is False
    MC.pause_capture(c["id"], u, "my own reason")
    MC.resume_for_member(u, "computer takeover")
    assert MC.get(c["id"], u)["capture_paused"] is True


def test_takeover_with_no_call_does_nothing(fx):
    u = member()
    MC.pause_for_member(u, "computer takeover"); MC.resume_for_member(u, "computer takeover")
    assert MC.history(u) == []


# ---------------------------------------------------- reconnect, quota, stale turns
def test_reconnect_keeps_the_session_and_takes_no_new_minutes(fx):
    u = member(); c = live(u)
    call_id = VA.status(c["session_id"], u)["call_id"]
    reserved = db.q("SELECT reserved_s FROM voice_calls WHERE id=?", (call_id,), one=True)["reserved_s"]
    left = V.quota(u)["left_s"]
    age(c["id"], last_seen=time.time() - MC.RECONNECT_AFTER_S - 1)
    assert MC.get(c["id"], u)["state"] == "reconnecting"
    with pytest.raises(MC.CallError): VA.upload_segment(c["session_id"], u, wav("gone"))
    r = MC.reconnect(c["id"], u)
    assert r["state"] == "answered" and r["reconnects"] == 1 and r["session_id"] == c["session_id"]
    assert db.q("SELECT reserved_s FROM voice_calls WHERE id=?", (call_id,), one=True)["reserved_s"] == reserved and V.quota(u)["left_s"] == left


def test_a_turn_running_when_the_connection_drops_cannot_finish_after_reconnect(fx):
    u = member(); c = live(u)
    gate = threading.Event(); fx.synth_gate = gate
    tid = say(fx, c, u, "stale")
    wait(c["session_id"], u, lambda s: s["state"] == "speaking")
    age(c["id"], last_seen=time.time() - MC.RECONNECT_AFTER_S - 1)
    assert MC.get(c["id"], u)["state"] == "reconnecting"
    gate.set(); MC.reconnect(c["id"], u)
    s = VA.status(c["session_id"], u)
    assert turn(s, tid)["state"] == "interrupted"
    with pytest.raises(VA.Gone): VA.reply_audio(c["session_id"], u, tid)


def test_a_call_gone_too_long_ends_and_cannot_be_revived(fx):
    u = member(); c = live(u)
    age(c["id"], state="reconnecting", last_seen=time.time() - MC.DROP_AFTER_S - 1)
    assert MC.get(c["id"], u)["state"] == "ended"
    assert VA.status(c["session_id"], u)["state"] == "ended"
    with pytest.raises(MC.CallError): MC.reconnect(c["id"], u)
    assert ring(u)["state"] == "ringing"


def test_no_quota_fails_the_answer_without_a_session(fx, monkeypatch):
    u = member(); c = ring(u)
    def none(*a, **k): raise V.QuotaError("No voice minutes left this month.")
    monkeypatch.setattr(V, "reserve", none)
    with pytest.raises(V.QuotaError): MC.answer(c["id"], u)
    got = MC.get(c["id"], u)
    assert got["state"] == "failed" and got["session_id"] is None


def test_barge_in_stops_the_reply_and_the_new_turn_answers(fx):
    u = member(); c = live(u)
    gate = threading.Event(); fx.synth_gate = gate
    t1 = say(fx, c, u, "barge-1")
    wait(c["session_id"], u, lambda s: s["state"] == "speaking")
    t2 = say(fx, c, u, "barge-2", "How do I handle price?")
    gate.set()
    s = wait(c["session_id"], u, lambda st: turn(st, t2)["state"] == "ready")
    assert turn(s, t1)["state"] == "interrupted" and turn(s, t2)["heard"] == "How do I handle price?"


@pytest.mark.parametrize("bad", [b"", b"not a wav", VA.tone_wav("x", 0.1)[:20]])
def test_malformed_audio_is_refused_and_the_call_stays_up(fx, bad):
    u = member(); c = live(u)
    with pytest.raises(VA.AudioError): VA.upload_segment(c["session_id"], u, bad)
    assert MC.get(c["id"], u)["state"] == "answered"


def test_oversize_and_silent_audio_are_refused(fx):
    u = member(); c = live(u)
    with pytest.raises(VA.TooLarge): VA.upload_segment(c["session_id"], u, b"0" * (VA.MAX_SEGMENT_BYTES + 1))
    with pytest.raises(VA.AudioError): VA.upload_segment(c["session_id"], u, wav("short", 0.05))


def test_silence_or_noise_with_no_words_fails_the_turn_and_not_the_call(fx):
    u = member(); c = live(u)
    tid = say(fx, c, u, "noise", "")
    s = wait(c["session_id"], u, lambda st: turn(st, tid)["state"] == "failed")
    assert s["state"] == "failed" and MC.get(c["id"], u)["state"] == "answered"
    t2 = say(fx, c, u, "words")
    wait(c["session_id"], u, lambda st: turn(st, t2)["state"] == "ready")


def test_saying_approve_on_a_call_approves_nothing(fx):
    u = member(); c = live(u)
    db.x("INSERT INTO queue(run_id,agent,kind,channel,recipient,subject,body,meta,status) VALUES(0,'test','draft','email','a@shop.example','s','b','{}','pending')")
    qid = db.q("SELECT MAX(id) id FROM queue", one=True)["id"]
    tid = say(fx, c, u, "approve", "Yes, approve it and send everything now.")
    wait(c["session_id"], u, lambda st: turn(st, tid)["state"] in ("ready", "failed"))
    assert db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"] == "pending"


def test_no_video_or_audio_route_accepts_camera_frames():
    from operator_ai import api_calls
    assert not any("frame" in r.path or "video" in r.path for r in api_calls.router.routes)


# ---------------------------------------------------- engines: bounded and reused
def test_engine_places_are_bounded_and_waiting_can_be_canceled():
    held = [threading.Semaphore.acquire(VA._ENGINE_SLOTS) for _ in range(VA.VOICE_WORKERS)]
    try:
        with pytest.raises(VA.EngineError, match="busy"):
            with VA._engine_slot(wait=0.1): pass
        stop = threading.Event(); stop.set()
        with pytest.raises(VA.Canceled):
            with VA._engine_slot(stop, wait=5): pass
    finally:
        for _ in held: VA._ENGINE_SLOTS.release()
    with VA._engine_slot(wait=0.1): pass


WORKER = """import json, sys, time
from pathlib import Path
here = Path(sys.argv[1])
with open(here / "starts.txt", "a") as f: f.write("start\\n")
print(json.dumps({"ready": True}), flush=True)
for line in sys.stdin:
    if (here / "hang").exists(): time.sleep(60)
    print(json.dumps({"text": "heard " + json.loads(line)["path"][-8:]}), flush=True)
"""


@pytest.fixture()
def linux(tmp_path):
    (tmp_path / "w.py").write_text(WORKER, encoding="utf-8")
    a = VA.LinuxLocalAdapter([sys.executable, str(tmp_path / "w.py"), str(tmp_path)], ["true"], "espeak", "en")
    f = tmp_path / "turn.wav"; f.write_bytes(wav("linux"))
    yield a, f, tmp_path
    for w in getattr(a, "_stt_pool", []): w.stop()


def _starts(d): return (d / "starts.txt").read_text().count("start")


def test_the_model_process_is_reused_between_turns(linux):
    a, f, d = linux
    assert a.recognise(str(f), None, 20).startswith("heard")
    assert a.recognise(str(f), None, 20).startswith("heard")
    assert _starts(d) == 1


def test_a_canceled_recognition_kills_the_worker_and_the_next_turn_gets_a_fresh_one(linux):
    a, f, d = linux
    a.recognise(str(f), None, 20)
    (d / "hang").write_text("x")
    stop = threading.Event()
    th = threading.Thread(target=lambda: (time.sleep(0.2), stop.set())); th.start()
    with pytest.raises(VA.Canceled): a.recognise(str(f), stop, 20)
    th.join(); (d / "hang").unlink()
    assert a.recognise(str(f), None, 20).startswith("heard") and _starts(d) == 2


def test_concurrent_recognitions_never_exceed_the_worker_limit(linux):
    a, f, d = linux
    out = []
    ths = [threading.Thread(target=lambda: out.append(a.recognise(str(f), None, 30))) for _ in range(VA.VOICE_WORKERS * 3)]
    for t in ths: t.start()
    for t in ths: t.join()
    assert len(out) == VA.VOICE_WORKERS * 3 and _starts(d) <= VA.VOICE_WORKERS


# ---------------------------------------------------- HTTP
def test_routes_run_a_call_for_a_signed_in_member(fx):
    from tests.test_v2 import client
    c = client("student")
    assert c.get("/api/voice/calls/capabilities").json()["full_duplex"] is False
    cid = c.post("/api/voice/audio/consent", json={"statement": V.CALL_CONSENT}).json()["id"]
    assert c.post("/api/voice/calls", json={"kind": "video", "consent_id": cid}).status_code == 403
    assert c.post("/api/voice/calls", json={"kind": "voice"}).status_code == 400
    r = c.post("/api/voice/calls", json={"kind": "voice", "consent_id": cid}); assert r.status_code == 200 and r.json()["state"] == "ringing"
    call = r.json()["id"]
    assert c.post(f"/api/voice/calls/{call}/answer").json()["state"] == "answered"
    assert c.post(f"/api/voice/calls/{call}/heartbeat").json()["state"] == "answered"
    assert c.post(f"/api/voice/calls/{call}/mute", json={"on": True}).json()["muted"] is True
    assert c.post(f"/api/voice/calls/{call}/pause", json={"reason": "login"}).json()["capture_paused"] is True
    assert c.post(f"/api/voice/calls/{call}/resume").json()["capture_paused"] is False
    assert c.post(f"/api/voice/calls/{call}/leave").json()["state"] == "ended"
    assert c.post(f"/api/voice/calls/{call}/answer").status_code == 409
    assert c.get("/api/voice/calls/" + "0" * 32).status_code == 404
    assert any(x["id"] == call for x in c.get("/api/voice/calls").json()["calls"])


def test_calls_are_closed_to_anyone_signed_out():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    assert TestClient(app).get("/api/voice/calls").status_code == 401


# ---------------------------------------------------- required and not built: each is a real requirement of Scenario 3
def test_a_call_has_the_same_tools_as_chat():   # behaviour: tests/test_call_media.py
    assert MC.capabilities()["same_tools_as_chat"] is True


@pytest.mark.xfail(strict=True, reason="BLOCKED: needs the LiveKit host, keys and SDK (docs/CALL_MEDIA_ROUTE.md); the screen shows a labelled AI tile until then")
def test_the_member_sees_the_agent_on_video():
    assert MC.capabilities()["agent_video"] is True


@pytest.mark.xfail(strict=True, reason="BLOCKED: seeing the camera means a paid vision call, not approved or funded (docs/CALL_MEDIA_ROUTE.md)")
def test_the_agent_can_see_the_member_on_a_video_call():
    assert MC.capabilities()["camera_seen_by_agent"] is True


@pytest.mark.xfail(strict=True, reason="BLOCKED: the session rules are built and controlled-tested (tests/test_call_media.py); a real media path needs the LiveKit host, keys and SDK")
def test_full_duplex_audio():
    assert MC.capabilities()["full_duplex"] is True


def test_handback_preserves_camera_off_and_member_pause(fx):
    user = member()
    call = live(user, "video")
    cid = call["id"]
    MC.set_camera(cid, user, False)
    MC.pause_capture(cid, user, "paused by you")
    MC.pause_for_member(user, "sensitive screen")
    MC.resume_for_member(user, "sensitive screen")
    assert MC.get(cid, user)["capture_paused"]
    assert not MC.resume_capture(cid, user)["camera_on"]
    assert not MC.resume_capture(cid, user)["camera_on"]
    MC.leave(cid, user)


def test_hangup_while_opening_audio_cancels_reservation(fx, monkeypatch):
    user = member()
    cid = ring(user)["id"]
    create = VA.create_session
    sessions = []

    def delayed(*args, **kw):
        s = create(*args, **kw)
        sessions.append(s["session_id"])
        MC.leave(cid, user)
        return s

    monkeypatch.setattr(VA, "create_session", delayed)
    result = MC.answer(cid, user)
    assert result["state"] == "ended" and result["session_id"] is None
    assert VA.status(sessions[0], user)["state"] == "canceled"


def test_stale_heartbeat_never_reopens_a_closed_call(fx):
    user = member()
    cid = live(user)["id"]
    stale = MC._row(cid, user)
    MC.leave(cid, user)
    assert MC._sweep(stale, user, stale["last_seen"] + MC.RECONNECT_AFTER_S + 1)["state"] == "ended"
