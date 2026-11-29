"""Package 40: push-to-talk AUDIO sessions (voice_audio.py + api_audio.py).

EVIDENCE LEVELS IN THIS FILE (kept apart on purpose):
  CONTROLLED   every test that uses the `fx` fixture runs against voice_audio.FixtureAdapter, a labelled TEST DOUBLE: the "speech" it
               recognises is looked up by the sha256 of synthetic tone WAVs we generate here, and the "speech" it produces is a synthetic
               tone. No voice, no person, no network. These tests prove the session machinery (WAV validation, states, barge-in,
               cancellation, quota, retention, isolation, the spoken-text policy reaching the synthesiser), NOT speech quality.
  LOCAL ENGINE tests named *_windows_sapi_* drive Windows' built-in offline System.Speech (stock voices 'Microsoft Zira/David
               Desktop') through the real SapiAdapter subprocess path. They are skipped off Windows / without System.Speech.
  NOT HERE     a real microphone in a real browser. That needs a person with a mic; nothing in this file claims it."""
import json, struct, sys, threading, time, uuid
from types import SimpleNamespace as NS
import pytest
from operator_ai import db, auth, settings, tenancy, voice as V, voice_audio as VA, voice_clone as VC, voice_agent, tools, index, llm
from tests.test_meaning_guard import RED, RED_CLAUSE, EV

Q_IDENTITY = "Are you a real person?"
Q_FOLLOWUP = "How do I run follow-up?"

def fixture_wav(seed, seconds=1.2):
    """DEMO synthetic tone input (not speech, not anyone's voice)."""
    return VA.tone_wav("DEMO-input:" + seed, seconds)

@pytest.fixture(autouse=True, scope="module")
def _app_seeded():
    from tests.test_parity_v3 import client
    c = client(None)
    yield
    try: c.__exit__(None, None, None)
    except Exception: pass

@pytest.fixture(autouse=True)
def _base(_app_seeded):
    with db.use(db.DB):
        db.init(); auth.init(); V.init_calls(); VC.init(); VA.init(); settings._init()
        yield

@pytest.fixture()
def fx():
    """CONTROLLED: install the fixture adapter as this process's engine, restore detection afterwards."""
    a = VA.FixtureAdapter()
    VA.use_adapter(a)
    yield a
    VA.use_adapter(None)

def _user(name=None, role="student"):
    name = name or f"va{uuid.uuid4().hex[:8]}"
    auth.create_user(name, role, name.title())
    return {"username": name, "role": role, "display": name.title()}

def _consent(u): return V.record_call_consent(u, V.CALL_CONSENT)["id"]

def _wait(sid, u, pred, t=15):
    end = time.time() + t
    while time.time() < end:
        st = VA.status(sid, u)
        if pred(st): return st
        time.sleep(0.02)
    raise AssertionError(f"timed out; last status {json.dumps(VA.status(sid, u), default=str)[:800]}")

def _turn(st, tid): return next(t for t in st["turns"] if t["id"] == tid)

def _session(u, fx_, **kw):
    s = VA.create_session(u, _consent(u), **kw)
    g = s["turns"][0]["id"]
    _wait(s["session_id"], u, lambda st: _turn(st, g)["state"] == "ready")
    VA.played(s["session_id"], u, g)
    return s["session_id"]

# ================================================================ WAV format validation
def _wav(rate=16000, ch=1, bits=16, tag=1, n=16000, fmt_extra=b""):
    align = ch * bits // 8
    pcm = b"\x00" * (n * align)
    fmt = struct.pack("<HHIIHH", tag, ch, rate, rate * align, align, bits) + fmt_extra
    return b"RIFF" + struct.pack("<I", 4 + 8 + len(fmt) + 8 + len(pcm)) + b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(pcm)) + pcm

def test_wav_format_validation_rejects_non_pcm_and_wrong_shapes():
    pcm, secs = VA.parse_wav(_wav())
    assert len(pcm) == 32000 and secs == 1.0
    assert VA.parse_wav(_wav(fmt_extra=b"\x00\x00"))[1] == 1.0                     # 18-byte fmt chunk (what SAPI writes) is fine
    for bad, why in ((_wav(tag=3, bits=32), "not PCM"), (_wav(tag=0xFFFE), "not PCM"), (_wav(ch=2), "channels"), (_wav(rate=44100), "44100 Hz"),
                     (_wav(bits=8), "8-bit"), (b"ID3\x03" + b"\x00" * 100, "isn't a WAV"), (b"RIFF", "isn't a WAV"), (_wav()[:60], "truncated")):
        with pytest.raises(VA.FormatError, match=why): VA.parse_wav(bad)
    # round trip through our own encoder (the browser encoder writes the same 44-byte header)
    assert VA.parse_wav(VA.make_wav(b"\x01\x00" * 800))[1] == pytest.approx(0.05)

