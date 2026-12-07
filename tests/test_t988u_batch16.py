"""t988u batch 16 (fresh live 300 on 65dea02c): a pasted landing page under review never gets the share-link reply; a greeting before a
how-to question still gets a quick answer, never a build."""
import pytest
from tests import audit596_kit as K

LP = ("Headline: Get More Clients For Your gym\nSubheadline: The done-for-you system that books 15+ calls a month without cold outreach\n"
      "CTA: Book your free strategy call\nProof: 40+ gyms helped")


def _tools(m): return [e.get("tool") for e in m["meta"].get("events") or [] if e.get("t") == "step" and e.get("tool")]


@pytest.mark.parametrize("q", ["what's wrong with my landing page copy thanks\n\n" + LP, "hey what's wrong with my landing page copy asap\n" + LP])
def test_pasted_landing_copy_is_reviewed_not_a_share_link(q, monkeypatch):
    from operator_ai import sites
    K.model_off(monkeypatch)
    c = K.client("owner"); me = K.me(c)
    monkeypatch.setattr(sites, "mine", lambda u: [{"slug": "pg1", "kind": "webinar", "title": "Webinar X", "url": "/s/pg1/register", "created": 1,
                                                   "pages": [{"key": "register", "label": "Registration", "url": "/s/pg1/register"}]}])
    tid, m = K.turn(c, q)
    assert "review_work" in _tools(m) and "link to share" not in (m.get("text") or ""), (_tools(m), m.get("text"))


@pytest.mark.parametrize("q", ["hiya what makes a good vsl for me", "yo how long should my webinar be", "hey what's a good close rate"])
def test_greeting_then_question_is_a_quick_answer(q):
    from operator_ai import agent as A
    p, how = A.plan(q, None, {"username": "t988u16", "role": "member"})
    tools = [x.get("tool") for x in p.get("calls") or []]
    assert tools and set(tools) <= {"quick_answer", "coach"}, (q, p, how)


@pytest.mark.parametrize("q", ["help me grow!!", "quick one, help me grow!!", "urgent: help me grow thanks"])
def test_help_me_grow_gets_the_one_bottleneck_question(q):
    from operator_ai import agent as A
    p, how = A.plan(q, None, {"username": "t988u16", "role": "member"})
    assert p.get("action") == "reply" and p.get("reply") == A.VAGUE_REPLY, (q, p, how)


def test_help_me_write_is_still_a_build():
    from operator_ai import agent as A
    p, _ = A.plan("help me write a cold email to gyms", None, {"username": "t988u16", "role": "member"})
    assert [x.get("tool") for x in p.get("calls") or []] == ["build"], p
