"""CLAUDE_MASTER_COMPLETE_f630ce8f NEW-04 (F-18): the do-not-contact / erasure check fails CLOSED. If action_safety.never_contact raises,
lead_search.find inserts nothing for that row, writes one ops alert (exception class only) and drafts no opener."""
import uuid
import pytest
from operator_ai import tenancy, db, lead_search, prospect_finder, action_safety, ops_alerts

PW = "correct-horse-battery-1"
ROW = {"name": "Coach Ana | Online Fitness Coach", "handle": "coachana", "platform": "instagram", "url": "https://www.instagram.com/coachana/",
       "email": "ana@example.invalid", "fit": 70, "niche_match": True, "reasons": ["online fitness coach"]}


@pytest.fixture
def ws(monkeypatch):
    with db.use(db.DB): db.init()
    t = f"n04{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "NEW04 Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    monkeypatch.setattr(prospect_finder, "find", lambda icp, plats, limit=10, enrich_pages=False, search=None: [dict(ROW)])
    with tenancy.use(t):
        yield t


def test_a_failing_suppression_check_inserts_nothing_and_alerts(ws, monkeypatch):
    alerts = []
    monkeypatch.setattr(ops_alerts, "alert", lambda k, t, now=None: alerts.append((k, t)) or {"sent": [], "skipped": None})
    def boom(*a, **k): raise RuntimeError("database is locked: secret-path")
    monkeypatch.setattr(action_safety, "never_contact", boom)
    q0 = len(db.q("SELECT id FROM queue"))
    out = lead_search.find("online fitness coaches", n=1, user={"username": "boss"}, save=True, search_fn=lambda *a, **k: [])
    assert not db.q("SELECT id FROM leads WHERE source LIKE 'Lead search:%'"), "a prospect was inserted although the check failed"
    assert out["saved"] == [] and out["openers"] == []
    assert len(db.q("SELECT id FROM queue")) == q0                                 # no opener drafted
    assert len(alerts) == 1 and "RuntimeError" in alerts[0][1] and "secret-path" not in alerts[0][1], alerts
    assert "do-not-contact" in out["message"]
