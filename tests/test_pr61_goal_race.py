"""PR 61, section E: a goal that waits on a person reads the same whatever the background goal runner is doing. Offline.

The flaky test was test_audit_596_inputs.py::test_engine_eval_criteria_while_waiting. POST .../run shares the goal with the goal runner's
thread. When the runner had picked up a step first, /run used up its passes in milliseconds and answered "executing", at times before the
approval card existed."""
import json, threading, time

import pytest
from operator_ai import db, goal_engine as GE, goals
from tests.test_audit_596_inputs import EP


@pytest.fixture(scope="module")
def http():
    from fastapi.testclient import TestClient
    from operator_ai import buyer, goal_adapters as GA
    from operator_ai.app import app
    from tests.test_goal_scenarios import adapter, physio
    with TestClient(app), TestClient(app, raise_server_exceptions=False) as c:
        buyer._RL.clear()
        r = c.post("/api/signup", json={"invite": buyer.new_invite("pr61", 7, "test"), "business": "Riverside Physio DEMO", "display": "Boss 61", "username": "pr61-boss",
                                        "password": "pr61-test-password-1", "accept_terms": True})
        assert r.status_code == 200, r.text
        adapter("physio-596", physio())
        yield c
        for n in list(GA._REG): GA.unregister(n)


def _new(c, crm="physio-596"):
    from tests.test_goal_scenarios import A_GOAL
    r = c.post(EP, json={**A_GOAL, "adapter": crm}); assert r.status_code == 200, r.text
    return r.json()["id"]


def _waiting(c, gid):
    v = c.post(EP + f"/{gid}/run").json()
    cards = [n["queue_id"] for n in v["approvals_needed"] if n["kind"] == "item"]
    assert v["status"] in ("awaiting_approval", "waiting") and cards, (v["status"], [(s["id"], s["status"]) for s in v["plan"]["steps"]])
    return v, cards


def _reads_waiting(c, gid, v, cards):
    e = c.get(EP + f"/{gid}/evaluation").json(); ev = e["evaluation"]
    assert e["status"] in ("awaiting_approval", "waiting") and ev["status"] == "waiting" and ev["provisional"] is True, e
    assert ev["waiting_on"]["queue_ids"] == cards and {x["id"] for x in ev["criteria"]} == {x["id"] for x in v["plan"]["success_criteria"]}
    assert all(x["met"] is False and f"waiting on approval of {cards[0]}" in x["reason"] for x in ev["criteria"]), ev


class _Ticker:
    """The goal runner with no pause between ticks. ahead: its clock is that far on, so every waiting step is due to be looked at again."""
    def __init__(self, ahead=0): self.ahead = ahead; self.stop = threading.Event(); self.n = 0; self.t = threading.Thread(target=self.run, daemon=True)
    def run(self):
        while not self.stop.is_set(): goals.tick(time.time() + self.ahead if self.ahead else None); self.n += 1
    def __enter__(self): self.t.start(); return self
    def __exit__(self, *a): self.stop.set(); self.t.join(30)


@pytest.mark.parametrize("ahead", [0, 120])
def test_the_evaluation_names_the_card_while_the_runner_is_busy(http, ahead):
    c = http
    with _Ticker(ahead) as tk:
        for _ in range(4):
            gid = _new(c); v, cards = _waiting(c, gid)
            for _ in range(15): _reads_waiting(c, gid, v, cards)
            assert c.post(EP + f"/{gid}/cancel").status_code == 200
    assert tk.n > 5


def test_run_waits_for_a_step_the_runner_already_started(http, monkeypatch):
    c = http; started = threading.Event(); real = GE.HANDLERS["inspect"]
    def slow(ctx): started.set(); time.sleep(1.5); return real(ctx)   # a slow page read
    monkeypatch.setitem(GE.HANDLERS, "inspect", slow)
    gid = _new(c)
    goals.tick()   # the runner starts the first step and moves on
    assert started.wait(10)
    v, cards = _waiting(c, gid); _reads_waiting(c, gid, v, cards)


