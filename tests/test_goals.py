"""E goal runner + G swarm: plan DAG, parallel roles under a per-workspace cap, blackboard, approval-gated outward steps,
retries, resume after restart, budgets, one consolidated report, tenant isolation. Network is mocked; nothing sends."""
import json, threading, time, pytest
from operator_ai import tenancy, db, goals, prospect_scan, threads
from tests.exec_fakes import tenant, OWNER

ROWS = [{"name": f"Coach {i}", "platform": "instagram", "url": f"https://instagram.com/coach{i}", "niche": "fitness", "followers": "12k",
         "offer": "12-week programme", "fit": f"runs a free challenge #{i}"} for i in range(3)]

@pytest.fixture(autouse=True)
def _mocks(monkeypatch):
    monkeypatch.setattr(goals, "_search", lambda q, n=5: [{"title": f"R {q}", "url": f"https://ex.org/{abs(hash(q)) % 999}", "snippet": "s"}])
    monkeypatch.setattr(prospect_scan, "match", lambda t, n=12: (ROWS[:n], "2026-10-30"))
    monkeypatch.setattr(goals, "BACKOFF", lambda t: 0)
    def _no_browser(name, user, **a): raise RuntimeError("no browser in tests")
    monkeypatch.setattr(goals, "_web", _no_browser)   # legacy path: plain search + verified snapshot; the browser path has its own test
    goals._INFLIGHT.clear()

def _st(r): return {s["tool"]: s["status"] for s in r["steps"]}

def test_clients_goal_runs_as_team_and_waits_for_approval():
    t = tenant()
    with tenancy.use(t):
        threads.init(); th = threads.create(OWNER, "goal")
        r = goals.start(OWNER, "Get me 3 booked calls from fitness coaches", thread_id=th)
        assert r["kind"] == "clients" and len(r["steps"]) == 8
        r = goals.drive(r["id"])
        st = _st(r)
        assert st["brief"] == st["research"] == st["prospects"] == st["review_funnel"] == st["openers"] == "done"
        assert st["queue_openers"] == "waiting_approval" and st["report"] == "queued" and r["status"] == "waiting_approval"
        assert len(r["approvals"]) == 3 and all(a["status"] == "pending" for a in r["approvals"])
        assert db.q("SELECT COUNT(*) n FROM leads WHERE source LIKE ?", (f"goal {r['id']}%",), one=True)["n"] == 3
        roles = {x["role"]: x for x in r["team"]}
        assert roles["setter"]["status"] == "waiting_approval" and roles["prospector"]["status"] == "done"
        assert {b["key"] for b in r["board"]} >= {"icp", "questions", "sources", "prospects", "openers"}
        # owner decides: 2 approved, 1 declined -> setter done, report posted to the thread, follow-up waits for its gap
        q = [a["id"] for a in r["approvals"]]
        db.decide(q[0], "approved", "boss"); db.decide(q[1], "approved", "boss"); db.decide(q[2], "rejected", "boss")
        db.x("UPDATE goal_steps SET not_before=0 WHERE run_id=?", (r["id"],))
        r = goals.drive(r["id"]); st = _st(r)
        assert st["queue_openers"] == "done" and st["report"] == "done" and st["followups"] == "waiting_approval"
        md = r["report"]["markdown"]
        assert "Coach 0" in md and "2 approved" in md and "Nothing was sent or spent" in md
        assert any("Goal report" in json.dumps(m) for m in threads.messages(th))
        # gap elapses -> follow-ups go on approval (only to the 2 approved), then the run finishes
        f = [s for s in r["steps"] if s["tool"] == "followups"][0]
        out = f["output"]; out["due"] = time.time() - 1
        db.x("UPDATE goal_steps SET output=?, not_before=0 WHERE id=?", (json.dumps(out), f["id"]))
        r = goals.drive(r["id"])
        fq = [a for a in r["approvals"] if a["step"].startswith("Follow up")]
        assert len(fq) == 2 and {a["recipient"] for a in fq} == {"Coach 0", "Coach 1"}
        for a in fq: db.decide(a["id"], "approved", "boss")
        db.x("UPDATE goal_steps SET not_before=0 WHERE run_id=?", (r["id"],))
        r = goals.drive(r["id"])
        assert r["status"] == "done"
        assert db.q("SELECT COUNT(*) n FROM queue WHERE status='sent'", one=True)["n"] == 0

