"""pkg38: durable orchestration. Side-effecting steps run under an atomic claim and are never replayed blindly: a crash
before the effect -> 'unknown' (owner resolves); a crash after the effect -> reconciled from the artifact, no second one;
cancel stops queued steps and expires approvals; cold restart / two workers / edited payload / wrong tenant never produce
a duplicate artifact; pure steps still retry with backoff. Network is mocked; nothing sends."""
import json, threading, time, pytest
from operator_ai import tenancy, db, goals, prospect_scan
from tests.exec_fakes import tenant, OWNER
pytestmark = pytest.mark.usefixtures("lead_auto_add_on")   # JI-04: these tests cover leads already in Leads (owner auto-add on); the default is tests/test_ji04_lead_auto_add_off.py

ROWS = [{"name": f"Coach {i}", "platform": "instagram", "url": f"https://instagram.com/coach{i}", "niche": "fitness", "followers": "12k",
         "offer": "12-week programme", "fit": f"runs a free challenge #{i}"} for i in range(3)]
GOAL = "Get me 3 booked calls from fitness coaches"

def _search_api_hits(q, n=10):
    """P1-12: the sanctioned lead-search API, stubbed. Same three public profiles the snapshot used to give (a client tenant never gets
    the snapshot), so the crash and replay scenarios still have prospects to save, openers to queue and approvals to wait on."""
    return [{"title": f"Coach {i} (@coach{i}) \u2022 Instagram photos and videos", "url": f"https://www.instagram.com/coach{i}/",
             "snippet": f"12K Followers - Coach {i}, fitness coach. 12-week programme, runs a free challenge #{i}. Book a call."} for i in range(3)]

def stub_lead_search(monkeypatch):
    from operator_ai import lead_search
    monkeypatch.setattr(lead_search, "connected", lambda: True)
    monkeypatch.setattr(lead_search, "provider", lambda: ("brave", "BRAVE_API_KEY"))   # lead_search.find reads the provider too
    monkeypatch.setattr(lead_search, "search", _search_api_hits)

@pytest.fixture(autouse=True)
def _mocks(monkeypatch):
    monkeypatch.setattr(goals, "_search", lambda q, n=5: [{"title": f"R {q}", "url": f"https://ex.org/{abs(hash(q)) % 999}", "snippet": "s"}])
    monkeypatch.setattr(prospect_scan, "match", lambda t, n=12: (ROWS[:n], "2026-10-30"))
    monkeypatch.setattr(goals, "BACKOFF", lambda t: 0)
    def _no_browser(name, user, **a): raise RuntimeError("no browser in tests")
    monkeypatch.setattr(goals, "_web", _no_browser)
    stub_lead_search(monkeypatch)
    goals._INFLIGHT.clear()

def _st(r): return {s["tool"]: s["status"] for s in r["steps"]}
def _step(rid, tool): return db.q("SELECT * FROM goal_steps WHERE run_id=? AND tool=?", (rid, tool), one=True)
def _leads(rid): return db.q("SELECT COUNT(*) n FROM leads WHERE source LIKE ?", (f"goal {rid}%",), one=True)["n"]
def _queue(rid): return db.q("SELECT id, status, note, meta FROM queue WHERE agent=? ORDER BY id", (f"goal:{rid}",))
def _claims(sid): return db.q("SELECT * FROM goal_claims WHERE step_id=?", (sid,))

def _fake_claim(rid, step, state="claimed"):
    """Simulate a worker that took the claim and died (state 'claimed' = started, no completion marker)."""
    run = db.q("SELECT * FROM goal_runs WHERE id=?", (rid,), one=True)
    key = goals.claim_key(run, step)
    db.x("INSERT OR IGNORE INTO goal_claims(key,run_id,step_id,tool,state,at,updated,owner) VALUES(?,?,?,?,?,?,?,?)", (key, rid, step["id"], step["tool"], state, time.time(), time.time(), "dead-worker"))
    db.x("UPDATE goal_steps SET claim_key=? WHERE id=?", (key, step["id"]))
    return key

