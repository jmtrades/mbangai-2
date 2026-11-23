"""Fixes from 21 Oct 12:08: run ownership on /api/runs/{id}; the Ask button never calls the AI while the AI budget is 0;
the classic UI's cached demo digest is cleared after the clean-story reset."""
import time, json
import pytest
from tests.test_v2 import client
from operator_ai import db, llm, config, settings

@pytest.fixture(autouse=True)
def _cleanup_runs():
    """Runs made here are removed afterwards so later tests (which read the newest student runs) see the usual data."""
    client("owner")
    top = (db.q("SELECT MAX(id) m FROM runs", one=True) or {}).get("m") or 0
    yield
    db.x("DELETE FROM runs WHERE id>?", (top,))

def _wait(c, rid, t=60):
    end = time.time() + t
    while time.time() < end:
        r = c.get(f"/api/runs/{rid}").json()
        if r.get("status") in ("done", "error"): return r
        time.sleep(0.2)
    raise AssertionError("run did not finish")

def _mk_run(agent, subject):
    return db.x("INSERT INTO runs(agent,title,input,status,started,finished,subject) VALUES(?,?,?,?,?,?,?)",
                (agent, f"test {agent}", json.dumps({"question": "x"}), "done", time.time(), time.time(), subject))

def test_run_detail_checks_ownership():
    student, owner, coach, setter = client("student"), client("owner"), client("coach"), client("setter")
    me = "student_demo"   # the seeded DEMO student signed in by the role switcher
    mine, other_student, owners, sales = _mk_run("coach", me), _mk_run("coach", "student_demo_99"), _mk_run("coach", "owner_demo"), _mk_run("sales", "Lead X (DEMO)")
    assert student.get(f"/api/runs/{mine}").status_code == 200
    for rid in (other_student, owners, sales):
        assert student.get(f"/api/runs/{rid}").status_code == 404    # not 403: doesn't confirm the run exists
    for c in (owner, coach):   # unchanged: staff see everything
        for rid in (mine, other_student, owners, sales): assert c.get(f"/api/runs/{rid}").status_code == 200
    assert setter.get(f"/api/runs/{sales}").status_code == 200 and setter.get(f"/api/runs/{mine}").status_code == 404
    # the list endpoint already scopes students to their own runs
    ids = {r["id"] for r in student.get("/api/runs?agent=coach&limit=500").json()}
    assert mine in ids and other_student not in ids and owners not in ids

@pytest.fixture
def ai_reachable(monkeypatch):
    """Make the AI look connected (fake key, LLM not disabled) and record every attempted xAI HTTP call instead of making it."""
    calls = []
    def fake_post(*a, **k):
        calls.append(a[0] if a else k.get("url")); raise RuntimeError("blocked in test: no real xAI call")
    monkeypatch.setattr(config, "DISABLE_LLM", False)
    monkeypatch.setattr(llm, "_load_key", lambda *a, **k: "test-key-not-real")
    monkeypatch.setattr(llm.httpx, "post", fake_post)
    return calls

def test_ask_makes_no_ai_call_when_budget_is_zero(ai_reachable):
    assert int(settings.get("ai_token_budget", 0) or 0) == 0
    s = client("student")
    r = s.post("/api/coach", json={"question": "How many reminder emails should go out before a webinar q7?"}).json()
    assert r["ai"] == "off (budget 0)"
    out = _wait(s, r["run_id"])
    assert ai_reachable == [], "an xAI call was attempted with budget 0"
    from operator_ai import app as _A
    saved = _A._run(out["id"])   # F-022: the budget note and model list stay in the saved run (owner audit); the student's payload is an allow-list
    assert out["status"] == "done" and "AI writing is off" in saved["output"]["budget_note"] and "budget_note" not in out["output"]
    assert saved["llm"] in (None, []) and "llm" not in out

