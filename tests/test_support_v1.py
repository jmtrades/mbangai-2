"""attribution-v1 step 3: member help requests + the owner's one support queue (operator_ai/support.py).
Nothing is sent anywhere: replies are rows in the member's own workspace, nudges are pending approval-queue items."""
import json, time, uuid
import pytest
from operator_ai import db, tenancy, support as S
from tests.exec_fakes import net, OWNER  # noqa: F401
from tests.test_api_exec import app, P, PW  # noqa: F401
from tests.test_owner_command import boss, owner  # noqa: F401

def _fresh(boss):
    r = boss.get("/api/owner/support/queue?fresh=1"); assert r.status_code == 200, r.text; return r.json()

def test_member_asks_for_help_and_gets_an_approved_in_app_reply(app, boss):
    c, tid = owner(app)
    assert c.get("/api/owner/support/queue").status_code in (401, 403)
    assert c.post("/api/owner/support/act", json={"key": "x", "action": "resolve"}).status_code in (401, 403)
    assert c.post("/api/support/ticket", json={"kind": "nope", "text": "hi there"}).status_code == 400
    r = c.post("/api/support/ticket", json={"kind": "human", "text": "My funnel page will not publish, please help", "page": "funnels"})
    assert r.status_code == 200, r.text; t = r.json(); assert t["sla_hours"] == 4
    q = _fresh(boss)
    it = next(x for x in q["items"] if x["key"] == f"{tid}:t:{t['id']}")
    assert it["kind"] == "human" and it["label"] == "Wants a person" and it["sla"] in ("ok", "due_soon") and it["suggested_reply"]
    assert c.get("/api/support/mine").json()["items"][0]["reply"] is None          # nothing reaches the member before the owner acts
    r = boss.post("/api/owner/support/act", json={"key": it["key"], "action": "reply", "text": "Fixed it, try publishing again now."})
    assert r.status_code == 200, r.text
    assert "Nothing was emailed" in r.json()["note"]
    m = c.get("/api/support/mine").json(); assert m["unseen"] == 1
    assert m["items"][0]["reply"] == "Fixed it, try publishing again now." and m["items"][0]["status"] == "answered"
    assert c.post("/api/support/seen").status_code == 200 and c.get("/api/support/mine").json()["unseen"] == 0
    assert not any(x["key"] == it["key"] for x in _fresh(boss)["items"])           # done items leave the queue

def test_thumbs_down_error_and_quiet_land_in_the_one_queue(app, boss):
    c, tid = owner(app)
    t = tenancy.get(tid); now = time.time()
    with tenancy.use(t):
        th = db.x("INSERT INTO threads(username, title) VALUES(?,?)", (f"cc-member", "t"))
        db.x("INSERT INTO messages(thread_id, role, text, meta, created) VALUES(?,?,?,?,?)", (th, "user", "write my ad", "{}", now - 20 * 86400))
        bad = db.x("INSERT INTO messages(thread_id, role, text, meta, created) VALUES(?,?,?,?,?)", (th, "assistant", "an answer",
                   json.dumps({"agent": 1, "status": "done", "feedback": {"rating": -1, "note": "did not answer my question", "at": now}}), now - 3600))
        err = db.x("INSERT INTO messages(thread_id, role, text, meta, created) VALUES(?,?,?,?,?)", (th, "assistant", "",
                   json.dumps({"agent": 1, "status": "error"}), now - 7200))
    keys = {x["key"]: x for x in _fresh(boss)["items"] if x["tid"] == tid}
    assert keys[f"{tid}:d:{bad}"]["summary"] == "did not answer my question"
    assert keys[f"{tid}:e:{err}"]["kind"] == "error"
    quiet = [x for x in keys.values() if x["kind"] == "quiet"]; assert quiet and "20 days" in quiet[0]["summary"]
    r = boss.post("/api/owner/support/act", json={"key": f"{tid}:d:{bad}", "action": "reply"})   # suggested text, owner's explicit tap
    assert r.status_code == 200, r.text
    fu = c.get("/api/support/mine").json()["items"]
    assert any(i["kind"] == "followup" and "didn't help" in (i["reply"] or "") for i in fu)
    assert boss.post("/api/owner/support/act", json={"key": f"{tid}:e:{err}", "action": "nudge"}).status_code == 400   # only check-ins nudge
    assert boss.post("/api/owner/support/act", json={"key": f"{tid}:e:{err}", "action": "resolve"}).status_code == 200

