"""B-06d / B-06e (MASTER_LAUNCH_PROMPT_20261202): goal controls give plain answers, and replan on an active goal gives a new plan
version. The all-agentic run's "pause -> resume -> cancel" check got 409 on pause and resume: its goal had stopped part-way
("partial", see B-06a), and pausing it raised the raw "goal N: partial -> paused is not an allowed transition". A member now gets
one plain sentence saying what to do instead; pause / resume / cancel on an active goal are unchanged (test_goal_scenarios).
Replan on an ended goal stays refused (B-06e decision: an ended goal is final; start a new goal), with a plain message."""
import pytest
from operator_ai import tenancy, goal_engine as GE
from tests.exec_fakes import tenant, OWNER
from tests.test_goal_scenarios import adapter, physio, A_GOAL


def _goal():
    adapter("physio-A", physio())
    gid = GE.intake(OWNER, A_GOAL)["id"]; GE.drive(gid)
    return gid


@pytest.mark.parametrize("stopped", ["partial", "incomplete"])
def test_b06d_pause_on_a_goal_that_stopped_part_way_is_a_plain_answer(stopped):
    with tenancy.use(tenant()):
        gid = _goal()
        GE._set(gid, status=stopped)
        with pytest.raises(GE.TransitionError) as e: GE.control(OWNER, gid, "pause")
        msg = str(e.value)
        assert "->" not in msg and "allowed transition" not in msg and "goal " + str(gid) not in msg, msg
        assert "isn't running" in msg and "Replan" in msg and "Cancel" in msg, msg
        with pytest.raises(GE.TransitionError) as e: GE.control(OWNER, gid, "resume")
        assert str(e.value) == "Only a paused goal can be resumed."
        assert GE.control(OWNER, gid, "cancel")["status"] == "cancelled"          # cancel still ends it


def test_b06e_replan_on_an_active_goal_gives_a_new_plan_version():
    with tenancy.use(tenant()):
        gid = _goal()
        v0 = GE.view(OWNER, gid)["version"]
        v1 = GE.replan(OWNER, gid, "owner asked for a fresh plan")["version"]
        assert int(v1) == int(v0) + 1, (v0, v1)


def test_b06e_replan_on_an_ended_goal_is_refused_in_plain_words():
    with tenancy.use(tenant()):
        gid = _goal()
        GE.control(OWNER, gid, "cancel")
        with pytest.raises(GE.TransitionError) as e: GE.replan(OWNER, gid)
        assert str(e.value) == "This goal has ended. Start a new goal to try again." and "->" not in str(e.value)
