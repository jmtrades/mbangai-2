"""CLAUDE_NEXT_da246b4c F-08: a booked-calls goal ("book 5 calls this month with a $20/day cap") never opens a metered browser session for
its research step, so no browser_minute hold lands on the member's balance. Only an explicit research goal may browse."""
import uuid
import pytest
from operator_ai import goals, tenancy, db, credits

PW = "correct-horse-battery-1"


def _run(kind, goal):
    rid = f"r{uuid.uuid4().hex[:6]}"
    db.x("INSERT INTO goal_runs(id, username, goal, kind, status, used) VALUES(?,?,?,?,?,?)", (rid, "boss", goal, kind, "running", "{}"))
    return {"id": rid, "kind": kind, "goal": goal, "username": "boss", "budget": "{}"}


@pytest.fixture
def ws():
    with db.use(db.DB): db.init()
    t = f"f8{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "F08 Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        credits._wallet(); goals.init(); yield t


def test_booked_calls_goal_research_uses_plain_search_not_a_browser(ws, monkeypatch):
    opened = []
    monkeypatch.setattr(goals, "_web", lambda *a, **k: opened.append(a) or (_ for _ in ()).throw(AssertionError("browser opened")))
    monkeypatch.setattr(goals, "_search", lambda q, n: [{"title": "Coach directory", "url": "https://fixture.example/coaches", "snippet": "online fitness coaches"}])
    assert goals.classify("book 5 calls this month with a $20/day ad spend cap") != "research"
    run = _run("clients", "book 5 calls this month with a $20/day ad spend cap")
    bal0 = credits.balance()["balance"]
    out = goals.tool_research(run, {})
    assert not opened and out["sources"] == 1
    assert credits.balance()["balance"] == bal0                       # no hold, no charge
    assert not [r for r in credits.history(50) if "browser" in (r.get("ref") or "") or r.get("kind") == "hold"]


def test_an_explicit_research_goal_may_still_browse(ws, monkeypatch):
    opened = []
    monkeypatch.setattr(goals, "_web", lambda *a, **k: opened.append(a) or {"sources": [{"url": "https://fixture.example/a", "title": "A"}], "_secs": 1})
    run = _run("research", "research my market")
    goals.tool_research(run, {})
    assert opened
