"""v7 item 1: "build a landing page offering a free posture audit" is a build. The word "audit" in the offer's name sent it to the page-audit tool."""
import pytest

from operator_ai import agent, site_ask
from tests.audit596_kit import model, model_off, turn
from tests.opus_v7_kit import ROLES, who

LIVE = ("Build a clean demo landing page for DEMO Peak Posture Academy offering a free 15-minute posture audit for desk workers. Just create the page and give me the link.",
        "Can you build a demo landing page from scratch for DEMO Peak Posture Academy offering a free 15-minute posture audit for desk workers and give me its shareable link?")
VARIANTS = ("Create a landing page for my free marketing audit", "Make me a landing page offering a free website audit",
            "Build a landing page for a free posture audit and give me the link", "Design a sales page for my growth review session",
            "Create a landing page for my business check-up call")
PASTE = "Paste the link and I'll open it"


def direct(text): return agent.direct_action(text) or {}


def tool_names(p): return [c.get("tool") for c in (p or {}).get("calls") or []]


@pytest.mark.parametrize("text", LIVE + VARIANTS)
def test_a_build_is_never_a_review(text):
    assert PASTE not in str(direct(text)) and "browse" not in tool_names(direct(text))
    rules = agent.plan_rules(text, None, True)
    assert "review_work" not in tool_names(rules) and "browse" not in tool_names(rules), rules
    assert site_ask.kind(text) is not None


def test_written_page_copy_for_an_audit_offer_is_not_a_review():
    text = "Write a landing page for my free posture audit"   # "write" is the copywriter, as for any other offer
    assert "browse" not in tool_names(direct(text)) and not {"review_work", "browse"} & set(tool_names(agent.plan_rules(text, None, True)))


@pytest.mark.parametrize("on", (True, False))
@pytest.mark.parametrize("role", ROLES)
def test_the_live_messages_build_a_page(monkeypatch, role, on):
    c = who(role); model(monkeypatch, "Fine.") if on else model_off(monkeypatch)
    for text in LIVE:
        _, m = turn(c, text)
        assert PASTE not in m["text"]
        if role == "member":   # a member is shown the credit price of the same build first
            assert "hosted page build" in m["text"] and "private preview" in m["text"] and "DEMO Peak Posture Academy" in m["text"], m["text"]
            continue
        assert "/s/" in m["text"] and "private draft preview" in m["text"], m["text"]
        assert "is published" not in m["text"] and "is live" not in m["text"]


@pytest.mark.parametrize("text", ("Audit my landing page", "Check my landing page please", "Review my landing page", "Scan my website",
                                  "do a website audit", "can you review the landing page I built", "check the site"))
def test_a_review_is_still_a_review(text):
    assert site_ask.kind(text) is None and "site_build" not in tool_names(direct(text))


@pytest.mark.parametrize("text", ("Audit my landing page", "Check my landing page please", "Scan my website"))
def test_a_review_with_no_link_still_asks_for_it(text):
    assert "link" in str(direct(text) or agent.plan_rules(text, None, True)).lower()


def test_a_real_link_is_still_opened():
    p = direct("Scan https://example.invalid/offer for me")
    assert "https://example.invalid/offer" in str(p), p


def test_pasted_page_copy_is_still_reviewed():
    assert "review_work" in tool_names(agent.plan_rules("Review my landing page copy: " + "We help busy owners build a calmer week with one clear plan. " * 4, None, True))
