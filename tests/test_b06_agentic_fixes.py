"""system-builder, B-06 (MASTER_LAUNCH_PROMPT_20261202): the 6 failing all-agentic checks, reproduced offline with the harness's own
steps (agentic-all/agentic_all.py engine_job: intake, answer, two run cycles, approve, run, evaluation read-back, controls, replan) on
CONTROLLED TEST ADAPTERS (DEMO fixtures, no real account, no network, nothing sent or spent).

a  ads goal ended "partial": the creative step found no offer (the profile had none and "for my physio assessment (nothing ...)" was not
   read), so no creative, so the launch branch blocked. Now the offer comes from the goal's own business record and the run reaches
   awaiting_approval with a card (plan, then the spend card).
b  qualification: after approve the goal sat in "waiting" although approval cards were open. Open cards now read awaiting_approval.
c  evaluation criteria read back empty: the route nested them under "evaluation" only, and not at all before the evaluate step. Now
   the written criteria are always read back (top level too), provisional with the reason until evaluated.
d  pause/resume returned 409 on an "incomplete" goal. incomplete and partial goals can now be paused and resumed; cancel stays final.
e  replan on an ended goal is refused (decided: an ended goal is never reopened) with a plain sentence; on an active goal it gives v+1.
f  web search tried DuckDuckGo and Bing. browse.search now uses exactly one configured engine: the search API when set (no scraping
   fallback), keyless scraping only while OPERATOR_KEYLESS_SEARCH is not 0, otherwise it says search isn't set up."""
import pytest

from operator_ai import browse, goal_adapters as GA, goal_engine as GE, goal_jobs as GJ, goals, lead_search, tenancy
from tests.exec_fakes import OWNER, tenant
from tests.test_goal_scenarios import adapter, physio

ANS = {"q_client": "Jane Smith (DEMO)", "q_event_start": "2026-12-15 18:00 Europe/London", "q_when": "2026-12-15 18:00 Europe/London"}
DONE = ("completed", "executing", "awaiting_approval", "incomplete", "blocked")   # the harness's accepted end states


@pytest.fixture(autouse=True)
def _clean():
    goals._INFLIGHT.clear(); GJ._CITES.clear()
    yield
    for n in list(GA._REG): GA.unregister(n)
    GJ._CITES.clear()


def _job(text):
    v = GE.intake(OWNER, {"outcome": text, "success_criteria": ["agentic-all test, no send or spend"], "adapter": "physio-A", "limits": {"approval_ttl_h": 240}})
    gid = v["id"]
    for _ in range(6):
        qs = [q for q in (v.get("questions") or []) if isinstance(q, dict) and q.get("id") and not q.get("answered")]
        if v.get("status") != "needs_input" or not qs: break
        q = qs[0]
        o = (q.get("options") or [None])[0]
        v = GE.answer(OWNER, gid, q["id"], (o.get("id") if isinstance(o, dict) else o), None if o else ANS.get(q["id"], "Jane Smith (DEMO)"))
    for _ in range(2):
        GE.drive(gid); v = GE.view(OWNER, gid)
    return gid, v


def _approve_and_run(gid, v):
    v = GE.approve_plan(OWNER, gid, int(v["version"]))
    GE.drive(gid)
    return GE.view(OWNER, gid)


def test_b06a_ads_goal_reaches_awaiting_approval_with_a_card():
    with tenancy.use(tenant()):
        adapter("physio-A", physio())
        gid, v = _job("Launch a £5/day paused ads test for my physio assessment (nothing spends until I approve)")
        st = {s["kind"]: s["status"] for s in v["plan"]["steps"]}
        assert st["ads_make"] == "done" and st["ads_creatives"] == "done", st
        assert v["status"] == "awaiting_approval" and any(n["kind"] == "plan" for n in v["approvals_needed"]), v["status"]
        v = _approve_and_run(gid, v)
        assert v["status"] == "awaiting_approval", (v["status"], {s["kind"]: s["status"] for s in v["plan"]["steps"]})   # the spend card
        assert v["status"] in DONE