def test_ready_roles_run_in_parallel_under_the_cap(monkeypatch):
    live, peak, lock = [0], [0], threading.Lock()
    def slow(q, n=5):
        with lock: live[0] += 1; peak[0] = max(peak[0], live[0])
        time.sleep(0.3)
        with lock: live[0] -= 1
        return []
    def slow_match(t, n=12):
        slow("x"); return ROWS, ""
    monkeypatch.setattr(goals, "_search", slow); monkeypatch.setattr(prospect_scan, "match", slow_match)
    t = tenant()
    with tenancy.use(t):
        r = goals.start(OWNER, "get me clients from gym owners")
        goals.step_run(r["id"])                                   # strategist first (everything depends on it)
        t0 = time.time(); goals.step_run(r["id"])                 # researcher + prospector + reviewer at once
        assert peak[0] >= 2 and time.time() - t0 < 1.6
        r2 = goals.start(OWNER, "get me clients from yoga teachers")
        monkeypatch.setattr(goals, "cap", lambda: 1); peak[0] = 0
        goals.step_run(r2["id"]); goals.step_run(r2["id"])
        assert peak[0] == 1

def test_retries_then_failure_skips_dependants_but_still_reports(monkeypatch):
    calls = []
    def boom(q, n=5): calls.append(q); raise RuntimeError("search down")
    monkeypatch.setattr(goals, "_search", boom)
    t = tenant()
    with tenancy.use(t):
        r = goals.drive(goals.start(OWNER, "research the market for dental clinics and report back")["id"])
        res = [s for s in r["steps"] if s["tool"] == "research"][0]
        assert r["kind"] == "research" and res["status"] == "failed" and res["attempts"] == 3 and "search down" in res["error"]
        assert _st(r)["report"] == "done" and r["status"] == "failed"

def test_resumes_stale_running_step_after_restart():
    t = tenant()
    with tenancy.use(t):
        r = goals.start(OWNER, "review my marketing funnel and ads")
        sid = r["steps"][0]["id"]
        db.x("UPDATE goal_steps SET status='running', heartbeat=? WHERE id=?", (time.time() - 3600, sid))   # process died mid-step
        r = goals.drive(r["id"])
        assert r["status"] == "done" and all(s["status"] == "done" for s in r["steps"])
        assert "No funnel built yet" in json.dumps(r["steps"])

def test_budget_stops_work_and_reports():
    t = tenant()
    with tenancy.use(t):
        r = goals.start(OWNER, "get me clients from fitness coaches", budget={"max_steps": 2})
        r = goals.drive(r["id"]); st = _st(r)
        assert st["report"] == "done" and "skipped" in st.values()
        assert any("step limit" in (s["error"] or "") for s in r["steps"])

def test_permissions_caps_and_isolation(monkeypatch):
    t1, t2 = tenant(), tenant()
    with tenancy.use(t1):
        with pytest.raises(PermissionError): goals.start({"role": "student", "username": "s"}, "get me clients")
        with pytest.raises(ValueError): goals.start(OWNER, "  ")
        monkeypatch.setattr(goals, "max_active_runs", lambda: 1)
        a = goals.start(OWNER, "get me clients from coaches")
        with pytest.raises(OverflowError): goals.start(OWNER, "get me clients from coaches")
        assert goals.control(a["id"], "pause", OWNER)["status"] == "paused"
        assert goals.step_run(a["id"]) == 0
        assert goals.control(a["id"], "resume", OWNER)["status"] == "running"
        assert goals.control(a["id"], "cancel", OWNER)["status"] == "cancelled"
    with tenancy.use(t2):
        assert goals.get(a["id"]) is None and goals.list_runs() == []

class _Turn:
    def __init__(self, text, tid=None): self.user_text, self.tid, self.events, self.said = text, tid, [], []
    def step(self, sid, **kw): self.events.append({"t": "step", **kw})
    def emit(self, ev): self.events.append(ev)
    def say(self, s): self.said.append(s)

