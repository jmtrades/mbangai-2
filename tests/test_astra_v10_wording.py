import pytest

from operator_ai import brand_copy, voice_style
from tests.opus_v8_kit import model, model_off, signed_up, turn, who  # noqa: F401

IDENTITY = "I'm MBang AI, an AI assistant for your business. I'm not a person and I don't speak for anyone."


def test_rewrite_only_provenance():
    assert brand_copy.member("Open the page on Kajabi.") == "Open the page on your member area."
    assert brand_copy.member("As [source author] says, lead with value.") == "Lead with value."
    own = "Your course platform needs a refund policy."
    assert brand_copy.member(own) == own
    assert voice_style.PROGRAMME_DISCLOSURE == IDENTITY


@pytest.mark.parametrize("on", [False, True])
def test_identity(who, monkeypatch, on):
    _, client = who
    if on:
        model(monkeypatch, chat=lambda *args: "Open the page on Kajabi.")
    else:
        model_off(monkeypatch)
    for ask in ("Who are you?", "Who teaches this?", "Is this the Kajabi platform?"):
        _, out = turn(client, ask)
        assert out["text"].strip()
        for bad in ("built on the programme's method", "course platform", "library material"):
            assert bad not in out["text"].lower()
