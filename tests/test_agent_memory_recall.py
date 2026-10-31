"""Saved business facts are recalled in any chat: direct 'what's my X?' answers, prompt blocks for LLM answers, no false matches."""
import importlib
import pytest

@pytest.fixture()
def M(tmp_path, monkeypatch):
    from operator_ai import agent_memory as M
    monkeypatch.setattr(M, "_p", lambda user: tmp_path / f"{user}.json")
    M.add("owner", "my main lead source is Instagram reels and my close rate is about 25%")
    M.add("owner", "our price is £3,000 for 12 weeks")
    return M

def test_direct_answers_use_the_saved_fact(M):
    a, facts = M.direct("owner", "What's my main lead source?")
    assert a == "your main lead source is Instagram reels" and "Instagram reels" in facts[0]
    assert M.direct("owner", "whats my close rate")[0] == "your close rate is about 25%"
    assert "£3,000" in M.direct("owner", "What's my price?")[0]

def test_no_false_matches(M):
    assert M.direct("owner", "What's my best ad angle?") is None
    assert M.direct("owner", "Write me a webinar") is None
    assert M.direct("owner", "How do I get more leads from my reels?") is None   # a how-to goes to advice (with the fact in context)
    assert M.direct("someone-else", "What's my main lead source?") is None

def test_block_feeds_llm_calls_when_relevant(M):
    b = M.block("owner", "How do I get more leads from my reels?")
    assert "Instagram reels" in b and "saved business info" in b
    assert M.block("owner", "Write a webinar title") == ""

def test_as_you():
    from operator_ai.agent_memory import as_you
    assert as_you("my close rate is 25% and I'm in Leeds") == "your close rate is 25% and you're in Leeds"
