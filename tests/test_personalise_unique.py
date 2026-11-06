"""Different member profiles must produce distinct agent context and distinct 90-day plans.
Regression for 'the plan boxes look the same for every business'."""
from operator_ai import mbang, scaling_plan as SP, workers


def test_context_differs_for_two_profiles(monkeypatch):
    monkeypatch.setattr(workers, "get_profile", lambda s: {
        "data": {
            "alice": {"business_name": "Northside Fitness", "niche": "busy dads at home", "offer": "12-week coaching", "price": 3000, "tone": "direct and blunt"},
            "bob": {"business_name": "River Dental Growth", "niche": "private dental clinics", "offer": "90-day patient pipeline", "price": 8500, "tone": "warm and precise"},
        }.get(s, {})
    })
    ca, cb = mbang._context("alice"), mbang._context("bob")
    assert ca != cb
    assert "Northside" in ca and "busy dads" in ca
    assert "River" in cb and ("dental" in cb.lower() or "patient" in cb)


def test_scaling_plans_diverge_by_numbers():
    pa = SP.compute({"revenue": 8000, "price": 2000, "goal": 20000, "calls": 40, "show": 55, "close": 15})
    pb = SP.compute({"revenue": 45000, "price": 8000, "goal": 90000, "calls": 25, "show": 80, "close": 30})
    assert pa["constraint"]["key"] != pb["constraint"]["key"]
    assert pa["gap"] != pb["gap"]
    assert [w["target"] for w in pa["weeks"]] != [w["target"] for w in pb["weeks"]]
    assert pa["mistake"] != pb["mistake"]


def test_scaling_plan_uses_profile_price():
    nums = SP.parse("I made £6k last month and want to hit £15k", prof={"price": "2500"})
    assert nums.get("price") == 2500 and nums.get("revenue") == 6000 and nums.get("goal") == 15000
    assert SP.compute(nums)["funnel"]["price"] == 2500
