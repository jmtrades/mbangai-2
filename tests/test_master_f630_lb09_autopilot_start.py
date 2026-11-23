"""CLAUDE_MASTER_COMPLETE_f630ce8f LB-09 (F-12 + N10) / AUTOPILOT_TRAINING AP-07, corrected by LAUNCH_TODAY L-06 / L-31 (NEW-10, LB-09):
a goal starts an Autopilot job only for an area the member names to run, only for job types visible at launch (ads; funnel, outreach,
organic and webinar stay hidden until their readers exist), and only when it can run. A goal with no Meta account connected starts
nothing and says what it needs ("Connect Meta"), at 0 credits. This file used to assert ads + outreach + funnel blocked jobs for
"book 5 calls ... ad spend cap", which was the wrong behaviour the 23 Nov sweep reported (E-01)."""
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


def test_a_chat_goal_with_no_meta_starts_no_job_and_says_connect_meta_free():
    with tenancy.use(_tenant(fund=True)):
        bal0 = credits.balance()["balance"]
        r = goals.start(OWNER, GOAL)
        member = OWNER["username"]
        assert not db.q("SELECT 1 FROM brain_jobs WHERE member=?", (member,))          # nothing left sitting blocked (L-31)
        needs = goals.board(r["id"], "autopilot_needs")
        flat = [n for x in (needs or []) for n in (x["value"] if isinstance(x, dict) and "value" in x else x if isinstance(x, list) else [x])]
        assert any((n or {}).get("connect") == "meta" for n in flat), needs
        assert credits.balance()["balance"] == bal0
        got = B.start_goal(member, GOAL)                                                 # the Start card path says the same
        assert got["jobs"] == [] and got["needs"] and got["needs"][0]["connect"] == "meta" and got["needs"][0]["domain"] == "ads"


def test_goal_parsing_takes_only_the_members_own_numbers():
    doms, goal, caps = B.goal_jobs("get 12 booked calls a week, £1,500 per month max on Meta ads")
    assert doms == ["ads"] and goal["calls"] == 12 and goal["period"] == "week" and caps == {"monthly_spend_cap": 1500.0} and goal["currency"] == "GBP"
    assert B.goal_jobs("write me a blog post about my holiday")[0] == []   # a build ask, not a job


def test_the_start_card_route_refuses_an_empty_goal_and_never_leaves_a_blocked_job():
    from tests.test_v2 import client
    c = client("owner"); B.init()
    assert c.post("/api/operator/start", json={"goal": ""}).status_code == 400
    r = c.post("/api/operator/start", json={"goal": "get 3 booked calls a week from Meta ads, $15 per day max", "source": "start_card"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["jobs"] == [] and j["needs"][0]["connect"] == "meta", j
    q = c.post("/api/operator/start", json={"goal": "more clients", "source": "start_card"}).json()
    assert q["jobs"] == [] and q["question"], q
