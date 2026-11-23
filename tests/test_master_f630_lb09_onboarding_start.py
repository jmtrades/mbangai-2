"""CLAUDE_MASTER_COMPLETE_f630ce8f LB-09 / AUTOPILOT_TRAINING AP-07, last part: finishing onboarding with a 90-day goal starts the same
Autopilot jobs the chat goal and the Start card start (L-06 / L-31: only ads at launch, and only when Meta is connected).
Skipping onboarding starts nothing. Nothing is sent anywhere."""
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from operator_ai import db, tenancy, member_onboard as MO
from operator_ai import operator_brain as B

GOAL = "book 5 calls this month with a $20/day ad spend cap"


def _fill(c):
    by_step = {}
    for k, _label, step in MO.REQUIRED:
        by_step.setdefault(step, {})[k] = "2400" if k == "price" else (GOAL if k == "goal_90d" else f"Northstar TEST {k}")
    by_step.setdefault("goals", {})["goal_90d"] = GOAL
    for step, data in by_step.items():
        r = c.post("/api/tenant/onboard", json={"step": step, "data": data})
        assert r.status_code == 200, (step, r.text)


def test_finishing_onboarding_with_a_goal_starts_no_blocked_jobs(app, net):
    """L-06 / L-31 correction: this used to assert ads + funnel + outreach blocked jobs (the wrong behaviour, sweep E-01). With no
    Meta account connected, finishing onboarding leaves no job sitting blocked; the Start card says "Connect Meta" instead."""
    c, tid = owner(app)
    _fill(c)
    assert c.post("/api/tenant/onboard", json={"step": "done"}).status_code == 200
    with tenancy.use(tid):
        B.init(); rows = db.q("SELECT id, domain, status FROM brain_jobs")
    assert rows == [], rows
    assert c.post("/api/tenant/onboard", json={"step": "done"}).status_code == 200   # finishing twice still starts nothing
    with tenancy.use(tid):
        assert db.q("SELECT COUNT(*) n FROM brain_jobs", one=True)["n"] == 0


def test_skipping_onboarding_starts_nothing(app, net):
    c, tid = owner(app)
    assert c.post("/api/tenant/onboard", json={"step": "skip"}).status_code == 200
    with tenancy.use(tid):
        B.init(); assert db.q("SELECT COUNT(*) n FROM brain_jobs", one=True)["n"] == 0
