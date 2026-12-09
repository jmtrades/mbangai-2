"""LAUNCH_TODAY L-04 (sweep E-08 / NEW-16 / LB-01): a chat or coach charge is never above the price shown, and a turn that only asks
a question back (or made nothing) is free.

On 062cbe0b the Credits page said "a coach answer uses up to 16" while chat turns were capped at the chat figure (30) and charged
23 and 20; "Build me a full sales funnel" was charged 11 for a reply that only asked "What do you sell?".
CONTROLLED: member workspaces, no network, no AI (token counts are set directly)."""
import math
import random

import pytest

from operator_ai import agent, credits, db, tenancy, usage
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401

N_FAST = 2000


@pytest.fixture(autouse=True)
def _ttl(monkeypatch):
    monkeypatch.setattr(credits, "_STATE_TTL", 0)


def _shown(action):
    r = usage.charge_rule(action)
    assert r["mode"] == "up_to"
    return r["credits"]


def charges_never_above_shown(app, what, action, seed):
    """N_FAST generated token counts for one metered box (fast profile): the ledger row is never above the published 'up to N'.
    8 Dec 2026: the chat box and the coach box ran in one test (4,000 real charges, each a wallet transaction: ~180 s alone, over the
    gate's 300 s a file on a busy machine, on b03ed11a too). Same 2,000 cases each, now one box a FILE: chat here, coach in
    tests/test_L04_charge_le_shown_coach.py. Nothing is skipped or reduced."""
    c, ten = owner(app)
    rnd = random.Random(seed)
    with tenancy.use(ten):
        credits.grant(9_000_000, by="test", why="TEST DELETE ME float")
        shown = _shown(action); cases = 0
        for _ in range(N_FAST):
            tok = rnd.choice([rnd.randint(1, 2000), rnd.randint(2000, 200_000), rnd.randint(200_000, 5_000_000)])
            cap = usage.chat_cap() if what == "AI chat" else None
            with usage.one_charge(what, label="TEST DELETE ME", cap=cap) as box:
                box["tokens"] = tok
            assert box["credits"] <= shown + 1e-9, (what, tok, box["credits"], shown)
            cases += 1
        assert cases == N_FAST == 2000
        assert db.q("SELECT COUNT(*) n FROM credit_ledger WHERE amount<0", one=True)["n"] >= 1      # real charges were written


def test_L04_charge_le_shown(app, boss):
    charges_never_above_shown(app, "AI chat", "chat_quick", 404)


def test_L04_credits_page_shows_the_enforced_caps(app, boss):
    c, ten = owner(app)
    j = c.get("/api/credits").json()
    assert j["actions"]["chat_quick"]["credits"] == math.ceil(usage.chat_cap() - 1e-9)
    assert j["actions"]["chat_quick"]["mode"] == "up_to"


class _T:
    def __init__(self, text, clarifying=False, deliverables=(), events=()):
        self.text, self.clarifying, self.deliverables, self.events = text, clarifying, list(deliverables), list(events)


def test_L04_clarifying_free_structural():
    assert agent._nothing_made(_T("What do you sell, and who is it for?", clarifying=True))
    assert agent._nothing_made(_T("What do you sell? No page was made in this reply."))
    assert agent._nothing_made(_T("I can't help with that, but here's what I can do instead: ..."))
    assert not agent._nothing_made(_T("Here's your sales page outline: ...", deliverables=[{"id": 1}]))
    assert not agent._nothing_made(_T("Long answer " * 80))                                    # a real answer is charged
    assert not agent._nothing_made(_T("Want the PDF?", events=[{"t": "card", "kind": "files"}]))   # something was built


def test_L04_clarifying_turn_writes_no_charge(app, boss):
    """A finished turn that only asked a question back closes its charge box: 0 credits, a 'No charge' row."""
    c, ten = owner(app)
    with tenancy.use(ten):
        credits.grant(1000, by="test", why="TEST DELETE ME float")
        b0 = credits.balance()["balance"]
        t = agent.Turn.__new__(agent.Turn)
        t.__dict__.update({"text": "", "events": [], "deliverables": [], "user": {"username": "ex-boss"}, "user_text": "Build me a full sales funnel",
                           "t0": 0, "done": False})
        t.say = lambda s, pace=True: t.__dict__.__setitem__("text", t.text + s)
        t.emit = lambda ev, save=True: t.events.append(ev) or ev
        t.persist = lambda status: None; t.wake = lambda: None; t._prior = lambda: []
        with usage.one_charge("AI chat", label="TEST DELETE ME clarify", cap=usage.chat_cap()) as box:
            box["tokens"] = 60_000
            t.charge_box = box
            agent._question(t, "What do you sell?", ["Coaching", "A course"])
            agent.Turn.finish(t)
        assert box["closed"] and not box.get("credits")
        assert abs(credits.balance()["balance"] - b0) < 0.01
        assert db.q("SELECT 1 FROM credit_ledger WHERE detail LIKE '%Question back to you%'", one=True)