def test_b06b_c_qualification_after_approval_awaits_the_open_cards_and_reads_criteria_back():
    with tenancy.use(tenant()):
        adapter("physio-A", physio())
        gid, v = _job("Qualify our inbound assessment enquiries and get qualified people ready to book an initial assessment")
        assert v["status"] == "awaiting_approval"
        v = _approve_and_run(gid, v)
        assert v["status"] == "awaiting_approval" and v["plan"]["state"] == "approved", v["status"]
        ev = GE.evaluation_view(OWNER, gid)
        assert ev["criteria"] and all(c["text"] and c["met"] is False and c["reason"] for c in ev["criteria"])
        assert ev["evaluation"]["criteria"] == ev["criteria"]


def test_b06c_finished_goal_reads_its_real_evaluation_at_the_top_level():
    with tenancy.use(tenant()):
        adapter("physio-A", physio())
        gid, v = _job("Prepare a weekly report of enquiries, bookings and follow-ups for the owner")
        ev = GE.evaluation_view(OWNER, gid)
        assert ev["criteria"] and not ev["evaluation"].get("provisional") and ev["criteria"] == ev["evaluation"]["criteria"]


def test_b06d_incomplete_goal_pauses_resumes_and_cancel_is_final():
    with tenancy.use(tenant()):
        adapter("physio-A", physio())
        gid, v = _job("Run a weekly accountability check-in for current clients, in-app nudges only")
        before = v["status"]
        assert GE.control(OWNER, gid, "pause")["status"] == "paused"
        assert GE.control(OWNER, gid, "resume")["status"] == before
        assert GE.control(OWNER, gid, "cancel")["status"] == "cancelled"
        GE.drive(gid); assert GE.view(OWNER, gid)["status"] == "cancelled"
        with pytest.raises(GE.TransitionError, match="been cancelled"):
            GE.control(OWNER, gid, "pause")


def test_b06e_replan_on_active_goal_gives_a_new_version_and_an_ended_goal_says_why():
    with tenancy.use(tenant()):
        adapter("physio-A", physio())
        gid, v = _job("Qualify our inbound assessment enquiries and get qualified people ready to book an initial assessment")
        v2 = GE.replan(OWNER, gid, "owner asked for a fresh plan")
        assert v2["version"] == v["version"] + 1
        gid2, r = _job("Prepare a weekly report of enquiries, bookings and follow-ups for the owner")
        assert r["status"] == "completed"
        with pytest.raises(GE.TransitionError, match="Start a new goal"):
            GE.replan(OWNER, gid2)


def test_b06f_search_uses_only_the_configured_engine(monkeypatch):
    browse._SCACHE.clear()
    called = []
    for name in ("_ddg_html", "_ddg_lite", "_bing"):
        monkeypatch.setattr(browse, name, lambda q, n, hx, _n=name: called.append(_n) or [])
    monkeypatch.setattr(browse, "enabled", lambda: True)
    monkeypatch.setenv("OPERATOR_SEARCH_PROVIDER", "brave"); monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "TEST_NOT_REAL")
    monkeypatch.setattr(lead_search, "search", lambda q, n: [])
    assert browse.search_provider() == "brave" and browse.search("physio leeds pricing") == [] and not called   # empty API: no scraping
    def boom(q, n): raise RuntimeError("down")
    monkeypatch.setattr(lead_search, "search", boom)
    with pytest.raises(browse.BrowseError):
        browse.search("physio leeds pricing 2")
    assert not called
    monkeypatch.delenv("OPERATOR_SEARCH_PROVIDER"); monkeypatch.setenv("OPERATOR_KEYLESS_SEARCH", "0")
    assert browse.search_provider() == "none"
    with pytest.raises(browse.BrowseError, match="isn't set up"):
        browse.search("physio leeds pricing 3")
    assert not called
    monkeypatch.delenv("OPERATOR_KEYLESS_SEARCH")
    assert browse.search_provider() == "keyless"
