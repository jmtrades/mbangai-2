"""LAUNCH_TODAY L-02 (sweep E-07 / NEW-17): "Template fallback (AI unavailable)" never reaches a member deliverable or the queue.

On 062cbe0b the roles prepended roles.core.FALLBACK_NOTE when the AI couldn't write a piece and saved / queued it; the test member's
Offer builder deliverable and a prospect follow-up draft carried it, and a follow-up could be drafted for a lead never contacted.
CONTROLLED: member workspaces, OPERATOR_DISABLE_LLM=1, no network."""
import json
import time

import pytest

from operator_ai import credits, db, mbang, outbound_filter as OF, tenancy
from operator_ai.roles import core
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_edge_cases import boss  # noqa: F401

FB = core.FALLBACK_NOTE + "# Offer\n\nYour offer, assembled from the template."


@pytest.fixture(autouse=True)
def _no_ai(monkeypatch):
    monkeypatch.setenv("OPERATOR_DISABLE_LLM", "1")


def test_filter_names_fallback_and_filler():
    assert OF.check(FB) == "fallback" and OF.is_fallback(FB)
    assert OF.check("") == "empty" and OF.check("Hi there, lorem ipsum") == "filler"
    assert OF.check("Hi Sam, a quick follow-up on the call notes I sent on Monday.") is None


def test_L02_no_fallback_outbound(app, boss):
    c, ten = owner(app)
    with tenancy.use(ten):
        assert tenancy.is_client()
        mbang.init()
        with pytest.raises(OF.NoDraft):   # every role path saves through mbang.save (roles.core.save -> mbang.save)
            core.save({"username": "ex-boss"}, "offer", "Offer builder", "build my offer", FB)
        with pytest.raises(OF.NoDraft):
            mbang.save("ex-boss", "offer", "Offer builder", "build my offer", FB, [], {}, None, False)
        assert not db.q("SELECT 1 FROM deliverables WHERE markdown LIKE '%AI unavailable%'")
        qid = db.enqueue(None, "outreach", "follow-up day 3", "email (approval needed)", "qa@example.test", "Follow-up", FB,
                         meta={"prospect_facing": True})
        assert qid is None
        assert not db.q("SELECT 1 FROM queue WHERE body LIKE '%AI unavailable%'")
        ok = db.enqueue(None, "outreach", "follow-up day 3", "email (approval needed)", "qa@example.test", "Follow-up",
                        "Hi Sam, a quick follow-up on the notes I sent. Would Tuesday suit for ten minutes?", meta={"prospect_facing": True})
        assert ok
    # the chat path: a build with the AI off ends without a template deliverable, and says it didn't finish
    r = c.post("/api/mbang/agent/threads", json={"text": "build my offer"})
    if r.status_code == 200:
        tid, mid = r.json()["id"], r.json()["message_id"]
        for _ in range(300):
            m = c.get(f"/api/mbang/agent/threads/{tid}/messages/{mid}").json()
            if m["meta"].get("status") != "running": break
            time.sleep(0.1)
        assert "AI unavailable" not in json.dumps(m) and "Template fallback" not in json.dumps(m)
    assert "AI unavailable" not in c.get("/api/queue").text
    with tenancy.use(ten):
        assert not db.q("SELECT 1 FROM deliverables WHERE markdown LIKE '%AI unavailable%'")


def test_L02_followup_requires_contact(app, boss):
    c, ten = owner(app)
    with tenancy.use(ten):
        lid = db.x("INSERT INTO leads(name, email, source, status, created) VALUES(?,?,?,?,?)",
                   ("QA TEST Lead", "qa-lead@example.test", "manual", "new", time.time()))
    r = c.post(f"/api/leads/{lid}/follow-up", json={})
    assert r.status_code == 409 and "Send the first message before a follow-up" in r.text, (r.status_code, r.text[:200])
    with tenancy.use(ten):
        assert not db.q("SELECT 1 FROM queue WHERE meta LIKE ?", (f'%"lead_id": {lid}%',))


def test_L02_existing_fallback_rows_cleaned(app, boss):
    c, ten = owner(app)
    with tenancy.use(ten):
        mbang.init()
        did = db.x("INSERT INTO deliverables(owner,skill,title,request,markdown,sources,meta,run_id,created,demo) VALUES(?,?,?,?,?,?,?,?,?,?)",
                   ("ex-boss", "offer", "Offer builder", "TEST DELETE ME", FB, "[]", "{}", 987654, time.time(), 0))
        qid = db.x("INSERT INTO queue(run_id, agent, kind, channel, recipient, subject, body, status, created, meta) VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (987654, "outreach", "follow-up", "email", "qa@example.test", "Follow-up", FB, "pending", time.time(), "{}"))
        credits.init() if hasattr(credits, "init") else None
        db.x("INSERT INTO credit_ledger(ts, kind, amount, bucket, username, ref, detail) VALUES(?,?,?,?,?,?,?)",
             (time.time(), "chat_quick", -7, "allowance", "ex-boss", "987654", "TEST DELETE ME charge for the fallback run"))
        first = OF.clean_existing()
        assert first["deliverables"] == 1 and first["queue"] == 1 and first["refunded"] == 7
        assert not db.q("SELECT 1 FROM deliverables WHERE id=?", (did,))
        assert db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"] == "rejected"
        assert db.q("SELECT 1 FROM credit_ledger WHERE amount=7 AND detail LIKE '%run 987654%'", one=True)   # the charge is given back
        again = OF.clean_existing()                                       # idempotent: nothing twice, no second refund
        assert again == {"deliverables": 0, "queue": 0, "refunded": 0, "runs": 0}   # C-04 adds the run-plan count
        assert OF.restore("deliverables", did) and db.q("SELECT 1 FROM deliverables WHERE id=?", (did,))   # reversible
    assert "AI unavailable" not in c.get("/api/queue").text