def test_run_waits_for_a_step_the_runner_has_taken_but_not_yet_marked_running(http, monkeypatch):
    """Linux run 51462012283: the runner had taken the first step and was about to write 'running'. The table still said 'queued', so /run
    used up its passes in 0.1 s and answered "executing". The runner is held exactly there until /run has gone round (or would have)."""
    c = http; gid = _new(c); taken, go, looked = threading.Event(), threading.Event(), threading.Event(); real_xn, real_idle = db.xn, goals.wait_idle
    def xn(sql, args=()):
        if threading.current_thread() is runner and sql.startswith("UPDATE goal_steps SET status='running'") and not taken.is_set(): taken.set(); assert go.wait(20)
        return real_xn(sql, args)
    def wait_idle(rid, until): looked.set(); return real_idle(rid, until)
    monkeypatch.setattr(db, "xn", xn); monkeypatch.setattr(goals, "wait_idle", wait_idle)
    runner = threading.Thread(target=goals.tick, daemon=True); runner.start(); assert taken.wait(10)
    out = {}
    def ask():
        try: out["v"] = _waiting(c, gid)
        except AssertionError as e: out["e"] = e
    asker = threading.Thread(target=ask, daemon=True); asker.start(); assert looked.wait(10)
    asker.join(1.0); early = not asker.is_alive()   # it must still be waiting for the runner's step
    go.set(); asker.join(40); runner.join(20)
    assert not early and "e" not in out, out.get("e")
    _reads_waiting(c, gid, *out["v"])


def test_the_runner_never_finds_a_new_run_without_its_steps(http, monkeypatch):
    """Linux run 51462012283: the run was written before its steps. The runner looked in between, took a run with no steps for a finished
    one and marked it done, so the goal said "executing" for good and never ran. Here the runner looks after every write of a new goal."""
    from operator_ai import tenancy
    c = http; seen = []; looking = threading.local(); mine = [x for x in tenancy.all_tenants() if x.get("kind") != "owner" and not x.get("legacy")]; assert len(mine) == 1
    def look():
        with tenancy.use(mine[0]):
            for r in db.q("SELECT id FROM goal_runs WHERE status IN ('queued','running','waiting_approval')"):
                seen.append(db.q("SELECT COUNT(*) n FROM goal_steps WHERE run_id=?", (r["id"],), one=True)["n"]); goals._finish_if_done(r["id"])
    def spy(real):
        def f(*a, **k):
            out = real(*a, **k)
            if not getattr(looking, "on", False):
                looking.on = True
                try: look()
                finally: looking.on = False
            return out
        return f
    with monkeypatch.context() as m:
        for n in ("x", "xn", "xs"):
            if hasattr(db, n): m.setattr(db, n, spy(getattr(db, n)))
        gid = _new(c)
    with tenancy.use(mine[0]): run = db.q("SELECT r.status FROM goal_runs r JOIN ge_plans p ON p.run_id=r.id WHERE p.goal_id=?", (gid,), one=True)
    assert run["status"] in ("queued", "running"), run
    assert seen and 0 not in seen, "the runner found a run with no steps"
    v, cards = _waiting(c, gid); _reads_waiting(c, gid, v, cards)


def test_several_writes_are_kept_together_or_not_at_all():
    db.init(); db.x("CREATE TABLE IF NOT EXISTS pr61_xs(v INTEGER UNIQUE)"); db.x("DELETE FROM pr61_xs"); put = "INSERT INTO pr61_xs VALUES(?)"
    db.xs([(put, (1,)), (put, (2,))])
    with pytest.raises(Exception): db.xs([(put, (3,)), (put, (1,))])
    assert [r["v"] for r in db.q("SELECT v FROM pr61_xs ORDER BY v")] == [1, 2]


def test_a_step_whose_start_could_not_be_written_is_let_go(http, monkeypatch):
    c = http; gid = _new(c); real = db.xn; failed = []
    def xn(sql, args=()):
        if sql.startswith("UPDATE goal_steps SET status='running'") and not failed: failed.append(args[-1]); raise RuntimeError("database is locked (test)")
        return real(sql, args)
    monkeypatch.setattr(db, "xn", xn); goals.tick()
    assert failed and failed[0] not in goals._INFLIGHT   # it used to stay "taken" until the app restarted
    v, cards = _waiting(c, gid); _reads_waiting(c, gid, v, cards)


def test_the_runner_never_moves_a_goal_past_an_undecided_card(http):
    c = http; gid = _new(c); v, cards = _waiting(c, gid)
    before = [(s["id"], s["status"]) for s in v["plan"]["steps"]]
    for i in range(1, 6): goals.tick(time.time() + 120 * i)
    for _ in range(200):   # the pool finishes the looks it started
        now = c.get(EP + f"/{gid}").json()
        if [(s["id"], s["status"]) for s in now["plan"]["steps"]] == before: break
        threading.Event().wait(0.02)
    assert [(s["id"], s["status"]) for s in now["plan"]["steps"]] == before and now["status"] == v["status"] and now["version"] == v["version"]
    assert now["effects"] == v["effects"] and [n["queue_id"] for n in now["approvals_needed"] if n["kind"] == "item"] == cards


