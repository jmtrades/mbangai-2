"""honesty1 (3 Nov 2026): (1) /ready, /api/jobs and the command-centre tile report the LEADER's job workers whichever worker
answers (a follower used to say 0 and /ready went 503); a stale heartbeat honestly reads 0. (2) /ready shows whether ad writes
are possible (Meta read-only + platform kill switch). (3) The owner lockdown path (meta_read_only on + kill switch on) refuses
every write before any network call."""
import pytest
from operator_ai import leader

def _cluster(age=2.0, n=12, held=True):
    return lambda: {"leader_held": held, "leader_pid": 4242, "hb_age_s": age, "leader_job_workers": n, "ok": held and n > 0}

def test_follower_reports_the_leaders_job_workers(monkeypatch):
    from operator_ai import app as A
    monkeypatch.setattr(leader, "role", lambda: "follower"); monkeypatch.setattr(leader, "is_leader", lambda: False)
    monkeypatch.setattr(A.jobs, "alive", lambda: 0)
    monkeypatch.setattr(leader, "cluster", _cluster())
    assert A._job_workers() == (12, "leader")
    m = A._sys_metrics(); assert m["job_workers"] == 12 and m["job_workers_source"] == "leader"
    r = A.ready(); import json; d = json.loads(r.body)
    assert d["workers"] == 12 and d["workers_source"] == "leader"
    monkeypatch.setattr(A.db, "q", lambda *a, **k: [])   # /api/jobs counts; no jobs table needed for the workers field
    assert A.api_jobs(u={})["workers"] == 12

def test_stale_or_missing_leader_heartbeat_reads_zero(monkeypatch):
    from operator_ai import app as A
    monkeypatch.setattr(leader, "role", lambda: "follower"); monkeypatch.setattr(leader, "is_leader", lambda: False)
    monkeypatch.setattr(A.jobs, "alive", lambda: 0)
    monkeypatch.setattr(leader, "cluster", _cluster(age=leader.HB_STALE_S + 100))
    assert A._job_workers() == (0, "leader_stale")
    monkeypatch.setattr(leader, "cluster", _cluster(held=False))
    assert A._job_workers() == (0, "leader_stale")
    import json; d = json.loads(A.ready().body); assert d["workers"] == 0 and d["ready"] is False

def test_leader_counts_its_own_workers(monkeypatch):
    from operator_ai import app as A
    monkeypatch.setattr(leader, "role", lambda: "leader"); monkeypatch.setattr(A.jobs, "alive", lambda: 7)
    monkeypatch.setattr(leader, "cluster", _cluster(n=99))
    assert A._job_workers() == (7, "self")

def test_ready_shows_ad_write_state(monkeypatch):
    from operator_ai import app as A, spend_guard as SG
    from operator_ai.live import meta as LM
    monkeypatch.setattr(LM, "read_only", lambda: True); monkeypatch.setattr(SG, "frozen", lambda tid=None: True)
    s = A._live_status(); assert s["meta_read_only"] is True and s["ad_writes_frozen"] is True
    monkeypatch.setattr(LM, "read_only", lambda: False); monkeypatch.setattr(SG, "frozen", lambda tid=None: False)
    s = A._live_status(); assert s["meta_read_only"] is False and s["ad_writes_frozen"] is False

@pytest.mark.real_guard
def test_owner_lockdown_refuses_every_write_without_a_network_call(monkeypatch):
    import os
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    from operator_ai import settings, config, spend_guard as SG
    from operator_ai.live import meta as LM, net
    TestClient(app).__enter__()   # creates the temp data dir's tables
    SG._CFG.update(mt=None, v=None)
    calls = []
    monkeypatch.setattr(net, "request", lambda *a, **k: calls.append(a) or (_ for _ in ()).throw(AssertionError("network")))
    settings.put("meta_read_only", True, "honesty1-test"); SG.set_config("honesty1-test", frozen_all=True)
    try:
        assert LM.read_only() and SG.frozen()
        with pytest.raises(SG.Blocked): SG.require("honesty1-test:POST act/campaigns")
        with pytest.raises(SG.Blocked) as e:
            SG.register("meta", "honesty1-test", "scale", {"daily_budget": 10}, risk="spend", amount_after=10, delta=1, pct=10,
                        account="act_TESTONLY", mode="live", by="honesty1-test")
        assert e.value.kind == "frozen"
        with pytest.raises(LM.MetaReadOnly): LM.MetaClient("test-only-not-a-token").post("act_TESTONLY/campaigns", status="PAUSED")
        assert calls == []
    finally:
        settings.put("meta_read_only", True, "honesty1-test")
        try: os.remove(os.path.join(config.DATA_DIR, "ad_safety.json"))
        except OSError: pass
        SG._CFG.update(mt=None, v=None)
