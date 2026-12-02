"""B-06c (MASTER_LAUNCH_PROMPT_20261202): every goal's written evaluation criteria are stored and shown to the owner. The
all-agentic run's "evaluation criteria read back" check got an empty list for a qualification goal: after approval the goal was
"waiting" with no approval pending, and GET .../evaluation returned the null evaluation (criteria only while an approval was
pending). It now lists the current plan's written criteria, marked provisional, with a plain reason, until a real evaluation runs."""
import pytest
from operator_ai import tenancy, goal_engine as GE
from tests.exec_fakes import tenant, OWNER
from tests.test_goal_scenarios import adapter, physio, A_GOAL


def _crit(gid):
    ev = GE.evaluation_view(OWNER, gid)["evaluation"]
    return ev, (ev or {}).get("criteria") or []


def test_b06c_written_criteria_are_stored_on_the_plan():
    with tenancy.use(tenant()):
        adapter("physio-A", physio())
        gid = GE.intake(OWNER, A_GOAL)["id"]
        crit = GE.view(OWNER, gid)["plan"]["success_criteria"]
        assert len(crit) >= 2 and all(c["text"] for c in crit)


@pytest.mark.parametrize("state", ["waiting", "executing", "needs_input", "paused"])
def test_b06c_evaluation_lists_the_criteria_when_nothing_is_pending(state):
    with tenancy.use(tenant()):
        adapter("physio-A", physio())
        gid = GE.intake(OWNER, A_GOAL)["id"]; GE.drive(gid)
        GE.approve_plan(OWNER, gid, GE.view(OWNER, gid)["version"])
        GE._set(gid, status=state)          # the harness's state after approve: waiting, nothing pending
        want = [c["text"] for c in GE.view(OWNER, gid)["plan"]["success_criteria"]]
        ev, crit = _crit(gid)
        assert [c["text"] for c in crit] == want and want
        assert ev["provisional"] is True and all(c["met"] is False and c["reason"] for c in crit)
        assert GE.view(OWNER, gid)["evaluation"] is None          # never stored as a real evaluation