def test_every_tool_is_classified_and_outward_tools_are_side_effecting():
    goals._plugins()
    assert set(goals.TOOLS) <= set(goals.TOOL_META), set(goals.TOOLS) - set(goals.TOOL_META)
    for t in ("queue_openers", "followups", "queue_listing", "queue_ads", "booking", "prospects", "build_funnel"):
        assert goals.TOOL_META[t]["side_effects"] is True, t
    for t in ("brief", "research", "openers", "review_funnel", "report"):
        assert goals.TOOL_META[t]["side_effects"] is False, t
    assert goals.tool_meta("some_new_plugin_tool") == goals.UNKNOWN_TOOL_META and goals.UNKNOWN_TOOL_META["side_effects"]

def test_crash_before_effect_becomes_unknown_and_is_not_replayed():
    with tenancy.use(tenant()):
        r = goals.start(OWNER, GOAL); rid = r["id"]
        goals.step_run(rid)                                      # brief done; prospects is next
        pros = _step(rid, "prospects"); _fake_claim(rid, pros)   # claim taken, process died before any lead was saved
        r = goals.drive(rid); st = _st(r)
        assert st["prospects"] == "unknown" and _leads(rid) == 0, st
        assert st["openers"] == "queued" and st["queue_openers"] == "queued"            # dependants wait for the owner
        assert st["report"] == "done" and "outcome unknown" in r["report"]["markdown"] and "Needs your decision" in r["report"]["markdown"]
        assert r["status"] == "waiting_approval"
        for _ in range(3): r = goals.drive(rid)                  # more passes never replay it
        assert _st(r)["prospects"] == "unknown" and _leads(rid) == 0 and _queue(rid) == []
        team = {x["role"]: x for x in r["team"]}; assert team["prospector"]["status"] == "unknown"
        # the owner resolves it explicitly: retry -> runs from scratch exactly once, downstream proceeds
        with pytest.raises(ValueError): goals.control(rid, "resolve_unknown", OWNER, _step(rid, "brief")["id"], "retry")
        with pytest.raises(ValueError): goals.control(rid, "resolve_unknown", OWNER, pros["id"], "maybe")
        with pytest.raises(PermissionError): goals.control(rid, "resolve_unknown", {"role": "student", "username": "s"}, pros["id"], "retry")
        r = goals.control(rid, "resolve_unknown", OWNER, pros["id"], "retry")
        assert _st(r)["prospects"] == "queued" and _claims(pros["id"]) == []
        r = goals.drive(rid); st = _st(r)
        assert st["prospects"] == "done" and _leads(rid) == 3 and st["openers"] == "done" and st["queue_openers"] == "waiting_approval"
        assert len(_queue(rid)) == 3 and len(_claims(pros["id"])) == 1 and _claims(pros["id"])[0]["state"] == "done"
        assert any(a["action"] == "goal_step_unknown" for a in db.q("SELECT action FROM audit WHERE target=?", (rid,)))

def test_owner_can_resolve_unknown_as_done():
    with tenancy.use(tenant()):
        r = goals.start(OWNER, GOAL); rid = r["id"]
        goals.step_run(rid); pros = _step(rid, "prospects"); _fake_claim(rid, pros)
        r = goals.drive(rid); assert _st(r)["prospects"] == "unknown"
        r = goals.control(rid, "resolve_unknown", OWNER, pros["id"], "done")
        s = [x for x in r["steps"] if x["tool"] == "prospects"][0]
        assert s["status"] == "done" and s["output"]["resolved"] == "done" and s["output"]["resolved_by"] == "boss"
        assert _claims(pros["id"])[0]["state"] == "done"
        r = goals.drive(rid)
        assert _leads(rid) == 0 and _st(r)["openers"] == "done"     # nothing replayed; the team carried on from the owner's word

