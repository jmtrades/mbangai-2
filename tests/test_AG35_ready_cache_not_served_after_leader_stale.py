"""LAUNCH_MASTER P0-06 / AG-35: /ready cached a "ready" body for 5 s, so a job-worker leader that went stale inside that window was
still reported ready (the verifier's clean run: test_honesty1 'assert 12 == 0'). A cached "ready" is served only while the worker
source is still fresh. CONTROLLED: no network."""
import json

from operator_ai import app as A, leader
from tests.store_ready import needs_hydrated_store


@needs_hydrated_store
def test_AG35_ready_cache_not_served_after_leader_stale(monkeypatch):
    monkeypatch.setattr(leader, "role", lambda: "follower"); monkeypatch.setattr(leader, "is_leader", lambda: False)
    fresh = {"leader_held": True, "hb_age_s": 1, "leader_job_workers": 12}
    monkeypatch.setattr(leader, "cluster", lambda: fresh)
    monkeypatch.setattr(A.index, "get_index", lambda: type("I", (), {"N": 5})())
    A._READY.update(at=0.0, body=None)
    first = json.loads(A.ready().body)
    assert first["ready"] is True and first["workers"] == 12
    monkeypatch.setattr(leader, "cluster", lambda: {"leader_held": True, "hb_age_s": leader.HB_STALE_S + 100, "leader_job_workers": 12})
    second = A.ready()
    d = json.loads(second.body)
    assert d["workers"] == 0 and d["ready"] is False and second.status_code == 503, d
