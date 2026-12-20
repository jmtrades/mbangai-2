"""Linux review of b789e869, item 8: background work stops when the app shuts down, and starts again on the next start.

Before this the timer loops (goal runner, schedules, exec hub, trigger scheduler, ops worker, leader heartbeat) slept and ticked for
the life of the process and a chat turn had no stop but the member's own. In one long test process they kept working, and calling
out, while later test files ran. Offline: nothing here opens a socket (the suite's net-block hook is on as everywhere)."""
import threading, time
import pytest
from operator_ai import shutdown, goals, agent_schedules, api_v3, leader, agent


def _real(fn): return getattr(fn, "__wrapped__", fn)   # tests/conftest.py swaps the loop starters for no-ops when files share a process
def _start_loops(every):
    _real(goals.start_ticker)(every=every); _real(agent_schedules.start)(every=every); _real(api_v3.start_scheduler)(interval=every)

def _alive(name): return [t for t in threading.enumerate() if t.name == name and t.is_alive()]

def _gone(name, secs=3.0):
    end = time.time() + secs
    while time.time() < end and _alive(name): time.sleep(0.01)
    return not _alive(name)


@pytest.fixture(autouse=True)
def _fresh():
    shutdown.request(); assert all(_gone(n) for n in ("goal-runner", "agent-schedules", "exec-hub-tick", "trigger-scheduler"))
    shutdown.reset()
    yield
    shutdown.request()


def test_wait_returns_at_once_when_a_stop_is_asked_and_reset_clears_it():
    assert shutdown.wait(0.01) is False and not shutdown.requested()
    t0 = time.time(); threading.Timer(0.05, shutdown.request).start()
    assert shutdown.wait(30) is True and time.time() - t0 < 5 and shutdown.requested()     # a 30 s sleep ends with the stop
    shutdown.reset(); assert shutdown.wait(0.01) is False


def test_the_timer_loops_end_on_stop_never_tick_again_and_start_again_after_a_new_start(monkeypatch):
    ticks = {"goal": 0, "sched": 0, "hub": 0, "trig": 0}
    monkeypatch.setattr(goals, "tick", lambda *a, **k: ticks.__setitem__("goal", ticks["goal"] + 1))
    monkeypatch.setattr(agent_schedules, "tick", lambda *a, **k: ticks.__setitem__("sched", ticks["sched"] + 1))
    monkeypatch.setattr(agent_schedules, "hub_tick", lambda *a, **k: ticks.__setitem__("hub", ticks["hub"] + 1))
    monkeypatch.setattr(api_v3.db, "each", lambda: (ticks.__setitem__("trig", ticks["trig"] + 1), [])[1])
    _start_loops(0.02)
    end = time.time() + 5
    while time.time() < end and not all(ticks.values()): time.sleep(0.01)
    assert all(ticks.values()), ticks                                                       # all four are really ticking
    shutdown.request()
    for n in ("goal-runner", "agent-schedules", "exec-hub-tick", "trigger-scheduler"): assert _gone(n), n
    seen = dict(ticks); time.sleep(0.15)
    assert ticks == seen                                                                    # stopped means stopped: no tick after the stop
    assert goals._started is False and agent_schedules._started is False and api_v3._sched["started"] is False
    shutdown.reset()                                                                        # what the app's startup handler does
    _start_loops(0.02)
    end = time.time() + 5
    while time.time() < end and not all(ticks[k] > seen[k] for k in ticks): time.sleep(0.01)
    assert all(ticks[k] > seen[k] for k in ticks), (ticks, seen)                            # a new start runs them again
    assert len(_alive("goal-runner")) == 1 and len(_alive("trigger-scheduler")) == 1        # one of each, never a second copy


def test_a_stop_halts_live_chat_turns_and_leaves_finished_ones_alone(monkeypatch):
    monkeypatch.setattr(agent, "_BUS", {})
    u = {"username": "sd-owner", "role": "owner"}
    live, done = agent.Turn(1, 901, u), agent.Turn(1, 902, u); done.done = True
    assert not getattr(live, "halt", False)
    shutdown.request()
    assert live.halt is True and not getattr(done, "halt", False) and agent.halt_all() == 1


def test_the_leader_start_runs_again_after_a_stop(monkeypatch):
    monkeypatch.setenv("OPERATOR_LEADER", "off"); monkeypatch.setenv("OPERATOR_ROLE", "all")
    monkeypatch.setitem(leader._state, "started", False)
    n = []
    assert leader.when_leader(lambda: n.append(1)) is True and leader.when_leader(lambda: n.append(1)) is True and n == [1]   # once per start
    shutdown.request(); shutdown.reset()
    assert leader.when_leader(lambda: n.append(1)) is True and n == [1, 1]


def test_the_app_stops_its_background_work_on_shutdown_and_clears_the_stop_on_startup():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    with TestClient(app) as c:
        assert not shutdown.requested() and c.get("/health").status_code == 200
    assert shutdown.requested()                                                             # the shutdown handler ran
    from operator_ai import jobs
    assert jobs._stop.is_set()                                                              # job workers stop with the app
    with TestClient(app) as c:
        assert not shutdown.requested()                                                     # a new start clears it
        assert not jobs._stop.is_set()
