"""Launch day P0-11 (NEW-28): a good cached "ready" was dropped, and a 503 recomputed, whenever a follower read the leader's
heartbeat as stale. The heartbeat is written every 15 s and counts as stale after 60 s, so one late write on a busy leader (or one
unreadable read of the file) flipped /ready to 503 although the leader was alive and holding its lock.

Now a late heartbeat on a leader that still HOLDS THE LOCK is a blip: the cached answer keeps being served (marked
workers_source "leader_stale", with its age_s) for as long as the cache itself is recent. It is still a 503 when
  - the leader no longer holds the lock (it died: the kernel released it),
  - the heartbeat is far past stale (AG-35: tests/test_AG35_ready_cache_not_served_after_leader_stale.py, unchanged),
  - the cached answer itself has gone stale during the blip (nothing can refresh it then).
CONTROLLED: frozen clock, no network."""
import json
import time

import pytest

from operator_ai import app as A, leader
from tests.store_ready import needs_hydrated_store

pytestmark = needs_hydrated_store

_REAL = time.time


class _Clock:
    def __init__(self): self.off = 0.0
    def __call__(self): return _REAL() + self.off


@pytest.fixture
def follower(monkeypatch):
    """A follower process with a fresh 'ready' in its cache; returns (clock, set_cluster)."""
    clock = _Clock(); monkeypatch.setattr(A.time, "time", clock)
    monkeypatch.setattr(leader, "role", lambda: "follower"); monkeypatch.setattr(leader, "is_leader", lambda: False)
    monkeypatch.setattr(A.index, "get_index", lambda: type("I", (), {"N": 5})())
    monkeypatch.setattr(A, "_refresh_bg", lambda *a, **k: None)   # the refresh is exercised directly below
    state = {"c": {"leader_held": True, "hb_age_s": 1, "leader_job_workers": 12}}
    monkeypatch.setattr(leader, "cluster", lambda: dict(state["c"]))
    A._READY.update(at=0.0, body=None)
    first = A.ready(); d = json.loads(first.body)
    assert first.status_code == 200 and d["ready"] is True and d["workers"] == 12
    def set_cluster(**kw): state["c"] = kw
    yield clock, set_cluster
    A._READY.update(at=0.0, body=None)


def _late(by=10, held=True, workers=12):
    return {"leader_held": held, "hb_age_s": leader.HB_STALE_S + by, "leader_job_workers": workers}


def test_a_late_heartbeat_on_a_live_leader_keeps_the_cached_ready(follower):
    clock, set_cluster = follower
    clock.off += 3; set_cluster(**_late(10))
    for call in (A.ready, A._ready_cached):
        r = call(); d = json.loads(r.body)
        assert r.status_code == 200 and d["ready"] is True, d
        assert d["workers_source"] == "leader_stale" and d["workers"] == 12 and 2.5 <= d["age_s"] <= 10, d


def test_healthy_traffic_never_sees_a_503_during_a_blip(follower):
    clock, set_cluster = follower
    set_cluster(**_late(5))
    codes = []
    for _ in range(36):
        clock.off += 1; codes.append(A.ready().status_code)
    assert codes == [200] * 36, codes


def test_an_unreadable_heartbeat_file_with_the_lock_held_is_a_blip_too(follower):
    clock, set_cluster = follower
    clock.off += 2; set_cluster(leader_held=True, hb_age_s=None, leader_job_workers=None)
    assert A.ready().status_code == 200


def test_a_dead_leader_is_not_ready(follower):
    clock, set_cluster = follower
    clock.off += 3; set_cluster(**_late(10, held=False))   # lock released: the leader process is gone
    r = A.ready(); d = json.loads(r.body)
    assert r.status_code == 503 and d["ready"] is False and d["workers"] == 0, d
    assert A._READY["body"] is None


def test_a_heartbeat_far_past_stale_is_not_a_blip(follower):
    clock, set_cluster = follower
    clock.off += 3; set_cluster(**_late(A.LEADER_BLIP_GRACE_S + 1))
    assert A.ready().status_code == 503
    A._READY.update(at=0.0, body=None)
    set_cluster(**_late(100))   # the AG-35 case
    assert A.ready().status_code == 503


def test_a_blip_ends_when_the_cache_itself_goes_stale(follower):
    clock, set_cluster = follower
    set_cluster(**_late(5))
    clock.off += A.LEADER_BLIP_CACHE_S - 5
    assert A.ready().status_code == 200
    clock.off += 10   # nothing could refresh the cache during the blip: it is now too old to vouch for the box
    r = A.ready()
    assert r.status_code == 503 and json.loads(r.body)["ready"] is False


def test_recovery_returns_to_the_leaders_own_count(follower):
    clock, set_cluster = follower
    clock.off += 3; set_cluster(**_late(10))
    assert json.loads(A.ready().body)["workers_source"] == "leader_stale"
    clock.off += 3; set_cluster(leader_held=True, hb_age_s=2, leader_job_workers=7)
    d = json.loads(A.ready().body)
    assert d["ready"] is True and d["workers"] == 7 and d["workers_source"] == "leader"


def test_a_refresh_during_a_blip_keeps_the_cache(follower):
    """The background refresh used to wipe the cache when it ran inside the blip, so the next probe recomputed a 503."""
    clock, set_cluster = follower
    clock.off += 6; set_cluster(**_late(10))
    code, body = A._ready_compute()
    assert code == 200 and body["ready"] is True and body["workers_source"] == "leader_stale", body
    assert A._READY["body"] is not None
    assert A.ready().status_code == 200


def test_no_cached_ready_means_no_grace(follower):
    """A box that has never been ready (or was just found not ready) gets no benefit of the doubt."""
    clock, set_cluster = follower
    A._READY.update(at=0.0, body=None)
    set_cluster(**_late(10))
    code, body = A._ready_compute()
    assert code == 503 and body["ready"] is False and body["workers"] == 0
    assert A.ready().status_code == 503


def test_a_leader_reporting_zero_workers_is_not_a_blip(follower):
    clock, set_cluster = follower
    clock.off += 3; set_cluster(leader_held=True, hb_age_s=2, leader_job_workers=0)   # fresh heartbeat, honestly 0 workers
    assert A.ready().status_code == 503
