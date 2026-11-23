"""CLAUDE_MASTER_ALL_e2faa77a Step 1 NEW-08: the opt-out hook (NEW-07) must never suppress the workspace's own people. A member, student,
team user or the owner answering the coach bot with "No" / "stop" by email or SMS keeps getting coach replies: suppression, the leads
table and the queue are unchanged. A lead / prospect's "please stop" still suppresses, marks do_not_contact and rejects pending items."""
import json
import time
import uuid

import pytest

from operator_ai import db, erasure, lead_search, tenancy

PW = "correct-horse-battery-1"
MEMBER_EMAIL = "member.ana@example.invalid"
STUDENT_EMAIL = "student.ben@example.invalid"
TEAM_EMAIL = "team.cara@example.invalid"
MEMBER_PHONE = "+447700900123"
LEAD_EMAIL = "lead.dan@example.invalid"


@pytest.fixture
def ws():
    with db.use(db.DB): db.init()
    t = f"n08{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "NEW08 Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        from operator_ai import channels
        channels.init() if hasattr(channels, "init") else None
        db.x("INSERT INTO users(username, role, display, pw, demo) VALUES(?,?,?,?,0)", (MEMBER_EMAIL, "member", "Ana", "x"))
        db.x("INSERT INTO users(username, role, display, pw, demo) VALUES(?,?,?,?,0)", (TEAM_EMAIL, "team", "Cara", "x"))
        db.x("INSERT INTO students(name, email, demo) VALUES(?,?,0)", ("Ben", STUDENT_EMAIL))
        db.x("INSERT INTO channel_links(channel, external_id, username, code, created, linked) VALUES('sms',?,?,?,?,?)",
             (MEMBER_PHONE, MEMBER_EMAIL, "C0DE01", time.time(), time.time()))
        lid = db.x("INSERT INTO leads(name, email, status, answers, created) VALUES(?,?,?,?,?)",
                   ("Dan", LEAD_EMAIL, "new", json.dumps({"email": LEAD_EMAIL}), time.time()))
        db.enqueue(None, "outreach", "opener", "email (approval needed)", LEAD_EMAIL, "First message to Dan", "Hi Dan",
                   meta={"prospect_facing": True, "lead_id": lid, "outreach": True})
        yield {"lead": lid}


def _state():
    return (json.dumps([dict(r) for r in db.q("SELECT id, status FROM leads ORDER BY id")]),
            json.dumps([dict(r) for r in db.q("SELECT id, status FROM queue ORDER BY id")]))


@pytest.mark.parametrize("channel, sender", [("email", MEMBER_EMAIL), ("email", STUDENT_EMAIL), ("email", TEAM_EMAIL), ("sms", MEMBER_PHONE),
                                             ("email", "boss")])
@pytest.mark.parametrize("text", ["No", "stop", "No thanks"])
def test_new08_member_no_is_not_opt_out(ws, channel, sender, text):
    before = _state()
    assert lead_search.on_inbound_reply(channel, sender, text) is False
    assert _state() == before
    assert not erasure.is_erased(sender)


def test_new08_a_leads_stop_still_suppresses(ws):
    assert lead_search.on_inbound_reply("email", LEAD_EMAIL, "Please stop") is True
    assert db.q("SELECT status FROM leads WHERE id=?", (ws["lead"],), one=True)["status"] == "do_not_contact"
    assert {r["status"] for r in db.q("SELECT status FROM queue WHERE json_extract(meta,'$.lead_id')=?", (ws["lead"],))} == {"rejected"}
    assert erasure.is_erased(LEAD_EMAIL)


def test_new08_an_unknown_sender_is_not_suppressed(ws):
    """Not a lead, not a prospect we wrote to: nothing to opt out of, so nothing is written."""
    before = _state()
    assert lead_search.on_inbound_reply("email", "stranger@example.invalid", "stop") is False
    assert _state() == before and not erasure.is_erased("stranger@example.invalid")


def test_new08_member_keeps_getting_coach_replies_after_saying_no(ws, monkeypatch):
    from operator_ai import channels
    seen = []
    monkeypatch.setattr(channels, "handle_update", lambda upd: seen.append(upd) or {"ok": True})
    channels.email_inbound({"from": MEMBER_EMAIL, "subject": "", "text": "No"})
    assert seen and not erasure.is_erased(MEMBER_EMAIL)
