"""90-day scaling plan: questionnaire when numbers are missing, deterministic maths, one constraint, 12 weeks, editable + tracked, tenant-safe storage."""
from operator_ai import scaling_plan as SP
from tests.test_agent import turn, kinds
from tests.test_parity_v3 import client, _no_ai

def test_maths_and_constraint():
    n = SP.parse("revenue 8k, price 1500, goal 20k, 30 calls a month, 80% show up, 12% close")
    assert n == {"revenue": 8000, "price": 1500, "goal": 20000, "calls": 30, "show": 80, "close": 12}
    p = SP.compute(n)
    assert p["constraint"]["key"] == "close" and p["gap"] == 12000 and len(p["weeks"]) == 12
    assert p["weeks"][0]["target"] == 12 and p["weeks"][7]["target"] == 25 and p["mistake"]

def test_chat_questionnaire_then_plan_then_tracking(monkeypatch):
    _no_ai(monkeypatch); o = client("owner")
    tid, m = turn(o, "Build my 90-day scaling plan")
    assert "card:scaling_form" in kinds(m)
    tid, m = turn(o, "My scaling numbers: revenue £10000, price £3000, goal £25000, 55% show up, close rate 18%. Build my 90-day scaling plan.", tid)
    assert "card:scaling_plan" in kinds(m) and "constraint" in m["text"].lower() and "not promises" in m["text"]
    r = o.put("/api/mbang/agent/scaling-plan/weeks/3", json={"actual": 21, "target": 20}); assert r.status_code == 200
    w = r.json()["plan"]["weeks"][2]; assert w["actual"] == 21 and w["target"] == 20
    assert o.put("/api/mbang/agent/scaling-plan/weeks/13", json={"actual": 1}).status_code == 400
    tid, m = turn(o, "Show my 90-day scaling plan", tid)
    assert "card:scaling_plan" in kinds(m) and "week 1 of 12" in m["text"].lower()
    s = client("student"); assert s.get("/api/mbang/agent/scaling-plan").json()["plan"] is None