def test_crash_after_effect_reconciles_to_done_without_second_artifact():
    with tenancy.use(tenant()):
        r = goals.start(OWNER, GOAL); rid = r["id"]
        goals.step_run(rid)
        run = db.q("SELECT * FROM goal_runs WHERE id=?", (rid,), one=True); pros = _step(rid, "prospects")
        _fake_claim(rid, pros)
        goals.TOOLS["prospects"](run, pros)                      # the effect happened (3 leads), then the process died before recording it
        db.x("DELETE FROM goal_board WHERE run_id=? AND key='prospects'", (rid,))   # even the board note was lost
        assert _leads(rid) == 3
        r = goals.drive(rid); st = _st(r)
        s = [x for x in r["steps"] if x["tool"] == "prospects"][0]
        assert s["status"] == "done" and s["output"]["reconciled"] is True and s["output"]["found"] == 3
        assert _leads(rid) == 3                                   # no second set of leads
        assert {p["name"] for p in goals.board(rid, "prospects")} == {"Coach 0", "Coach 1", "Coach 2"}
        assert st["openers"] == "done" and st["queue_openers"] == "waiting_approval" and len(_queue(rid)) == 3
        assert any(a["action"] == "goal_step_reconciled" for a in db.q("SELECT action FROM audit WHERE target=?", (rid,)))

def test_crash_after_enqueue_recovers_the_same_approval_items():
    with tenancy.use(tenant()):
        r = goals.drive(goals.start(OWNER, GOAL)["id"]); rid = r["id"]
        qo = _step(rid, "queue_openers"); ids = [q["id"] for q in _queue(rid)]
        assert len(ids) == 3 and _st(r)["queue_openers"] == "waiting_approval"
        # the worker enqueued the 3 items and died before it saved the output / marked its claim
        db.x("UPDATE goal_steps SET status='queued', output=NULL, not_before=0 WHERE id=?", (qo["id"],))
        db.x("UPDATE goal_claims SET state='claimed' WHERE step_id=?", (qo["id"],))
        goals._INFLIGHT.clear()
        r = goals.drive(rid)
        s = [x for x in r["steps"] if x["tool"] == "queue_openers"][0]
        assert s["status"] == "waiting_approval" and sorted(s["output"]["queue"]) == sorted(ids) and s["output"]["reconciled"] is True
        assert [q["id"] for q in _queue(rid)] == ids             # exactly the original 3, nothing enqueued again
        # the owner's decisions still complete the step normally
        for q in ids: db.decide(q, "approved", "boss")
        db.x("UPDATE goal_steps SET not_before=0 WHERE run_id=?", (rid,))
        r = goals.drive(rid)
        assert _st(r)["queue_openers"] == "done" and len(_queue(rid)) == 3

def test_cancel_stops_queued_steps_and_expires_pending_approvals():
    with tenancy.use(tenant()):
        r = goals.drive(goals.start(OWNER, GOAL)["id"]); rid = r["id"]
        assert r["status"] == "waiting_approval" and all(q["status"] == "pending" for q in _queue(rid))
        r = goals.control(rid, "cancel", OWNER)
        assert r["status"] == "cancelled"
        assert all(q["status"] == "rejected" and q["note"] == "run cancelled" for q in _queue(rid)) and len(_queue(rid)) == 3
        st = _st(r); assert st["queue_openers"] == st["followups"] == st["booking"] == st["report"] == "skipped"
        for q in _queue(rid): assert db.decide(q["id"], "approved", "boss").get("already_decided")    # void: can't be approved later
        for _ in range(3): goals.step_run(rid); goals.drive(rid)
        assert len(_queue(rid)) == 3 and goals.get(rid)["status"] == "cancelled"
        assert db.q("SELECT COUNT(*) n FROM queue WHERE status='sent'", one=True)["n"] == 0

