"""B-06a (MASTER_LAUNCH_PROMPT_20261202): an ads goal's run cycle ended "partial" with nothing to act on. Reproduced (2 Dec 2026): with
no finished ad creative the creatives step stops (correctly: nothing is built, proposed or spent), but the goal page listed no action.
It now lists the named next step ("Make me ads" in chat, then a fresh plan). With creatives the cycle already reaches "waiting" with
the spend card (test_goal_jobs). The spend gate is unchanged: nothing is launched or queued."""
import pytest
from operator_ai import tenancy, db, goal_engine as GE
from tests.exec_fakes import tenant, OWNER
from tests.test_goal_scenarios import adapter, physio
from tests.test_goal_jobs import meta_practice, JOBS, _clean   # noqa: F401  (fixtures)


def test_b06a_an_ads_goal_with_no_creative_lists_the_step_that_unblocks_it(meta_practice, monkeypatch):
    from operator_ai import agent_meta as AM
    monkeypatch.setattr(AM, "creative_inputs", lambda tid, user, job_ids=None, limit=4: [])
    with tenancy.use(tenant()):
        adapter("physio-J", physio())
        gid = GE.intake(OWNER, {"outcome": JOBS["ads_launch"][0], "adapter": "physio-J"})["id"]
        GE.drive(gid); GE.drive(gid)                                             # two run cycles: the creatives step stops, the run ends
        v = GE.view(OWNER, gid)
        assert v["status"] in ("partial", "incomplete")
        assert not [n for n in v["approvals_needed"] if n["kind"] == "plan"], v["approvals_needed"]   # never ask to approve a finished plan
        acts = [n for n in v["approvals_needed"] if n["kind"] == "owner_action"]
        assert len(acts) == 1 and acts[0]["offer"] == "make_ads" and "Make me ads" in acts[0]["subject"] and acts[0]["where"] == "Chat", v["approvals_needed"]
        with pytest.raises(GE.TransitionError) as e:                              # the harness's "approve": a plain answer, not a version error
            GE.approve_plan(OWNER, gid, v["plan"]["version"])
        assert "Replan" in str(e.value) and "Only the current plan version" not in str(e.value)
        assert meta_practice["fake"].requests == []                               # nothing touched the ad account
        assert not db.q("SELECT name FROM sqlite_master WHERE name='meta_actions'") or db.q("SELECT COUNT(*) n FROM meta_actions", one=True)["n"] == 0