def test_upload_limits_size_duration_order_and_format(fx):
    u = _user(); sid = _session(u, fx)
    with pytest.raises(VA.FormatError): VA.upload_segment(sid, u, _wav(tag=3, bits=32))
    with pytest.raises(VA.FormatError): VA.upload_segment(sid, u, _wav(rate=48000))
    with pytest.raises(VA.TooLarge): VA.upload_segment(sid, u, b"RIFF" + b"\x00" * (VA.MAX_SEGMENT_BYTES + 1))
    with pytest.raises(VA.AudioError, match="didn't catch"): VA.upload_segment(sid, u, fixture_wav("short", 0.1))
    with pytest.raises(VA.AudioError, match="out of order"): VA.upload_segment(sid, u, fixture_wav("a", 1), final=False, seq=3)
    for i in range(2): VA.upload_segment(sid, u, fixture_wav(f"seg{i}", 25), final=False, seq=i)
    with pytest.raises(VA.TooLarge, match="longer than 60"): VA.upload_segment(sid, u, fixture_wav("seg2", 25), final=True, seq=2)
    st = VA.status(sid, u)
    assert st["state"] not in ("recognising", "thinking") and all(t["kind"] == "greeting" for t in st["turns"])
    assert fx.recognised == []                                                      # nothing reached the engine

# ================================================================ full loop (CONTROLLED fixture)
def test_fixture_full_loop_wav_to_transcript_to_reply_wav(fx):
    """CONTROLLED: upload WAV -> fixture transcript -> the real typed-turn brain (identity disclosure) -> synthesised reply WAV."""
    u = _user()
    q = fixture_wav("identity"); fx.transcripts[VA.sha256(q)] = Q_IDENTITY
    s = VA.create_session(u, _consent(u))
    assert s["controlled_fixture"] is True and "FIXTURE" in s["engine_label"] and s["voice"] == "fixture-tone (DEMO, not a voice)"
    g = s["turns"][0]
    assert g["kind"] == "greeting" and V.disclosed(g["speak"])
    st = _wait(s["session_id"], u, lambda st: _turn(st, g["id"])["state"] == "ready")
    assert st["state"] == "speaking"
    gw = VA.reply_audio(s["session_id"], u, g["id"]).read_bytes()
    assert VA.parse_wav(gw)[1] > 0.3 and fx.spoken[0] == g["speak"]
    VA.played(s["session_id"], u, g["id"]); assert VA.status(s["session_id"], u)["state"] == "listening"
    # two segments make one utterance
    half = len(q) // 2 // 2 * 2
    pcm = VA.parse_wav(q)[0]
    VA.upload_segment(s["session_id"], u, VA.make_wav(pcm[:half]), final=False, seq=0)
    r = VA.upload_segment(s["session_id"], u, VA.make_wav(pcm[half:]), final=True, seq=1)
    assert r["state"] == "recognising" and r["audio_s"] == pytest.approx(1.2, abs=0.01)
    st = _wait(s["session_id"], u, lambda st: _turn(st, r["turn_id"])["state"] in ("ready", "failed"))
    t = _turn(st, r["turn_id"])
    assert t["state"] == "ready", t
    assert t["heard"] == Q_IDENTITY and t["label"] == "AI assistant disclosure" and t["citations"] == []
    assert V.disclosed(t["speak"]) and not V.has_pointers(t["speak"])
    assert fx.spoken[-1] == t["speak"]                                              # exactly the policy-checked text was synthesised
    wav = VA.reply_audio(s["session_id"], u, r["turn_id"]).read_bytes()
    assert VA.parse_wav(wav)[1] == pytest.approx(min(8.0, 0.3 + 0.03 * len(t["speak"])), abs=0.01)
    # the call ledger and transcript are voice.py's: source 'speech', minutes charged for audio + reply
    tr = V.call_transcript(s["call_id"], u)
    assert tr[-2]["who"] == "caller" and tr[-2]["source"] == "speech" and tr[-2]["text"] == Q_IDENTITY and tr[-1]["speak"] == t["speak"]
    call = db.q("SELECT used_s, transport FROM voice_calls WHERE id=?", (s["call_id"],), one=True)
    assert call["transport"] == "local_audio" and call["used_s"] >= 1.2
    # raw caller audio is gone right after recognition; only the reply sits in the member's session dir
    d = VA.session_dir(V._tenant_id(), u["username"], s["session_id"])
    assert not list(d.glob("in_*.wav")) and sorted(p.name for p in d.glob("reply_*.wav")) == sorted([f"reply_{g['id']}.wav", f"reply_{r['turn_id']}.wav"])
    VA.played(s["session_id"], u, r["turn_id"])
    assert _turn(VA.status(s["session_id"], u), r["turn_id"])["state"] == "spoken"
    e = VA.end(s["session_id"], u)
    assert e["state"] == "ended" and not d.exists()
    assert db.q("SELECT status FROM voice_calls WHERE id=?", (s["call_id"],), one=True)["status"] == "ended"
    with pytest.raises(VA.AudioError): VA.upload_segment(s["session_id"], u, q)

