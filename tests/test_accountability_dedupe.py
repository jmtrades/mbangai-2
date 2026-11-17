"""Package 45: accountability sweep dedupe, consent and stage-aware next steps (controlled, offline, DEMO fixtures only).

Each test binds its own workspace DB file so the assertions are about exactly the fixture students written here:
repeated / restarted / concurrent sweeps -> one open coach task + one nudge draft per student per signal window; a new window
-> a new task; a corrected check-in closes the task without fabricating progress; opted-out / never-contact students get a
coach task and no draft; different stages -> different interventions. Drafts stay in the approval queue, nothing is sent."""
import contextvars, datetime as dt, importlib, json, threading, time
import pytest
from operator_ai import db, action_safety
from operator_ai.agents import accountability as A

TODAY = dt.date.today()

@pytest.fixture
def ws(tmp_path):
    """A fresh, isolated workspace database for one test (the sweep reads/writes only this file)."""
    p = tmp_path / "acc_ws.db"
    # 17 Nov (verify lane: A.run() did not return in 30 s on Linux; not reproduced on Windows): if a test here runs past 25 s, every
    # thread's stack goes to stderr, so the next run names the exact line that is waiting instead of a bare timeout.
    import faulthandler, sys
    faulthandler.dump_traceback_later(25, repeat=False, file=sys.stderr, exit=False)
    try:
        with db.use(p):
            db.init()
            yield p
    finally:
        faulthandler.cancel_dump_traceback_later()

def student(name, email, stage="active", coach="coach_a", profile=None):
    return db.x("INSERT INTO students(name,email,niche,offer,joined,stage,goal,last_checkin,demo,coach,profile) VALUES(?,?,?,?,?,?,?,?,1,?,?)",
                (f"{name} (DEMO)", email, "dentists", "offer", (TODAY - dt.timedelta(days=60)).isoformat(), stage, "goal", None, coach,
                 json.dumps(profile) if profile is not None else None))

def checkin(sid, days_ago, outreach=5, booked=0, shown=0, clients=0, mood=4):
    wk = (TODAY - dt.timedelta(days=days_ago)).isoformat()
    db.x("INSERT INTO checkins(student_id,week,outreach,calls_booked,calls_shown,clients,revenue,blockers,mood,demo) VALUES(?,?,?,?,?,?,0,'DEMO',?,1)",
         (sid, wk, outreach, booked, shown, clients, mood))
    db.x("UPDATE students SET last_checkin=(SELECT MAX(week) FROM checkins WHERE student_id=?) WHERE id=?", (sid, sid))

def high_risk(name="Quiet Q", email="quiet.demo@example.invalid", **kw):
    """gap (>10 days) + low outreach = 55 -> high."""
    sid = student(name, email, **kw); checkin(sid, 20, outreach=3); return sid

def tasks(sid, status=None):
    return db.q("SELECT * FROM coach_tasks WHERE student_id=?" + (f" AND status='{status}'" if status else "") + " ORDER BY id", (sid,))

def drafts(sid):
    return [r for r in db.q("SELECT * FROM queue WHERE agent='accountability' ORDER BY id") if json.loads(r["meta"]).get("student_id") == sid]

# ---------------------------------------------------------------- one task + one draft per member per window
def test_repeated_sweeps_one_task_one_draft(ws):
    sid = high_risk()
    first = A.run(nudge_top=8)
    assert first["escalations"]["created"] == 1 and len(first["queued"]) == 1
    for _ in range(4): out = A.run(nudge_top=8)
    assert out["escalations"]["created"] == 0 and out["queued"] == [] and out["skipped"]["already_drafted"] == 1
    assert len(tasks(sid, "open")) == 1 and len(tasks(sid)) == 1 and len(drafts(sid)) == 1
    assert out["escalations"]["tasks"] == 1   # the open task still counts for the dashboard on every sweep
    assert all(d["status"] in ("pending", "blocked_guardrail") for d in drafts(sid))   # drafts only, never sent

def test_five_sweeps_finish_well_inside_30_seconds(ws):
    """P3-4: repeated sweeps stay bounded (the fixed intervention lookups are read once per KB snapshot, not on every sweep)."""
    high_risk()
    t0 = time.time(); A.run(nudge_top=8); first = time.time() - t0
    t1 = time.time()
    for _ in range(4): A.run(nudge_top=8)
    rest = time.time() - t1
    assert first + rest < 30, (first, rest)
    assert rest < max(2.0, first), (first, rest)          # later sweeps never repeat the cold-start retrieval work

def test_restart_reimport_still_one(ws):
    sid = high_risk()
    A.run(nudge_top=8)
    db._TL.c = {}                                   # drop this thread's cached connection: a fresh process would start the same way
    A2 = importlib.reload(importlib.import_module("operator_ai.agents.accountability"))
    out = A2.run(nudge_top=8)
    assert out["escalations"]["created"] == 0 and out["queued"] == []
    assert len(tasks(sid, "open")) == 1 and len(drafts(sid)) == 1

