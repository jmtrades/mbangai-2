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


def _new(c):
    from tests.test_goal_scenarios import A_GOAL
    r = c.post(EP, json={**A_GOAL, "adapter": "physio-596"}); assert r.status_code == 200, r.text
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
