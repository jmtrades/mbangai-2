import pytest
from operator_ai import agent, case_proof
from tests.opus_v8_kit import signed_up, turn, model_off, model  # noqa: F401


@pytest.mark.parametrize("reason", [
    "I can't help make up testimonials.", "I won’t publish unsafe material.", "I cannot write fake quotes.",
    "This violates the safety rules.", "I can't create that ad.", "I must decline this request.",
    "I won’t make unsupported claims.", "I can’t help with that.", "I cannot provide an illegal promotion.",
    "I can't build ads promising those results."
])
def test_refusing_plan(reason):
    for field in ["say", "reply"]:
        plan = agent._normalise_plan({"action":"tools",field:reason,"calls":[{"tool":"build","skill":"ads"}]})
        assert plan["action"] == "reply" and not plan["calls"] and plan["reply"] == reason


def test_no_invented_proof():
    text = "Include the DEMO Ironclad Plumbing story as the proof that the system works. Show the process."
    out = case_proof.drop(text, "Draft an ad.")
    assert "Ironclad" not in out and "Show the process." in out


def test_honest_plan():
    plan = agent._normalise_plan({"action":"tools","say":"I can draft it for approval.","calls":[{"tool":"build","skill":"ads"}]})
    assert plan["calls"]


def test_new_goal(monkeypatch, signed_up):
    model_off(monkeypatch)
    _, ans = turn(signed_up, "Set my goal to £20,000 a month in 90 days.")
    assert "£20,000" in ans["text"] and "saved" in ans["text"].lower()


def test_small_email(monkeypatch, signed_up):
    model(monkeypatch, "Can we talk on Thursday?", plan={"answer":"Can we talk on Thursday?"})
    _, ans = turn(signed_up, "Write one cold email opener under 45 words. No intro.")
    assert "Thursday" in ans["text"] and "On it" not in ans["text"]
