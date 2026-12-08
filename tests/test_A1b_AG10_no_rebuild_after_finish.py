"""DFY A1b / AG-10: "Yes, go ahead and build it" after a finished funnel built a second funnel and charged again. A bare go-ahead in a
chat that already has a finished build (and no cost card waiting for its Go ahead) answers with the existing link: nothing rebuilt,
nothing charged. CONTROLLED: no network, no AI."""
import pytest

from operator_ai import agent, paused_builds, sites

U = {"username": "qa-a1b"}


@pytest.fixture
def built(monkeypatch):
    monkeypatch.setattr(sites, "mine", lambda user: [{"slug": "fn1", "kind": "vslf"}, {"slug": "other", "kind": "site"}])
    meta = {"fn1": {"slug": "fn1", "thread_id": 7, "title": "Dad Strength funnel", "url": "/s/fn1/watch"},
            "other": {"slug": "other", "thread_id": 99, "title": "x", "url": "/s/other"}}
    monkeypatch.setattr(sites, "_meta", lambda slug: meta[slug])
    monkeypatch.setattr(paused_builds, "awaiting", lambda username=None, limit=20: [])


@pytest.mark.parametrize("text", ["Yes, go ahead and build it", "yes go ahead", "ok build it", "Sure, do it!", "go ahead"])
def test_AG10_go_ahead_after_a_finished_build_does_not_rebuild(built, text):
    out = agent._already_built(U, 7, text)
    assert out and "/s/fn1/watch" in out and "already built" in out.lower() and "charged" in out.lower(), out


@pytest.mark.parametrize("text", ["build me another funnel for my new offer", "change the headline to Strong Dads", "what's next?"])
def test_AG10_real_new_asks_are_not_swallowed(built, text):
    assert agent._already_built(U, 7, text) is None


def test_AG10_other_threads_and_waiting_cost_cards_are_untouched(built, monkeypatch):
    assert agent._already_built(U, 8, "yes go ahead") is None   # nothing built in thread 8
    monkeypatch.setattr(paused_builds, "awaiting", lambda username=None, limit=20: [{"thread_id": 7, "id": "p1"}])
    assert agent._already_built(U, 7, "yes go ahead") is None   # a cost card is waiting: "go ahead" means that card


def test_AG10_a_held_plan_or_open_question_owns_the_go_ahead(built, monkeypatch):
    from operator_ai import automation
    monkeypatch.setattr(automation, "peek", lambda tid: {"plan": {}} if tid == 7 else None)
    assert agent._already_built(U, 7, "yes go ahead") is None
    monkeypatch.setattr(automation, "peek", lambda tid: None)
    monkeypatch.setitem(agent._ASK, agent._bk(7), {"q": "Who is it for?"})
    assert agent._already_built(U, 7, "yes go ahead") is None
