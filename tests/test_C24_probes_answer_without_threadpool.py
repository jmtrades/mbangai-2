"""CORRECTIONS 3a6585c7 / 1181be36 C-24 (E-13, E-28): /api/health 4.4 s and /readyz 4.6 s under a modest crawl. Both were sync endpoints,
so every call (even a cached /api/health) queued for a threadpool slot behind page requests, and /readyz recomputed disk, memory, queue
depth and the cluster view every time. Now: both are async, a cached answer never touches the threadpool, /readyz caches a 200 for 5 s.
CONTROLLED: no network."""
import asyncio
import inspect

from operator_ai import app as A


def test_C24_probes_are_async():
    for fn in (A.readyz, A.api_health):
        assert inspect.iscoroutinefunction(fn), fn.__name__


def test_C24_readyz_cached_200_skips_the_work(monkeypatch):
    calls = []
    monkeypatch.setattr(A, "_sys_metrics", lambda: calls.append(1) or {"job_workers": 1})
    from operator_ai import readiness
    monkeypatch.setattr(readiness, "ready_report", lambda m, dbok, app=None: (200, {"ready": True}))
    A._READYZ.update(at=0.0, body=None)
    r1 = asyncio.run(A.readyz()); r2 = asyncio.run(A.readyz())
    assert r1.status_code == 200 and r2.status_code == 200 and len(calls) == 1, calls


def test_C24_readyz_503_is_never_cached(monkeypatch):
    calls = []
    monkeypatch.setattr(A, "_sys_metrics", lambda: calls.append(1) or {})
    from operator_ai import readiness
    monkeypatch.setattr(readiness, "ready_report", lambda m, dbok, app=None: (503, {"ready": False}))
    A._READYZ.update(at=0.0, body=None)
    asyncio.run(A.readyz()); r = asyncio.run(A.readyz())
    assert r.status_code == 503 and len(calls) == 2


def test_C24_api_health_cache_hit_needs_no_thread(monkeypatch):
    from starlette import concurrency
    A._API_HEALTH.clear()
    first = asyncio.run(A.api_health())
    assert first["ok"] is True
    def boom(*a, **k): raise AssertionError("cache hit went to the threadpool")
    monkeypatch.setattr(concurrency, "run_in_threadpool", boom)
    monkeypatch.setattr(A, "run_in_threadpool", boom, raising=False)
    assert asyncio.run(A.api_health())["ok"] is True
