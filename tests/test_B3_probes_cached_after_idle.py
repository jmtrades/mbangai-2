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
