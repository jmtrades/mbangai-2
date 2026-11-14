"""v4 L-W1: when speech-to-text is blocked (spend ledger, provider off, daily cap) the clip is cut on its natural pauses with ffmpeg only,
the package still reaches the quote / Go-ahead step, and the member never sees ledger wording or model names."""
import json, subprocess, uuid, shutil, pytest
from operator_ai import video_ads as VA, footage_ads as FA, agent_video as AV, uploads, whitelabel
from tests.test_phase1b_footage import env, T, OWNER, _bal   # noqa: F401  (fixture + helpers)
from tests.test_video_ads import needs_ffmpeg, CAPS

JARGON = ("AI spend blocked", "verified_by", "placeholder price", "grok-", "pricing not verified")


def _pulsed(path, secs=24):
    """A DEMO clip whose sound is 2 s of tone then 1 s of silence, repeated: natural 'pauses' with no words."""
    if CAPS["ffmpeg"] != "available": pytest.skip("ffmpeg: unavailable on this machine")
    cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size=360x640:rate=25:duration={secs}",
           "-f", "lavfi", "-i", f"sine=frequency=330:duration={secs}", "-af", "volume='if(lt(mod(t,3),2),1,0)':eval=frame",
           "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)]
    subprocess.run(cmd, check=True, capture_output=True); return path


def _blocked(mp3):
    raise VA.VideoError("Captions need speech-to-text, which isn't switched on for your workspace yet.",
                        "I've cut your clip on its natural pauses instead; nothing is charged until you tap Go ahead.", "stt_spend_blocked")


@needs_ffmpeg
def test_speech_segments_find_the_pauses(tmp_path):
    p = _pulsed(tmp_path / "DEMO_pulse.mp4", 12)
    segs = VA.speech_segments(p, 12)
    assert 3 <= len(segs) <= 5 and all(1.5 <= b - a <= 2.6 for a, b in segs[:-1])


@needs_ffmpeg
def test_blocked_transcription_still_reaches_go_ahead_with_pause_cuts(env, monkeypatch):
    monkeypatch.setattr(VA, "STT", _blocked)
    src = _pulsed(env["tmp"] / f"src-{uuid.uuid4().hex[:6]}.mp4"); tmp = env["tmp"] / "in.bin"; shutil.copy(src, tmp)
    m = uploads.save_video("boss", "DEMO_pulse.mp4", tmp); before = _bal()
    t = T("make UGC ads from this", atts=[m]); r = AV.t_video_ads(t, "s", {}, OWNER)
    assert r["status"] == "awaiting_confirm" and _bal() == before
    pkg = VA.get("boss", r["pkg"])
    assert pkg["kind"] == "pauses" and pkg["variants"] and pkg["quote"]["per_ad"] == 40
    assert all(not v["plan"]["captions"] for v in pkg["variants"])
    blob = json.dumps(VA.public(pkg)) + " ".join(t.said) + json.dumps(t.events)
    for j in JARGON: assert j not in blob, j
    assert "natural pauses" in blob
    # one cut renders from the member's own audio (cuts only) and is settled
    key = next(v["key"] for v in pkg["variants"] if v["aspect"] == "9:16")
    FA.start("boss", r["pkg"], {"music": "none", "intro": "none", "broll": "none", "end_card": False}, [key])
    VA.render_all("boss", r["pkg"], only=[key])
    v = next(x for x in VA.get("boss", r["pkg"])["variants"] if x["key"] == key)
    assert v["status"] == "done"


def test_whitelabel_hides_ledger_wording_and_model_ids():
    raw = ("AI spend blocked: pricing not verified for 'grok-voice-transcribe-2.0' (audio_second): placeholder price, "
           "no verified_by/verified_at/source. Try later.")
    out = whitelabel.text(raw)
    for j in JARGON: assert j not in out
    assert out.startswith("This AI feature isn't switched on for your workspace yet") and out.endswith("Try later.")
    assert "grok" not in whitelabel.json_text(json.dumps({"model": "grok-4.20-fast"}))
