import pytest
"""E goal runner + G swarm: plan DAG, parallel roles under a per-workspace cap, blackboard, approval-gated outward steps,
retries, resume after restart, budgets, one consolidated report, tenant isolation. Network is mocked; nothing sends."""
import json, threading, time, pytest
from operator_ai import tenancy, db, goals, prospect_scan, threads
from tests.exec_fakes import tenant as _tenant, OWNER
pytestmark = pytest.mark.usefixtures("lead_auto_add_on")   # JI-04: these tests cover leads already in Leads (owner auto-add on); the default is tests/test_ji04_lead_auto_add_off.py
def tenant(**k): return _tenant(fund=True, **k)   # builds are billed at their fixed price (Phase 2)

@pytest.fixture(autouse=True)
def _preconfirmed(monkeypatch):   # these tests are about the build itself; the Go ahead step has its own tests
    from operator_ai import paused_builds
    monkeypatch.setattr(paused_builds, "needs_confirm", lambda action: 0.0)


ROWS = [{"name": f"Coach {i}", "platform": "instagram", "url": f"https://instagram.com/coach{i}", "niche": "fitness", "followers": "12k",
         "offer": "12-week programme", "fit": f"runs a free challenge #{i}"} for i in range(3)]

@pytest.fixture(autouse=True)
def _mocks(monkeypatch):
    monkeypatch.setattr(goals, "_search", lambda q, n=5: [{"title": f"R {q}", "url": f"https://ex.org/{abs(hash(q)) % 999}", "snippet": "s"}])
    monkeypatch.setattr(prospect_scan, "match", lambda t, n=12: (ROWS[:n], "2026-10-30"))
    monkeypatch.setattr(goals, "BACKOFF", lambda t: 0)
    def _no_browser(name, user, **a): raise RuntimeError("no browser in tests")
    monkeypatch.setattr(goals, "_web", _no_browser)   # legacy path: plain search + verified snapshot; the browser path has its own test
    # G23: a member workspace never gets snapshot rows; prospects come from a configured search API. Fake one (no network) whose
    # results are the fixture rows (read through prospect_scan.match at call time, so a test that slows that fake still applies).
    from operator_ai import lead_search
    monkeypatch.setattr(lead_search, "connected", lambda: True)
    monkeypatch.setattr(lead_search, "find", lambda text, n=None, user=None, save=True, **k: {"connected": True, "rows": prospect_scan.match(text, int(n or 12))[0],
                        "saved": [], "openers": [], "message": "", "label": lead_search.LABEL, "provider": "fake"})
    goals._INFLIGHT.clear()

def _st(r): return {s["tool"]: s["status"] for s in r["steps"]}

def test_clients_goal_runs_as_team_and_waits_for_approval():
    t = tenant()
    with tenancy.use(t):
        threads.init(); th = threads.create(OWNER, "goal")
        r = goals.start(OWNER, "Get me 3 booked calls from fitness coaches", thread_id=th)
        assert r["kind"] == "clients" and len(r["steps"]) == 9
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
        assert _st(r)["booking"] == "waiting_approval"          # watching for replies for the reply window
        b = [s for s in r["steps"] if s["tool"] == "booking"][0]
        db.x("UPDATE goal_steps SET output=?, not_before=0 WHERE id=?", (json.dumps({**b["output"], "until": time.time() - 1}), b["id"]))
        r = goals.drive(r["id"])
        assert r["status"] == "done"
        assert db.q("SELECT COUNT(*) n FROM queue WHERE status='sent'", one=True)["n"] == 0

