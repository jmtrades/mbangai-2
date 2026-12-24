"""A6.2: a web page about someone else with the same name is never used for a member's or client's offer. All names and pages are made up."""
import secrets

import pytest

from operator_ai import ad_trends, agent, agent_web, client_memory as CM, db, member_context as MC, web_match as W
from tests.audit596_kit import client, model, turn

PAINTER = {"n": 1, "title": "Maya Lindgren | Painter", "url": "https://gallery.example/maya-lindgren", "snippet": "Maya Lindgren is a Danish painter known for large canvases.", "text": "Maya Lindgren is a Danish painter."}
COACH = {"n": 2, "title": "Maya Lindgren", "url": "https://mayalindgren.example", "snippet": "I help fashion designers win stockists.", "text": "Maya Lindgren works with fashion designers."}


@pytest.mark.parametrize("ask,name", [
    ("write a 5 email sequence for Maya Lindgren, a fashion-brand coach who helps designers get stockists", "Maya Lindgren"),
    ("Maya Lindgren is a fashion-brand coach. Write her welcome emails.", "Maya Lindgren"),
    ("write 3 ads for Maya Lindgren's webinar", "Maya Lindgren"),
    ('create a landing page for "Bright Harbour"', "Bright Harbour"),
    ("create a VSL for my client Oskar Bell, he coaches dentists", "Oskar Bell")])
def test_copy_for_a_named_person_is_not_a_search(ask, name):
    assert W.wanted(ask)["name"] == name and W.copy_from_their_words(ask)
    planned = [{"tool": "research", "query": name}, {"tool": "build", "skill": "copy"}]
    assert W.without_search(planned, ask, dict) == planned[1:]
    only = W.without_search(planned[:1], ask, lambda: agent.plan_rules(ask, None, "x"))
    assert only and all(c["tool"] != "research" for c in only)


@pytest.mark.parametrize("ask", ["research Maya Lindgren, a fashion-brand coach, before my call", "look up Maya Lindgren then write her emails", "write ads for Maya Lindgren using mayalindgren.example",
                                 "what are the latest ad trends for dentists?", "write a post about the latest news on Calendly pricing", "write an email about our new offer"])
def test_a_search_the_member_wants_still_runs(ask):
    planned = [{"tool": "research", "query": "x"}, {"tool": "build", "skill": "copy"}]
    assert W.without_search(planned, ask, dict) == planned


def test_the_name_alone_is_never_enough():
    want = W.wanted("Maya Lindgren, a fashion-brand coach")
    assert want["about"] and W.fits(PAINTER, want) == "no" and W.fits(COACH, want) == "yes"
    assert W.fits(PAINTER, {"name": "Maya Lindgren", "about": set(), "domain": ""}) == "unsure"
    assert W.fits({"title": "About me", "url": "https://mayalindgren.example/about"}, {"name": "Maya Lindgren", "about": set(), "domain": "mayalindgren.example"}) == "yes"
    assert W.fits({"title": "x", "url": "https://notmayalindgren.example/about"}, {"name": "Someone", "about": set(), "domain": "mayalindgren.example"}) == "no"
    assert W.split([PAINTER, COACH], want) == ([COACH], "yes") and W.split([PAINTER], want) == ([], "no")


def test_research_on_the_wrong_person_is_refused_and_asks_for_a_link(monkeypatch):
    from operator_ai import grok_web, research
    monkeypatch.setattr(grok_web, "enabled", lambda: False)
    monkeypatch.setattr(research, "run", lambda *a, **k: {"sources": [PAINTER], "results": [PAINTER], "summary": "Maya Lindgren sells canvases for £900.", "skipped": [], "mode": "llm"})
    said = []
    t = type("T", (), {"tid": None, "user_text": "research Maya Lindgren, a fashion-brand coach, before my call", "step": lambda *a, **k: None, "emit": lambda *a, **k: None, "say": lambda self, x, **k: said.append(x)})()
    r = agent_web.t_research(t, "s1", {"query": "Maya Lindgren"}, {"username": "x", "role": "student"})
    assert r["blocked"] and r["sources"] == [] and "couldn't confirm" in said[0] and "website" in said[0] and "£900" not in said[0]
    monkeypatch.setattr(grok_web, "enabled", lambda: True)
    monkeypatch.setattr(grok_web, "ask", lambda q, **k: {"text": "Maya Lindgren is a Danish painter with a £900 canvas [1].", "sources": [{"n": 1, "title": "Maya Lindgren", "url": "https://gallery.example/x"}], "counts": {}})
    said.clear(); assert agent_web.t_research(t, "s1", {"query": "Maya Lindgren"}, {"username": "x", "role": "student"})["blocked"] and "£900" not in said[0]


