"""Synthetic follow-ups. Exercise the planner, delivery gate and saved student chat."""
import pytest

from operator_ai import agent, question_gate as gate
from operator_ai.turn_evidence import Evidence
from tests.audit596_kit import client, model_off, turn

QUESTION = "Why is my attendance dropping?"
CORRECTION = "No more scripts. " + QUESTION
DRAFT = "- **Rep:** Hello DEMO store.\n- **Prospect:** Tomorrow morning.\n- **Rep:** Perfect."


def corrected():
    e = Evidence(42)
    e.member_input(CORRECTION, current=True)
    assert e.no_script
    return e


@pytest.mark.parametrize("pattern", [
    "- **{}:**", "* **{}**:", "• *{}:*", "> {}:", "1. **{}:**",
    "2) __{}__:", "> 3. **{}**:", "+ {}:", "### {}:", "  - **{}:**",
])
def test_formatted_dialogue_is_detected_before_routing_and_delivery(pattern):
    draft = "\n".join(pattern.format(role) + " Hello." for role in ("Setter", "Lead", "Closer"))
    assert gate.unsolicited_script(QUESTION, draft)
    assert gate.bad_advice(QUESTION, draft, [], corrected=True)
    plan = gate.protect_answer({"action": "reply", "reply": draft}, QUESTION, [], corrected=True)
    assert plan["calls"] == [{"tool": "coach", "question": QUESTION}]
    assert corrected().check(draft) == gate.recovery(QUESTION)
    assert not gate.unsolicited_script("Write a script for a sales call.", draft)


@pytest.mark.parametrize("intro", [
    "Sure.\n\n### Sales call script\nHello DEMO store.",
    "I can help.\n> **Cold call script:** Hello DEMO store.",
    "### Sales call script", "1. **Rep:** Hello DEMO store.",
    "> **Prospect:** Tomorrow morning.", "• Caller: Hello DEMO store.",
    "- **You:** “Hello DEMO store.”", "- **You:** Hello DEMO store.",
])
def test_no_script_turn_blocks_first_decisive_fragment(intro):
    e = corrected()
    assert e.check(intro) == gate.recovery(QUESTION)
    assert (e.reason, e.gate, e.script_blocks) == ("off_topic", "blocked", 1)


@pytest.mark.parametrize("advice", [
    "1. Compare attendance by wait time.\n2. Try an earlier slot.",
    "- Lead: measure how many booked.\n- Booking: measure how many attended.",
    "Your caller should compare attendance by day.",
    "### Compare booking delays\nTest a shorter wait.",
    "You: track the wait time.\nTeam: review it weekly.",
    "A script alone cannot explain missed calls.",
])
def test_normal_advice_survives(advice):
    assert corrected().check(advice) == advice
    assert not gate.bad_advice(QUESTION, advice, [], corrected=True)


def test_explicit_script_request_is_not_blocked_on_a_later_turn():
    proof = Evidence(43)
    proof.member_input("Write me a sales script.", current=True)
    proof.history([CORRECTION])
    assert not proof.no_script
    assert proof.check(DRAFT) == DRAFT


def test_completed_chat_stops_replaying_the_previous_draft(monkeypatch):
    model_off(monkeypatch)
    c = client("student")
    monkeypatch.setattr(agent, "plan", lambda *a: ({"action": "reply", "reply": DRAFT}, "ai"))
    monkeypatch.setattr(agent, "_tail", lambda *a, **k: ({"answer": DRAFT, "covered": True}, None))
    try:
        tid, first = turn(c, "Write a sales call script")
        assert "demo store" in first["text"].lower()
        _, latest = turn(c, CORRECTION, tid)
        assert latest["meta"]["status"] == "done"
        assert not latest["meta"].get("deliverables")
        assert "Compare booked calls" in latest["text"]
        assert all(k not in latest["text"].lower() for k in ("demo store", "tomorrow morning", "perfect."))
    finally:
        c.__exit__(None, None, None)


@pytest.mark.parametrize("advice", [
    "- **Setter:** Check booking delays.",
    "1. **Caller:** Review cancellations.\n2. **Setter:** Compare wait times.\n3. **Closer:** Track attendance.",
])
def test_assignment_list_is_not_a_conversation(advice):
    assert corrected().check(advice) == advice
    assert not gate.bad_advice(QUESTION, advice, [], corrected=True)