def test_cancel_while_a_step_runs_stops_it_before_its_side_effect(monkeypatch):
    monkeypatch.setattr(goals, "cap", lambda: 1)   # one step at a time: research runs before prospects
    box = {}
    def cancel_during_research(q, n=5):
        goals.control(box["rid"], "cancel", OWNER); return []
    monkeypatch.setattr(goals, "_search", cancel_during_research)
    with tenancy.use(tenant()):
        r = goals.start(OWNER, GOAL); box["rid"] = r["id"]
        r = goals.drive(r["id"]); st = _st(r)
        assert r["status"] == "cancelled" and st["prospects"] == "skipped" and st["queue_openers"] == "skipped"
        assert _leads(r["id"]) == 0 and _queue(r["id"]) == []
    # the guard itself: a claimed side-effecting step whose run was cancelled under it does nothing and releases its claim
    with tenancy.use(tenant()):
        r = goals.start(OWNER, GOAL); rid = r["id"]
        goals.step_run(rid); pros = _step(rid, "prospects")
        db.x("UPDATE goal_steps SET status='running', heartbeat=? WHERE id=?", (time.time(), pros["id"]))
        db.x("UPDATE goal_runs SET status='cancelled' WHERE id=?", (rid,))
        goals._exec_step(rid, pros["id"])
        assert _step(rid, "prospects")["status"] == "skipped" and _leads(rid) == 0 and _claims(pros["id"]) == []
        with pytest.raises(goals.Cancelled): goals.effect_guard({"id": rid})

def test_pause_sends_an_inflight_step_back_to_queued_without_acting():
    with tenancy.use(tenant()):
        r = goals.start(OWNER, GOAL); rid = r["id"]
        goals.step_run(rid); pros = _step(rid, "prospects")
        db.x("UPDATE goal_steps SET status='running', heartbeat=? WHERE id=?", (time.time(), pros["id"]))
        db.x("UPDATE goal_runs SET status='paused' WHERE id=?", (rid,))
        goals._exec_step(rid, pros["id"])
        assert _step(rid, "prospects")["status"] == "queued" and _leads(rid) == 0 and _claims(pros["id"]) == []
        goals.control(rid, "resume", OWNER); r = goals.drive(rid)
        assert _st(r)["prospects"] == "done" and _leads(rid) == 3

def test_cold_restart_with_stale_heartbeats_does_not_duplicate():
    with tenancy.use(tenant()):
        r = goals.drive(goals.start(OWNER, GOAL)["id"]); rid = r["id"]
        ids = [q["id"] for q in _queue(rid)]; assert len(ids) == 3 and _leads(rid) == 3
        pros, qo = _step(rid, "prospects"), _step(rid, "queue_openers")
        # new process: nothing in flight here, yet the DB says both side-effecting steps are 'running' with an hour-old heartbeat
        db.x("UPDATE goal_steps SET status='running', heartbeat=? WHERE id IN (?,?)", (time.time() - 3600, pros["id"], qo["id"]))
        goals._INFLIGHT.clear()
        goals.step_run(rid); r = goals.get(rid); st = _st(r)
        assert st["prospects"] == "done" and st["queue_openers"] == "waiting_approval", st
        assert _leads(rid) == 3 and [q["id"] for q in _queue(rid)] == ids
        qs = [x for x in r["steps"] if x["tool"] == "queue_openers"][0]
        assert sorted(qs["output"]["queue"]) == sorted(ids)
        # a pure step in the same state simply resumes (existing behaviour)
        br = _step(rid, "brief"); db.x("UPDATE goal_steps SET status='running', heartbeat=? WHERE id=?", (time.time() - 3600, br["id"]))
        goals.step_run(rid); assert _step(rid, "brief")["status"] == "done"
        # a side-effecting step that died after taking its claim but before acting is 'unknown', not re-run
        fu = _step(rid, "followups"); _fake_claim(rid, fu)
        db.x("UPDATE goal_steps SET status='running', heartbeat=? WHERE id=?", (time.time() - 3600, fu["id"]))
        goals.step_run(rid); assert _step(rid, "followups")["status"] == "unknown" and len(_queue(rid)) == 3

