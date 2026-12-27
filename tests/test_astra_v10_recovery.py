import pytest
from operator_ai import db, exec_hub, creative_jobs as jobs, attachment_review


def test_action():
    exec_hub._init()
    for key, stamp in (("DEMO stale", 1), ("DEMO recent", 9999)):
        db.x("INSERT INTO ex_actions(id,status,area,op,decided) VALUES(?,'running','email_send','send',?)", (key, stamp))
    exec_hub.recover_actions(10000)
    assert db.q("SELECT status FROM ex_actions WHERE id='DEMO stale'", one=True)["status"] == "unknown"
    assert db.q("SELECT status FROM ex_actions WHERE id='DEMO recent'", one=True)["status"] == "running"


@pytest.mark.parametrize("kind", ["image", "video"])
def test_stale(monkeypatch, kind):
    d = {k: dict(id=k, kind=kind, updated=stamp, status="generating", pending_hold="DEMO hold")
         for k, stamp in (("DEMO stale",1), ("DEMO recent", 9999))}
    d["DEMO film"] = dict(d["DEMO stale"], id="DEMO film", shots=[1])
    monkeypatch.setattr(jobs, "_load", lambda: d)
    monkeypatch.setattr(jobs, "_save", lambda data: None)
    recorded = []
    monkeypatch.setattr(jobs, "_release_studio", lambda jid: recorded.append(jid))
    monkeypatch.setattr(jobs, "_release_failed_slot", lambda jid, why: recorded.append(jid))
    monkeypatch.setattr(jobs.M, "finish_job", lambda sub, ok, why: recorded.append((sub["_hold"], ok)))
    jobs.sweep_stale(10000)
    jobs.sweep_stale(10000)
    assert d["DEMO stale"]["status"] == "failed"
    assert recorded.count(("DEMO hold", False)) == 1 and recorded.count("DEMO stale") == 2
    assert d["DEMO film"]["status"] == d["DEMO recent"]["status"] == "generating"


def test_screenshot():
    assert attachment_review.review_intent("Audit this ad screenshot. List the spelling and metric issues.")
    assert "visible metrics" in attachment_review._SYSTEM
    assert not attachment_review.review_intent("Build an image and review the copy")
