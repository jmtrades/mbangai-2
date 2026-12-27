import pytest

from operator_ai import memory_facts
from tests.opus_v8_kit import model, signed_up, turn  # noqa: F401


@pytest.mark.parametrize("fact, ask", [
    ("Remember that I never work Sundays.", "Also what should I do on Monday?"),
    ("Remember DEMO Sarah prefers mornings", "then write her a text"),
    ("Remember our opening time is noon", "then draft a short email"),
])
def test_follow_up(fact, ask):
    msg = fact + (" " if fact.endswith(".") else ", ") + ask
    assert memory_facts.cut(msg) == (fact, ask)


def test_save_and_advise(signed_up, monkeypatch):
    model(monkeypatch, chat=lambda s, u, js: {"covered": "yes", "answer": "Plan the week on Monday."} if js else "Plan the week on Monday.")
    _, reply = turn(signed_up, "Remember that I never work Sundays. Also what should I do on Monday?")
    assert "Monday" in reply["text"] and "haven't started" not in reply["text"]
    _, memory = turn(signed_up, "what do you remember about me?")
    assert "Sundays" in memory["text"] and "Monday" not in memory["text"]
