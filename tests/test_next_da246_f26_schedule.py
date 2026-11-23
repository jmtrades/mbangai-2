"""CLAUDE_NEXT_da246b4c F-26 (behaviour, offline, model off): "Set a weekly report" in chat creates the built-in weekly_report schedule
named "Weekly report, Mondays 8am", builds no webinar and charges nothing; Run now returns a deliverable (or a skipped reason) and writes
a notification within 10 s."""
import time
from operator_ai import agent, agent_schedules, db, credits, notifications
from tests.test_agent import turn as chat_turn
from tests.test_parity_v3 import client

A = "/api/mbang/agent"


def _debits():
    try: return [r for r in credits.history(200) if float(r["amount"]) < 0]
    except Exception: return []


def test_set_a_weekly_report_creates_the_weekly_report_schedule_not_a_webinar(monkeypatch):
    o = client("owner")
    monkeypatch.setattr(agent.llm, "available", lambda: False); monkeypatch.setattr(agent.llm, "_proxied", lambda: False)
    built = []
    monkeypatch.setitem(agent.TOOLS, "build", lambda turn, sid, c, user: built.append(c) or {"tool": "build", "skill": c.get("skill")})
    before = len(_debits())
    _tid, m = chat_turn(o, "Set a weekly report")
    xs = o.get(f"{A}/schedules").json()
    xs = xs.get("items", xs) if isinstance(xs, dict) else xs
    wr = [s for s in xs if s.get("kind") == "weekly_report"]
    assert wr, (xs, m["text"])
    assert "Weekly report" in wr[-1]["title"] and wr[-1]["title"] != "Set a"
    assert not built, built                                   # never the webinar (or any) builder
    assert len(_debits()) == before                           # 0 credits

    def _bell(): return {x.get("id") or (x.get("title"), x.get("at")) for x in o.get(f"{A}/notifications").json().get("items", [])}
    n_before = _bell()
    t0 = time.time()
    r = o.post(f"{A}/schedules/{wr[-1]['id']}/run")
    assert r.status_code == 200, r.text
    assert time.time() - t0 < 10
    j = r.json()
    # RESUME_f630ce8f 1d: a weekly_report deliverable, or an explicit skipped reason, AND a notification row (a bare "reason" key is not enough)
    assert j.get("kind") == "weekly_report", j
    if j.get("deliverable_id"):
        from operator_ai import mbang
        d = mbang.deliverable(j["deliverable_id"]); assert d["skill"] in ("report", "weekly_report") and "report" in d["title"].lower(), (j, d["skill"], d["title"])
    else:
        assert j.get("status") == "skipped" and str(j.get("skipped") or j.get("reason") or "").strip(), j
    assert _bell() - n_before, "no notification row for the run"


def test_parse_never_names_a_schedule_from_a_fragment():
    for t in ("Set a weekly report", "send me a weekly report every monday", "schedule my weekly report"):
        p = agent_schedules.parse(t)
        assert p and p["kind"] == "weekly_report" and p["title"].startswith("Weekly report, "), (t, p)
    assert agent_schedules.parse("Set a") is None
    assert agent_schedules.parse("send me my numbers summary every monday")["kind"] == "numbers"
