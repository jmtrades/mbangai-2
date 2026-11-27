"""W1.3: the Loom (cold video) review path. A link alone is never reviewed and never fetched; a recording or a transcript is reviewed
with timestamped fixes; bad files get plain-words errors."""
import io, socket, wave

import pytest

from operator_ai import loom_review as LR, review_contract as RC

URL = "https://www.loom.com/share/0123456789abcdef0123456789abcdef"
FIXTURE = """[00:00] Hey there, I made this video for you.
[00:04] I looked at your website and I think we could help.
[00:11] We do marketing for lots of businesses and we have a proven process.
[00:21] If you want, hop on a call with me this week.
[00:30] One thing you could do is move the booking button above the fold on your pricing page.
[00:44] Or you can reply to this message and I'll send more details.
[00:52] Let me know what works for you and we can chat."""


def _wav(seconds=60, rate=8000):
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1); w.setsampwidth(1); w.setframerate(rate); w.writeframes(b"\x80" * (rate * seconds))
    return b.getvalue()


@pytest.fixture
def no_network(monkeypatch):
    def boom(*a, **k): raise AssertionError("real network call blocked in tests")
    monkeypatch.setattr(socket.socket, "connect", boom); monkeypatch.setattr(socket, "create_connection", boom)


def test_url_alone_asks_for_the_recording_gives_no_scores_and_never_fetches(no_network):
    saved = []
    out = LR.from_url(URL, save=saved.append)
    assert out["status"] == "needs_recording" and out["review"] is None and out["scores"] is None
    assert saved == [URL] and "Upload the recording" in out["message"] and "paste the transcript" in out["message"]
    assert LR.is_loom_url(URL) and LR.is_loom_url(URL + "?sid=abc")
    for bad in ("https://loom.com/share/", "http://www.loom.com/share/0123456789abcdef0123456789abcdef", "https://evil.example/loom.com/share/0123456789abcdef0123456789abcdef",
                "https://www.loom.com/embed/0123456789abcdef0123456789abcdef", ""):
        assert not LR.is_loom_url(bad)
        with pytest.raises(LR.LoomInputError): LR.from_url(bad)


def test_module_has_no_downloader():
    src = open(LR.__file__, encoding="utf-8").read()
    for word in ("yt_dlp", "yt-dlp", "httpx", "requests", "urllib", "subprocess", "video_links"):
        assert word not in src, word


def test_sixty_second_recording_gets_timestamped_fixes_inside_the_clip(no_network):
    calls = []
    def stub_stt(data, name):
        calls.append((len(data), name)); return LR.parse_transcript(FIXTURE)
    out = LR.from_upload("pitch.wav", _wav(60), transcribe=stub_stt, demo=True)
    assert calls and out["status"] == "reviewed" and out["duration"] == 60.0
    r = out["review"]
    assert r["asset_type"] == "loom" and r["demo"] is True and r["no_source"] is True
    src = " ".join(s["text"] for s in LR.parse_transcript(FIXTURE))
    assert RC.validate(r, src) == []
    assert len(r["line_fixes"]) >= 3
    for f in r["line_fixes"]:
        assert f["quote"] in FIXTURE and 0 <= f["t_start"] <= f["t_end"] <= 60, f
    by = {f["quote"]: f for f in r["line_fixes"]}
    assert by["Hey there, I made this video for you."]["t_start"] == 0.0 and by["Hey there, I made this video for you."]["t_end"] == 4.0
    assert set(r["scores"]) == {"first_5_seconds", "specific_observation", "value_before_ask", "one_cta", "length"}
    assert r["scores"]["first_5_seconds"] <= 4 and r["scores"]["specific_observation"] <= 4 and r["scores"]["value_before_ask"] <= 4
    assert r["scores"]["one_cta"] <= 4 and r["scores"]["length"] == 9
    assert r["constraint"] == r["ranked_constraints"][0] and 7 <= r["attack_point"]["days"] <= 14


def test_pasted_transcript_without_timestamps_is_reviewed_without_times():
    text = ("Hi Dana, I saw the headline on your pricing page says 'Plans for everyone'. One thing you could do is name the one person it is for, "
            "because a stranger can't tell if it's for them. I'd change the first line and move the booking button up. "
            "If that's useful, book a 15 minute slot with me on Thursday.")
    r = LR.review_transcript(text).as_dict()
    assert all("t_start" not in f for f in r["line_fixes"]) and r["confidence"] == "low"
    assert r["scores"]["first_5_seconds"] == 9 and r["scores"]["specific_observation"] == 9 and r["scores"]["value_before_ask"] == 9 and r["scores"]["one_cta"] == 9
    assert RC.validate(r, text) == []


def test_vtt_transcript_keeps_its_times():
    vtt = "WEBVTT\n\n00:00:00.000 --> 00:00:04.500\nHey there, quick video for you about your site.\n\n00:00:04.500 --> 00:00:12.000\nWe help lots of companies grow with our system and our team is great at it.\n\n00:00:12.000 --> 00:00:20.000\nLet me know if you want to chat sometime soon about it.\n"
    segs = LR.parse_transcript(vtt)
    assert [(s["t_start"], s["t_end"]) for s in segs] == [(0.0, 4.5), (4.5, 12.0), (12.0, 20.0)]
    r = LR.review_transcript(vtt).as_dict()
    assert r["confidence"] == "med" and all(0 <= f["t_start"] <= f["t_end"] <= 20 for f in r["line_fixes"])


def test_unsupported_format_and_oversize_get_plain_words():
    with pytest.raises(LR.LoomInputError) as e: LR.from_upload("pitch.exe", b"MZ" * 100, transcribe=lambda d, n: FIXTURE)
    assert str(e.value) == LR.BAD_FORMAT and "MP4, WEBM, M4A or WAV" in str(e.value)
    with pytest.raises(LR.LoomInputError) as e: LR.from_upload("noext", b"x" * 100, transcribe=lambda d, n: FIXTURE)
    assert str(e.value) == LR.BAD_FORMAT
    called = []
    with pytest.raises(LR.LoomInputError) as e:
        LR.from_upload("big.mp4", b"\0" * (LR.MAX_BYTES + 1), transcribe=lambda d, n: called.append(1) or FIXTURE)
    assert str(e.value) == LR.TOO_BIG and "40 MB" in str(e.value) and called == []          # refused before any transcription
    for ok in ("a.mp4", "a.webm", "a.m4a", "a.WAV"):
        assert LR.from_upload(ok, _wav(60) if ok.lower().endswith("wav") else b"data", transcribe=lambda d, n: FIXTURE)["status"] == "reviewed"


def test_silence_or_too_little_speech_is_not_reviewed():
    with pytest.raises(LR.LoomInputError) as e: LR.from_upload("quiet.wav", _wav(5), transcribe=lambda d, n: [{"t_start": 0, "t_end": 1, "text": "Hi."}])
    assert str(e.value) == LR.NO_SPEECH
    with pytest.raises(LR.LoomInputError): LR.review_transcript("Too short to review.")
