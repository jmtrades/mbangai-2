"""CLAUDE_MASTER_COMPLETE_f630ce8f LB-07 part 2 (F-08) / CLAUDE_WIRING_TEST_ACCOUNTS 2.5: Reserved is not spent.

* A hold (any action, here a browser run) is shown as `reserved` and does NOT lower the member-visible `balance`, `allowance_left` or
  `topup_left` until the work is charged (settle: only the actual amount) or the hold is released (nothing). `available` is what a new
  action can still take, and the internal gates read that.
* A research goal shows its estimate before it charges (goals.estimate, on every run payload) and its browser hold is never bigger than
  that estimate. Part 1 (no browser for a non-research goal, the blocked prospect step) stays in test_master_f630_lb07_goal_setup.py.
DEMO client workspaces; no network, no browser, no provider calls."""
import uuid
import pytest
from operator_ai import tenancy, db, credits, price_book, browser_meter as BM, goals

PW = "correct-horse-battery-1"


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"lb7r{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Reserved Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet()
        yield t


def test_a_hold_is_reserved_not_deducted_until_it_is_charged(ws):
    b0 = credits.balance()
    h = credits.reserve_action("browser_minute", 5, job_id="lb7-hold")          # 5 x 70 = 350 held
    b1 = credits.balance()
    assert b1["reserved"] == 350 and b1["reserved_note"]
    assert b1["balance"] == b0["balance"] and b1["allowance_left"] == b0["allowance_left"] and b1["topup_left"] == b0["topup_left"], (b0, b1)
    assert b1["available"] == b0["available"] - 350                               # a new action can't take the reserved credits
    assert credits.settle(h, 2) == 140                                           # the work ran 2 minutes: only that is charged
    b2 = credits.balance()
    assert b2["reserved"] == 0 and b2["balance"] == b0["balance"] - 140 and b2["available"] == b0["available"] - 140


def test_a_released_hold_never_shows_as_spent(ws):
    b0 = credits.balance()
    h = credits.reserve_action("browser_minute", 6, job_id="lb7-release")
    assert credits.balance()["balance"] == b0["balance"]
    credits.release(h, "didn't run")
    b2 = credits.balance()
    assert b2["balance"] == b0["balance"] and b2["reserved"] == 0 and b2["available"] == b0["available"]


def test_gates_use_what_is_available_not_the_shown_balance(ws):
    from operator_ai import cost_confirm
    b0 = credits.balance()
    credits.reserve_action("browser_minute", 10, job_id="lb7-gate")              # 700 reserved
    assert BM._affordable_minutes(70.0) == int(b0["available"] - 700) // 70
    try: cost_confirm.require("browser_minute", 20, upto=True, what="test")
    except cost_confirm.ConfirmCost as e: assert abs(e.balance - (b0["available"] - 700)) < 1e-6, e.balance


def _research_run(ws_user="boss"):
    return goals.start({"username": ws_user, "role": "owner"}, "research what online fitness coaches charge for 12-week programmes", test=True)


def test_every_goal_shows_an_estimate_and_only_a_research_goal_costs_credits(ws):
    r = goals.start({"username": "boss", "role": "owner"}, "book 5 calls this month with a $20/day ad spend cap", test=True)
    assert r["estimate"]["credits"] == 0 and "No credits" in r["estimate"]["text"]
    rr = _research_run()
    assert rr["kind"] == "research", rr["kind"]
    mins = -(-rr["budget"]["browser_secs"] // 60)
    assert rr["estimate"] == {**rr["estimate"], "credits": credits.cost("browser_minute", mins), "browser_minutes": mins}
    assert f"Up to {credits.cost('browser_minute', mins):,.0f} credits" in rr["estimate"]["text"]


def test_a_research_goal_hold_is_never_more_than_the_estimate_and_the_balance_does_not_drop_by_it(ws, monkeypatch):
    rr = _research_run(); est = rr["estimate"]["credits"]
    b0 = credits.balance(); seen = {}

    def fake_web(name, user, **a):   # what web_tools.call("research") does: a metered browser session, here without Chrome
        with BM.BrowserRun(job_id="lb7-research") as run:
            row = db.q("SELECT amount FROM credit_holds WHERE id=?", (run.hold,), one=True)
            seen["hold"] = row["amount"]; seen["during"] = credits.balance()
        return {"sources": [{"title": "Price list", "url": "https://fixture.example/prices", "snippet": "12 weeks, £600"}], "_secs": 30}
    monkeypatch.setattr(goals, "_web", fake_web)
    out = goals.tool_research(goals.get(rr["id"]), None)
    assert out["sources"] == 1
    assert 0 < seen["hold"] <= est, (seen["hold"], est)                            # the hold is at most the estimate the member saw
    assert seen["during"]["balance"] == b0["balance"] and seen["during"]["reserved"] == seen["hold"]   # reserved, not spent
    b2 = credits.balance()
    assert b2["reserved"] == 0 and b0["balance"] - b2["balance"] == credits.cost("browser_minute", 1) <= est   # one started minute charged


def test_build_estimates_use_spendable_credits_and_preserve_zero(ws):
    from operator_ai.api_credits import _build_needs
    total = price_book.action_credits("webinar_build")
    assert _build_needs({"balance": total}) == {}
    held = _build_needs({"balance": total, "reserved": total, "available": 0})
    assert set(held) == {"funnel_build", "webinar_build"}
    assert all("you have 0" in message for message in held.values())
    assert _build_needs({"available": 0, "unlimited": True}) == {}
