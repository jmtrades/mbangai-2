"""CORRECTIONS 3a6585c7 C-03 / 1181be36 B-3 (NEW-45, MASTER_FINAL Stage 1 "vague goal gets one question") and C-17 (NEW-46).

C-03: chat "more clients" ran the Planner (9 of 10 steps, 6 pieces built, 90 credits) on live; the Start card asked one question.
A vague growth goal in chat gets ONE question, 0 credits (also at 0 balance), no deliverable, no Autopilot job.
C-17: build-ask detection was anchored at the start, so "Hey, can you write me a blog post?", "I would like a sales page for my offer" and
"sales page please" got the Meta-ads question instead of being treated as a build. CONTROLLED: no network, no AI."""
import random
import time

import pytest

from operator_ai import credits, db, operator_brain as B, tenancy
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401

VAGUE = ["more clients", "grow my business", "help me get clients", "I want more clients", "get more leads", "more sales please",
         "how do I get more clients?", "I need more customers", "scale my business", "double my revenue", "more bookings"]
NOT_VAGUE = ["build me a sales page for my 12-week fat loss coaching", "write 3 emails", "pause autopilot", "what's my bottleneck?",
             "run my Meta ads to book 5 calls this month, £20 a day max", "how should I price a group offer?"]

_GREET = ["", "Hey, ", "hi ", "ok so ", "Hello! ", "quick one: "]
_ASK = ["can you write me {a} {n}?", "could you build {a} {n}", "I would like {a} {n} for my offer", "I'd like {a} {n}", "{n} please",
        "I need {a} {n} for my coaching", "please draft {a} {n}", "would you make me {a} {n}?", "write {a} {n}", "I want {a} {n} for my programme"]
_NOUN = [("a", "blog post"), ("a", "sales page"), ("a", "landing page"), ("an", "email sequence"), ("a", "VSL script"), ("a", "webinar script"),
         ("a", "lead magnet"), ("an", "opt-in page"), ("a", "headline"), ("a", "caption"), ("an", "offer doc"), ("a", "funnel")]


def build_phrasings(n=200, seed=3):
    rnd = random.Random(seed); out = set()
    while len(out) < n:
        a, nn = rnd.choice(_NOUN)
        out.add(rnd.choice(_GREET) + rnd.choice(_ASK).format(a=a, n=nn))
    return sorted(out)


def test_C03_vague_goals_are_recognised():
    miss = [t for t in VAGUE if not B.vague_goal(t)]
    assert not miss, miss
    wrong = [t for t in NOT_VAGUE if B.vague_goal(t)]
    assert not wrong, wrong


def test_C17_natural_build_asks_are_builds():
    ps = build_phrasings()
    assert len(ps) >= 200
    bad = [t for t in ps if not B.is_build_ask(t)]
    assert not bad, bad[:10]
    for t in ("Hey, can you write me a blog post?", "I would like a sales page for my offer", "sales page please"):
        assert B.goal_question(t) is None, t
    for t in ("more clients", "I want more clients", "run my ads"):
        assert not B.is_build_ask(t), t


def test_C03_question_uses_workspace_currency():
    q = B.goal_question("more clients", symbol="£")
    assert "£20" in q and "$" not in q


def _paid(tenant, since):
    with tenancy.use(tenant):
        return db.q("SELECT COALESCE(SUM(ABS(amount)),0) s FROM credit_ledger WHERE kind NOT IN ('grant','no_charge','adjust') AND ts>?",
                    (since,), one=True)["s"]


def _reply(c, tid):
    for _ in range(150):
        r = c.get(f"/api/mbang/agent/threads/{tid}")
        if r.status_code == 200:
            msgs = r.json().get("messages") or []
            done = [m for m in msgs if m.get("role") == "assistant" and m.get("text")]
            if done and all((m.get("meta") or {}).get("status") != "running" for m in msgs): return done[-1]
        time.sleep(0.1)
    raise AssertionError("no reply")


@pytest.mark.parametrize("drain", [True, False])
def test_C03_chat_vague_goal_one_question_free(app, boss, monkeypatch, drain):
    monkeypatch.setattr(credits, "_STATE_TTL", 0)
    c, ten = owner(app)
    with tenancy.use(ten):
        if drain: credits.grant(-credits.balance()["balance"], why="TEST DELETE ME drain")
        else: credits.grant(500, why="TEST DELETE ME credits")
        before_d = db.q("SELECT COUNT(*) n FROM deliverables", one=True)["n"] if db.q("SELECT name FROM sqlite_master WHERE name='deliverables'") else 0
        B.init(); before_j = db.q("SELECT COUNT(*) n FROM brain_jobs", one=True)["n"]
    t0 = time.time() - 1
    for text in ("more clients", "grow my business", "help me get clients"):
        r = c.post("/api/mbang/agent/threads", json={"text": text})
        assert r.status_code == 200, (text, r.status_code, r.text[:200])
        m = _reply(c, r.json()["id"])
        body = str(m.get("text") or "")
        assert body.count("?") >= 1 and "cost nothing" in body.lower(), body[:300]
    time.sleep(1.0)
    assert _paid(ten, t0) == 0
    with tenancy.use(ten):
        after_d = db.q("SELECT COUNT(*) n FROM deliverables", one=True)["n"] if db.q("SELECT name FROM sqlite_master WHERE name='deliverables'") else 0
        assert after_d == before_d
        assert db.q("SELECT COUNT(*) n FROM brain_jobs", one=True)["n"] == before_j
