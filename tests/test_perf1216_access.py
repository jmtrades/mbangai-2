"""Perfection round (16 Dec 2026), section 6 security pass: one member must not reach another member's data by changing an id.

Found by reading every route that takes an id, each confirmed in the code, each fixed in this change:
  1. the ad-render store is one file for the whole box; on the owner workspace a student, setter or closer could list and open the
     renders (brief, script, file) that member workspaces made. Now only the owner and coaches see those.
  2. a running reply was looked up by message id alone. Message ids count up, so from a thread of their own a member could follow
     another member's running reply. Now the turn must be running in the thread the caller was checked against.
  3. the same for Stop: a member could stop another member's running turn.
  4. POST /api/workers/{id}/run took "subject" from any role, so a student could run a worker on another member's profile and
     write into their memory. Now only the owner and coaches act for another member, as on /api/profile.
  5. POST /api/calls/review took "rep" from any role, so a review could be filed under another rep's name. Same rule now.
CONTROLLED: TestClient, no network, no AI. All data is fictional and marked DEMO."""
import json

import pytest

from operator_ai import agent, creative_jobs
from tests.test_parity_v3 import client

A = "/api/mbang/agent"


# ------------------------------------------------------------------ 1. ad renders made in member workspaces
@pytest.fixture()
def jobs(tmp_path, monkeypatch):
    f = tmp_path / "live_jobs.json"
    monkeypatch.setattr(creative_jobs, "JOBS", f)
    d = {"ad-1000000000001": {"id": "ad-1000000000001", "kind": "image", "status": "done", "brief": "DEMO owner workspace brief", "created": 2.0,
                             "file": "ad-1000000000001.png", "tenant": None},
         "ad-1000000000002": {"id": "ad-1000000000002", "kind": "image", "status": "done", "brief": "DEMO member workspace brief", "created": 3.0,
                             "file": "ad-1000000000002.png", "tenant": "tdemo1", "script": "DEMO member script"}}
    f.write_text(json.dumps(d), encoding="utf-8")
    monkeypatch.setattr(creative_jobs, "_VIEW", {"k": None, "d": {}})
    return d


@pytest.mark.parametrize("role", ["student", "setter", "closer"])
def test_other_roles_on_the_owner_workspace_do_not_see_member_workspace_renders(jobs, role):
    c = client(role)
    r = c.get("/api/mbang/creatives/live")
    if r.status_code == 403: pytest.skip(f"{role} has no access to this page at all")
    assert r.status_code == 200
    ids = [j["id"] for j in r.json()["jobs"]]
    assert ids == ["ad-1000000000001"] and "DEMO member" not in r.text
    assert c.get("/api/mbang/creatives/jobs/ad-1000000000002").status_code == 404
    assert c.get("/api/mbang/creatives/ad-1000000000002.png").status_code == 404
    assert c.get("/api/mbang/creatives/jobs/ad-1000000000001").status_code == 200      # this workspace's own job is still theirs to see


@pytest.mark.parametrize("role", ["owner", "coach"])
def test_the_owner_and_coaches_still_see_every_render(jobs, role):
    c = client(role)
    r = c.get("/api/mbang/creatives/live")
    assert r.status_code == 200 and [j["id"] for j in r.json()["jobs"]] == ["ad-1000000000002", "ad-1000000000001"]
    assert c.get("/api/mbang/creatives/jobs/ad-1000000000002").json()["brief"] == "DEMO member workspace brief"


def test_made_in_a_member_workspace_reads_the_job_behind_a_file_name(jobs):
    assert creative_jobs.made_in_a_member_workspace("ad-1000000000002") is True
    assert creative_jobs.made_in_a_member_workspace("ad-1000000000002.png") is True
    assert creative_jobs.made_in_a_member_workspace("ad-1000000000001.png") is False
    assert creative_jobs.made_in_a_member_workspace("ad-9999999999999") is False and creative_jobs.made_in_a_member_workspace("../x") is False
    assert [j["id"] for j in creative_jobs.recent(8, own_workspace_only=True)] == ["ad-1000000000001"]
    assert len(creative_jobs.recent(8)) == 2


# ------------------------------------------------------------------ 2 + 3. a running turn belongs to its thread
_N = iter(range(1, 1000))
def _thread(c):
    r = c.post(f"{A}/threads", json={"text": f"DEMO question {next(_N)}: what should I fix first?"})   # the same text twice is refused as a repeat
    assert r.status_code == 200, r.text
    return r.json()["id"], r.json()["message_id"]


def _running_turn(tid, mid):
    """A turn left running on the bus, as a slow reply would be."""
    t = agent.Turn(tid, mid, {"username": "demo-victim", "role": "student"})
    with agent._BL: agent._BUS[agent._bk(mid)] = t
    return t