def test_waiting_for_an_approval_does_not_use_up_the_goals_steps(http):
    """The runner looks at a waiting step every minute. Each look counted as a step, so after 25 minutes the rest of the plan was skipped
    ("stopped: the step limit") with the card still on show, and approving it did nothing. The runner's clock here moves on 40 minutes."""
    from operator_ai import tenancy
    c = http; mine = [x for x in tenancy.all_tenants() if x.get("kind") != "owner" and not x.get("legacy")]; assert len(mine) == 1, mine
    # goals left waiting by the tests above share the workspace's slots, and with the clock this far on they are always due: stop them first
    with tenancy.use(mine[0]): GE.init(); left = [g["id"] for g in db.q("SELECT id, status FROM ge_goals") if g["status"] not in GE.FINAL]
    for g in left: assert c.post(EP + f"/{g}/cancel").status_code == 200
    gid = _new(c); v, cards = _waiting(c, gid); t = time.time(); looks = []; real = goals._exec_step   # looks: at this goal's steps only
    def look(r, sid):
        if r == rid: looks.append(sid)
        return real(r, sid)
    def minute(i):
        """The runner passes until it has looked at every waiting step (the app's own runner may have just taken one of them)."""
        n, until = len(looks), time.monotonic() + 60
        while not waiting <= set(looks[n:]):
            assert time.monotonic() < until, f"minute {i}: only looked at {looks[n:]} of {waiting}"
            goals.tick(t + 61 * i)
            with tenancy.use(mine[0]): assert goals.wait_idle(rid, until)
    def used():
        with tenancy.use(mine[0]): return json.loads(db.q("SELECT used FROM goal_runs WHERE id=?", (rid,), one=True)["used"])["steps"]
    steps = lambda: {s["id"]: s["status"] for s in c.get(EP + f"/{gid}").json()["plan"]["steps"]}
    with tenancy.use(mine[0]): rid = db.q("SELECT run_id FROM ge_plans WHERE goal_id=? AND version=?", (gid, v["version"]), one=True)["run_id"]
    with tenancy.use(mine[0]): waiting = {r["id"] for r in db.q("SELECT id FROM goal_steps WHERE run_id=? AND status='waiting_approval'", (rid,))}
    before, was = used(), steps(); assert was["crm_fields"] == "waiting_approval" and waiting
    with pytest.MonkeyPatch.context() as m:
        m.setattr(goals, "_exec_step", look)
        for i in range(1, 41): minute(i)
        assert steps() == was and used() == before
        assert len(looks) >= 80, "control: the runner really did look more often than the goal has steps"
        with tenancy.use(mine[0]): db.decide(cards[0], "approved", by="pr61-boss")   # and the approval still moves the goal on
        minute(41); assert steps()["crm_fields"] == "done"


def test_an_approval_given_while_the_runner_is_looking_is_not_missed(http, monkeypatch):
    """The runner looks at a waiting step every minute, and the step is 'running' for that moment. An approval given then woke only steps
    marked waiting, so the look, which had already read the card as undecided, put the step back to sleep for a minute. Here the owner
    approves exactly between that read and the write, and the runner's real clock is used: the next pass must carry the approval out."""
    from operator_ai import tenancy
    c = http; mine = [x for x in tenancy.all_tenants() if x.get("kind") != "owner" and not x.get("legacy")]; assert len(mine) == 1, mine
    with tenancy.use(mine[0]): GE.init(); left = [g["id"] for g in db.q("SELECT id, status FROM ge_goals") if g["status"] not in GE.FINAL]
    for g in left: assert c.post(EP + f"/{g}/cancel").status_code == 200
    from tests.test_goal_scenarios import adapter, physio
    adapter("physio-look", physio())   # its own CRM: once the test above has approved the new fields, the shared one needs no card
    gid = _new(c, "physio-look"); v, cards = _waiting(c, gid); real = db.x; approved = []
    with tenancy.use(mine[0]):
        rid = db.q("SELECT run_id FROM ge_plans WHERE goal_id=? AND version=?", (gid, v["version"]), one=True)["run_id"]
        sid = json.loads(db.q("SELECT meta FROM queue WHERE id=?", (cards[0],), one=True)["meta"])["step_id"]   # the step this card belongs to
        step = lambda: db.q("SELECT status, not_before, args FROM goal_steps WHERE id=?", (sid,), one=True)
        assert json.loads(step()["args"])["sid"] == "crm_fields" and step()["status"] == "waiting_approval"
        def x(sql, args=()):
            if not approved and sql.startswith("UPDATE goal_steps SET status='waiting_approval', output=?, not_before") and args[-1] == sid:
                approved.append(cards[0]); db.decide(cards[0], "approved", by="pr61-boss")
            return real(sql, args)
        with monkeypatch.context() as m:
            m.setattr(db, "x", x); until = time.monotonic() + 60
            while not approved:
                assert time.monotonic() < until, step()
                goals.tick(time.time() + 61); assert goals.wait_idle(rid, until)
        assert step()["status"] != "waiting_approval" or (step()["not_before"] or 0) <= time.time(), "the approval was missed: the step sleeps on"
        while step()["status"] != "done":   # another pass of the app's own runner may hold the step for a moment
            assert time.monotonic() < until, step()
            goals.tick(); assert goals.wait_idle(rid, until)


