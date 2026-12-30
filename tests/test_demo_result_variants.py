"""Synthetic DEMO only. Never call a provider."""
import pytest

from operator_ai import claim_check, llm
from operator_ai.funnel_engine import generate

BRIEF = "DEMO runs a design studio."
RESULTS = [
    "37% more bookings", "37 % more bookings", "37 percent more bookings",
    "37 per cent more bookings", "12.5 percent more qualified leads",
    "3x leads", "3x more leads", "3× as many leads", "3 times as many leads",
    "2.5 x more sales", "3 times more calls", "2× as much revenue",
]


@pytest.mark.parametrize("claim", RESULTS)
def test_funnel_rejects_unsupported_result(monkeypatch, claim):
    sentence = f"DEMO saw {claim}."
    fields = {"body": "See our process. " + sentence, "h2": "Design with DEMO"}
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"sections": [{"i": 0, "fields": fields}]}, 0))
    page = generate._llm_page("landing", [{"type": "body"}], {"offer": "DEMO"}, {}, evidence=BRIEF)
    assert page[0]["h2"] == "Design with DEMO"
    assert "See our process." in page[0]["body"]
    assert claim not in page[0]["body"]


@pytest.mark.parametrize("claim", RESULTS)
def test_exact_supplied_result_survives(claim):
    sentence = f"DEMO saw {claim}."
    assert claim_check.generated(sentence, sentence) == sentence


@pytest.mark.parametrize("text", [
    "Meet 3 times a week.", "Review the schedule 3 times.",
    "DEMO sells a 3 x 4 print.", "Check the 37th percentile.",
    "We cannot verify 37 percent more sales.",
    "Do not claim 3x more leads.",
])
def test_unrelated_or_cautionary_text(text):
    assert claim_check.generated(text, BRIEF) == text