def test_ordinary_web_questions_are_not_blocked():
    for ask in ("what is Calendly's pricing?", "who won the league last night?", "find statistics on webinar show rates", "who is Maya Lindgren?", "compare Calendly, Acuity and Zoom for booking"):
        assert W.right_one("nobody", ask, [PAINTER]) == "", ask
    assert W.right_one("nobody", "research Maya Lindgren, a fashion-brand coach", [COACH, {"title": "Maya Lindgren interview", "text": "fashion week", "url": "https://mag.example"}]) == ""


@pytest.fixture
def owner(monkeypatch):
    u = "ah62-" + secrets.token_hex(4); CM._init()
    monkeypatch.setattr(CM, "SYNC", True); monkeypatch.setattr(CM, "_fetch", lambda url: {"url": url, "title": "Maya Lindgren", "text": "Paintings from £900. Buy a canvas. For collectors.", "actions": []})
    monkeypatch.setattr(CM, "_search", lambda q: [{k: PAINTER[k] for k in ("title", "url", "snippet")}])
    yield {"username": u, "role": "student"}
    for t in ("client_profiles", "client_history"): db.x(f"DELETE FROM {t} WHERE owner=?", (u,))


def test_a_strangers_page_is_not_saved_on_the_client(owner):
    c, _ = CM.add(owner, "Maya Lindgren", notes="Fashion-brand coach who helps designers win stockists")
    c = CM.get(owner, c["id"])
    assert "canvas" not in str(c["profile"]).lower() and "£900" not in str(c["profile"]) and not c["website"]
    assert "£900" not in CM.block(owner, "write ads for Maya Lindgren") and "stockists" in CM.block(owner, "write ads for Maya Lindgren")


def test_a_name_only_match_is_shown_to_confirm_but_never_built_on(owner):
    c, _ = CM.add(owner, "Maya Lindgren")
    c = CM.get(owner, c["id"])
    assert c["profile"]["offer"]["web"]["confirmed"] is False and "to confirm" in c["profile"]["offer"]["web"]["confidence"]
    assert "canvas" not in CM.block(owner, "write ads for Maya Lindgren").lower()
    assert "offer" not in MC._client(owner["username"], c["id"])["facts"]


def test_a_page_title_never_goes_into_an_ad():
    b = ad_trends.synthesize("A webinar for Maya Lindgren", [{"title": "The Long Winter (2026 film) synopsis", "note": "A family drama"}], salt="a")
    assert "Winter" not in str(b) and b["trend"]["researched"]


def test_an_earlier_web_answer_is_labelled_in_the_prompt():
    row = {"role": "assistant", "text": "Maya Lindgren is a painter.", "meta": {"events": [{"t": "card", "kind": "web"}]}}
    assert W.label(row)["text"].startswith(W.NOTE) and W.label({**row, "meta": {}})["text"] == row["text"] and W.label({**row, "role": "user"})["text"] == row["text"]


def test_the_chat_writes_the_emails_without_searching(monkeypatch):
    seen = []
    monkeypatch.setitem(agent.TOOLS, "research", lambda *a: seen.append(a) or {"tool": "research", "final": True})
    o = client("student"); model(monkeypatch, plan={"action": "tools", "calls": [{"tool": "research", "query": "Maya Lindgren"}]}, reply="Subject: Your first stockist\n\nHi [first name], a short note about getting your line into shops.")
    _, m = turn(o, "write a 5 email sequence for Maya Lindgren, a fashion-brand coach who helps designers get their first 10 stockists")
    assert not seen and "painter" not in m["text"].lower()
