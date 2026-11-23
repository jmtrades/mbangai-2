"""RESUME_f630ce8f 1d / LB-04 (F-26):
- generic wrong-tool refund: a turn that only ran a non-building tool (schedule, review, answer...) but produced a builder deliverable
  is not charged, writes a 0-credit "No charge" row and raises an ops alert; a weekly report from the schedule tool is NOT flagged;
- NEW candidate found here: "Review my Facebook ad: <pasted copy>" went to the scheduler ("every evening" inside the ad) and then to
  the ad-account read; pasted copy after "review ...:" is content, not a cadence or an account request."""
import uuid
import pytest
from operator_ai import tenancy, db, credits, usage, agent, threads, agent_schedules, ops_alerts
from operator_ai.areas import ads_fix

PW = "correct-horse-battery-1"
USER = {"username": "boss", "role": "owner"}
AD = ("Review my Facebook ad: Tired of spending every evening on admin instead of coaching? Our 12-week system helps busy fitness "
      "coaches fill their calendar with ideal clients without cold DMs. Book a free strategy call today, every week counts.")


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"lb04{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "LB04 Wrong Tool Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        credits.set_plan("growth"); credits._wallet(); threads.init()
        yield t


def _rows(): return credits.history(500, member=False)


def _fake(tool, skill):
    def run_turn(tid, mid, user, text):
        turn = agent.live(mid) or agent.Turn(tid, mid, user)
        turn.step("s1", label="x", tool=tool, status="running")
        usage.record_llm({"total_tokens": 5000})
        turn.deliverables.append({"id": 1, "skill": skill, "skill_title": skill.title(), "title": "x"})
        turn.user_text = text; turn.finish("done"); return turn
    return run_turn


def test_wrong_tool_turn_is_not_charged_and_alerts(ws, monkeypatch):
    alerts = []
    monkeypatch.setattr(ops_alerts, "alert", lambda k, t, now=None: alerts.append((k, t)) or {"sent": [], "skipped": None})
    monkeypatch.setattr(agent, "run_turn", _fake("schedule", "webinar"))
    before = credits.balance()["balance"]; n0 = len(_rows())
    agent._run_gated(7, 9101, USER, "Set a weekly report")
    new = _rows()[: len(_rows()) - n0]
    assert credits.balance()["balance"] == before, new                      # nothing taken
    assert any(float(r["amount"]) == 0 and "No charge" in r["detail"] and "by mistake" in r["detail"] for r in new), new
    assert alerts and alerts[0][0].startswith("wrong_tool:") and "schedule" in alerts[0][1]


def test_right_tool_is_charged_normally(ws, monkeypatch):
    monkeypatch.setattr(ops_alerts, "alert", lambda *a, **k: pytest.fail("no alert expected"))
    monkeypatch.setattr(agent, "run_turn", _fake("schedule", "report"))      # the weekly report IS what the schedule makes
    before = credits.balance()["balance"]; n0 = len(_rows())
    agent._run_gated(7, 9102, USER, "Send me a weekly report")
    new = _rows()[: len(_rows()) - n0]
    assert not any("by mistake" in r["detail"] for r in new), new
    # CORRECTIONS_d108d5db item 5: the right tool IS charged: the balance went down and a non-zero ledger row exists
    assert credits.balance()["balance"] < before, (before, credits.balance(), new)
    assert any(abs(float(r["amount"] or 0)) > 0 for r in new), new


def test_pasted_review_is_not_a_schedule_or_an_account_read():
    assert agent_schedules.parse(AD) is None
    assert ads_fix.route(AD, 1, USER) is None
    assert agent_schedules.parse("Send me a weekly report every Monday at 8am")          # real schedules still parse
    assert ads_fix.route("analyse my facebook ads", 1, USER)                            # real account asks still route
