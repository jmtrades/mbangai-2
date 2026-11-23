"""CLAUDE_MASTER_COMPLETE_f630ce8f LB-09 (F-12 + N10) / AUTOPILOT_TRAINING AP-07: a chat goal "book 5 calls this month with a $20/day ad spend
cap" starts Autopilot jobs for its measurable parts (ads, outreach, follow-up). With no accounts connected each job is ONE honest Blocked
step with its Connect target and 0 credits, and the caps are shown. Starting the same goal again links, never duplicates.
The Start card (Autopilot.tsx) and onboarding (test_master_f630_lb09_onboarding_start) use the same start_from_goal."""
import pytest
from operator_ai import tenancy, db, goals, credits, lead_search
from operator_ai import operator_brain as B
from tests.exec_fakes import tenant as _tenant, OWNER

GOAL = "book 5 calls this month with a $20/day ad spend cap"


@pytest.fixture(autouse=True)
def _mocks(monkeypatch):
    monkeypatch.setattr(goals, "_web", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no browser")))
    monkeypatch.setattr(goals, "_search", lambda q, n=5: [])
    monkeypatch.setattr(lead_search, "connected", lambda: False)
    goals._INFLIGHT.clear()


def test_a_chat_goal_lists_ads_outreach_and_follow_up_jobs_blocked_at_zero_credits_with_caps():
    with tenancy.use(_tenant(fund=True)):
        bal0 = credits.balance()["balance"]
        r = goals.start(OWNER, GOAL)
        member = OWNER["username"]
        jobs = [B._view(B.job(x["id"])) for x in db.q("SELECT id FROM brain_jobs WHERE member=?", (member,))]
        assert sorted(j["domain"] for j in jobs) == ["ads", "funnel", "outreach"], jobs
        for j in jobs:
            assert j["status"] == "blocked" and j["blocked"]["charged"] == 0, j
            if j["domain"] == "ads": assert j["blocked"]["connect"] == "meta" and not j["blocked"].get("not_built"), j   # NEW-09: startable
            else: assert j["blocked"].get("not_built") is True and not j["blocked"].get("connect"), j                     # NEW-09: says so, no dead end
            assert j["timeline"] and "Nothing was charged" in j["timeline"][0]["text"], j
            assert j["goal"]["calls"] == 5 and j["goal"]["period"] == "month", j
        ads = [j for j in jobs if j["domain"] == "ads"][0]
        assert ads["caps"]["daily_budget_cap"] == 20.0 and ads["goal"]["currency"] == "USD", ads
        assert credits.balance()["balance"] == bal0
        B.start_from_goal(member, GOAL, goal_id=r["id"])                       # the same goal again: linked, not duplicated
        assert db.q("SELECT COUNT(*) n FROM brain_jobs WHERE member=?", (member,), one=True)["n"] == 3


def test_goal_parsing_takes_only_the_members_own_numbers():
    doms, goal, caps = B.goal_jobs("get 12 booked calls a week, £1,500 per month max on Meta ads")
    assert "ads" in doms and goal["calls"] == 12 and goal["period"] == "week" and caps == {"monthly_spend_cap": 1500.0} and goal["currency"] == "GBP"
    assert B.goal_jobs("write me a blog post about my holiday")[0] == ["organic"]


def test_the_start_card_route_starts_the_jobs_and_refuses_an_empty_goal():
    from tests.test_v2 import client
    c = client("owner"); B.init()
    assert c.post("/api/operator/start", json={"goal": ""}).status_code == 400
    r = c.post("/api/operator/start", json={"goal": "get 3 booked calls a week from Meta ads, $15 per day max", "source": "start_card"})
    assert r.status_code == 200, r.text
    jobs = r.json()["jobs"]
    assert {j["domain"] for j in jobs} >= {"ads", "outreach"} and all(j["status"] == "blocked" and j["blocked"]["charged"] == 0 for j in jobs), jobs
    assert [j for j in jobs if j["domain"] == "ads"][0]["caps"]["daily_budget_cap"] == 15.0
