import pytest
from operator_ai import agent, intent_gate, llm
from tests.test_astra_v10_drafts import stand_in, OWNER


@pytest.mark.parametrize("n", [2, 3, 5])
def test_subjects_inline(n, monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)
    ask = f"Please write {n} email subject lines for my DEMO launch"
    plan, _ = agent.plan(ask, None, OWNER)
    piece, = plan["calls"]
    assert piece["tool"] == "build" and piece["skill"] == "copy"
    assert f"exactly {n} subject lines" in piece["request"] and "not a sequence" in piece["request"]
    call, = intent_gate.plan(ask)["calls"]
    assert call["tool"] == "written_copy" and call["format"] == "subject"
    turn = stand_in(ask)
    turn.say = lambda text, **kw: turn.lines.append(text)
    agent.TOOLS["written_copy"](turn, "draft", call, OWNER)
    lines = turn.lines[0].splitlines()
    assert len(lines) == len(set(lines)) == n and all("DEMO launch" in line for line in lines)


def test_single_subject():
    assert intent_gate.plan("Just one subject line for my invitation")["calls"][0]["tool"] == "answer"


def test_no_replacement_on_refusal(monkeypatch):
    line = "I cannot invent results."
    monkeypatch.setattr(intent_gate, "respond", lambda text, tid: line)
    assert intent_gate.subject_variants("Write 3 email subject lines", None) == line
