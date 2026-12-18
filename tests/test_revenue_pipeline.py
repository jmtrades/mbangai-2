"""Revenue actions run against isolated workspace databases, never real recipients."""

import json
import time
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from operator_ai import autonomy, crm, db, growth_systems as G, lead_followups as LF
from operator_ai import operator_brain as B, revenue_pipeline as P, delivery_bridge
from operator_ai.adapters.ghl import LiveGHL
from tests.test_followup_lifecycle import ws, lead  # noqa: F401

OWNER = {"username": "principal", "role": "owner"}
NOW = time.time()
DAY = 86400


@pytest.fixture
def data(ws, monkeypatch):
    db.x(
        "CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, role TEXT)"
    )
    db.x("INSERT INTO users(username,role) VALUES('principal','owner')")
    monkeypatch.setattr(autonomy, "paused", lambda: False)
    monkeypatch.setattr(
        LF,
        "assets",
        lambda *a, **kw: [
            {"key": "guide", "kind": "link", "title": "https://product.invalid/guide"}
        ],
    )
    return ws


def prospect(i=0, age=7, status="new"):
    lid = lead("Jamie", f"jamie{i}@company.invalid", age, status)
    db.x("UPDATE leads SET demo=0,name='Jamie',score=? WHERE id=?", (i, lid))
    return lid


def queue():
    return db.q(
        "SELECT * FROM queue WHERE kind='follow-up (daily recovery)' ORDER BY id"
    )


def test_workspace_recovery_and_recheck(data):
    lid = prospect()
    prospect(1, 1)
    prospect(2, status="booked")
    prospect(3, status="opted_out")
    prospect(4, status="replied")
    lead("Demo", "demo@company.invalid")
    start = P.start(OWNER, "leads", NOW)
    jid = start["id"]
    assert start["status"] == "running"
    assert P.start(OWNER, "leads", NOW)["id"] == jid
    assert not B.check(jid, NOW + 100)
    (msg,) = queue()
    assert "https://product.invalid/guide" in msg["body"] and msg["status"] in db.OPEN
    meta = json.loads(msg["meta"])
    assert meta["lead_id"] == lid and P.delivery_allowed(meta, msg["recipient"])
    assert not P.delivery_allowed(meta, "other@company.invalid")
    db.x("UPDATE leads SET status='replied' WHERE id=?", (lid,))
    assert not P.delivery_allowed(meta, msg["recipient"])
    assert delivery_bridge._send_now(msg, msg["recipient"])["state"] == "skipped"
    B.check(jid, NOW + DAY)
    assert len(queue()) == 1
    B.stop(jid, "principal")
    assert queue()[0]["status"] == "rejected"


def test_batch_limit_score_priority_and_pause(data):
    for i in range(15):
        prospect(i)
    j = P.start(OWNER, "leads", NOW)
    assert len(queue()) == 10 and queue()[0]["recipient"] == "jamie14@company.invalid"
    B.pause(j["id"], "principal")
    B.tick_due(NOW + DAY)
    assert len(queue()) == 10
    B.resume(j["id"], "principal", now=NOW + DAY)
    B.tick_due(NOW + DAY)
    assert len(queue()) == 15 and len(set(r["recipient"] for r in queue())) == 15


def test_no_resources_or_permissions(data, monkeypatch):
    prospect()
    with pytest.raises(HTTPException):
        P.start(dict(OWNER, role="setter"), "leads")
    monkeypatch.setattr(LF, "assets", lambda *a, **kw: [])
    j = P.start(OWNER, "leads", NOW)
    assert not queue() and "resource" in j["timeline"][-1]["text"]
    monkeypatch.setattr(crm, "provider", lambda: None)
    with pytest.raises(HTTPException):
        P.start(OWNER, "crm")


def test_pipeline_respects_remote_replies_and_account_binding(data, monkeypatch):
    prospect()
    provider = crm.GHLProvider(SimpleNamespace(loc="test-location"))
    monkeypatch.setattr(crm, "provider", lambda: provider)
    monkeypatch.setattr(provider, "stage_names", lambda: {"s": "interested"})
    monkeypatch.setattr(
        provider,
        "opportunities",
        lambda status: [
            {"contactId": k, "pipelineStageId": "s", "monetaryValue": 50}
            for k in ["open", "dnd", "book", "inbound", "recent"]
        ],
    )
    monkeypatch.setattr(provider, "appointments", lambda *_: [])
    monkeypatch.setattr(provider, "has_appointment", lambda cid, events: cid == "book")
    monkeypatch.setattr(
        provider,
        "get",
        lambda cid: {
            "id": cid,
            "firstName": "Cam",
            "email": cid + "@company.invalid",
            "dnd": cid == "dnd",
        },
    )
    provider.a.latest_activity = lambda cid: (
        "inbound" if cid == "inbound" else "outbound",
        NOW - (1 if cid == "recent" else 4) * DAY,
    )
    j = P.start(OWNER, "crm", NOW)
    B.check(j["id"], NOW)
    (msg,) = queue()
    assert msg["recipient"] == "open@company.invalid"
    meta = json.loads(msg["meta"])
    assert P.delivery_allowed(meta, msg["recipient"])
    provider.a.latest_activity = lambda cid: ("inbound", NOW)
    assert not P.delivery_allowed(meta, msg["recipient"])
    provider.a.loc = "swapped"
    assert not P.delivery_allowed(meta, msg["recipient"])
    B.check(j["id"], NOW + DAY)
    assert len(queue()) == 1
    assert B.decisions(j["id"])[-1]["status"] == "waiting"


def test_inbound_wins_same_time_and_unknown_direction():
    rows = [
        {"lastMessageDirection": "outbound", "lastMessageDate": NOW},
        {"lastMessageDirection": "inbound", "lastMessageDate": NOW},
    ]
    stub = SimpleNamespace(loc="test", _req=lambda *a, **kw: {"conversations": rows})
    assert LiveGHL.latest_activity(stub, "x")[0] == "inbound"
    rows.append({})
    assert LiveGHL.latest_activity(stub, "x") is None


def test_enroll_once_and_booked_before_delivery(data, monkeypatch):
    lid = prospect()
    s = G.build_followup(OWNER, "Set up follow ups")
    row = {
        "id": lid,
        "name": "Jamie",
        "email": "  JAMIE0@company.invalid ",
        "phone": "+1 212 555 0123",
    }
    e = G.enroll(row, OWNER, s)
    assert len(e["queued"]) == 1
    assert (
        G.enroll(dict(row, id=None, email="jamie0@company.invalid"), OWNER, s) is None
    )
    assert (
        G.enroll(dict(row, id=None, email="", phone="+12125550123"), OWNER, s) is None
    )
    stored = db.q(
        "SELECT * FROM followup_enrollments WHERE id=?", (e["enrollment"],), one=True
    )
    late = stored["created"] + 2 * DAY
    assert len(G._advance(s, stored, OWNER, late)) == 1
    assert not G._advance(s, stored, OWNER, late)
    msg = db.q("SELECT * FROM queue WHERE id=?", (e["queued"][0],), one=True)
    assert G.delivery_allowed(json.loads(msg["meta"]), "email", msg["recipient"])
    db.x("UPDATE leads SET status='booked' WHERE id=?", (lid,))
    assert delivery_bridge._send_now(msg, msg["recipient"])["state"] == "skipped"
    assert not G.tick(late + 5 * DAY)
    assert (
        db.q("SELECT status FROM followup_enrollments", one=True)["status"] == "stopped"
    )
