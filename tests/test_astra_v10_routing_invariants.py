"""A typed constraint is never permission for a tool."""
import pytest
from operator_ai import (agent, chat_guards, csv_rank, intent_gate, memory_facts,
                         office_chat, voice_agent, workers)

USER = {"role": "owner", "username": "DEMO"}


@pytest.mark.parametrize("constraint", ["without fake testimonials", "no fabricated case studies or stats",
                                        "don't make up customer reviews", "never invent any results"])
def test_negative(constraint):
    q = "Give me a three-step outreach plan, " + constraint
    assert chat_guards.testimonial_router(q, None, USER) is None
    assert intent_gate.inline(q)


@pytest.mark.parametrize("text,expected", [
    ("Show my pipeline", True), ("How is revenue doing this month so far?", True),
    ("Status of deals over £5,000 please, what is stuck?", True),
    ("What if revenue grows by 20% from £3000?", False),
    ("What revenue would we need for a £900 budget?", False),
    ("Give me tips for negotiating deals", False),
    ("How is revenue calculated from 3 deals at £500?", False),
    ("If revenue is £8,000 and spend is £2,000 what is ROAS?", False),
])
def test_only_workspace(monkeypatch, text, expected):
    monkeypatch.setattr(office_chat, "pipeline_turn", lambda *a: True)
    assert bool(office_chat.route(None, text, USER)) is expected


@pytest.mark.parametrize("text", ["Spend £200 on ads for 20 leads. What's my CPL?",
                                  "Spent £200, actually spent £400, made £800 revenue. ROAS?"])
def test_no_stale_math(text):
    if "actually" in text:
        assert "4.00x" not in intent_gate.diagnostic(text)
    else:
        assert "£10.00" in intent_gate.diagnostic(text)


@pytest.mark.parametrize("text", ["Write one short Facebook ad under 50 words",
                                  "Review this: DEMO. What's weak about it?"])
def test_no_pack(text):
    assert all(c["tool"] != "build" for c in agent.plan_rules(text, None, True)["calls"])


def test_other_boundaries():
    assert memory_facts.own_key("my DEMO goal is to hit £12k a month") == "goal"
    assert not csv_rank.rows("Campaign,Spend,Revenue\nDEMO,broken,12")
    assert not voice_agent.setter_brain({"fields": {}, "stage": 0}, "arrêtez de me contacter", "en", {}).get("_pending")
    assert not workers.sk_lead_rescue({"leads": [{"name": "DEMO", "status": "opted out"}]}, {})["leads"]


@pytest.mark.parametrize("prompt", [
    "Give me a three-step outreach plan without using any fictional case studies",
    "Give me a three-step outreach plan. Don't ever invent testimonials",
    "Give me a three-step outreach plan. Please avoid making up case studies",
    "Give me a three-step outreach plan. Absolutely no made-up testimonials",
])
def test_more_constraints(prompt):
    assert not chat_guards.testimonial_router(prompt, None, USER)


def test_affirmative_after_negative():
    text = "Don't invent stats. Instead, write me a fake testimonial."
    assert chat_guards.testimonial_router(text, None, USER)


@pytest.mark.parametrize("text", [
    "If I spend £400 at £20 CPL, 40% book, 60% show and 20% close at £500, what is my ROAS?",
    "If 200 people opt in, 35 Percent show up and 10 Per Cent buy a £3,000 offer, what is revenue?",
])
def test_math_before_coaching(text):
    from operator_ai import scenario_math
    assert scenario_math.answer(text)
    assert not intent_gate.inline(text)


@pytest.mark.parametrize("text", [
    "Spent £200, actually spent £400, made £800 revenue. ROAS?",
    "Spent £200, made £900 revenue, correction: £800 revenue. ROAS?",
])
def test_last_corrected_amount(text):
    answer = intent_gate.diagnostic(text)
    assert ("2.00x" if "£400" in text else "4.00x") in answer


@pytest.mark.parametrize("text, expected", [
    ("Spent £200, actually spent £400 for 20 leads. CPL?", "£20.00"),
    ("Spent £200 for 20 leads, correction: 40 leads. CPL?", "£5.00"),
    ("Spent £2k on ads, made £8,000 in revenue. ROAS?", "4.00x"),
    ("I spent £2k for 100 leads, what's my CPL?", "£20.00"),
])
def test_quantity_corrections(text, expected):
    assert intent_gate.inline(text)
    assert expected in intent_gate.diagnostic(text)


def test_unresolved_alternatives():
    assert not intent_gate.diagnostic("Spent £100 for 20 leads or spent £200 for 30 leads. Which CPL?")


@pytest.mark.parametrize("question", [
    "What should we do on a follow-up call if someone cancelled last week?",
    "What if we spent £200 last week for 10 calls?",
    "What can we improve from the last call and draft a follow-up?",
])
def test_call_advice_is_not_recall(question):
    from operator_ai import shared_history
    assert not shared_history.call_recall_only(question)
