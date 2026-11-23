"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-03: Privacy tells the truth about voice. Speech-to-text runs locally (voice_agent._Stt, faster-whisper)
and the stock voice is local (piper / espeak), so xAI is never described as doing transcription; ElevenLabs is mentioned only as the
opt-in voice it is."""
import os, re
import pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, db, legal, voice_agent


@pytest.fixture
def c(monkeypatch):
    monkeypatch.setattr(legal, "_env", lambda k, d="": os.environ.get(k, d))
    with db.use(db.DB): db.init()
    return TestClient(A.app)


def test_xai_is_not_described_as_transcribing(c):
    t = c.get("/privacy").text
    row = re.search(r"<li data-sp='xAI Corp\.'.*?</li>", t, re.S).group(0)
    assert "transcri" not in row.lower() and "speech" not in row.lower(), row
    assert "the language model that drafts answers, copy and reports" in row


def test_local_stt_is_claimed_only_when_the_engine_is_local(c, monkeypatch):
    claim = "Speech-to-text and the stock voice run on our own servers; audio is not sent to a third party."
    assert "local" in voice_agent.stt_status()["engine"]
    assert claim in c.get("/privacy").text
    monkeypatch.setattr(voice_agent, "stt_status", lambda: {"engine": "remote service"})
    assert claim not in c.get("/privacy").text


def test_elevenlabs_is_mentioned_only_as_the_opt_in_voice(c):
    t = c.get("/privacy").text
    for m in re.finditer(r"ElevenLabs", t):
        ctx = t[max(0, m.start() - 200): m.end() + 200]
        assert re.search(r"\bif you choose\b|\bonly if\b", ctx, re.I), ctx