def test_fixture_unrecognised_audio_fails_the_turn_honestly_and_session_recovers(fx):
    u = _user(); sid = _session(u, fx)
    r = VA.upload_segment(sid, u, fixture_wav("unknown-to-fixture"))
    st = _wait(sid, u, lambda st: _turn(st, r["turn_id"])["state"] == "failed")
    assert st["state"] == "failed" and "didn't catch" in _turn(st, r["turn_id"])["error"]
    q = fixture_wav("again"); fx.transcripts[VA.sha256(q)] = Q_IDENTITY
    r2 = VA.upload_segment(sid, u, q)
    assert _wait(sid, u, lambda st: _turn(st, r2["turn_id"])["state"] == "ready")["state"] == "speaking"

# ================================================================ meaning preserved in what is spoken
def _demo_evidence(monkeypatch, answer):
    class C:
        id, doc_id, kind, title, path, text, quality, line_start, line_end = "c1", "demo:1", "sop", "Follow-up SOP (DEMO)", "sops/demo.txt", EV[0]["quote"], "ok", 1, 2
    monkeypatch.setattr(tools, "search", lambda qs, k=6, **kw: [{"chunk": C(), "score": 10.0}])
    monkeypatch.setattr(tools, "evidence_from", lambda res, **kw: [dict(EV[0])])
    monkeypatch.setattr(index, "get_index", lambda: NS(search=lambda q, k=3, **kw: [{"score": 10.0, "coverage": 1.0}]))
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"covered": "yes", "answer": answer}, 0.1))

def test_fixture_spoken_reply_is_source_free_and_keeps_negation_optout(fx, monkeypatch):
    """CONTROLLED: the real coach brain with DEMO evidence answers with a [S1] ref and a 'as explained in your SOP' pointer. What reaches
    the synthesiser has neither, and still says 'never contact people who opted out'; the provenance stays in `citations`."""
    _demo_evidence(monkeypatch, RED.replace("your SOP", "your SOP [S1]"))
    u = _user(); sid = _session(u, fx)
    q = fixture_wav("followup"); fx.transcripts[VA.sha256(q)] = Q_FOLLOWUP
    r = VA.upload_segment(sid, u, q)
    t = _turn(_wait(sid, u, lambda st: _turn(st, r["turn_id"])["state"] == "ready"), r["turn_id"])
    said = fx.spoken[-1]
    assert said == t["speak"] and RED_CLAUSE in said and "[S" not in said and "SOP" not in said and not V.has_pointers(said)
    assert [c["ref"] for c in t["citations"]] == ["S1"]

def test_fixture_spoken_reply_keeps_prices_units_conditions_through_audio_turn(fx, monkeypatch):
    """CONTROLLED: a brain answer carrying pointers next to a price, a unit, a duration, a condition and an opt-out. The synthesised
    text drops the pointers and keeps every one of those (meaning_guard via voice.spoken)."""
    ans = ("As explained in your SOP, keep the test ad spend under 497 pounds per week [S1] and hold each slot for 48 hours [S2], unless the "
           "lead asks you to stop. Do not text anyone after 9 pm [S1]. Never contact people who opted out [S3]. Keep each voice note under 2 minutes [S2].")
    monkeypatch.setattr(voice_agent, "coach_brain", lambda text, lang="en", form="voice": {"answer": ans, "covered": "yes", "citations": [{"ref": "S1"}], "label": "DEMO brain"})
    u = _user(); sid = _session(u, fx)
    q = fixture_wav("rules"); fx.transcripts[VA.sha256(q)] = "What are the follow-up rules?"
    r = VA.upload_segment(sid, u, q)
    t = _turn(_wait(sid, u, lambda st: _turn(st, r["turn_id"])["state"] in ("ready", "failed")), r["turn_id"])
    assert t["state"] == "ready" and t["label"] == "DEMO brain", t        # not held by the spoken guardrails: the answer itself is spoken
    said = fx.spoken[-1]
    for must in ("under 497 pounds per week", "48 hours", "unless the lead asks you to stop", "Do not text anyone after 9 pm", "Never contact people who opted out", "under 2 minutes"):
        assert must in said, (must, said)
    assert not V.has_pointers(said) and "[S" not in said and "SOP" not in said