def test_member_goal_without_lead_search_saves_no_snapshot_leads(monkeypatch):
    from operator_ai import lead_search
    monkeypatch.setattr(lead_search, "connected", lambda: False)
    monkeypatch.setattr(prospect_scan, "match", lambda *a, **k: (_ for _ in ()).throw(AssertionError("snapshot rows in a member workspace")))
    t = tenant()
    with tenancy.use(t):
        threads.init(); th = threads.create(OWNER, "goal")
        r = goals.start(OWNER, "Get me 3 booked calls from fitness coaches", thread_id=th)
        r = goals.drive(r["id"])
        p = [s for s in r["steps"] if s["tool"] == "prospects"][0]
        assert p["output"]["found"] == 0 and p["output"]["note"] == lead_search.NOT_CONNECTED
        assert p["status"] == "blocked" and p["output"]["credits"] == 0   # MASTER_f630 LB-07: one honest BLOCKED step (reason + Connect + 0 credits)
        assert db.q("SELECT COUNT(*) n FROM leads WHERE source LIKE ?", (f"goal {r['id']}%",), one=True)["n"] == 0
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
        assert "0 of 9 steps" in tu2.said[0]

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
    from operator_ai import lead_search
    monkeypatch.setattr(lead_search, "connected", lambda: False)   # P1-12: with the search API connected nothing is scraped; here it isn't
    t = tenant()
    with tenancy.use(t):
        monkeypatch.setattr(goals, "_search", lambda q, n: [{"title": "Pricing study", "url": "https://ex.org/p", "snippet": "s"}])
        r = goals.drive(goals.start(OWNER, "Get me 3 booked calls from fitness coaches")["id"])
        b = goals.board(r["id"])
        # next-da246 F-08: a booked-calls goal's research is plain web search (no metered browser session, no hold).
        # MASTER_f630 LB-07 (F-08 / P2-15): with lead search NOT connected the prospect step never falls back to the metered find_prospects
        # browser; it is one honest BLOCKED step (spec: CLAUDE_MASTER_COMPLETE_f630ce8f 3.A LB-07). Prospects come from lead_search when connected.
        assert "research" not in [c[0] for c in calls] and "find_prospects" not in [c[0] for c in calls] and b["sources"][0]["url"] == "https://ex.org/p"
        assert not b.get("prospects")
        assert [s for s in r["steps"] if s["tool"] == "prospects"][0]["status"] == "blocked"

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


# ---------------- chat phrasings, AI planner, launch goal, booking after a reply ----------------
def test_plain_chat_phrasings_start_team_goals():
    U = {"role": "owner", "username": "boss"}
    for t, kind in (("hire me a video editor for my YouTube channel", "hiring"), ("Can you recruit me a VA?", "hiring"),
                    ("find me 10 gym owner prospects and draft openers", "clients"), ("Find 5 leads in the dental niche and write DMs for them", "clients"),
                    ("launch a VSL funnel and ads for my 12-week fitness programme", "launch")):
        assert goals.route_chat(t, 1, U)[0]["calls"][0]["tool"] == "goal_start", t
        assert goals.route(t, 1, U)[0]["calls"][0]["tool"] == "goal_start", t
        assert goals.classify(t) == kind, t
    for t in ("write a job description for a VA", "how do I hire a VA?", "find prospects in the dental niche", "build me a VSL funnel",
              "run my meta ads at £20/day", "don't hire anyone yet", "launch my ads"):
        assert goals.route_chat(t, 1, U) is None, t
    assert goals.route_chat("hire me a VA", 1, {"role": "student", "username": "s"}) is None

def test_agent_fast_plan_sends_chat_goals_to_the_runner_before_web_tools():
    from operator_ai import agent
    U = {"role": "owner", "username": "boss"}
    t = tenant()
    with tenancy.use(t):
        threads.init(); th = threads.create(OWNER, "g")
        for txt in ("hire me a video editor", "find me 10 gym owner prospects and draft openers", "launch a VSL funnel and ads for my coaching offer"):
            out = agent.plan(txt, th, U)
            assert out[0]["calls"][0]["tool"] == "goal_start", (txt, out)

def _llm(monkeypatch, steps=None, exc=None):
    from operator_ai import llm
    calls = []
    monkeypatch.setattr(llm, "budget_zero", lambda: False); monkeypatch.setattr(llm, "available", lambda: True)
    def chat(system, user, json_mode=False, temperature=0.2, max_tokens=1800):
        calls.append(max_tokens)
        if exc: raise exc
        return {"steps": steps}, 0.1
    monkeypatch.setattr(llm, "chat", chat)
    return calls