def test_concurrent_sweeps_one_task_one_draft(ws):
    sid = high_risk()
    A.run(nudge_top=8, today=TODAY - dt.timedelta(days=400))   # warm the retrieval index outside the window under test
    db.x("DELETE FROM coach_tasks"); db.x("DELETE FROM queue"); db.x("DELETE FROM action_once")
    outs, errs = [], []
    def sweep():
        try: outs.append(A.run(nudge_top=8))
        except Exception as e: errs.append(repr(e))
    ts = [threading.Thread(target=contextvars.copy_context().run, args=(sweep,)) for _ in range(4)]
    for t in ts: t.start()
    for t in ts: t.join(60)
    assert not errs and len(outs) == 4
    assert sum(o["escalations"]["created"] for o in outs) == 1 and sum(len(o["queued"]) for o in outs) == 1
    assert len(tasks(sid, "open")) == 1 and len(drafts(sid)) == 1

def test_new_window_new_task_closed_task_blocks_same_window(ws):
    sid = high_risk()
    w1 = TODAY; w2 = TODAY + dt.timedelta(days=A.window_days())
    A.run(nudge_top=8, today=w1)
    t = tasks(sid, "open")[0]; assert t["window_start"] == A.window_start(w1) and t["signal_key"].startswith(f"acc:{sid}:coach_a:")
    db.x("UPDATE coach_tasks SET status='closed' WHERE id=?", (t["id"],))   # the coach closed it by hand
    same = A.run(nudge_top=8, today=w1)
    assert same["escalations"]["created"] == 0 and tasks(sid, "open") == []   # closed task: no new one in the same window
    nxt = A.run(nudge_top=8, today=w2)
    assert nxt["escalations"]["created"] == 1 and len(nxt["queued"]) == 1
    assert [x["window_start"] for x in tasks(sid)] == [A.window_start(w1), A.window_start(w2)] and len(drafts(sid)) == 2

def test_fixed_data_many_sweeps_no_storm(ws):
    ids = [high_risk(f"S{i}", f"s{i}.quiet.demo@example.invalid", coach=f"coach_{i % 2}") for i in range(6)]
    for _ in range(6): A.run(nudge_top=8)
    assert db.q("SELECT COUNT(*) n FROM coach_tasks", one=True)["n"] == 6
    assert db.q("SELECT COUNT(*) n FROM queue WHERE agent='accountability'", one=True)["n"] == 6
    assert all(len(tasks(i, "open")) == 1 and len(drafts(i)) == 1 for i in ids)

# ---------------------------------------------------------------- corrected check-ins
def test_corrected_checkin_lowers_risk_and_closes_task_without_fabrication(ws):
    sid = high_risk()
    A.run(nudge_top=8); assert len(tasks(sid, "open")) == 1
    checkin(sid, 0, outreach=80, booked=4, shown=4, clients=1, mood=4)   # a new check-in with better numbers
    out = A.run(nudge_top=8)
    assert out["escalations"]["closed"] == 1 and tasks(sid, "open") == []
    t = tasks(sid)[0]; assert t["status"] == "closed" and t["closed_ts"]
    assert "not independently verified" in t["note"] and "as reported by the student" in t["note"]
    assert "scores 0 (low)" in t["note"] or "(low)" in t["note"] or "(medium)" in t["note"]
    for word in ("improved", "well done", "great progress", "guilt"): assert word not in t["note"].lower()
    assert out["skipped"]["already_drafted"] == 0 and out["queued"] == []   # low risk now: no new draft either

# ---------------------------------------------------------------- consent: inactivity is never consent to contact
def test_opted_out_student_gets_task_not_draft(ws):
    sid = high_risk("Opted Out", "optout.demo@example.invalid", profile={"contact_ok": False, "resources": ["email list 300"]})
    out = A.run(nudge_top=8)
    assert drafts(sid) == [] and out["queued"] == [] and out["skipped"]["no_contact"] == 1
    t = tasks(sid, "open"); assert len(t) == 1 and "No automated contact" in t[0]["note"] and "no nudge was drafted" in t[0]["note"]
    for _ in range(3): A.run(nudge_top=8)
    assert len(tasks(sid)) == 1 and drafts(sid) == []

def test_never_contact_list_student_gets_task_not_draft(ws, monkeypatch):
    monkeypatch.setattr(action_safety, "never_contact", lambda addr: "blocked.demo@example.invalid" in str(addr or ""))
    sid = high_risk("Blocked B", "blocked.demo@example.invalid")
    out = A.run(nudge_top=8)
    assert drafts(sid) == [] and out["queued"] == [] and len(tasks(sid, "open")) == 1