def test_missed_checkin_nudge_goes_to_the_approval_queue_not_out(app, boss):
    k = uuid.uuid4().hex[:6]
    with db.use(db.DB):
        sid = db.x("INSERT INTO students(name,email,stage,last_checkin,demo) VALUES(?,?,?,?,1)", (f"Demo Student {k}", f"demo-{k}@example.invalid", "launch", "2020-01-01"))
        db.x("INSERT INTO checkins(student_id,week,outreach,calls_booked,calls_shown,clients,revenue,mood,demo) VALUES(?,?,?,?,?,?,?,?,1)", (sid, "2020-01-01", 1, 0, 0, 0, 0, 2))
    q = _fresh(boss)
    it = next((x for x in q["items"] if x["kind"] == "checkin" and x["context"].get("student_id") == sid), None)
    assert it, [x["summary"] for x in q["items"] if x["kind"] == "checkin"][:5]
    assert it["suggested_reply"].startswith("Demo,") and it["actions"] == ["nudge", "resolve"]
    assert boss.post("/api/owner/support/act", json={"key": it["key"], "action": "reply"}).status_code == 400
    r = boss.post("/api/owner/support/act", json={"key": it["key"], "action": "nudge"}); assert r.status_code == 200, r.text
    with db.use(db.DB):
        row = db.q("SELECT * FROM queue WHERE id=?", (r.json()["queue_id"],), one=True)
    assert row["agent"] == "accountability" and row["kind"] == "check-in nudge" and row["status"] in ("pending", "blocked_guardrail") and row["demo"] == 1
    assert "approve it there" in r.json()["note"]
    assert not any(x["key"] == it["key"] for x in _fresh(boss)["items"])

def test_known_issue_banner_and_matching_reply(app, boss):
    c, tid = owner(app)
    assert c.post("/api/owner/support/issues", json={"title": "x"}).status_code in (401, 403)
    r = boss.post("/api/owner/support/issues", json={"title": "Funnel publishing is slow today", "body": "Publishing funnels can take ten minutes."})
    assert r.status_code == 200; iid = r.json()["id"]
    assert any(i["id"] == iid for i in c.get("/api/support/status").json()["issues"])
    t = c.post("/api/support/ticket", json={"kind": "bug", "text": "publishing my funnel is stuck"}).json()
    it = next(x for x in _fresh(boss)["items"] if x["key"] == f"{tid}:t:{t['id']}")
    assert it["known_issue"] == "Funnel publishing is slow today" and "known issue" in it["suggested_reply"]
    assert boss.post("/api/owner/support/issues", json={"id": iid, "status": "resolved"}).status_code == 200
    assert not any(i["id"] == iid for i in c.get("/api/support/status").json()["issues"])

def test_typed_ticket_carries_honest_sla_scope_and_escalation(app, boss, monkeypatch):
    """Package 56: category/severity/scope on a ticket; with no staffed hours the member gets an honest 'no promise', the owner queue
    shows it as unavailable_staffing escalated to the owner; a member can't raise event-customer tickets; bad types are rejected."""
    c, tid = owner(app)
    assert c.post("/api/support/ticket", json={"kind": "human", "text": "refund please", "category": "money"}).status_code == 400
    assert c.post("/api/support/ticket", json={"kind": "human", "text": "refund please", "severity": "asap"}).status_code == 400
    ev = c.post("/api/support/ticket", json={"kind": "human", "text": "an event customer asks for a refund", "scope": "customer_event", "category": "refund"})
    assert ev.status_code == 200 and ev.json()["scope"] == "customer_event"                                 # the workspace owner's team raises these
    assert all(m["id"] != ev.json()["id"] for m in c.get("/api/support/mine").json()["items"])             # and they never appear in the member-scope list
    monkeypatch.setattr(S, "hours_from_settings", lambda: S.Hours(staffed=False))
    r = c.post("/api/support/ticket", json={"kind": "human", "text": "I was charged twice for the challenge", "category": "billing", "severity": "urgent"})
    assert r.status_code == 200, r.text; t = r.json()
    assert t["category"] == "billing" and t["severity"] == "urgent" and t["scope"] == "platform_member"
    assert t["sla"]["state"] == "unavailable_staffing" and t["sla"]["due_at"] is None and "won't promise a time" in t["message"]
    it = next(x for x in _fresh(boss)["items"] if x["key"] == f"{tid}:t:{t['id']}")
    assert it["sla"] == "unavailable_staffing" and it["escalation"] == "owner" and it["category"] == "billing" and it["severity"] == "urgent"
    monkeypatch.setattr(S, "hours_from_settings", lambda: S.Hours(days=(0, 1, 2, 3, 4, 5, 6), open_h=0, close_h=24, roster={"technical": "ops"}))
    t2 = c.post("/api/support/ticket", json={"kind": "bug", "text": "the workbook download link is broken", "severity": "emergency"}).json()
    assert t2["category"] == "technical" and t2["sla"]["assigned_to"] == "ops" and t2["sla"]["escalate_to"] == "owner" and t2["sla"]["target_minutes"] == 0
    it2 = next(x for x in _fresh(boss)["items"] if x["key"] == f"{tid}:t:{t2['id']}")
    assert it2["escalation"] == "owner" and it2["assigned_to"] == "ops"
    mine = c.get("/api/support/mine").json()["items"]
    assert {m["id"] for m in mine} >= {t["id"], t2["id"]} and all(m["category"] for m in mine if m["id"] in (t["id"], t2["id"]))

def test_sla_order_and_states():
    now = 1_000_000.0
    assert S._sla(now, "human", now)[1] == "ok"
    assert S._sla(now - 3 * 3600, "human", now)[1] == "due_soon"
    assert S._sla(now - 5 * 3600, "human", now)[1] == "breached"
    assert S.SLA_H["human"] < S.SLA_H["bug"] < S.SLA_H["stuck"] <= S.SLA_H["thumbs_down"]