# ================================================================ interruption / barge-in / cancel
def test_fixture_interrupt_mid_synthesis_kills_reply_and_waits_for_next_turn(fx):
    u = _user(); sid = _session(u, fx)
    gate = threading.Event(); fx.synth_gate = gate; fx.synth_started.clear()
    q = fixture_wav("identity-int"); fx.transcripts[VA.sha256(q)] = Q_IDENTITY
    r = VA.upload_segment(sid, u, q)
    assert fx.synth_started.wait(10)
    st = VA.status(sid, u)
    assert st["state"] == "speaking" and _turn(st, r["turn_id"])["state"] == "speaking"
    st = VA.interrupt(sid, u)
    t = _turn(st, r["turn_id"])
    assert st["state"] == "interrupted" and t["state"] == "interrupted" and not t["has_audio"]
    assert len(fx.canceled) == 1 and fx.canceled[0] == t["speak"] and t["speak"] not in fx.spoken[1:]
    with pytest.raises(VA.Gone): VA.reply_audio(sid, u, r["turn_id"])
    assert not list(VA.session_dir(V._tenant_id(), u["username"], sid).glob(f"reply_{r['turn_id']}.wav"))
    # the session keeps working: the next utterance is processed
    gate.set()
    q2 = fixture_wav("identity-next"); fx.transcripts[VA.sha256(q2)] = Q_IDENTITY
    r2 = VA.upload_segment(sid, u, q2)
    assert _turn(_wait(sid, u, lambda st: _turn(st, r2["turn_id"])["state"] == "ready"), r2["turn_id"])["has_audio"]

def test_fixture_barge_in_new_utterance_cancels_inflight_synthesis_and_playback(fx):
    u = _user(); sid = _session(u, fx)
    gate = threading.Event(); fx.synth_gate = gate; fx.synth_started.clear()
    q1 = fixture_wav("barge-1"); fx.transcripts[VA.sha256(q1)] = Q_IDENTITY
    q2 = fixture_wav("barge-2"); fx.transcripts[VA.sha256(q2)] = "Are you a bot?"
    r1 = VA.upload_segment(sid, u, q1)
    assert fx.synth_started.wait(10)
    r2 = VA.upload_segment(sid, u, q2)                                     # caller talks over the reply being synthesised
    st = VA.status(sid, u)
    assert _turn(st, r1["turn_id"])["state"] == "interrupted" and st["current_turn"] == r2["turn_id"]
    assert len(fx.canceled) == 1
    gate.set()
    st = _wait(sid, u, lambda st: _turn(st, r2["turn_id"])["state"] == "ready")
    # barge-in during PLAYBACK (reply ready, not yet played): the ready reply is dropped too
    q3 = fixture_wav("barge-3"); fx.transcripts[VA.sha256(q3)] = Q_IDENTITY
    r3 = VA.upload_segment(sid, u, q3)
    st = _wait(sid, u, lambda st: _turn(st, r3["turn_id"])["state"] == "ready")
    assert _turn(st, r2["turn_id"])["state"] == "interrupted" and not _turn(st, r2["turn_id"])["has_audio"]
    with pytest.raises(VA.Gone): VA.reply_audio(sid, u, r2["turn_id"])

def test_fixture_interrupt_while_thinking_drops_the_pending_agent_turn(fx, monkeypatch):
    u = _user(); sid = _session(u, fx)
    in_brain, release = threading.Event(), threading.Event()
    real = voice_agent.coach_brain
    def slow(text, lang="en", form="voice"):
        in_brain.set(); release.wait(10); return real(text, lang, form=form)
    monkeypatch.setattr(voice_agent, "coach_brain", slow)
    q = fixture_wav("think"); fx.transcripts[VA.sha256(q)] = "How do I improve my show rate?"
    n_spoken = len(fx.spoken)
    r = VA.upload_segment(sid, u, q)
    assert in_brain.wait(10)
    th = threading.Thread(target=lambda: (time.sleep(0.2), release.set())); th.start()
    st = VA.interrupt(sid, u)                                              # cancels; the worker sees it as soon as the brain returns
    th.join()
    t = _turn(st, r["turn_id"])
    assert t["state"] == "interrupted" and len(fx.spoken) == n_spoken and not t["has_audio"]
    tr = V.call_transcript(st["call_id"], u)
    assert tr[-1]["who"] == "caller" and tr[-1].get("interrupted") is True    # the caller's line is kept, no reply was committed

def test_fixture_cancel_ends_call_releases_quota_and_deletes_audio(fx):
    u = _user(); sid = _session(u, fx)
    gate = threading.Event(); fx.synth_gate = gate; fx.synth_started.clear()
    q = fixture_wav("cancel"); fx.transcripts[VA.sha256(q)] = Q_IDENTITY
    r = VA.upload_segment(sid, u, q)
    assert fx.synth_started.wait(10)
    before = V.quota(u)["used_s"]
    st = VA.cancel(sid, u)
    assert st["state"] == "canceled" and st["ended_reason"] == "canceled by caller"
    assert _turn(st, r["turn_id"])["state"] in ("interrupted", "canceled") and len(fx.canceled) == 1
    call = db.q("SELECT status, ended_reason, used_s FROM voice_calls WHERE id=?", (st["call_id"],), one=True)
    assert call["status"] == "ended" and call["ended_reason"] == "canceled by caller"
    assert V.quota(u)["used_s"] < before                                   # the unused reservation went back to the ledger
    assert not VA.session_dir(V._tenant_id(), u["username"], sid).exists()
    with pytest.raises(VA.Gone): VA.reply_audio(sid, u, st["turns"][0]["id"])
    with pytest.raises(VA.AudioError): VA.upload_segment(sid, u, q)
    gate.set()

