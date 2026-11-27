"""v4 B3 (26afd53e live, P0-07 / LT-53): the first /ready after a ~5 minute idle took 3.6-4.6 s, /api/health 1.6-1.8 s. The cached
answer was only served while younger than 60 s (300 s for /api/health); after an idle the probe recomputed inline.

Now: a cached answer is served at ANY age, at once (< 50 ms), and one background refresh starts. Only the refresh is time-limited: a
refresh stuck for longer than PROBE_HARD_S no longer blocks the next one. CONTROLLED: no network."""
import asyncio
import threading
import time

from operator_ai import app as A


class _Clock:
    def __init__(self): self.off = 0.0
    def __call__(self): return _REAL() + self.off


_REAL = time.time


def _slow_compute(calls, ev):
    def f(*a):
        calls.append(1); ev.wait(5)
        return 200, {"ready": True, "db": True, "index": True, "workers": 1, "workers_source": "self"}
    return f


def test_B3_ready_after_10_min_idle_serves_cache_fast_and_refreshes_once(monkeypatch):
    clock = _Clock(); monkeypatch.setattr(A.time, "time", clock)
    monkeypatch.setattr(A, "_job_workers", lambda: (1, "self"))
    A._READY.update(at=_REAL(), body={"ready": True, "db": True, "index": True, "workers": 1, "workers_source": "self"})
    calls, ev = [], threading.Event()
    monkeypatch.setattr(A, "_ready_compute", _slow_compute(calls, ev))
    with A._REFRESH_L: A._REFRESHING.clear()
    clock.off = 600   # 10 minutes later, nobody asked in between
    t0 = _REAL(); r = asyncio.run(A.ready_route()); ms = (_REAL() - t0) * 1000
    r2 = asyncio.run(A.ready_route())
    ev.set()
    assert r.status_code == 200 and r2.status_code == 200
    assert ms < 50, f"/ready after idle took {ms:.0f} ms"
    time.sleep(0.2)
    assert len(calls) == 1, f"one background refresh, got {len(calls)}"


def test_B3_readyz_and_api_health_after_10_min_idle_serve_cache(monkeypatch):
    clock = _Clock(); monkeypatch.setattr(A.time, "time", clock)
    from starlette import concurrency
    def boom(*a, **k): raise AssertionError("an idle cache hit went to the threadpool")
    A._READYZ.update(at=_REAL(), body={"ready": True})
    A._API_HEALTH.clear(); A._API_HEALTH["main"] = (_REAL(), {"ok": True})
    monkeypatch.setattr(A, "_readyz_refresh", lambda: None)
    monkeypatch.setattr(A, "_api_health_compute", lambda key: {"ok": True})
    monkeypatch.setattr(concurrency, "run_in_threadpool", boom)
    clock.off = 600
    t0 = _REAL()
    assert asyncio.run(A.readyz()).status_code == 200
    assert asyncio.run(A.api_health())["ok"] is True
    assert (_REAL() - t0) * 1000 < 50


def test_B3_a_stuck_refresh_does_not_block_the_next_one(monkeypatch):
    clock = _Clock(); monkeypatch.setattr(A.time, "time", clock)
    ran = []
    with A._REFRESH_L: A._REFRESHING.clear()
    A._refresh_bg("qa-b3", lambda: (ran.append(1), threading.Event().wait(2)))
    A._refresh_bg("qa-b3", lambda: ran.append(2))   # still running: skipped
    clock.off = A.PROBE_HARD_S + 1
    A._refresh_bg("qa-b3", lambda: ran.append(3))   # the first is stuck past the limit: a new one may start
    time.sleep(0.3)
    assert 1 in ran and 2 not in ran and 3 in ran, ran


# ---- corrections 67849aa4 section 2 (B3 stale serve): the cached 200 was served at ANY age, so a worker whose refresh thread is
# wedged could report "ready" for as long as it hung. Now the body carries the cache age (age_s) and there is a hard ceiling: once the
# answer is older than PROBE_MAX_AGE_S and a refresh has been outstanding for longer than PROBE_STALE_GRACE_S, the probe answers 503
# "stale". An idle box (nobody asked for 10+ minutes) is not a wedged one: its first probe still gets the cached 200 and the refresh.
READY_BODY = {"ready": True, "db": True, "index": True, "workers": 1, "workers_source": "self"}


def _reset():
    with A._REFRESH_L: A._REFRESHING.clear(); A._PENDING.clear()


def _hang(calls, ev):
    def f(*a):
        calls.append(1); ev.wait(10)   # the wedged refresh: never produces an answer during the test
    return f


def _body(r):
    import json
    return json.loads(r.body)


def test_stale_ready_carries_its_age(monkeypatch):
    clock = _Clock(); monkeypatch.setattr(A.time, "time", clock)
    monkeypatch.setattr(A, "_job_workers", lambda: (1, "self"))
    monkeypatch.setattr(A, "_ready_compute", lambda: (200, READY_BODY)); _reset()
    A._READY.update(at=_REAL(), body=dict(READY_BODY))
    clock.off = 42
    r = asyncio.run(A.ready_route())
    assert r.status_code == 200 and 41 <= _body(r)["age_s"] <= 44, _body(r)
    A._READYZ.update(at=_REAL(), body={"ready": True}); monkeypatch.setattr(A, "_readyz_refresh", lambda: None)
    r = asyncio.run(A.readyz())
    assert r.status_code == 200 and 41 <= _body(r)["age_s"] <= 44, _body(r)
    _reset()