def test_two_workers_on_the_same_run_produce_one_artifact_per_side_effecting_step():
    with tenancy.use(tenant()):
        r = goals.start(OWNER, GOAL); rid = r["id"]
        ctx_t = tenancy.current(); errors = []
        def worker():
            with tenancy.use(ctx_t):
                until = time.monotonic() + 30
                for _ in range(12):
                    try:
                        goals.step_run(rid)
                        if not goals.wait_idle(rid, until):
                            raise TimeoutError("Concurrent goal step did not settle")
                    except Exception as e: errors.append(e)
                    if goals.get(rid)["status"] == "waiting_approval": break
        ths = [threading.Thread(target=worker) for _ in range(2)]
        for t in ths: t.start()
        for t in ths: t.join(60)
        r = goals.get(rid); st = _st(r)
        assert not errors and st["queue_openers"] == "waiting_approval" and st["prospects"] == "done", (errors, st)
        assert _leads(rid) == 3 and len(_queue(rid)) == 3
        assert len(_claims(_step(rid, "prospects")["id"])) == 1 and len(_claims(_step(rid, "queue_openers")["id"])) == 1
        assert db.q("SELECT COUNT(*) n FROM goal_board WHERE run_id=? AND key='prospects'", (rid,), one=True)["n"] == 1

def test_payload_change_after_claim_is_refused():
    with tenancy.use(tenant()):
        r = goals.drive(goals.start(OWNER, GOAL)["id"]); rid = r["id"]
        qo = _step(rid, "queue_openers"); assert qo["claim_key"] and qo["status"] == "waiting_approval"
        db.x("UPDATE goal_steps SET args=?, not_before=0 WHERE id=?", (json.dumps({"recipients": ["someone else"]}), qo["id"]))
        r = goals.drive(rid)
        s = [x for x in r["steps"] if x["tool"] == "queue_openers"][0]
        assert s["status"] == "failed" and "payload changed after claim" in s["error"]
        assert len(_queue(rid)) == 3 and _st(r)["followups"] == "skipped"
        assert any(a["action"] == "goal_step_refused" for a in db.q("SELECT action FROM audit WHERE target=?", (rid,)))

def test_tenant_mismatch_is_refused():
    t = tenant()
    with tenancy.use(t):
        r = goals.start(OWNER, GOAL); rid = r["id"]
        assert r["tenant"] == t and r["actor"] == "boss" and r["plan_hash"] and all(s["plan_hash"] == r["plan_hash"] for s in r["steps"])
        db.x("UPDATE goal_runs SET tenant='someoneelse' WHERE id=?", (rid,))      # the run claims to belong to another workspace
        r = goals.drive(rid); st = _st(r)
        assert st["brief"] == "failed" and "tenant mismatch" in [s["error"] for s in r["steps"] if s["tool"] == "brief"][0]
        assert st["prospects"] == st["queue_openers"] == "skipped" and r["status"] == "failed"
        assert st["report"] == "failed" and "tenant mismatch" in [s["error"] for s in r["steps"] if s["tool"] == "report"][0]   # every step refuses, the reporter too
        assert _leads(rid) == 0 and _queue(rid) == []

def test_approval_items_carry_run_step_plan_and_actor_binding():
    t = tenant()
    with tenancy.use(t):
        r = goals.drive(goals.start(OWNER, GOAL)["id"]); rid = r["id"]
        qo = _step(rid, "queue_openers")
        for q in _queue(rid):
            m = json.loads(q["meta"])
            assert m["run_id"] == rid and m["step_id"] == qo["id"] and m["plan_hash"] == r["plan_hash"] and m["actor"] == "boss" and m["tenant"] == t
            assert m["goal_run"] == rid and m["step"] == qo["id"]      # older keys kept for existing readers
        assert goals.claim_key(db.q("SELECT * FROM goal_runs WHERE id=?", (rid,), one=True), qo) == qo["claim_key"]

