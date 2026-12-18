"""Privacy must cover the chat API, browser dictation and optional voice services."""
import os, re
import pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, db, legal


@pytest.fixture
def c(monkeypatch):
    monkeypatch.setattr(legal, "_env", lambda k, d="": os.environ.get(k, d))
    with db.use(db.DB): db.init()
    return TestClient(A.app)


def test_chat_voice_is_disclosed_separately_from_calls(c):
    for path in ("/privacy", "/subprocessors"):
        t = c.get(path).text
        assert "xAI may process the recording" in t and "browser dictation" in t
        assert "audio is not sent to a third party" not in t
        assert "self-hosted on our servers, no third party" not in t


def test_commas_checkout_disclosures(c, monkeypatch):
    monkeypatch.setenv("OPERATOR_BILLING_PROVIDER", "commas")
    for path in ("/privacy", "/subprocessors"):
        t = c.get(path).text
        assert "Commas (FanBasis)" in t and "Card details are handled by Stripe." not in t
    assert "Commas processes new MBang AI purchases" in c.get("/privacy").text


def test_elevenlabs_is_mentioned_only_as_the_opt_in_voice(c):
    t = c.get("/privacy").text
    for m in re.finditer(r"ElevenLabs", t):
        ctx = t[max(0, m.start() - 200): m.end() + 200]
        assert re.search(r"\bif you choose\b|\bonly if\b", ctx, re.I), ctx
