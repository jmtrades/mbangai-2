"""Round on 0811935b. P-3: sandbox_check 'book' waits for the approved action to finish, then reads the appointment back BY the id it
returned, and the appointment title starts MBANG-TEST. P-1: the 'followups' step makes one MBANG-TEST contact that qualifies (tagged
needs-follow-up) and requires exactly one pending draft for it, greeting its real first name; nothing is sent. Run on the stand-in."""
from operator_ai import db, crm_followups as CF
from tests.test_s15_sandbox_check import env, _check  # noqa: F401  (same harness as S15)
from tests.standins import ghl as SG


def test_p3_book_reads_back_by_id_and_title_is_mbang_test(env):
    from tests import sbx_kit as K
    g = env["s"].ghl
    K.connect_ghl(calendar_id=SG.CAL)
    SC, chk = _check(env, OPERATOR_TEST_GHL_CALENDAR_ID=SG.CAL)
    assert chk.run() == 0, "\n".join(env["out"])
    ev = {s: e for s, r, e in chk.rows}
    booked = g.bodies("POST", "/calendars/events/appointments")
    assert booked and all(str(b.get("title") or "").startswith("MBANG-TEST") for b in booked), [b.get("title") for b in booked]
    gets = [r["path"] for r in g.requests if r["method"] == "GET" and r["path"].startswith("/calendars/events/appointments/")]
    assert gets and "done; GET /calendars/events/appointments/" in ev["book"] and "title='MBANG-TEST" in ev["book"], ev["book"]
    # P-1: one qualifying contact, exactly one draft for it, real first name, nothing sent
    fu = [c for c in g.contacts.values() if (c.get("email") or "") == f"test+{chk.n}fu@example.invalid"]
    assert len(fu) == 1 and "needs-follow-up" in [t.lower() for t in fu[0]["tags"]] and not fu[0].get("phone")
    assert "drafts for it: 1 (want 1), greets 'Hi Priya,'=True" in ev["followups"], ev["followups"]
    with db.use(db.DB):
        rows = db.q("SELECT status, body FROM queue WHERE meta LIKE ?", (f'%"crm_contact_id": "{fu[0]["id"]}"%',))
    assert len(rows) == 1 and rows[0]["body"].startswith("Hi Priya,") and rows[0]["status"] == "rejected"
    assert g.sent("POST", "/conversations/messages") == []


def test_p1_tagged_contact_qualifies_even_when_added_today():
    class P:   # a minimal CRM: one contact added a minute ago and never written to, tagged by the owner for a follow-up
        name, label, kind = "ghl", "GoHighLevel", "GoHighLevel"
        def __init__(self, tags): self.c = {"id": "c1", "firstName": "MBANG-TEST Priya", "email": "test+1@example.invalid", "tags": tags,
                                            "dateAdded": "2099-01-01T00:00:00Z"}
        def stage_names(self): return {}
        def opportunities(self, status=None): return []
        def appointments(self, a, b): return []
        def contacts(self, limit=1000): return [self.c]
        def has_appointment(self, cid, ev): return False
        def stage_is(self, s, words): return False
        def is_example(self, c): return False
        def dnd(self, c): return False
        def display(self, c): return c["firstName"]
        def last_outbound(self, cid): return 0
    with db.use(db.DB):
        r0 = CF.sweep(P(["MBANG-TEST"]))
        r1 = CF.sweep(P(["MBANG-TEST", "needs-follow-up"]))
        body = db.q("SELECT body FROM queue WHERE id=?", (r1["queue_ids"][0],), one=True)["body"] if r1["queue_ids"] else ""
        db.x("UPDATE queue SET status='rejected' WHERE id IN (%s)" % ",".join("?" * len(r1["queue_ids"])), r1["queue_ids"]) if r1["queue_ids"] else None
    assert r0["drafted"] == 0 and r0["skipped_list"][0]["reason"] == "added recently, no first message yet"
    assert r1["drafted"] == 1 and body.startswith("Hi Priya,")