def test_chat_routes_and_starts_without_hijacking(monkeypatch):
    U = {"role": "owner", "username": "boss"}
    assert goals.route("get me 10 booked calls from gym owners on autopilot", 1, U)[0]["calls"][0]["tool"] == "goal_start"
    assert goals.route("pause the goal", 1, U)[0]["calls"][0] == {"tool": "goal_status", "action": "pause"}
    for t in ("build my webinar funnel", "write me a DM to get more clients", "how do I use autopilot?", "publish it", "run my meta ads at £20/day"):
        assert goals.route(t, 1, U) is None, t
    assert goals.route("get me 10 booked calls on autopilot", 1, {"role": "student", "username": "s"}) is None
    monkeypatch.setattr(goals, "kick", lambda rid: None)
    t = tenant()
    with tenancy.use(t):
        tu = _Turn("get me 3 booked calls from fitness coaches on autopilot")
        out = goals.t_goal_start(tu, "s1", {}, U)
        card = [e for e in tu.events if e.get("kind") == "goal"][0]
        assert out["run_id"] == card["run_id"] and "nothing is sent or spent" in tu.said[0]
        assert goals.get(out["run_id"])["goal"] == "get me 3 booked calls from fitness coaches"
        tu2 = _Turn("goal status"); goals.t_goal_status(tu2, "s2", {}, U)
        assert "0 of 8 steps" in tu2.said[0]

def test_usage_counts_survive_parallel_steps():
    t = tenant()
    with tenancy.use(t):
        r = goals.drive(goals.start(OWNER, "get me clients from fitness coaches")["id"])
        assert r["used"]["steps"] == sum(1 for s in r["steps"] if s["status"] in ("done", "waiting_approval"))


def _fake_web(calls):
    def f(name, user, **a):
        calls.append((name, a))
        if name == "research":
            return {"summary": "Coaches charge per programme [1].", "sources": [{"n": 1, "title": "Pricing study", "url": "https://ex.org/p", "snippet": "s", "text": "t"}], "_secs": 2.5}
        if name == "find_prospects":
            assert a["save"] is False
            return {"rows": [{"label": "public", "platform": "instagram", "handle": "@fitjo", "name": "Fit Jo", "url": "https://instagram.com/fitjo",
                              "followers": 9000, "offer": "coaching", "fit": 80, "reasons": ["posts client wins"]}], "sent": 0, "_secs": 1.0}
        if name == "draft_job":
            assert a["queue_listing"] is False
            return {"title": "Video Editor (Contract)", "text": "We need a video editor...", "rubric": ["Portfolio of short-form edits", "Turnaround"], "family": "creative", "posted": False}
        if name == "find_candidates":
            return {"rows": [{"name": "Ed Cutter", "url": "https://contra.com/ed", "source": "contra", "fit": 70, "why": "short-form reels", "contacted": False}], "contacted": 0, "_secs": 1.5}
        raise KeyError(name)
    return f

def test_goal_runner_uses_web_tools_when_available(monkeypatch):
    calls = []; monkeypatch.setattr(goals, "_web", _fake_web(calls))
    t = tenant()
    with tenancy.use(t):
        r = goals.drive(goals.start(OWNER, "Get me 3 booked calls from fitness coaches")["id"])
        b = goals.board(r["id"])
        assert [c[0] for c in calls if c[0] in ("research", "find_prospects")] and b["sources"][0]["url"] == "https://ex.org/p"
        assert b["research_summary"].startswith("Coaches") and b["prospects"][0]["name"] == "Fit Jo"
        assert "posts client wins" in b["prospects"][0]["observation"] and r["used"]["browser_secs"] >= 3.5

def test_hiring_goal_drafts_job_finds_candidates_and_waits_for_approval(monkeypatch):
    calls = []; monkeypatch.setattr(goals, "_web", _fake_web(calls))
    assert goals.classify("Hire me a video editor for my reels") == "hiring"
    t = tenant()
    with tenancy.use(t):
        threads.init(); th = threads.create(OWNER, "goal")
        r = goals.start(OWNER, "Hire me a video editor for my reels", thread_id=th)
        assert r["kind"] == "hiring" and [s["tool"] for s in r["steps"]] == ["brief", "draft_job", "find_candidates", "queue_listing", "report"]
        r = goals.drive(r["id"]); st = _st(r)
        assert goals.board(r["id"], "role") == "video editor"
        assert st["draft_job"] == st["find_candidates"] == "done" and st["queue_listing"] == "waiting_approval"
        assert len(r["approvals"]) == 1 and "recruiter" in {x["role"] for x in r["team"]}
        db.decide(r["approvals"][0]["id"], "approved", "boss"); db.x("UPDATE goal_steps SET not_before=0 WHERE run_id=?", (r["id"],))
        r = goals.drive(r["id"]); assert r["status"] == "done"
        md = r["report"]["markdown"]
        assert "Video Editor" in md and "Ed Cutter" in md and "nobody contacted" in md and "Nothing was sent" in md
