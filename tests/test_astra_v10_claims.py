import pytest
from operator_ai import agent, story_guard
from tests.opus_v8_kit import who, signed_up, turn, model_off, model  # noqa: F401

NAME = "90-Day 15-New-Patients Guarantee"


def test_name():
    line = f"Call it the {NAME} on the sales page."
    assert agent.safe(line) == line


@pytest.mark.parametrize("bad", ["30 lbs in 21 days guaranteed", "We guarantee you will make £10k in 30 days."])
def test_promise(bad):
    assert bad not in agent.safe(bad)


@pytest.mark.parametrize("amount", ["£10k", "$50k"])
def test_goal_echo(amount):
    line = f"Your target: make {amount} a month by March."
    token = story_guard.MEMBER_TEXT.set(f"My goal is to make {amount} a month by March.")
    try:
        assert agent.safe(line) == line
        assert amount not in agent.safe(f"We guarantee you will make {amount} a month.")
    finally:
        story_guard.MEMBER_TEXT.reset(token)


def test_goals(who, monkeypatch):
    _, c = who
    model_off(monkeypatch)
    for q in ("My goal is to make £10k a month by March.", "What is my goal?", "What do you remember about me?"):
        _, reply = turn(c, q)
        text = reply["text"]
        assert "£10k" in text and "****" not in text and "Revenue: £10k" not in text, text
        assert "- Business:" not in {s.strip() for s in text.splitlines()}
