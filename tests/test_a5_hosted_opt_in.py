"""MASTER_FINAL A5 / A21: the hosted webinar (about 1,650 credits, a Waiting row) starts only on an explicit hosting ask. "Build my
webinar" gets the script and slides with one priced line offering hosting. No model calls."""
import pytest

from operator_ai import webinarrun as W


@pytest.mark.parametrize("t", ["run a webinar for me", "host my webinar", "set up a done-for-you webinar",
                               "run my masterclass on the day", "build my webinar and host it", "build a webinar with a registration page"])
def test_hosting_asks(t):
    assert W.wants_webinar(t) and W.wants_hosting(t), t


@pytest.mark.parametrize("t", ["host it for me", "Yes, host it", "please run it for me", "ok host my webinar too"])
def test_the_reply_to_the_host_line_counts(t):
    assert W.HOST_IT.match(t), t


def test_reply_host_it_opens_the_intake(monkeypatch):
    monkeypatch.setattr(W, "_pending", lambda tid: None)
    monkeypatch.setattr(W, "_set_pending", lambda *a, **k: None)
    monkeypatch.setattr(W, "prefill", lambda u, t="": {})
    t = _T()
    assert W.chat_turn(t, 1, {"username": "m"}, "host it for me") is True and t.events


@pytest.mark.parametrize("t", ["build my webinar", "make me a webinar", "I need a webinar to sell my coaching", "set up my masterclass",
                               "create a webinar about fat loss for dads", "plan my workshop"])
def test_build_asks_are_not_hosting(t):
    assert W.wants_webinar(t) and not W.wants_hosting(t), t


class _T:
    def __init__(self): self.said, self.events = [], []
    def say(self, x): self.said.append(x)
    def emit(self, e): self.events.append(e)
    def step(self, *a, **k): pass


def test_chat_build_ask_passes_to_the_script_builder_with_no_intake_or_hold(monkeypatch):
    monkeypatch.setattr(W, "_pending", lambda tid: None)
    called = {}
    monkeypatch.setattr(W, "_set_pending", lambda *a, **k: called.setdefault("pending", True))
    monkeypatch.setattr(W, "_build_turn", lambda *a, **k: called.setdefault("built", True))
    t = _T()
    assert W.chat_turn(t, 1, {"username": "m"}, "build my webinar") is False
    assert not called and not t.events and not t.said


def test_chat_hosting_ask_opens_the_hosted_intake(monkeypatch):
    monkeypatch.setattr(W, "_pending", lambda tid: None)
    monkeypatch.setattr(W, "_set_pending", lambda *a, **k: None)
    monkeypatch.setattr(W, "prefill", lambda u, t="": {})
    t = _T()
    assert W.chat_turn(t, 1, {"username": "m"}, "host my webinar for me") is True
    assert any(e.get("kind") for e in t.events) and "set up your webinar" in t.said[0]


def test_host_line_names_the_cost_and_the_words_to_say():
    assert "1,650 credits" in W.HOST_LINE and "host it for me" in W.HOST_LINE and W.wants_hosting("host it for me")
