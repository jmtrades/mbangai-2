"""CLAUDE_MASTER_COMPLETE_f630ce8f LB-07 (F-08 / P2-15): a whole goal-setup run of "book 5 calls this month with a $20/day ad spend cap",
with lead search NOT connected and search stubbed: no metered browser is ever opened (no browser_minute hold), the prospect step is ONE
honest BLOCKED step (reason + Connect + 0 credits), and nothing is taken from the member's balance for it."""
import json
import pytest
from operator_ai import tenancy, db, goals, credits, lead_search
from tests.exec_fakes import tenant as _tenant, OWNER

GOAL = "book 5 calls this month with a $20/day ad spend cap"


def test_whole_goal_setup_without_lead_search_is_one_blocked_step_and_no_browser(monkeypatch):
    opened = []
    monkeypatch.setattr(goals, "_web", lambda name, *a, **k: opened.append(name) or (_ for _ in ()).throw(AssertionError(f"browser opened: {name}")))
    monkeypatch.setattr(goals, "_search", lambda q, n: [{"title": "Coach directory", "url": "https://fixture.example/coaches", "snippet": "online fitness coaches"}])
    monkeypatch.setattr(lead_search, "connected", lambda: False)
    with tenancy.use(_tenant(fund=True)):
        bal0 = credits.balance()["balance"]
        holds0 = db.q("SELECT COUNT(*) n FROM credit_holds", one=True)["n"]
        r = goals.drive(goals.start(OWNER, GOAL)["id"])
        assert not opened, opened
        pros = [s for s in r["steps"] if s["tool"] == "prospects"]
        assert len(pros) == 1 and pros[0]["status"] == "blocked", pros
        out = pros[0]["output"] if isinstance(pros[0]["output"], dict) else json.loads(pros[0]["output"] or "{}")
        assert out["credits"] == 0 and out["reason"] == lead_search.NOT_CONNECTED and "Connections" in out["connect"], out
        assert not db.q("SELECT 1 FROM credit_holds WHERE kind LIKE 'browser%'")          # no browser_minute hold, ever
        assert db.q("SELECT COUNT(*) n FROM credit_holds", one=True)["n"] == holds0      # and no other hold for the goal setup
        assert not db.q("SELECT 1 FROM leads WHERE source LIKE ?", (f"goal {r['id']}%",))  # nothing scraped, nothing inserted
        assert credits.balance()["balance"] == bal0                                       # 0 credits for the blocked step
        assert r["status"] != "done"                                                     # an honest partial, never "done"
