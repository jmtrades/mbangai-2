"""LAUNCH_MASTER P0-07 / C-24 (-> LT-53): /ready answered in 3.3 s and /api/health in 3.4 s whenever their 5 s / 15 s cache had expired,
because the next probe recomputed the slow checks (index load, model status, live gates) inline. Done: once a first answer exists, every
probe answers at once from the last answer and the slow checks refresh in the background (stale-while-revalidate). A stale job-worker
leader is still read on every /ready call (a cheap heartbeat read), so /ready says not ready within one call (P0-06 / AG-35 kept).
CONTROLLED: TestClient, slow stubs, no network."""
import threading
import time

import pytest
from fastapi.testclient import TestClient

from tests.test_api_exec import app  # noqa: F401

SLOW = 1.5


@pytest.fixture
def slow(monkeypatch):
    from operator_ai import app as A, index
    real = index.get_index
    state = {"slow": False}

    def get_index():
        if state["slow"]: time.sleep(SLOW)
        return real()
    monkeypatch.setattr(index, "get_index", get_index)
    monkeypatch.setattr(A, "_job_workers", lambda: (2, "self"))
    yield state, A


def _timed(c, path):
    t = time.time(); r = c.get(path); return r, time.time() - t


@pytest.mark.parametrize("path,cache", [("/ready", "_READY"), ("/api/health", "_API_HEALTH"), ("/readyz", "_READYZ")])
def test_probe_answers_fast_after_its_cache_aged(app, slow, path, cache):  # noqa: F811
    state, A = slow
    c = TestClient(app)
    first = c.get(path)
    assert first.status_code in (200, 503)
    state["slow"] = True
    store = getattr(A, cache)   # age every cached answer well past its old window
    if "at" in store: store["at"] = time.time() - 30
    else:
        for k, v in list(store.items()): store[k] = (time.time() - 30, v[1])
    r, dt = _timed(c, path)
    assert r.status_code == first.status_code and dt < 0.5, (path, dt)
    deadline = time.time() + SLOW * 4   # the background refresh lands without anyone waiting on it
    while time.time() < deadline and threading.active_count() and any(t.name.startswith("probe-refresh") for t in threading.enumerate()):
        time.sleep(0.05)


def test_stale_leader_is_not_ready_at_once_even_with_a_cached_ready(app, slow, monkeypatch):  # noqa: F811
    state, A = slow
    c = TestClient(app)
    assert c.get("/ready").status_code in (200, 503)
    monkeypatch.setattr(A, "_job_workers", lambda: (0, "leader_stale"))
    r, dt = _timed(c, "/ready")
    assert r.status_code == 503 and r.json().get("ready") is False and dt < 1.0, (r.status_code, dt)