# ================================================================ quota
def test_fixture_quota_exhaustion_ends_the_audio_session(fx):
    settings.put("voice_minutes_quota", 0.1)                               # 6 seconds this month
    try:
        u = _user()
        s = VA.create_session(u, _consent(u), reserve_s=5)
        sid = s["session_id"]; g = s["turns"][0]["id"]
        _wait(sid, u, lambda st: _turn(st, g)["state"] == "ready"); VA.played(sid, u, g)
        with pytest.raises(V.QuotaError): VA.upload_segment(sid, u, fixture_wav("too-long-for-quota", 8))    # refused before any engine work
        q = fixture_wav("quota", 3); fx.transcripts[VA.sha256(q)] = Q_IDENTITY
        r = VA.upload_segment(sid, u, q)                                   # 3 s fits, but 3 s + the spoken reply does not
        st = _wait(sid, u, lambda st: st["state"] in ("ended", "failed"))
        assert st["state"] == "ended" and st["ended_reason"] == "quota exhausted", st
        assert _turn(st, r["turn_id"])["state"] == "failed" and "minutes" in _turn(st, r["turn_id"])["error"]
        call = db.q("SELECT status, ended_reason, used_s, reserved_s FROM voice_calls WHERE id=?", (s["call_id"],), one=True)
        assert call["status"] == "ended" and call["ended_reason"] == "quota exhausted" and call["used_s"] <= call["reserved_s"]
        assert V.quota(u)["used_s"] <= 6
        with pytest.raises(VA.AudioError): VA.upload_segment(sid, u, q)
        with pytest.raises(V.QuotaError): VA.create_session(u, _consent(u), reserve_s=5)
    finally:
        settings.put("voice_minutes_quota", 60)

def test_status_never_pairs_an_ended_session_with_a_stale_turn(fx, monkeypatch):
    # 29 Nov full run: status() read the turns, then the session; a worker that finished between the two reads gave a reply with the
    # session 'ended' and its turn still 'thinking'. Here the "worker" finishes exactly between status()'s two session reads.
    u = _user()
    s = VA.create_session(u, _consent(u), reserve_s=5)
    sid = s["session_id"]; g = s["turns"][0]["id"]
    _wait(sid, u, lambda st: _turn(st, g)["state"] == "ready")
    real, calls = VA._session, []
    def racing(sid_, user_):
        calls.append(1)
        if len(calls) == 2:
            VA._db().x("UPDATE voice_audio_turns SET state='failed', error='late' WHERE id=?", (g,))
            VA._db().x("UPDATE voice_audio_sessions SET state='ended', ended_reason='quota exhausted' WHERE id=?", (sid,))
        return real(sid_, user_)
    monkeypatch.setattr(VA, "_session", racing)
    st = VA.status(sid, u)
    assert len(calls) == 2 and st["state"] == "ended" and _turn(st, g)["state"] == "failed", st

# ================================================================ isolation, privacy
def test_fixture_cross_member_and_owner_denied(fx):
    a, b = _user(), _user()
    owner = {"username": "owner", "role": "owner"}
    sid = _session(a, fx)
    q = fixture_wav("x-member"); fx.transcripts[VA.sha256(q)] = Q_IDENTITY
    r = VA.upload_segment(sid, a, q); _wait(sid, a, lambda st: _turn(st, r["turn_id"])["state"] == "ready")
    for other in (b, owner):
        for fn, args in ((VA.status, ()), (VA.upload_segment, (q,)), (VA.interrupt, ()), (VA.cancel, ()), (VA.end, ()), (VA.delete_audio, ()),
                         (VA.reply_audio, (r["turn_id"],)), (VA.played, (r["turn_id"],))):
            with pytest.raises(KeyError): fn(sid, other, *args)
    with pytest.raises(KeyError): VA.status("../../etc", a)               # ids are validated before any path is built
    assert VA.status(sid, a)["state"] == "speaking"                        # untouched by the denied attempts
    with pytest.raises(V.ConsentError): VA.create_session(b, _consent(a))  # someone else's consent record

def test_fixture_cross_tenant_denied(fx):
    ta, tb = f"aa{uuid.uuid4().hex[:8]}", f"ab{uuid.uuid4().hex[:8]}"
    tenancy.provision(ta, "A Co (DEMO)", "client", owner_username="boss", owner_password="correct-horse-battery-1")
    tenancy.provision(tb, "B Co (DEMO)", "client", owner_username="boss", owner_password="correct-horse-battery-1")
    boss = {"username": "boss", "role": "owner"}
    with tenancy.use(ta):
        V.init_calls(); VA.init()
        s = VA.create_session(boss, _consent(boss)); sid = s["session_id"]
        _wait(sid, boss, lambda st: st["turns"][0]["state"] == "ready")
        da = VA.session_dir(ta, "boss", sid); assert da.exists()
    with tenancy.use(tb):
        V.init_calls(); VA.init()
        with pytest.raises(KeyError): VA.status(sid, boss)                 # same username, other workspace: nothing
        with pytest.raises(KeyError): VA.reply_audio(sid, boss, s["turns"][0]["id"])
        with pytest.raises(KeyError): VA.cancel(sid, boss)
    assert da.exists() and VA.session_dir(tb, "boss", sid) != da
    with tenancy.use(ta):
        assert VA.end(sid, boss)["state"] == "ended" and not da.exists()