def test_medium_risk_opted_out_gets_personal_checkin_task(ws):
    sid = student("Medium M", "medium.demo@example.invalid", profile={"do_not_contact": True})
    checkin(sid, 2, outreach=10); checkin(sid, 9, outreach=20); checkin(sid, 16, outreach=30)   # low outreach 20 + falling 3 weeks 15 = 35 -> medium
    out = A.run(nudge_top=8)
    x = next(s for s in out["students"] if s["id"] == sid); assert x["level"] == "medium" and x["contactable"] is False
    assert drafts(sid) == [] and out["escalations"]["no_contact_tasks"] == 1
    t = tasks(sid, "open"); assert len(t) == 1 and t[0]["title"].startswith("Check in personally (no automated contact)")
    A.run(nudge_top=8); assert len(tasks(sid)) == 1

def test_contactable_defaults_to_true_only_when_nothing_says_otherwise():
    assert A.contactable({"email": "ok.demo@example.invalid", "profile": None}) is True
    assert A.contactable({"email": "ok.demo@example.invalid", "profile": json.dumps({"contact_ok": "no"})}) is False
    assert A.contactable({"email": "ok.demo@example.invalid", "profile": "not json"}) is True
    assert A.contactable({"email": "jmtrades1990@gmail.com", "profile": None}) is False   # the fixed never-contact list

# ---------------------------------------------------------------- stage / resource-aware next steps
def test_two_stages_get_different_interventions(ws):
    a = high_risk("Onboarding O", "onb.demo@example.invalid", stage="onboarding")
    b = high_risk("Clients C", "cli.demo@example.invalid", stage="active", profile={"team": "1 VA", "hours_per_week": 20})
    checkin(b, 20, outreach=3, clients=2)
    out = A.run(nudge_top=8)
    xa = next(s for s in out["students"] if s["id"] == a); xb = next(s for s in out["students"] if s["id"] == b)
    assert xa["stage"] == "onboarding" and xb["stage"] == "has clients" and xa["codes"][0] == xb["codes"][0] == "gap"
    assert xa["next_step"] != xb["next_step"]
    assert "kickoff" in xa["next_step"] and "resources: unknown" in xa["next_step"]
    assert "client results" in xb["next_step"] and "team: 1 VA" in xb["next_step"] and "hours_per_week: 20" in xb["next_step"]
    ta, tb = tasks(a, "open")[0], tasks(b, "open")[0]
    assert "Stage: onboarding" in ta["note"] and "Stage: has clients" in tb["note"] and ta["note"] != tb["note"]
    assert "profile" not in json.dumps(out)   # the raw profile JSON never leaves the agent

def test_next_step_says_unknown_instead_of_inventing():
    s = A.next_step("unknown", ["outreach"])
    assert s.startswith("stage unknown (not on record)") and "resources: unknown" in s
    assert A.resources_of({"profile": None}) == "unknown" and A.resources_of({"profile": json.dumps({"budget": 500})}) == "budget: 500"
    assert A.stage_of({"stage": None}, []) == "unknown" and A.stage_of({"stage": "active"}, [{"clients": 0}]) == "no clients"
    for v in A.NEXT_STEP.values():
        for bad in ("guarantee", "should have", "lazy", "excuse", "no excuses", "you failed"): assert bad not in v.lower()

def test_schema_upgrade_from_legacy_coach_tasks(ws):
    db.x("CREATE TABLE coach_tasks(id INTEGER PRIMARY KEY, coach TEXT, student_id INTEGER, title TEXT, status TEXT DEFAULT 'open', ts REAL)")
    db.x("INSERT INTO coach_tasks(coach,student_id,title,ts) VALUES('c',1,'Day 30 review',0)")
    db.x("INSERT INTO coach_tasks(coach,student_id,title,ts) VALUES('c',2,'Day 30 review',0)")   # two legacy rows with NULL keys coexist
    A.ensure_tasks(); A.ensure_tasks()
    cols = {r["name"] for r in db.q("PRAGMA table_info(coach_tasks)")}
    assert {"signal_key", "window_start", "note", "closed_ts"} <= cols
    assert db.q("SELECT COUNT(*) n FROM coach_tasks", one=True)["n"] == 2


def test_a_fresh_claim_without_a_draft_yet_is_not_reclaimed(ws):
    """The race behind the concurrent-sweeps flake: sweep A claims, sweep B checks before A's draft is queued. B must not re-claim;
    a claim with no draft is only abandoned after CLAIM_GRACE_S."""
    assert A.claim_nudge(424242, "2026-W46")
    assert A.claim_nudge(424242, "2026-W46") is None                     # claimed moments ago, no draft yet: still held
    db.x("UPDATE action_once SET at=? WHERE key=?", (time.time() - A.CLAIM_GRACE_S - 5, "acc:nudge:424242:2026-W46"))
    assert A.claim_nudge(424242, "2026-W46")                             # stale claim, no draft: the window may be drafted again
