"""S11 [MEDIUM] (sandbox wiring run, 1 Dec 2026): no 60 s delay after approving a goal's card.

At 596beae5, approving the goal-external-change card and running the goal straight away did nothing: _item_approval had parked the
step with not_before = now + 60, the queue decide never woke it, and the fields were only created about a minute later, while the
reply already said "Approved. The goal carries out exactly this change"."""
import time
from operator_ai import db, tenancy, goals, goal_engine as GE, goal_adapters as GA
from tests.exec_fakes import tenant, OWNER


def _steps(v): return {s["id"]: s["status"] for s in v["plan"]["steps"]}


def test_goal_card_approval_runs_immediately():
    from tests.test_goal_scenarios import physio, A_GOAL
    goals._INFLIGHT.clear()
    with tenancy.use(tenant()):
        a = GA.ControlledAdapter("physio-S11", physio()); GA.register("physio-S11", a)
        try:
            v = GE.intake(OWNER, {**A_GOAL, "adapter": "physio-S11"}); gid = v["id"]
            for q in v.get("questions") or []: v = GE.answer(OWNER, gid, q["id"], "offer_record")
            GE.drive(gid); GE.approve_plan(OWNER, gid, GE.view(OWNER, gid)["version"])
            v = GE.view(OWNER, GE.drive(gid)["id"])                       # the plan is approved; the CRM change now waits on ITS card
            card = db.q("SELECT * FROM queue WHERE kind='goal-external-change' AND status='pending'", one=True)
            assert card and _steps(v)["crm_fields"] == "waiting_approval" and a.writes == []
            parked = db.q("SELECT not_before FROM goal_steps WHERE id=?", (__import__("json").loads(card["meta"])["step_id"],), one=True)["not_before"]
            assert parked > time.time() + 30                               # the step asked to be looked at again in about a minute
            db.decide(card["id"], "approved", by="boss")                   # the owner taps Approve ...
            v = GE.view(OWNER, GE.drive(gid)["id"])                        # ... and ONE run straight after applies the change (no clock moved)
            assert len(a.writes) == 1 and _steps(v)["crm_fields"] == "done", (a.writes, _steps(v))
        finally: GA.unregister("physio-S11")


def test_only_decision_polls_are_woken_and_the_reply_says_running_now():
    from operator_ai import app as APP
    with tenancy.use(tenant()):
        goals.init() if hasattr(goals, "init") else None
        rid = "run-s11"; now = time.time()
        try: db.x("INSERT INTO goal_steps(id, run_id, idx, label, tool, status, not_before) VALUES(?,?,?,?,?,?,?)", ("s11-poll", rid, 0, "poll", "ge_x", "waiting_approval", now + 60))
        except Exception:
            import pytest; pytest.skip("goal_steps has a different shape in this build")
        db.x("INSERT INTO goal_steps(id, run_id, idx, label, tool, status, not_before) VALUES(?,?,?,?,?,?,?)", ("s11-long", rid, 1, "reply window", "ge_y", "waiting_approval", now + 5 * 86400))
        assert goals.wake_after_decision() == 1
        nb = {r["id"]: r["not_before"] for r in db.q("SELECT id, not_before FROM goal_steps WHERE run_id=?", (rid,))}
        assert nb["s11-poll"] == 0 and nb["s11-long"] > now + 4 * 86400    # a real schedule is left alone
        r = APP._run_delivery({"id": 1, "kind": "goal-external-change", "agent": "goal:1", "channel": "crm", "recipient": "account", "subject": "s", "body": "b", "meta": {}, "status": "approved"}, "boss")
        assert r["delivery"].startswith("Approved. Running now")
