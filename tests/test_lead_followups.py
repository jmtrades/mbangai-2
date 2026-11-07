"""'Follow up with my leads who haven't replied in N days' creates a real daily job; running it drafts follow-ups into the approval queue only."""
import json, time
from operator_ai import lead_followups as LF, agent_schedules as AS
from tests.test_parity_v3 import client, _no_ai
from tests.test_agent import turn

def test_parse():
    assert LF.days("Follow up with my leads who haven't replied in 3 days") == 3
    assert LF.days("Every morning follow up with any leads who have not responded for 2 weeks") == 14
    assert LF.days("Write me 3 hooks") is None
    p = AS.parse("Follow up with my leads who haven't replied in 5 days")
    assert p and p["kind"] == "lead_followups" and p["days"] == 5 and p["freq"] == "daily"

def test_schedule_runs_and_queues_drafts_only(monkeypatch):
    _no_ai(monkeypatch); c = client("owner")
    from operator_ai import db
    now = time.time(); old = now - 6 * 86400
    stale = db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,1)",
                 ("Demo Lead Old", "old@example.com", "qa", "", json.dumps({"revenue": "10k"}), 60, "warm", "new", old))
    fresh = db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,1)",
                 ("Demo Lead New", "new@example.com", "qa", "", "{}", 60, "warm", "new", now - 3600))
    done = db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,1)",
                ("Demo Lead Replied", "rep@example.com", "qa", "", "{}", 60, "warm", "replied", old))
    tid, m = turn(c, "Follow up with my leads who haven't replied in 3 days")
    assert m["meta"]["status"] == "done", m["text"]
    sch = [e for e in m["meta"]["events"] if e.get("kind") == "schedule"]
    assert sch and sch[0]["schedule"]["kind"] == "lead_followups", m["text"]
    assert "nothing is sent" in m["text"].lower()
    sid = sch[0]["schedule"]["id"]
    sent0 = db.q("SELECT COUNT(*) n FROM queue WHERE status='sent'", one=True)["n"]
    u = dict(db.q("SELECT * FROM users WHERE role='owner' LIMIT 1", one=True))
    from operator_ai import mbang   # Package 14: a follow-up adds a REAL asset the member has; this owner has one built piece to offer
    mbang.save(u["username"], "webinar", "DEMO Calm pets training outline", "build my webinar",
               "# DEMO Calm pets training\n\nA 40-minute DEMO training on the three habits that settle an anxious dog at home, with the week-one checklist.", [], {"demo": True}, None, True)
    AS.run(u, sid, manual=True)
    rows = [r for r in db.q("SELECT * FROM queue WHERE agent='sales' AND kind LIKE 'follow-up (no reply%'")]
    ids = {json.loads(r["meta"])["lead_id"] for r in rows}
    assert stale in ids and fresh not in ids and done not in ids
    assert all(r["status"] in ("pending", "blocked_guardrail") for r in rows)
    for r in rows:   # value-led, never an empty chaser; the asset offered is the one that exists
        assert "just checking" not in r["body"].lower() and "DEMO Calm pets training outline" in r["body"], r["body"]
        assert json.loads(r["meta"])["asset_key"].startswith("deliverable:")
    assert LF.state(stale)["status"] == "open" and LF.state(stale)["last_sent_key"] == json.loads(rows[0]["meta"])["asset_key"]
    assert db.q("SELECT COUNT(*) n FROM queue WHERE status='sent'", one=True)["n"] == sent0
    AS.run(u, sid, manual=True)   # second run: the waiting draft is not duplicated
    assert len(db.q("SELECT id FROM queue WHERE kind LIKE 'follow-up (no reply%'")) == len(rows)
    AS.run(u, sid, manual=True, now=time.time() + 10 * 86400)   # ten days on, still pending: a waiting draft of ANY age blocks a new one
    mine = [r for r in db.q("SELECT meta FROM queue WHERE kind LIKE 'follow-up (no reply%'") if json.loads(r["meta"])["lead_id"] == stale]
    assert len(mine) == 1   # (other DEMO leads in this workspace are now stale too and get their first draft; this lead gets no second one)

def test_combined_message_creates_both(monkeypatch):
    _no_ai(monkeypatch); c = client("owner")
    _, m = turn(c, "Hold me accountable: every Monday at 9am give me my numbers summary and follow up with my leads who haven't replied in 4 days")
    kinds = [e["schedule"]["kind"] for e in m["meta"]["events"] if e.get("kind") == "schedule"]
    assert "lead_followups" in kinds and len(kinds) == 2, (kinds, m["text"])
