"""B-06b (MASTER_LAUNCH_PROMPT_20261202): "two run cycles + approve + run" on a qualification goal: after approval the goal stayed
"waiting" and seemed never to run. Reproduced (2 Dec 2026): after the plan and its external-change card are approved, the goal is
waiting on THE OWNER's own review and switch-on of the drafted qualification flow in Flows (by design the agent never switches a flow
on), but approvals_needed was empty, so nothing told the owner (or the harness) what to do. The wait is now listed as an owner
action with the flow id, and once the owner switches the flow on the goal runs on (then waits for real enquiries)."""
from pathlib import Path
from operator_ai import tenancy, db, goal_engine as GE
from tests.exec_fakes import tenant, OWNER
from tests.test_goal_scenarios import adapter, physio, A_GOAL, _publish_and_switch_on


def _steps(gid):
    return {s["id"]: s["status"] for s in GE.view(OWNER, gid)["plan"]["steps"]}


def test_b06b_the_owner_is_told_to_switch_the_flow_on_and_the_goal_then_runs():
    with tenancy.use(tenant()):
        adapter("physio-A", physio())
        gid = GE.intake(OWNER, A_GOAL)["id"]
        GE.drive(gid); GE.drive(gid)                                             # two run cycles
        assert GE.view(OWNER, gid)["status"] == "awaiting_approval"
        GE.approve_plan(OWNER, gid, GE.view(OWNER, gid)["version"]); GE.drive(gid)
        for n in GE.view(OWNER, gid)["approvals_needed"]:
            if n["kind"] == "item": db.decide(n["queue_id"], "approved", by="boss")
        GE.drive(gid)
        v = GE.view(OWNER, gid)
        acts = [n for n in v["approvals_needed"] if n["kind"] == "owner_action"]
        assert len(acts) == 1 and acts[0]["where"] == "Flows" and acts[0]["flow_id"], v["approvals_needed"]
        assert "switch" in acts[0]["subject"].lower() and "flow" in acts[0]["subject"].lower()
        waiting_before = [k for k, s in _steps(gid).items() if s == "waiting_approval"]
        _publish_and_switch_on(acts[0]["flow_id"])                              # the owner's own action in Flows
        assert not [n for n in GE.view(OWNER, gid)["approvals_needed"] if n["kind"] == "owner_action"]   # shown at once
        from tests.test_goal_scenarios import run_id                             # the step re-checks on its timer (as test_goal_scenarios)
        db.x("UPDATE goal_steps SET not_before=0 WHERE run_id=? AND status='waiting_approval'", (run_id(gid),))
        GE.drive(gid)
        v = GE.view(OWNER, gid)
        assert not [n for n in v["approvals_needed"] if n["kind"] == "owner_action"]
        after = _steps(gid)
        assert len([k for k in waiting_before if after[k] == "done"]) >= 1, (waiting_before, after)   # the go-live step ran


def test_b06b_goals_page_shows_the_owner_action():
    src = (Path(__file__).resolve().parents[1] / "web" / "src" / "views" / "GoalRuns.tsx").read_text(encoding="utf-8")
    assert 'n.kind === "owner_action"' in src and "n.where" in src