def test_positive_control_budget_above_zero_would_reach_the_ai(ai_reachable, tmp_path, monkeypatch):
    """Proves the fixture really catches calls. Package 42: a budget > 0 is no longer enough on its own: without an activated
    spend ledger + verified pricing + a bound approval the ask makes NO xAI attempt (spend blocked before any I/O). With the
    controlled spend fixture (temp ledger, verified-in-test pricing copy, fake supplier) the same ask attempts the faked request."""
    from tests import _spend_fixture as F
    settings.put("ai_token_budget", 1000, "test")
    try:
        s = client("student")
        r = s.post("/api/coach", json={"question": "How many reminder emails should go out before a webinar q8?"}).json()
        _wait(s, r["run_id"])
        assert ai_reachable == [], "spend gate closed: no xAI attempt may be made even with a budget"
        F.setup(tmp_path, monkeypatch); F.verified_supplier(monkeypatch)
        r = s.post("/api/coach", json={"question": "How many reminder emails should go out before a webinar q9?"}).json()
        assert r["ai"] == "on"; _wait(s, r["run_id"])
        assert ai_reachable, "positive control: expected an attempted (faked) xAI call"
        from operator_ai import ai_ledger
        assert ai_ledger.summary()["unknown_usd"] > 0, "the faked call failed after send: held as UNKNOWN, not free"
    finally:
        settings.put("ai_token_budget", 0, "test")

def test_budget_zero_replays_a_saved_answer_with_a_clear_note(ai_reachable):
    q = "What is a good show rate for booked calls z5?"
    db.x("INSERT INTO runs(agent,title,input,output,llm,status,started,finished,subject) VALUES(?,?,?,?,?,?,?,?,?)",
         ("coach", "saved", json.dumps({"question": q}), json.dumps({"answer": "Aim for most booked calls to show [S1].", "covered": "yes", "citations": [], "related": []}),
          json.dumps(["answer"]), "done", time.time() - 60, time.time() - 60, "student_demo"))
    s = client("student"); out = _wait(s, s.post("/api/coach", json={"question": q}).json()["run_id"])
    o = out["output"]
    assert ai_reachable == [] and o["replayed"] and "no new AI call" in o["replayed"]["label"] and "budget_note" not in o   # F-022: the note stays in the saved run

def test_stale_demo_cache_is_cleared():
    from operator_ai import demo_story
    settings.put("demo_story", {"cohort": "clean", "students": 24, "at": "2026-10-21"}, "test")
    settings.put("demo_cache", {"run_id": 1, "ts": 0, "children": {}, "summary": {"digest": "High: 95, Medium: 144, Low: 61"}}, "test")
    assert demo_story.drop_demo_cache(force=False) and settings.get("demo_cache") is None
    settings.put("demo_cache", {"run_id": 2, "ts": time.time() + 10, "children": {}, "summary": {}}, "test")
    assert not demo_story.drop_demo_cache(force=False)   # a cache made after the reset (new cohort) is kept
    assert demo_story.drop_demo_cache() and settings.get("demo_cache") is None   # the reset itself always clears it

def test_every_agent_launch_is_ai_off_at_budget_zero(ai_reachable):
    """The gate lives in llm._off(), so it also covers agents that fan out to worker threads."""
    from operator_ai import llm as L
    assert not L.available() and L.status()["state"] == "disabled"
    o = client("owner")
    rids = [o.post("/api/review", json={"text": "Hey! Love your content. Want to jump on a quick call this week? We help coaches grow.", "kind": "auto"}).json()["run_id"],
            o.post("/api/accountability", json={"limit": 5}).json()["run_id"],
            o.post("/api/webinar", json={"title": "DEMO webinar budget test"}).json()["run_id"]]
    for rid in rids: assert _wait(o, rid, 120)["status"] == "done"
    assert ai_reachable == [], "an xAI call was attempted with budget 0"

def test_run_list_matches_detail_rule_for_setters():
    sales, other = _mk_run("sales", "Lead Y (DEMO)"), _mk_run("coach", "student_demo")
    ids = {r["id"] for r in client("setter").get("/api/runs?limit=500").json()}
    assert sales in ids and other not in ids

def test_checkin_history_students_see_only_their_own():
    s = client("student")
    r = s.get("/api/checkin?student_id=2").json()
    assert r["student"]["id"] == 1 and "risk" in r and len(r["checkins"]) <= 8   # student_id is ignored for students
    assert client("coach").get("/api/checkin?student_id=2").json()["student"]["id"] == 2
    assert client("setter").get("/api/checkin").status_code == 403