def test_wedged_refresh_cannot_report_ready_forever(monkeypatch):
    clock = _Clock(); monkeypatch.setattr(A.time, "time", clock)
    monkeypatch.setattr(A, "_job_workers", lambda: (1, "self"))
    calls, ev = [], threading.Event()
    monkeypatch.setattr(A, "_ready_compute", _hang(calls, ev)); _reset()
    A._READY.update(at=_REAL(), body=dict(READY_BODY))
    try:
        clock.off = 10
        assert asyncio.run(A.ready_route()).status_code == 200          # stale-while-revalidate: the refresh starts and hangs
        time.sleep(0.1); assert len(calls) == 1
        clock.off = A.PROBE_MAX_AGE_S - 5
        r = asyncio.run(A.ready_route())
        assert r.status_code == 200 and _body(r)["age_s"] >= A.PROBE_MAX_AGE_S - 6   # still inside the ceiling: served, with its age
        clock.off = A.PROBE_MAX_AGE_S + 5
        r = asyncio.run(A.ready_route()); b = _body(r)
        assert r.status_code == 503 and b["ready"] is False and b["status"] == "stale" and b["age_s"] >= A.PROBE_MAX_AGE_S, b
        clock.off = A.PROBE_MAX_AGE_S * 6                                # and it stays 503 for as long as the refresh hangs
        assert asyncio.run(A.ready_route()).status_code == 503
        assert A.ready().status_code == 503                              # the sync twin (in-process callers) agrees
    finally:
        ev.set(); time.sleep(0.1); _reset()


def test_wedged_readyz_refresh_goes_stale_too(monkeypatch):
    clock = _Clock(); monkeypatch.setattr(A.time, "time", clock)
    calls, ev = [], threading.Event()
    monkeypatch.setattr(A, "_readyz_refresh", _hang(calls, ev)); _reset()
    A._READYZ.update(at=_REAL(), body={"ready": True})
    try:
        clock.off = 10
        assert asyncio.run(A.readyz()).status_code == 200
        clock.off = A.PROBE_MAX_AGE_S + 5
        r = asyncio.run(A.readyz()); b = _body(r)
        assert r.status_code == 503 and b["ready"] is False and b["status"] == "stale", b
    finally:
        ev.set(); time.sleep(0.1); _reset()


def test_an_idle_box_is_not_a_wedged_one(monkeypatch):
    """Nobody asked for 30 minutes: the first probe still answers 200 at once (v4 B3) and starts the refresh; once that refresh has
    been outstanding past the grace without an answer, the probe goes stale."""
    clock = _Clock(); monkeypatch.setattr(A.time, "time", clock)
    monkeypatch.setattr(A, "_job_workers", lambda: (1, "self"))
    calls, ev = [], threading.Event()
    monkeypatch.setattr(A, "_ready_compute", _hang(calls, ev)); _reset()
    A._READY.update(at=_REAL(), body=dict(READY_BODY))
    try:
        clock.off = 1800
        r = asyncio.run(A.ready_route())
        assert r.status_code == 200 and _body(r)["age_s"] >= 1799
        clock.off = 1800 + A.PROBE_STALE_GRACE_S - 2
        assert asyncio.run(A.ready_route()).status_code == 200
        clock.off = 1800 + A.PROBE_STALE_GRACE_S + 2
        assert asyncio.run(A.ready_route()).status_code == 503
    finally:
        ev.set(); time.sleep(0.1); _reset()


def test_a_refresh_that_finishes_clears_the_stale_state(monkeypatch):
    clock = _Clock(); monkeypatch.setattr(A.time, "time", clock)
    monkeypatch.setattr(A, "_job_workers", lambda: (1, "self"))
    def good():
        A._READY.update(at=A.time.time(), body=dict(READY_BODY)); return 200, READY_BODY
    monkeypatch.setattr(A, "_ready_compute", good); _reset()
    A._READY.update(at=_REAL(), body=dict(READY_BODY))
    clock.off = 1800
    assert asyncio.run(A.ready_route()).status_code == 200
    time.sleep(0.2)                                                      # the refresh ran and answered
    clock.off = 1800 + A.PROBE_STALE_GRACE_S + 60
    r = asyncio.run(A.ready_route())
    assert r.status_code == 200 and _body(r)["age_s"] <= A.PROBE_STALE_GRACE_S + 61 and not A._PENDING, _body(r)
    _reset()


def test_boot_warm_up_runs_on_render_and_never_under_pytest(monkeypatch):
    """Corrections 67849aa4 section 2 (files that time out under parallel load): every test that signs a member up with RENDER=true
    runs the app's startup, which started the three probe warm-up threads each time. The other boot threads already skip pytest."""
    started = []
    monkeypatch.setattr(A, "_refresh_bg", lambda name, *a: started.append(name))
    monkeypatch.setenv("RENDER", "true")
    assert A._boot_warm() is False and started == []                     # under pytest (PYTEST_CURRENT_TEST is set): nothing starts
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert A._boot_warm() is True and started == ["ready", "readyz", "api_health:main"]   # on Render: unchanged
    started.clear(); monkeypatch.delenv("RENDER", raising=False)
    assert A._boot_warm() is False and started == []                     # off Render: unchanged
