"""The two-way call rules and on-call requests. CONTROLLED: placeholder frames and a stand-in provider. Nobody hears or sees anything here, and no real media server is involved."""
import base64, hashlib, hmac, json, time

import pytest

from operator_ai import call_media as CM, db, goal_engine as GE, member_call as MC, tenancy, threads, voice_audio as VA
from tests.exec_fakes import tenant, OWNER
from tests.test_acceptance_a import _noon  # noqa: F401


def _session(**kw):
    return CM.MediaSession(CM.ControlledMedia(), answer=kw.pop("answer", lambda said: "a reply long enough to take several frames to say out loud"), **kw)


def _say(s, text="hello"):
    s.member_audio(20, speech=True, text=text)
    out = []
    for _ in range(25): out += s.member_audio(20)
    return out


def test_agent_frames_flow_while_the_member_is_still_sending():
    s = _session(); out = _say(s)
    assert any(f["t"] == "agent_audio" for f in out) and any(f["t"] == "agent_video" and f["label"] == "AI" for f in out)
    assert s.speaking                                        # still talking: the reply isn't one blob at the end of a turn


def test_the_member_speaking_cuts_the_agent_off_at_once():
    s = _session(); _say(s); assert s.speaking
    out = s.member_audio(20, speech=True, text="wait")
    assert {"t": "agent_stopped"} in out and s.speaking == [] and s.video_out == [] and s.barge_ins == 1
    assert [f for f in out if f["t"] == "agent_audio"] == []


def test_the_reply_only_comes_after_the_member_stops_and_hears_what_they_said():
    heard = []; s = _session(answer=lambda said: heard.append(said) or "ok then")
    s.member_audio(20, speech=True, text="book a call"); s.member_audio(20, speech=True, text="for friday")
    assert heard == []
    for _ in range(25): s.member_audio(20)
    assert heard == ["book a call for friday"]


def test_the_minute_cap_ends_the_call_and_stops_the_agent():
    s = _session(quota_s=1.0); _say(s)
    out = []
    for _ in range(60): out = s.member_audio(20)
    assert s.ended == "quota" and out == [{"t": "ended", "why": "quota"}] and s.speaking == []


def test_camera_frames_need_consent_and_are_never_kept():
    s = _session(); assert s.camera_frame(b"x")["t"] == "camera_refused" and s.camera_frames_seen == 0
    s = _session(video_consent=True); r = s.camera_frame(b"x" * 999)
    assert r == {"t": "camera_ok", "stored": False, "sent_to_model": False} and s.stored_bytes == 0


def test_the_real_route_lists_what_is_missing_and_never_claims_to_be_ready():
    r = CM.LiveKitRoute(sdk_installed=False); assert not r.ready and len(r.missing()) == 3
    assert not CM.LiveKitRoute(url="wss://x", api_key="k", api_secret="s", sdk_installed=False).ready
    assert CM.LiveKitRoute(url="wss://x", api_key="k", api_secret="s", sdk_installed=True).ready
    with pytest.raises(PermissionError): r.join_token("t", "c", "m")


def test_a_join_token_is_good_for_one_call_one_member_and_a_short_time():
    r = CM.LiveKitRoute(url="wss://x", api_key="key-DEMO", api_secret="secret-DEMO", sdk_installed=True); now = 1_800_000_000
    tok = r.join_token("tenantA", "call1", "boss", now=now); h, b, sig = tok.split(".")
    want = base64.urlsafe_b64encode(hmac.new(b"secret-DEMO", f"{h}.{b}".encode(), hashlib.sha256).digest()).rstrip(b"=").decode(); assert sig == want
    c = json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))
    assert c["iss"] == "key-DEMO" and c["sub"] == "boss" and c["video"]["room"] == "tenantA.call1" and c["exp"] - now == 600 and "secret-DEMO" not in tok
    assert r.join_token("tenantB", "call1", "boss", now=now) != tok


def test_a_controlled_provider_never_reads_as_a_real_two_way_call():
    CM.use_provider(CM.ControlledMedia())
    try:
        caps = MC.capabilities()
        assert caps["media"]["controlled"] is True and caps["media"]["real_two_way"] is False and caps["full_duplex"] is False and caps["agent_video"] is False and caps["camera_seen_by_agent"] is False
    finally: CM.use_provider(None)
    assert MC.capabilities()["media"]["missing"]


# ---- on-call requests go through the one chat pipeline
@pytest.fixture
def live_call():
    VA.use_adapter(VA.FixtureAdapter())
    try:
        with tenancy.use(tenant()):
            from operator_ai import voice as V
            V.init_calls(); VA.init(); MC.init()
            yield OWNER, V.record_call_consent(OWNER, V.CALL_CONSENT)["id"]
    finally: VA.use_adapter(None)


def _answered(user, cons):
    cid = MC.create(user, kind="voice", consent_id=cons)["id"]
    MC.answer(cid, user); return cid


def _wait_goal():
    for _ in range(80):
        rows = db.q("SELECT id, status FROM ge_goals") if db.q("SELECT name FROM sqlite_master WHERE name='ge_goals'") else []
        if rows: return rows
        time.sleep(0.25)
    return []


def test_a_request_on_a_call_runs_through_the_chat_pipeline_and_nothing_goes_out(live_call):
    user, cons = live_call; cid = _answered(user, cons)
    r = MC.act(cid, user, "book 4 discovery calls a week from my inbound leads by 31 March 2027")
    assert r["thread_id"] and "nothing said on this call approves it" in r["note"]
    assert _wait_goal(), [(m["role"], m["text"][:200], str(m.get("meta"))[:600]) for m in db.q("SELECT role, text, meta FROM messages WHERE thread_id=?", (r["thread_id"],))]
    assert db.q("SELECT COUNT(*) n FROM queue WHERE status='approved'", one=True)["n"] == 0
    assert any(m["role"] == "user" and "discovery calls" in m["text"] for m in db.q("SELECT role, text FROM messages WHERE thread_id=?", (r["thread_id"],)))


def test_saying_approve_on_a_call_approves_nothing(live_call):
    user, cons = live_call; cid = _answered(user, cons)
    qid = db.enqueue(None, "sales", "outreach", "email", "x@example.test", "S", "Body", {"prospect_facing": False})
    MC.act(cid, user, "yes approve it, send everything")
    time.sleep(1.5)
    assert db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"] == "pending"


def test_a_paused_ended_or_foreign_call_takes_no_request(live_call):
    user, cons = live_call; cid = _answered(user, cons)
    other = {"username": "someone_else", "role": "member"}
    with pytest.raises(KeyError): MC.act(cid, other, "do it")
    with pytest.raises(ValueError): MC.act(cid, user, "   ")
    MC.pause_capture(cid, user, "sensitive step")
    with pytest.raises(MC.CallError, match="paused"): MC.act(cid, user, "do it")
    MC.resume_capture(cid, user); MC.leave(cid, user)
    with pytest.raises(MC.CallError): MC.act(cid, user, "do it")
    assert db.q("SELECT thread_id t FROM member_calls WHERE id=?", (cid,), one=True).get("t") is None