def test_ai_planner_used_within_run_budget_else_rules(monkeypatch):
    good = [{"role": "strategist", "tool": "brief", "label": "Brief", "deps": []},
            {"role": "researcher", "tool": "research", "label": "Dig into the market", "deps": [0]},
            {"role": "prospector", "tool": "prospects", "label": "Find 3", "deps": [0]},
            {"role": "copywriter", "tool": "openers", "label": "Openers", "deps": [2]},
            {"role": "setter", "tool": "queue_openers", "label": "On approval", "deps": [3]},
            {"role": "reporter", "tool": "report", "label": "Report", "deps": [1, 4]}]
    calls = _llm(monkeypatch, good)
    t = tenant()
    with tenancy.use(t):
        r = goals.start(OWNER, "get me 3 clients from fitness coaches")            # no run budget: rules, AI never called
        assert r["used"]["planner"] == "rules" and r["used"]["ai_tokens"] == 0 and not calls and len(r["steps"]) == 9
        r = goals.start(OWNER, "get me 3 clients from yoga teachers", budget={"ai_tokens": 4000})
        assert r["used"]["planner"] == "ai" and [s["tool"] for s in r["steps"]] == [g["tool"] for g in good]
        assert 0 < r["used"]["ai_tokens"] <= 4000 and calls and calls[-1] <= 4000
        assert r["steps"][4]["depends_on"] == [r["steps"][3]["id"]]
        r = goals.start(OWNER, "get me 3 clients from chefs", budget={"ai_tokens": 50})      # too small for a plan: rules, nothing spent
        assert r["used"]["planner"] == "rules" and r["used"]["ai_tokens"] == 0
    for bad in ([{**good[0]}, {"role": "setter", "tool": "queue_openers", "label": "x", "deps": [0]}, good[-1]],      # approval step without its drafts
                [good[0], {"role": "x", "tool": "send_dms", "label": "x", "deps": [0]}, good[-1]],                   # unknown tool
                [good[0], {**good[1], "deps": [2]}, good[-1]], good[1:]):                                             # forward dep / no brief
        assert goals.validate_plan(bad) is None
    _llm(monkeypatch, exc=RuntimeError("boom"))
    with tenancy.use(tenant()):
        r = goals.start(OWNER, "get me 3 clients from chefs", budget={"ai_tokens": 4000})
        assert r["used"]["planner"] == "rules" and "failed" in r["used"]["planner_note"]

