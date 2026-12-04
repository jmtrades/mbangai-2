import pytest
from operator_ai import agent, agent_meta, goal_engine

U = {"role": "owner", "username": "x"}

def _tool(plan):
    if not plan: return None
    p = plan[0] if isinstance(plan, tuple) else plan
    calls = p.get("calls") or []
    return calls[0].get("tool") if calls else p.get("action")

@pytest.mark.parametrize("t", ["Rate this hook for coaching: 'Stop wasting money on ads that don't convert'",
                               "Critique my funnel: headline 'Stop wasting money on ads that don't convert', then a form, then a thank-you page. Niche gym."])
def test_quoted_copy_review_is_not_ad_pause(t):
    assert _tool(agent_meta.fast(t, None, U)) != "meta_pause"

@pytest.mark.parametrize("t", ["pause my losing ads", "stop all campaigns", "pause the worst ad sets"])
def test_real_pause_still_routes(t):
    assert _tool(agent_meta.fast(t, None, U)) == "meta_pause"

def test_vsl_opening_review_is_not_goal_engine():
    assert goal_engine.route_chat("Here's my VSL opening: 'Get 30 booked calls in 30 days or you don't pay'. Score it and rewrite it.", None, U) is None
    assert goal_engine.route_chat("get me 30 booked calls a month by December", None, U) is not None

@pytest.mark.parametrize("t,tool", [("Browse https://www.python.org and find the latest Python release.", "browse"),
                                    ("Find 5 public examples of good roofing landing pages and summarise what they do well.", "research"),
                                    ("wat shud i charge for dentist", "coach"), ("idk where to start", "coach")])
def test_rules_planner_routes_web_and_vague(t, tool):
    assert _tool(agent.plan_rules(t, None, True)) == tool
