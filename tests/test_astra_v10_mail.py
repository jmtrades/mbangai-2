import pytest
from operator_ai import agent_exec, llm
from tests.test_astra_v10_drafts import OWNER, stand_in


@pytest.fixture
def propose(monkeypatch):
    agent_exec._load_area_chat()
    proposals = []
    monkeypatch.setattr(llm, "available", lambda: False)
    monkeypatch.setattr(agent_exec, "propose_and_report", lambda *a: proposals.append(a[5]) or {"status": "awaiting"})
    def run(ask, name="email_send"):
        t = stand_in(ask)
        agent_exec.TOOLS[name](t, "draft", {}, OWNER)
        return proposals, t.lines
    return run


def test_only_addressed(propose):
    cards, _ = propose("Email demo@example.invalid saying Please send your notes to demo-info@example.invalid")
    assert cards[0]["to"] == ["demo@example.invalid"]
    assert "demo-info@example.invalid" in cards[0]["body"]


def test_no_show(propose):
    cards, _ = propose("Start a no-show follow-up sequence to demo@example.invalid", "email_sequence")
    assert len(cards[0]["steps"]) == 3
    for step in cards[0]["steps"]:
        assert "what we do" not in step["body"]
        assert any(w in step["body"].lower() for w in ("time", "meeting", "reschedule"))


def test_clarify(propose):
    cards, lines = propose("Email demo@example.invalid")
    assert not cards and "say" in lines[-1]