def test_fixture_transcript_scrubbed_of_secrets(fx):
    u = _user(); sid = _session(u, fx)
    q = fixture_wav("secret")
    fx.transcripts[VA.sha256(q)] = "My password is hunter2 and my card is 4111 1111 1111 1111 and key sk-DEMOabcdefghijklmnop, are you a real person?"
    r = VA.upload_segment(sid, u, q)
    st = _wait(sid, u, lambda st: _turn(st, r["turn_id"])["state"] in ("ready", "failed"))
    heard = _turn(st, r["turn_id"])["heard"]
    for leak in ("hunter2", "4111", "sk-DEMOabcdefghijklmnop"): assert leak not in heard
    assert "[secret removed]" in heard and "[number removed]" in heard
    stored = db.q("SELECT transcript FROM voice_calls WHERE id=?", (st["call_id"],), one=True)["transcript"]
    for leak in ("hunter2", "4111", "sk-DEMOabcdefghijklmnop"): assert leak not in stored

def test_fixture_retention_purges_old_session_audio(fx):
    u = _user(); sid = _session(u, fx)
    d = VA.session_dir(V._tenant_id(), u["username"], sid); assert any(d.glob("reply_*.wav"))
    assert VA.purge_expired(now=time.time() + 25 * 3600) >= 1
    st = VA.status(sid, u)
    assert st["state"] == "ended" and st["ended_reason"] == "retention expired" and not d.exists()
    assert all(not t["has_audio"] for t in st["turns"])

def test_fixture_delete_audio_now_keeps_scrubbed_transcript(fx):
    u = _user(); sid = _session(u, fx)
    q = fixture_wav("del"); fx.transcripts[VA.sha256(q)] = Q_IDENTITY
    r = VA.upload_segment(sid, u, q); _wait(sid, u, lambda st: _turn(st, r["turn_id"])["state"] == "ready")
    st = VA.delete_audio(sid, u)
    assert not any(VA.session_dir(V._tenant_id(), u["username"], sid).glob("*.wav"))
    assert _turn(st, r["turn_id"])["heard"] == Q_IDENTITY and not _turn(st, r["turn_id"])["has_audio"]
    with pytest.raises(VA.Gone): VA.reply_audio(sid, u, r["turn_id"])

# ================================================================ no impersonation; honest capabilities
def test_voice_choice_stock_only_never_a_named_person_or_unbacked_clone(fx):
    u = _user(); other = _user()
    for bad in ("Barack Obama", "stock:Elon Musk", "jeremy haynes voice"):
        with pytest.raises(PermissionError): VA.create_session(u, _consent(u), voice=bad)
    with pytest.raises(VA.AudioError, match="stock voices"): VA.create_session(u, _consent(u), voice="Microsoft Somebody Desktop")
    # a consented clone of the member's OWN voice: validated, then refused because no local engine can voice it (never faked)
    cid = db.x("INSERT INTO voice_consents(username,statement,sha256,seconds,stored,status,created,person) VALUES(?,?,?,?,?,?,?,?)",
               (u["username"], VC.STATEMENT, "0" * 64, 45.0, 0, "DEMO consent row", time.time(), u["username"]))
    with pytest.raises(V.CapabilityError, match="provider path"): VA.create_session(u, _consent(u), voice=f"clone:{cid}")
    with pytest.raises(PermissionError): VA.create_session(other, _consent(other), voice=f"clone:{cid}")       # someone else's consent
    db.x("UPDATE voice_consents SET revoked=? WHERE id=?", (time.time(), cid))
    with pytest.raises(PermissionError, match="revoked"): VA.create_session(u, _consent(u), voice=f"clone:{cid}")
    assert db.q("SELECT COUNT(*) n FROM voice_audio_sessions WHERE username IN (?,?)", (u["username"], other["username"]), one=True)["n"] == 0

