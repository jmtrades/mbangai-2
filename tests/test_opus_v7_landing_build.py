"""Item 1: "build a landing page ... offering a free posture audit" is a page build. It was sent to the page-audit tool ("Paste the link ...")."""
import re

import pytest
from operator_ai import agent, ask_shape, llm, site_ask
from tests.opus_v8_kit import blob, signed_up, turn, who  # noqa: F401

LIVE = ["Build a clean demo landing page for DEMO Peak Posture Academy offering a free 15-minute posture audit for desk workers. Just create the page and give me the link.",
        "Can you build a demo landing page from scratch for DEMO Peak Posture Academy offering a free 15-minute posture audit for desk workers and give me its shareable link?"]
MORE = ["Create a landing page for my free marketing audit", "Make me a landing page offering a free website audit", "Build a landing page for a free posture audit and give me the link",
        "Design a landing page for DEMO Glow Clinic with a free skin check", "build me a landing page selling my SEO audit call"]
LOOKS = ["Audit my landing page", "Check my landing page please", "Review my landing page", "Scan my website"]
PASTE = "Paste the link and I'll open it"


def _tools(plan): return [(c.get("tool"), c.get("skill")) for c in (plan or {}).get("calls") or []]


@pytest.mark.parametrize("text", LIVE + MORE)
def test_a_page_that_sells_an_audit_is_a_page_build(text):
    assert ask_shape.build_page_ask(text) and site_ask.kind(text) == "landing", site_ask.kind(text)
    for plan in (agent.direct_action(text), agent.plan_rules(text, None, True)):
        assert not {t for t, _ in _tools(plan)} & {"browse", "review_work"}, plan
    assert agent._site_kind("funnel", text)   # the funnel build also becomes hosted pages, not only a document


@pytest.mark.parametrize("text", LOOKS)
def test_a_look_at_a_page_stays_a_look(text):
    assert not ask_shape.build_page_ask(text) and site_ask.kind(text) is None
    assert ask_shape.without_offer_words(text) == text
    assert {t for t, _ in _tools(agent.plan_rules(text, None, True))} <= {"browse", "review_work"}
    d = agent.direct_action(text)
    assert d is None if text.startswith("Review") else (_tools(d) == [("browse", None)] and PASTE in d["say"])


@pytest.mark.parametrize("text", ["Write a review of my landing page", "Create an audit of my website", "Create a website audit checklist", "build a landing page then audit my funnel"])
def test_the_review_word_that_is_the_job_still_counts(text):
    assert "audit" in ask_shape.without_offer_words(text) or "review" in ask_shape.without_offer_words(text)
    assert site_ask.kind(text) is None


def test_a_real_link_is_still_opened():
    d = agent.direct_action("Audit this landing page https://example.com/offer")
    assert d is None or d["calls"][0].get("url") == "https://example.com/offer"
    assert not ask_shape.build_page_ask("Build a landing page like https://example.com")


@pytest.mark.parametrize("text", LIVE)
def test_the_live_ask_builds_a_private_preview(who, monkeypatch, text):  # noqa: F811
    role, c = who
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)
    _tid, m = turn(c, text); b = blob(m)
    assert PASTE not in b and "Paste the link" not in b, b[:600]
    assert "Peak Posture" in b, b[:900]
    offered = "Start?" in m["text"]   # a paying workspace is quoted first, as for every hosted page
    assert offered or "preview" in b.lower(), (role, m["text"])
    assert not __import__("re").search(r"\b(?:is|now) (?:live|published)\b", m["text"], 2), m["text"]


@pytest.mark.parametrize("text", LOOKS)
def test_looks_over_http(who, monkeypatch, text):  # noqa: F811
    _role, c = who
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)
    _tid, m = turn(c, text)
    assert "site_build" not in blob(m) and m["text"].strip()


def test_a_built_page_keeps_the_members_own_words():
    """The source filter once took "The programme shows business owners ..." off a member's own page and left the line under the headline empty."""
    from operator_ai import sites, source_net
    line = "Our 12-week programme teaches dance teachers how to fill a class."
    assert sites._clean(line) == line and source_net.COPY.get() is False
    assert "Haynes" not in sites._clean("As Jeremy Haynes says, start with one class.")
    c = sites._rules_copy("vsl", "# DEMO Elm\n\nA dance studio in Yorkshire", {}, {}, "DEMO Elm")
    assert c["sub"] and c["apply_head"] == "Apply to work with us" and not re.search("programme", c["sub"] + c["apply_head"], re.I), c