def test_ai_planner_off_while_workspace_ai_budget_is_zero(monkeypatch):
    from operator_ai import llm
    monkeypatch.setattr(llm, "budget_zero", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no AI call")))
    with tenancy.use(tenant()):
        r = goals.start(OWNER, "get me 3 clients from chefs", budget={"ai_tokens": 4000})
        assert r["used"]["planner"] == "rules" and r["used"]["ai_tokens"] == 0

def test_launch_goal_builds_funnel_and_puts_ads_on_approval(monkeypatch, tmp_path):
    from operator_ai import agent_meta, meta_ads
    t = tenant()
    with tenancy.use(t):
        r = goals.drive(goals.start(OWNER, "launch a VSL funnel and ads for my 12-week fitness programme")["id"])
        st = _st(r)
        assert r["kind"] == "launch" and st["build_funnel"] == st["review_funnel"] == st["draft_ads"] == "done"
        assert st["queue_ads"] == "done" and "not queued" in json.dumps([s["output"] for s in r["steps"] if s["tool"] == "queue_ads"])
        md = r["report"]["markdown"]
        assert "Funnel (draft)" in md and "Needs:" in md and r["status"] == "done"
        roles = {x["role"] for x in r["team"]}; assert {"builder", "media_buyer"} <= roles
        # with a finished creative and a link: the launch goes on approval, nothing is created or spent
        img = tmp_path / "ad.png"; img.write_bytes(b"\x89PNG fake")
        monkeypatch.setattr(agent_meta, "creative_inputs", lambda tid, user, job_ids=None, limit=4: [{"kind": "image", "path": str(img), "headline": "12 weeks", "text": "Train smarter.", "cta": "LEARN_MORE"}])
        r = goals.drive(goals.start(OWNER, "launch a VSL funnel and ads for my programme, run them to https://example.org/vsl")["id"])
        qa = [s for s in r["steps"] if s["tool"] == "queue_ads"][0]
        assert qa["status"] == "waiting_approval" and r["status"] == "waiting_approval"
        ma = db.q("SELECT status, mode FROM meta_actions WHERE id=?", (qa["output"]["action"],), one=True)
        assert ma["status"] == "awaiting" and ma["mode"] == "practice"
        meta_ads.decide(qa["output"]["action"], "reject", OWNER) if hasattr(meta_ads, "decide") else None
        db.x("UPDATE goal_steps SET not_before=0 WHERE id=?", (qa["id"],))
        r = goals.drive(r["id"])
        assert _st(r)["queue_ads"] == "done" and r["status"] == "done"

def test_booking_offered_after_a_reply_and_invite_is_gated(monkeypatch):
    from operator_ai import exec_hub
    monkeypatch.setattr(goals, "_slots", lambda: ([{"label": "Tue 3 Nov 10:00", "start": "2026-11-03T10:00:00+00:00"}, {"label": "Wed 4 Nov 14:00", "start": "2026-11-04T14:00:00+00:00"}], "calendar:local"))
    proposed = []
    monkeypatch.setattr(exec_hub, "propose", lambda aid, op, payload, user, thread_id=None: proposed.append((aid, op, payload)) or {"id": "ex1", "status": "awaiting"})
    t = tenant()
    with tenancy.use(t):
        r = goals.drive(goals.start(OWNER, "Get me 3 booked calls from fitness coaches")["id"])
        q = [a["id"] for a in r["approvals"]]
        db.decide(q[0], "approved", "boss"); db.decide(q[1], "approved", "boss"); db.decide(q[2], "rejected", "boss")
        db.x("UPDATE goal_steps SET not_before=0 WHERE run_id=?", (r["id"],))
        r = goals.drive(r["id"])
        assert _st(r)["booking"] == "waiting_approval" and not (goals.board(r["id"], "booking_offers"))
        with pytest.raises(ValueError): goals.mark_replied(r["id"], "Coach 2", OWNER)          # declined opener: not ours to book
        with pytest.raises(PermissionError): goals.mark_replied(r["id"], "Coach 0", {"role": "student", "username": "s"})
        with pytest.raises(ValueError): goals.book(r["id"], "Coach 0", "a@b.co", "2026-11-03T10:00:00+00:00", OWNER)   # no offer yet
        goals.mark_replied(r["id"], "Coach 0", OWNER)
        r = goals.drive(r["id"])
        offers = goals.board(r["id"], "booking_offers")
        assert list(offers) == ["Coach 0"] and [s["label"] for s in offers["Coach 0"]["slots"]] == ["Tue 3 Nov 10:00", "Wed 4 Nov 14:00"]
        bq = [a for a in r["approvals"] if "booking" in (a.get("kind") or a.get("step") or "").lower() or a["recipient"] == "Coach 0" and a["status"] == "pending"]
        assert bq and all(a["status"] == "pending" for a in bq)
        row = db.q("SELECT body, status FROM queue WHERE id=?", (offers["Coach 0"]["qid"],), one=True)
        assert row["status"] == "pending" and "Tue 3 Nov 10:00" in row["body"]
        assert db.q("SELECT COUNT(*) n FROM queue WHERE status='sent'", one=True)["n"] == 0
        a = goals.book(r["id"], "Coach 0", "coach0@example.org", "2026-11-03T10:00:00+00:00", OWNER)
        # the request is bound to the calendar account + generation it was proposed on (here the labelled practice calendar), so a
        # calendar swapped before the owner's tap is refused at run time instead of booking on the wrong account
        assert a["status"] == "awaiting" and proposed == [("booking", "book", {"email": "coach0@example.org", "start": "2026-11-03T10:00:00+00:00", "minutes": 30, "title": "Call with Coach 0",
                                                                               "account": "practice", "conn_gen": "practice"})]
        with pytest.raises(PermissionError): goals.book(r["id"], "Coach 0", "x@y.co", "2026-11-03T10:00:00+00:00", {"role": "coach", "username": "c"})
        db.decide(offers["Coach 0"]["qid"], "approved", "boss")
        b = [s for s in goals.get(r["id"])["steps"] if s["tool"] == "booking"][0]
        db.x("UPDATE goal_steps SET output=?, not_before=0 WHERE id=?", (json.dumps({**b["output"], "until": time.time() - 1}), b["id"]))
        r = goals.drive(r["id"])
        assert _st(r)["booking"] == "done"
        assert "Replies and booking offers" in (goals.get(r["id"])["report"] or {}).get("markdown", "")


def test_goal_runner_phrasing_routes_to_goal_not_ad_launch():
    from operator_ai import goals as G, agent_meta as M
    u = {"role": "owner"}
    t = "Set a goal and run it: research 3 competitor coaching offers in my niche and summarise their pricing. Use the goal runner."
    assert G.route(t, None, u)[0]["calls"][0]["tool"] == "goal_start"
    assert M.fast(t, None, u) is None
    assert M.fast("launch them", None, u)[0]["calls"][0]["tool"] == "meta_launch"
    assert M.fast("launch my facebook ads", None, u)[0]["calls"][0]["tool"] == "meta_launch"

def test_build1_funnel_build_goal_ends_in_pages_and_a_download_pack():
    t = tenant()
    with tenancy.use(t):
        r = goals.start(OWNER, "Get my sourdough course funnel built so I can start getting sign-ups")
        assert r["kind"] == "build" and [s["tool"] for s in r["steps"]] == ["brief", "build_funnel", "review_funnel", "report"]
        r = goals.drive(r["id"]); st = _st(r)
        assert st["build_funnel"] == "done" and r["status"] == "done", st
        f = goals.board(r["id"], "funnel")
        assert f["kit"]["zip"].endswith("kit.zip") and f["kit"]["preview"].startswith("/p/k")
    assert goals.classify("Get 10 new clients this month") == "clients" and goals.classify("Review my funnel") == "review"