def test_capability_flags_distinguish_fixture_local_engine_and_real_device(fx, monkeypatch):
    c = V.capabilities()
    assert c["audio_controlled_test"] == V.CAP_CONTROLLED and c["audio_real_device"] == V.CAP_NOT_VERIFIED
    assert c["grok_voice_embedding"] == V.CAP_UNSUPPORTED and c["realtime_call"] == V.CAP_UNSUPPORTED
    assert c["typed_turn"] == V.CAP_AVAILABLE and c["audio_in"] == V.CAP_UNSUPPORTED          # the provider audio path is unchanged
    assert "Grok" not in c["text"]["grok_voice_embedding"] and "third-party voice product" in c["text"]["grok_voice_embedding"] and "no voice-embedding rights are claimed" in c["text"]["grok_voice_embedding"]
    assert "real microphone" in c["text"]["audio_real_device"]
    for txt in c["text"].values(): assert not V._FORBIDDEN_CAP_TEXT.search(txt)
    a = VA.capabilities()
    assert a["engine_in_use"]["controlled"] is True and "FIXTURE" in a["engine_in_use"]["label"]
    assert a["limits"]["format"] == "WAV, 16 kHz, mono, 16-bit PCM"
    # a platform without an adapter: the local engine is 'unsupported' and, without the fixture, no session starts
    VA.use_adapter(None)
    monkeypatch.setattr(VA.sys, "platform", "linux")
    monkeypatch.setattr(VA, "_PROBE", {"done": False, "engine": None})
    c2 = V.capabilities()
    assert c2["audio_local_engine"] == V.CAP_UNSUPPORTED and c2["local_engine"] is None and "type instead" in c2["text"]["audio_local_engine"]
    assert VA.capabilities()["engine_in_use"] is None and not V.transport_allowed("local_audio")
    u = _user()
    with pytest.raises(V.CapabilityError, match="No local speech engine"): VA.create_session(u, _consent(u))
    with pytest.raises(V.CapabilityError): V.start_call(u, _consent(u), transport="local_audio")

def test_typed_call_refuses_audio_turn_and_audio_call_refuses_typed_turn(fx):
    u = _user()
    typed = V.start_call(u, _consent(u))
    with pytest.raises(V.CapabilityError): V.audio_turn(typed["call_id"], u, "hello", 1.0)
    s = VA.create_session(u, _consent(u))
    with pytest.raises(V.CapabilityError): V.typed_turn(s["call_id"], u, "hello")
    VA.end(s["session_id"], u)

# ================================================================ HTTP routes (CONTROLLED fixture)
def _poll(c, url, pred, t=15):
    end = time.time() + t
    while time.time() < end:
        j = c.get(url).json()
        if pred(j): return j
        time.sleep(0.03)
    raise AssertionError(c.get(url).json())

def test_http_routes_full_loop_and_cross_member_denial(fx):
    from tests.test_parity_v3 import client
    a, b = client("student"), client("coach")
    try:
        caps = a.get("/api/voice/audio/capabilities").json()
        assert caps["engine_in_use"]["controlled"] is True and caps["audio_real_device"] == "not_verified"
        cid = a.post("/api/voice/audio/consent", json={"statement": V.CALL_CONSENT}).json()["id"]
        assert a.post("/api/voice/audio/sessions", json={}).status_code == 400
        s = a.post("/api/voice/audio/sessions", json={"consent_id": cid}).json()
        sid, g = s["session_id"], s["turns"][0]["id"]
        base = f"/api/voice/audio/sessions/{sid}"
        _poll(a, f"{base}/turns/{g}", lambda j: j["state"] == "ready")
        ga = a.get(f"{base}/turns/{g}/audio")
        assert ga.status_code == 200 and ga.headers["content-type"] == "audio/wav" and "no-store" in ga.headers["cache-control"] and VA.parse_wav(ga.content)[1] > 0
        assert a.post(f"{base}/turns/{g}/played").json()["state"] == "listening"
        q = fixture_wav("http"); fx.transcripts[VA.sha256(q)] = Q_IDENTITY
        bad = a.post(f"{base}/segments", content=_wav(tag=3, bits=32), headers={"Content-Type": "audio/wav"})
        assert bad.status_code == 415 and "not PCM" in bad.json()["detail"]
        assert a.post(f"{base}/segments", content=b"x" * (VA.MAX_SEGMENT_BYTES + 10), headers={"Content-Type": "audio/wav"}).status_code == 413
        up = a.post(f"{base}/segments?final=1&seq=0", content=q, headers={"Content-Type": "audio/wav"})
        assert up.status_code == 200, up.text
        tid = up.json()["turn_id"]
        t = _poll(a, f"{base}/turns/{tid}", lambda j: j["state"] in ("ready", "failed"))
        assert t["state"] == "ready" and t["heard"] == Q_IDENTITY and V.disclosed(t["speak"]) and t["session_state"] == "speaking"
        assert VA.parse_wav(a.get(f"{base}/turns/{tid}/audio").content)[1] > 0
        # another member: every route answers 404, nothing changes
        for m, url in (("get", base), ("get", f"{base}/turns/{tid}"), ("get", f"{base}/turns/{tid}/audio"), ("post", f"{base}/interrupt"),
                       ("post", f"{base}/cancel"), ("post", f"{base}/end"), ("post", f"{base}/turns/{tid}/played"), ("delete", f"{base}/audio")):
            assert getattr(b, m)(url).status_code == 404, url
        assert b.post(f"{base}/segments", content=q, headers={"Content-Type": "audio/wav"}).status_code == 404
        assert b.post("/api/voice/audio/sessions", json={"consent_id": cid}).status_code == 403            # A's consent is not B's
        assert a.get(base).json()["state"] == "speaking"
        assert a.post(f"{base}/interrupt").json()["state"] == "interrupted"
        assert a.get(f"{base}/turns/{tid}/audio").status_code == 410
        assert a.post(f"{base}/cancel").json()["state"] == "canceled"
        assert a.post(f"{base}/segments", content=q, headers={"Content-Type": "audio/wav"}).status_code == 400
    finally:
        for c in (a, b):
            try: c.__exit__(None, None, None)
            except Exception: pass

