import pytest

from operator_ai import agent, memory_facts, site_ask
from tests.opus_v8_kit import model_off, signed_up, turn  # noqa: F401


@pytest.mark.parametrize("line", [
    "Your course materials don't mention the price. Add it to the sales page.",
    "Our course content doesn't include a refund policy, so add one to your site.",
    "Your programme doesn't include refunds. Say so on the sales page.",
])
def test_own_product(line):
    assert agent.safe(line) == line


@pytest.mark.parametrize("ask, expected", [
    ("Put up a page for my free posture check", "landing"),
    ("Make a page to sell my audit", "sales"),
    ("Can you build my audit landing page", "landing"),
    ("audit my landing page", None),
    ("Review a page for my workshop", None),
])
def test_page_kind(ask, expected):
    assert site_ask.kind(ask) == expected


FACT = "DEMO Timberline Builders is a client in Leeds, core offer £12,000, low show-up rate."
QUESTION = "What is DEMO Timberline Builders' current offer price, city, and bottleneck?"
UPDATE = "For DEMO Timberline Builders, update their core offer price to £15,500 — they raised prices today. Just confirm."


def test_legacy_client():
    assert memory_facts.client_of({"fact": FACT}) == "DEMO Timberline Builders"
    parsed = memory_facts.intent(UPDATE)
    assert parsed and parsed.client.name == "DEMO Timberline Builders"


def test_client_in_fresh_threads(signed_up, monkeypatch):
    model_off(monkeypatch)
    turn(signed_up, "Remember: " + FACT)
    for price in ("£12,000", "£15,500"):
        if price == "£15,500":
            turn(signed_up, UPDATE)
        _, answer = turn(signed_up, QUESTION)
        assert all(v in answer["text"] for v in (price, "Leeds", "low show-up rate")), answer["text"]
        if price == "£15,500":
            assert "£12,000" not in answer["text"]