def test_live_in_only_returns_a_turn_running_in_that_thread():
    t = _running_turn(900001, 800001)
    try:
        assert agent.live_in(900001, 800001) is t
        assert agent.live_in(900002, 800001) is None and agent.live_in(900001, 800002) is None
    finally:
        with agent._BL: agent._BUS.pop(agent._bk(800001), None)


def test_a_member_cannot_stop_a_turn_running_in_another_thread():
    c = client("student")
    tid, _mid = _thread(c)
    t = _running_turn(tid + 5000, 800010)          # someone else's thread, a message id the attacker guesses
    try:
        r = c.post(f"{A}/threads/{tid}/messages/800010/stop")
        assert r.status_code == 200 and r.json() == {"stopping": False}
        assert not getattr(t, "halt", False)
        assert agent.stop(800010, tid) is False and not getattr(t, "halt", False)
    finally:
        with agent._BL: agent._BUS.pop(agent._bk(800010), None)


def test_a_member_can_still_stop_a_turn_in_their_own_thread():
    c = client("student")
    tid, _mid = _thread(c)
    t = _running_turn(tid, 800020)
    try:
        assert c.post(f"{A}/threads/{tid}/messages/800020/stop").json() == {"stopping": True} and t.halt is True
    finally:
        with agent._BL: agent._BUS.pop(agent._bk(800020), None)


def test_stop_without_a_thread_still_works_for_internal_callers():
    t = _running_turn(900030, 800030)
    try: assert agent.stop(800030) is True and t.halt is True
    finally:
        with agent._BL: agent._BUS.pop(agent._bk(800030), None)


def test_the_stream_and_message_routes_use_the_thread_bound_lookup():
    from pathlib import Path
    from operator_ai import api_agent
    src = Path(api_agent.__file__).read_text(encoding="utf-8")
    assert "agent.live(mid)" not in src and src.count("agent.live_in(tid, mid)") == 3 and "agent.stop(mid, tid)" in src


def test_a_message_from_another_thread_is_not_found_in_mine():
    c = client("student")
    tid, _mid = _thread(c)
    _running_turn(tid + 5000, 800040)
    try: assert c.get(f"{A}/threads/{tid}/messages/800040").status_code == 404
    finally:
        with agent._BL: agent._BUS.pop(agent._bk(800040), None)


# ------------------------------------------------------------------ 4. running a worker "as" someone else
@pytest.fixture()
def launched(monkeypatch):
    from operator_ai import api_v3
    seen = []
    monkeypatch.setattr(api_v3, "launch", lambda fn, *a, **k: seen.append(a) or 1)
    return seen


def _a_worker(c):
    ws = c.get("/api/workers").json()
    rows = ws if isinstance(ws, list) else (ws.get("workers") or list(ws.values()))
    return rows[0]["id"]


@pytest.mark.parametrize("role", ["student", "setter", "closer"])
def test_only_staff_run_a_worker_for_another_member(launched, role):
    c = client(role)
    r0 = c.get("/api/workers")
    if r0.status_code == 403: pytest.skip(f"{role} has no workers page")
    wid = _a_worker(c)
    r = c.post(f"/api/workers/{wid}/run", json={"subject": "demo-someone-else", "input": {"note": "DEMO"}})
    assert r.status_code == 200, r.text
    assert launched and launched[-1][3] is None            # runs for the caller: workers.run_worker falls back to user["username"]


@pytest.mark.parametrize("role", ["owner", "coach"])
def test_staff_can_still_run_a_worker_for_a_member(launched, role):
    c = client(role)
    wid = _a_worker(c)
    assert c.post(f"/api/workers/{wid}/run", json={"subject": "demo-someone-else", "input": {}}).status_code == 200
    assert launched[-1][3] == "demo-someone-else"


# ------------------------------------------------------------------ 5. a review under another rep's name
@pytest.fixture()
def reviewed(monkeypatch):
    from operator_ai import call_review
    seen = []
    def fake(consent_id, rep, username, **kw):
        seen.append((rep, username)); return {"id": 1, "rep": rep, "score": 0, "demo": True}
    monkeypatch.setattr(call_review, "review", fake)
    return seen


def _me(c): return c.get("/api/me").json()["user"]["username"]


@pytest.mark.parametrize("role", ["setter", "closer"])
def test_only_staff_file_a_review_under_another_reps_name(reviewed, role):
    c = client(role)
    r = c.post("/api/calls/review", json={"consent_id": 1, "rep": "demo-other-rep", "transcript": "DEMO call"})
    if r.status_code == 403: pytest.skip(f"{role} has no call reviews")
    assert reviewed and reviewed[-1] == (_me(c), _me(c)), (r.status_code, r.text[:200], reviewed)


def test_the_owner_can_still_name_the_rep(reviewed):
    c = client("owner")
    c.post("/api/calls/review", json={"consent_id": 1, "rep": "Ana (DEMO)", "transcript": "DEMO call"})
    assert reviewed and reviewed[-1][0] == "Ana (DEMO)"