def test_http_routes_require_sign_in():
    from tests.test_parity_v3 import client
    c = client(None)
    try:
        assert c.get("/api/voice/audio/capabilities").status_code == 401
        assert c.post("/api/voice/audio/sessions", json={"consent_id": 1}).status_code == 401
    finally:
        try: c.__exit__(None, None, None)
        except Exception: pass

# ================================================================ LOCAL ENGINE: Windows System.Speech (skipped elsewhere)
def _sapi():
    VA.use_adapter(None)
    return VA.local_engine()

_NOT_WINDOWS = sys.platform != "win32"
_SKIP_SAPI = "needs Windows with System.Speech (powershell.exe + an installed SAPI voice and dictation recogniser); this is " + sys.platform

@pytest.mark.skipif(_NOT_WINDOWS, reason=_SKIP_SAPI)
def test_windows_sapi_round_trip_synthesise_then_recognise(tmp_path):
    """LOCAL ENGINE evidence (not a microphone): a stock SAPI voice says a rule with a negation, a price and an opt-out; SAPI dictation
    recognises it back. Recognition is the engine's own (it can mishear filler words), so only the key words are asserted."""
    eng = _sapi()
    if eng is None: pytest.skip("System.Speech probe found no stock voice or no dictation recogniser on this Windows machine")
    assert all(VA.STOCK_SAPI.fullmatch(v) for v in eng.voices())
    out = tmp_path / "said.wav"
    eng.synthesise("Do not call before ten. The price is 497 pounds, unless you opt out.", str(out), eng.voices()[0], threading.Event(), 60)
    pcm, secs = VA.parse_wav(out.read_bytes())
    assert 2.0 < secs < 15.0
    heard = eng.recognise(str(out), threading.Event(), 60).lower()
    for w in ("not", "call", "497", "pounds", "opt out"): assert w in heard, heard

@pytest.mark.skipif(_NOT_WINDOWS, reason=_SKIP_SAPI)
def test_windows_sapi_synthesis_is_killed_on_cancel(tmp_path):
    eng = _sapi()
    if eng is None: pytest.skip("System.Speech probe found no stock voice on this Windows machine")
    cancel = threading.Event(); threading.Timer(0.4, cancel.set).start()
    t0 = time.monotonic()
    with pytest.raises(VA.Canceled):
        eng.synthesise("This is a long reply that keeps going. " * 60, str(tmp_path / "long.wav"), eng.voices()[0], cancel, 120)
    assert time.monotonic() - t0 < 10 and not (tmp_path / "long.wav").exists()

@pytest.mark.skipif(_NOT_WINDOWS, reason=_SKIP_SAPI)
def test_windows_sapi_full_session_loop(tmp_path):
    """LOCAL ENGINE: a session on the real SAPI adapter. The caller audio is SAPI-synthesised speech (a stock voice, not a person)."""
    eng = _sapi()
    if eng is None: pytest.skip("System.Speech probe found no stock voice or no dictation recogniser on this Windows machine")
    q = tmp_path / "q.wav"
    eng.synthesise("Are you a real person?", str(q), eng.voices()[0], threading.Event(), 60)
    u = _user()
    s = VA.create_session(u, _consent(u))
    assert s["engine"] == "windows_sapi" and s["controlled_fixture"] is False and VA.STOCK_SAPI.fullmatch(s["voice"])
    g = s["turns"][0]["id"]
    _wait(s["session_id"], u, lambda st: _turn(st, g)["state"] in ("ready", "failed"), t=60)
    VA.played(s["session_id"], u, g)
    r = VA.upload_segment(s["session_id"], u, q.read_bytes())
    st = _wait(s["session_id"], u, lambda st: _turn(st, r["turn_id"])["state"] in ("ready", "failed"), t=90)
    t = _turn(st, r["turn_id"])
    assert t["state"] == "ready", t
    assert "person" in t["heard"].lower() and t["speak"] and not V.has_pointers(t["speak"])
    assert VA.parse_wav(VA.reply_audio(s["session_id"], u, r["turn_id"]).read_bytes())[1] > 0.5
    VA.end(s["session_id"], u)
