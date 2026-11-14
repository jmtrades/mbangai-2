"""Launch FINAL A-14: 2 coach runs per workspace by default, and a global queue limit that answers 429 'busy' instead of piling up."""
import os, pytest
from fastapi import HTTPException
from operator_ai import agent, api_agent as AA


def test_defaults():
    if not os.environ.get("OPERATOR_AGENT_RUNS_PER_WORKSPACE"): assert agent.RUNS_PER_WS == 2
    assert agent.QUEUE_MAX >= 1 and "Try again" in agent.BUSY_MSG and "nothing was sent" in agent.BUSY_MSG
    st = agent.run_slots() if hasattr(agent, "run_slots") else None
    if st: assert "queue_max" in st


def test_busy_is_a_429_with_retry_after(monkeypatch):
    monkeypatch.setattr(AA, "_t", lambda tid, u: None)
    monkeypatch.setattr(agent, "post", lambda *a, **k: (_ for _ in ()).throw(ValueError(agent.BUSY_MSG)))
    with pytest.raises(HTTPException) as e: AA.message_post(1, {"text": "hi"}, {"username": "m"})
    assert e.value.status_code == 429 and e.value.headers["Retry-After"] == "5"


def test_post_refuses_when_queue_full(monkeypatch):
    monkeypatch.setitem(agent._WAIT, "n", agent.QUEUE_MAX)
    monkeypatch.setattr(agent, "get_thread", lambda tid, u: {"title": "x"})
    monkeypatch.setattr(agent, "live", lambda mid: None)
    monkeypatch.setattr(agent.db, "q", lambda *a, **k: [])
    from operator_ai import agent_assistants
    monkeypatch.setattr(agent_assistants, "resolve", lambda u, tid, text: (None, text))
    with pytest.raises(ValueError) as e: agent.post(1, {"username": "m"}, "hello")
    assert str(e.value) == agent.BUSY_MSG