def test_a_decision_during_a_look_does_not_cut_a_real_schedule_short(monkeypatch):
    """Only a step polling for a decision is looked at again at once. One that waits for a set time (a reply window) keeps that time, unless
    what it waits for (an event) arrives during the look."""
    db.init(); goals._ensure(); now = time.time(); rid = f"pr61-look-{time.time_ns()}"; due = {"poll": now + 60, "window": now + 5 * 86400, "quiet": now + 60, "event": now + 5 * 86400}
    db.x("INSERT INTO goal_runs(id, username, goal, kind, status, budget, used, created, updated, tenant) VALUES(?,?,?,?,?,?,?,?,?,?)",
         (rid, "owner", "g", "custom", "running", json.dumps(goals.DEFAULT_BUDGET), "{}", now, now, goals._tenant_id()))
    for i, n in enumerate(due):
        db.x("INSERT INTO goal_steps(id, run_id, idx, role, label, tool, args, depends_on, status, attempts, max_attempts, not_before) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
             (f"{rid}_{n}", rid, i, "reporter", n, "pr61_look", "{}", "[]", "waiting_approval", 0, 3, 0))
    def tool(run, step):
        if step["label"] == "event": goals.wake_run(rid, "pr61_look")
        elif step["label"] != "quiet": goals.wake_after_decision()   # someone decides a card while this step is being looked at
        raise goals.Wait({"waiting": True}, due[step["label"]])
    monkeypatch.setitem(goals.TOOLS, "pr61_look", tool); monkeypatch.setattr(goals, "cap", lambda: 1)
    try:
        for n in ("event", "window", "poll", "quiet"):   # one at a time, "event" before the others are put to sleep: each hears only of its own
            db.x("UPDATE goal_steps SET status='running', not_before=0 WHERE id=?", (f"{rid}_{n}",)); goals._exec_step(rid, f"{rid}_{n}")
        got = {r["label"]: r["not_before"] for r in db.q("SELECT label, not_before FROM goal_steps WHERE run_id=?", (rid,))}
        assert got["poll"] == got["event"] == 0 and got["window"] == due["window"] and got["quiet"] == due["quiet"], got
    finally: db.x("DELETE FROM goal_steps WHERE run_id=?", (rid,)); db.x("DELETE FROM goal_runs WHERE id=?", (rid,))


def test_a_step_being_looked_at_again_is_still_waiting(monkeypatch):
    """The table says 'running' for that moment. While the card is undecided the member sees it waiting; once decided, it is running."""
    db.init(); goals._ensure()
    qid = db.enqueue(None, "ads", "ad-change", "meta", "x", "Raise the budget", "body")
    step = {"status": "running", "output": json.dumps({"waiting": True, "queue": [qid]})}
    assert goals.still_waiting(step)
    db.x("UPDATE queue SET status='approved' WHERE id=?", (qid,))
    assert not goals.still_waiting(step)
    assert not goals.still_waiting({"status": "running", "output": None}) and not goals.still_waiting({"status": "running", "output": json.dumps({"queue": "x"})})


def test_a_snapshot_reads_one_moment():
    db.init(); db.x("CREATE TABLE IF NOT EXISTS pr61_t(v INTEGER)"); db.x("DELETE FROM pr61_t"); db.x("INSERT INTO pr61_t VALUES(1)")
    get = lambda: db.q("SELECT v FROM pr61_t", one=True)["v"]
    with db.snapshot():
        assert get() == 1
        t = threading.Thread(target=lambda: db.x("UPDATE pr61_t SET v=2")); t.start(); t.join(10); assert not t.is_alive()   # a writer is never held up
        assert get() == 1
        with db.snapshot(): assert get() == 1
        assert get() == 1
    assert get() == 2
    with pytest.raises(ZeroDivisionError):
        with db.snapshot(): 1 / 0
    assert db._SNAP.get() is None and get() == 2