def test_pure_steps_retry_with_backoff_but_outward_steps_do_not(monkeypatch):
    calls = []
    def boom(q, n=5): calls.append(q); raise RuntimeError("search down")
    monkeypatch.setattr(goals, "_search", boom)
    monkeypatch.setattr(goals, "BACKOFF", lambda tries: 3600)
    with tenancy.use(tenant()):
        r = goals.drive(goals.start(OWNER, "research the market for dental clinics and report back")["id"]); rid = r["id"]
        res = _step(rid, "research")
        assert res["status"] == "queued" and res["attempts"] == 1 and res["not_before"] > time.time() + 1000 and len(calls) == 3   # one attempt (3 queries), then waits out the backoff
        assert _claims(res["id"]) == []                                       # pure: no claim involved
        monkeypatch.setattr(goals, "BACKOFF", lambda tries: 0)
        db.x("UPDATE goal_steps SET not_before=0 WHERE id=?", (res["id"],))
        r = goals.drive(rid); res = _step(rid, "research")
        assert res["status"] == "failed" and res["attempts"] == 3 and _st(r)["report"] == "done"
    # a non-idempotent side-effecting tool that raises is NOT retried: its outcome is unknown until the owner says
    monkeypatch.setattr(goals, "_search", lambda q, n=5: [])
    real = db.enqueue
    def flaky(*a, **k):
        raise RuntimeError("provider timeout after POST")
    monkeypatch.setattr(db, "enqueue", flaky)
    with tenancy.use(tenant()):
        r = goals.drive(goals.start(OWNER, GOAL)["id"]); rid = r["id"]
        qo = _step(rid, "queue_openers")
        assert qo["status"] == "unknown" and qo["attempts"] == 1 and "provider timeout" in qo["error"] and "not re-run" in qo["error"]
        assert _claims(qo["id"])[0]["state"] == "claimed" and r["status"] == "waiting_approval"
        monkeypatch.setattr(db, "enqueue", real)
        for _ in range(2): r = goals.drive(rid)
        assert _st(r)["queue_openers"] == "unknown" and _queue(rid) == []
        r = goals.control(rid, "resolve_unknown", OWNER, qo["id"], "retry"); r = goals.drive(rid)
        assert _st(r)["queue_openers"] == "waiting_approval" and len(_queue(rid)) == 3

def test_schema_migration_adds_columns_to_an_older_workspace():
    with tenancy.use(tenant()):
        goals.init()
        db.x("DROP TABLE goal_claims"); db.x("DROP TABLE goal_steps"); db.x("DROP TABLE goal_runs")
        db.x("CREATE TABLE goal_runs(id TEXT PRIMARY KEY, username TEXT, goal TEXT, kind TEXT, status TEXT, thread_id INTEGER, budget TEXT, used TEXT, report TEXT, error TEXT, created REAL, updated REAL, finished REAL, test INTEGER DEFAULT 0)")
        db.x("CREATE TABLE goal_steps(id TEXT PRIMARY KEY, run_id TEXT, idx INTEGER, role TEXT, tool TEXT, label TEXT, args TEXT, depends_on TEXT, status TEXT, attempts INTEGER DEFAULT 0, max_attempts INTEGER DEFAULT 3, not_before REAL DEFAULT 0, output TEXT, error TEXT, started REAL, finished REAL, heartbeat REAL)")
        r = goals.start(OWNER, GOAL)
        cols = {c["name"] for c in db.q("PRAGMA table_info(goal_steps)")}
        assert {"claim_key", "plan_hash"} <= cols and r["plan_hash"] and db.q("SELECT 1 FROM goal_claims LIMIT 1") == []
        assert goals.drive(r["id"])["status"] == "waiting_approval"

def test_connected_search_api_comes_first_and_nothing_is_scraped(monkeypatch):
    """P1-12 (2): with lead_search connected the prospect step uses the search API and never starts the headless scraper."""
    calls = []
    def scrape(name, user, **a): calls.append(name); raise RuntimeError("must not scrape")
    monkeypatch.setattr(goals, "_web", scrape)
    with tenancy.use(tenant()):
        r = goals.drive(goals.start(OWNER, GOAL)["id"])
        s = [x for x in r["steps"] if x["tool"] == "prospects"][0]
        assert s["status"] == "done" and s["output"]["found"] == 3 and s["output"]["snapshot"] == "live search API", s
    assert "find_prospects" not in calls, calls
