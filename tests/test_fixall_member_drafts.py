"""Fix-all 81b79317 P0-7: a real member's own drafts (welcome, plan, weekly report) were held by guardrails meant for the pitch demo
("$ figure not labelled DEMO") or for prospect copy (the name rule fired on the product name "MBang AI"), arrived with [First Name],
the member's own intake drafted a student-intake "Welcome aboard" email to themself, and the owner Support queue showed the held
flags as a Python list repr. All offline; a throwaway member workspace per test."""
import json, time, uuid
import pytest
from operator_ai import tenancy, db, guardrails as G

PW = "correct-horse-battery-1"


@pytest.fixture
def ws():
    with db.use(db.DB): db.init()
    t = f"md{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Member Drafts Co (TEST DELETE ME)", "client", owner_username="priya@example.invalid", owner_password=PW)
    with tenancy.use(t):
        yield t


def _row(qid): return db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)


def test_member_welcome_plan_and_report_are_pending_not_held(ws):
    w = db.enqueue(None, "onboarding", "welcome", "email", "priya@example.invalid", "Welcome to MBang AI",
                   "Hi [First Name],\n\nWelcome to MBang AI. Your plan is ready in the app.")
    p = db.enqueue(None, "mbang_ai", "Onboarding message", "email", "priya@example.invalid", "Your 30-day plan from MBang AI",
                   "Hey [Name], here is your 30-day plan. MBang AI drafted it from your answers.")
    r = db.enqueue(None, "mbang_ai", "Client report", "email", "client@example.invalid", "Your first weekly report",
                   "Dear [First Name],\n\nAd spend this week: $1,200 (from your ad account, 14 Nov).\nLeads: 31.")
    for qid in (w, p, r):
        row = _row(qid)
        assert row["status"] == "pending", (row["kind"], json.loads(row["meta"])["guardrail"]["flags"])
        assert "[First Name]" not in row["body"] and "[Name]" not in row["body"] and "[First Name]" not in row["subject"]
    assert _row(w)["body"].startswith("Hi there,")


def test_weekly_report_email_copy_is_pending_with_no_merge_field(ws):
    from operator_ai import weekly_report
    out = weekly_report.deliver({"username": "priya@example.invalid"}, manual=True)
    assert out["queue_id"], out
    row = _row(out["queue_id"])
    assert row["status"] == "pending" and "[First Name]" not in row["body"] and "[" not in row["subject"]


def test_demo_report_keeps_the_demo_label_rule(ws):
    qid = db.enqueue(None, "fulfilment", "client report", "email", "x@example.invalid", "Report", "Spend this week: $1,200", demo=True)
    assert _row(qid)["status"] == "blocked_guardrail"
    qid2 = db.enqueue(None, "fulfilment", "client report", "email", "x@example.invalid", "Report", "Spend this week: $1,200 (DEMO data)", demo=True)
    assert _row(qid2)["status"] == "pending"


def test_prospect_copy_naming_the_course_creator_is_still_held(ws):
    a = db.enqueue(None, "sales", "outreach", "email", "lead@example.invalid", "Quick idea", "I learned this from Jeremy Haynes and it works.")
    b = db.enqueue(None, "sales", "outreach", "email", "lead@example.invalid", "Quick idea", "I am Jeremy and I can fill your webinar.")
    # db.enqueue's scrub already replaces the creator's full name before the guard runs: the name never reaches the queued body
    assert "Haynes" not in _row(a)["body"] and "Jeremy" not in _row(a)["body"]
    assert G.check_item({"prospect_facing": True, "opener": False}, "Quick idea", "I learned this from Jeremy Haynes and it works.")["blocked"]
    assert G.check_item({"prospect_facing": True, "opener": False}, "Quick idea", "MBang AI and MBang taught me this.")["blocked"]
    assert _row(b)["status"] == "blocked_guardrail"   # impersonation in prospect copy is still held
    # bare "MBang" in a platform item is still the creator's name, not the product
    assert G.check_item({"prospect_facing": False, "opener": False}, "Hi", "MBang said this works.")["blocked"]
    assert not G.check_item({"prospect_facing": False, "opener": False}, "Hi", "MBang AI built your plan.")["blocked"]


def test_no_queue_body_has_a_merge_field(ws):
    # send-time templates ({first_name}) are filled per recipient by the sender and are left alone
    db.enqueue(None, "growth", "sequence", "email", "c@example.invalid", "Got it", "Hi {first_name}, thanks.")
    assert db.q("SELECT body FROM queue WHERE kind='sequence'", one=True)["body"] == "Hi {first_name}, thanks."
    db.enqueue(None, "mbang_ai", "Retention message", "email", "c@example.invalid", "Checking in", "Hi [first name], how are the sessions going?")
    db.enqueue(None, "mbang_ai", "Message", "sms", "c@example.invalid", "x", "Thanks [Client's Name] for the call.")
    assert not db.q("SELECT id FROM queue WHERE body LIKE '%[First Name]%' OR lower(body) LIKE '%[first name]%' OR body LIKE '%[Client''s Name]%'")


def test_support_row_shows_plain_words_not_a_list_repr(ws):
    qid = db.enqueue(None, "sales", "outreach", "email", "lead@example.invalid", "Quick idea", "I am Jeremy and I can fill your webinar.")
    a = db.q("SELECT detail FROM audit WHERE action='guardrail_blocked' AND target=?", (f"queue:{qid}",), one=True)
    d = json.loads(a["detail"])   # structured JSON, not "flags=['...']"
    assert "impersonation" in d["flags"] and d["plain"].startswith("Held: ") and "[" not in d["plain"]
    db.audit("onboarding", "guardrail_blocked", "queue:999", "welcome -> a@example.invalid (email) flags=['course provider personal name']")   # an old-format row
    from operator_ai import support
    t = tenancy.get(ws)
    rows = [x for x in support._scan_tenant(t, time.time(), []) if x["kind"] == "flag"]
    assert rows
    for x in rows:
        assert "[" not in x["summary"] and "['" not in x["summary"] and "flags=" not in x["summary"], x["summary"]
        assert x["summary"].startswith("Held: ")
    assert any("mentions the course creator's name" in x["summary"] for x in rows) and any("speaks as a real person" in x["summary"] for x in rows)
    legacy = G.audit_text("welcome -> a@example.invalid (email) flags=['course provider personal name', 'named third party']")
    assert legacy.startswith("Held: mentions the course creator's name") and "['" not in legacy and "[" not in legacy


def test_member_own_intake_gets_an_in_app_welcome_not_an_email(ws, monkeypatch):
    from operator_ai.agents import onboarding
    from operator_ai import notifications
    assert onboarding.member_self({"email": "Priya@example.invalid"}) == "priya@example.invalid"
    assert onboarding.member_self({"email": "a-client@example.invalid"}) is None
    out = onboarding.run({"name": "Priya", "email": "priya@example.invalid", "niche": "fitness coaching for dads", "offer": "12-week coaching"})
    assert not out.get("queued"), out.get("queued")
    assert not db.q("SELECT id FROM queue WHERE agent='onboarding' AND recipient='priya@example.invalid'")
    assert any("Welcome aboard" in n["title"] for n in notifications.items("priya@example.invalid"))
