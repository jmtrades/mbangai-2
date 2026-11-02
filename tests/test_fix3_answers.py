"""fix3 #1: members got the same canned answer whatever they asked (empty own index -> identical banner + owner no_answer suffix)."""
import pytest
from operator_ai import llm, tenancy, member_method, console
from operator_ai.agents import coach

NAMES = ("mbang", "haynes", "fladlien", "devin")

def test_off_topic_detection():
    for q in ["What is the capital of France?", "Write me a haiku about pizza"]:
        assert not member_method.is_business(q)
    for q in ["How do I price a 12-week coaching offer?", "What KPIs should I track on my webinar funnel?",
              "Write me a haiku about my coaching offer", "How should I handle 'I need to think about it'?"]:
        assert member_method.is_business(q)

def test_copy_check_catches_lifted_course_wording():
    ns = ["the first thing you want to do is pick a niche that already spends money on marketing every single month"]
    assert member_method.copied("Okay so the first thing you want to do is pick a niche that already spends money on marketing.", ns)
    assert not member_method.copied("Choose a market that already pays for growth; dentists are a good fit.", ns)

def test_notes_scrubbed_of_names(monkeypatch):
    from types import SimpleNamespace as NS
    root = str(member_method._roots()[0])
    txt = "[00:01:02] MBang here. Haynes taught me this: always lead with the outcome, then the mechanism, then the proof, and keep the hook short."
    class Ix:
        def search(self, q, k=8, **kw):
            return [{"chunk": NS(path=root + "/lesson1.txt", doc_id="l1", text=txt, quality="ok", title="Lesson 1", section="", source="course", meta={}), "score": 1.0}]
    monkeypatch.setattr("operator_ai.index.course_index", lambda: Ix())
    ns = member_method.notes("How do I write a hook for my ads?")
    assert ns
    blob = " ".join(ns).lower()
    assert all(x not in blob for x in NAMES) and "00:01" not in blob
    assert member_method.notes("What is the capital of France?") == []

def _client(monkeypatch, answer):
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(member_method, "notes", lambda q, **k: [])
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"answer": answer}, 0.01))

def test_member_answer_has_no_banner_and_no_owner_suffix(monkeypatch):
    _client(monkeypatch, "Dentists who already run ads are your first 10. Message 20 of them today with one question about new-patient flow.")
    out = coach._best_practice("How do I get my first 10 coaching clients?")
    assert out and not out.startswith(coach.CLIENT_BP_LABEL) and not out.startswith(coach.BP_LABEL)
    r = {"answer": out, "covered": "no", "best_practice": True}
    assert "no_answer_message" not in console.no_answer(dict(r))
    assert "no_answer_message" in console.no_answer({"answer": "x", "covered": "no", "best_practice": False})

def test_member_answer_naming_a_source_is_refused(monkeypatch):
    for bad in ["MBang says message 20 people.", "As Fladlien teaches, run a webinar.", "Devin's framework: pick a niche."]:
        _client(monkeypatch, bad + " Your move today: act.")
        assert coach._best_practice("How do I get my first 3 clients?") is None

def test_offline_member_gets_a_topic_card_not_one_stock_line(monkeypatch):
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    outs = {q: coach._method_card(q) for q in ["What should my Facebook ad hook say?", "How do I price a 12-week coaching offer?",
                                               "What KPIs should I track on my webinar funnel?"]}
    assert all(outs.values()) and len({str(v) for v in outs.values()}) == 3
    for v in outs.values():
        assert all(x not in str(v).lower() for x in NAMES)


def test_member_prompt_no_stock_lenses_or_jargon():
    from operator_ai.agents import coach
    p = coach.CLIENT_BP_PROMPT
    assert "never 'ICP'" in p and "the math is simple" in p and "EARLIER CHATS already made a point" in p
