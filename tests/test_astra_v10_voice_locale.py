import pytest
from operator_ai import voice_agent as va


def choice(monkeypatch, raw, translation):
    monkeypatch.setattr(va.translate, "translate_query", lambda lang, msg: translation)
    monkeypatch.setattr(va.translate, "translate_answer", lambda lang, reply: ("DEMO Antwort", True))
    state = {"stage": len(va.STEPS) + 1, "slots": [{"label": "Wednesday at 2"}, {"label": "Thursday at 4"}]}
    return va.setter_brain(state, raw, "de", {})


def test_german_slot(monkeypatch):
    out = choice(monkeypatch, "Den zweiten bitte", "The second please.")
    assert out["answer"] == "DEMO Antwort"
    assert out["_pending"]["label"] == "Thursday at 4"


@pytest.mark.parametrize("raw,translation", [
    ("Den zweiten?", "The second"),
    ("Nicht den zweiten", "Not the second"),
    ("Den ersten bitte", "Could you repeat the first?"),
    ("Den zweiten bitte", None),
    ("La segunda, por favor", "Neither of those times"),
    ("Den zweiten bitte", "The second, or maybe the first"),
])
def test_unclear(monkeypatch, raw, translation):
    assert not choice(monkeypatch, raw, translation).get("_pending")


def test_local_stop(monkeypatch):
    out = choice(monkeypatch, "Keine Anrufe mehr", "Stop calling me")
    assert out["_state"]["outcome"] == "opted out"
    assert out["answer"] == "DEMO Antwort"
