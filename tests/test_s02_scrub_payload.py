"""S2 [BLOCKER] (sandbox wiring run, 1 Dec 2026): the name filter never alters outbound payloads, tags or approval-card text.

At 596beae5 the queue card read 'Send SMS to contact ...: "[course author] TEST: hello"' and '.../[course author]-test' while the
payload went out unchanged, and "add test+3@example.invalid to GHL tagged MBANG-TEST" created a contact with no tags (the user's
text was filtered to "[course author]-TEST" before the tag was parsed)."""
import json
import pytest
from operator_ai import db, exec_hub as hub, runtime
from tests import sbx_kit as K

FILTERED = "[course author]"


def _strings(x):
    if isinstance(x, str): yield x
    elif isinstance(x, dict):
        for v in x.values(): yield from _strings(v)
    elif isinstance(x, (list, tuple)):
        for v in x: yield from _strings(v)


@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner(); K.connect_ghl()
    monkeypatch.setattr(hub, "SYNC", True)
    with db.use(db.DB):
        for aid in ("email_send", "sms_send", "google_ads", "publish_site"): hub.set_practice(aid, True, K.OWNER)
    yield standins


def _row(xid):
    return db.q("SELECT * FROM ex_actions WHERE id=?", (xid,), one=True)


def test_scrub_never_touches_payload_or_card(env):
    g = env.ghl
    slot = next(s for day in g.free_slot_starts().values() for s in day)
    cases = [
        ("ghl_full", "message", {"contact_id": g.jane, "type": "SMS", "message": "MBang TEST: hello, it's a 12 o'clock check. Reply STOP to opt out."}, "/conversations/messages"),
        ("ghl_full", "message", {"contact_id": g.jane, "type": "Email", "subject": "MBang TEST subject", "message": "MBANG-TEST email body https://example.com/mbang-test"}, "/conversations/messages"),
        ("ghl_full", "book", {"calendar_id": K.SG.CAL, "contact_id": g.jane, "start": slot, "title": "MBANG-TEST strategy call (card)"}, "/calendars/events/appointments"),
        ("ghl_full", "tag", {"contact_id": g.jane, "tags": ["MBANG-TEST", "MBang TEST vip"]}, "/tags"),
        ("ghl_full", "upsert_contact", {"email": "test+9@example.invalid", "firstName": "MBANG-TEST Nine", "tags": ["MBANG-TEST"], "source": "MBang AI"}, "/contacts/upsert"),
        ("email_send", "send", {"to": ["test+1@example.invalid"], "subject": "MBang TEST subject line", "body": "Hello from MBang TEST.\nSee https://example.com/mbang-test"}, None),
        ("sms_send", "send", {"to": "+447700900123", "consent": True, "body": "MBang TEST: text body"}, None),
        ("google_ads", "launch", {"name": "MBang TEST search", "final_url": "https://example.com/mbang-test", "daily_budget": 5, "days": 3, "keywords": ["mbang test physio"],
                                  "headlines": ["MBang TEST one", "MBang TEST two", "MBang TEST three"], "descriptions": ["MBang TEST description one.", "MBang TEST description two."]}, None),
        ("publish_site", "publish", {"title": "MBANG-TEST landing page", "site_id": "s-none", "html": "<h1>MBang TEST</h1>"}, None),
    ]
    with db.use(db.DB):
        for aid, op, payload, live_path in cases:
            a = hub.propose(aid, op, payload, K.OWNER)
            assert a["status"] in ("awaiting", "done"), (aid, op, a)
            sent = a["payload"]                                             # exactly what the hub stored and will send
            if a["status"] == "awaiting":
                r = _row(a["id"]); q = db.q("SELECT * FROM queue WHERE id=?", (r["qid"],), one=True)
                card = q["subject"] + "\n" + q["body"]
                assert FILTERED not in card, (aid, op, card)
                assert q["status"] == "pending", (aid, op, json.loads(q["meta"]).get("guardrail"))     # the MBANG-TEST label never trips the name rule
                for s in _strings(sent):
                    assert s in q["body"] or json.dumps(s, ensure_ascii=False)[1:-1] in q["body"], (aid, op, s, q["body"])
                meta = json.loads(q["meta"] or "{}")
                assert meta["payload_hash"] == hub.payload_hash(sent) == json.loads(r["summary"])["payload_hash"]
                a = hub.decide(a["id"], "approved", K.OWNER)
                if aid == "publish_site": assert a["status"] in ("done", "failed") and (a["status"] == "done" or a["error"]["kind"] == "not_found")   # no built funnel in this test: the card is the point
                else: assert a["status"] == "done", (aid, op, a.get("error"))
                assert hub.payload_hash(_row(a["id"])["payload"]) == meta["payload_hash"]          # card hash == executed hash
            if live_path:   # GoHighLevel is live against the stand-in: what arrived is byte-for-byte what the card showed
                body = json.dumps(g.bodies("POST", live_path)[-1], ensure_ascii=False)
                for s in _strings({k: v for k, v in sent.items() if k in ("message", "subject", "title", "tags", "email", "firstName")}):
                    assert json.dumps(s, ensure_ascii=False)[1:-1] in body, (aid, op, s, body)
    # an SMS without the opt-out line: the line is on the card, not added after the tap
    with db.use(db.DB):
        a = hub.propose("ghl_full", "message", {"contact_id": g.jane, "type": "SMS", "message": "MBang TEST: second hello"}, K.OWNER)
        q = db.q("SELECT body FROM queue WHERE id=?", (_row(a["id"])["qid"],), one=True)
        assert "MBang TEST: second hello Reply STOP to opt out." in q["body"]
        hub.decide(a["id"], "approved", K.OWNER)
        assert g.bodies("POST", "/conversations/messages")[-1]["message"] == "MBang TEST: second hello Reply STOP to opt out."


def test_card_and_payload_drift_refuses_execution(env):
    g = env.ghl
    with db.use(db.DB):
        a = hub.propose("ghl_full", "message", {"contact_id": g.jane, "type": "SMS", "message": "MBang TEST: drift A. Reply STOP to opt out."}, K.OWNER)
        db.x("UPDATE queue SET body=replace(body, 'drift A', 'drift B') WHERE id=?", (_row(a["id"])["qid"],))      # the card no longer shows the payload
        d = hub.decide(a["id"], "approved", K.OWNER)
        assert d["status"] == "failed" and "card" in d["error"]["message"], d
        b = hub.propose("ghl_full", "message", {"contact_id": g.jane, "type": "SMS", "message": "MBang TEST: drift C. Reply STOP to opt out."}, K.OWNER)
        db.x("UPDATE ex_actions SET payload=replace(payload, 'drift C', 'drift D') WHERE id=?", (b["id"],))          # the payload no longer matches the card
        d = hub.decide(b["id"], "approved", K.OWNER)
        assert d["status"] == "failed", d
    assert g.sent("POST", "/conversations/messages") == []


def test_the_filter_keeps_labels_links_and_the_product_name():
    s = runtime.scrub
    assert s("MBANG-TEST Jane") == "MBANG-TEST Jane" and s("tagged mbang-test") == "tagged mbang-test"
    assert s("MBang TEST: hello") == "MBang TEST: hello" and s("MBang TEST workspace") == "MBang TEST workspace"
    assert s("open https://example.com/mbang-test now") == "open https://example.com/mbang-test now"
    assert s("https://example.com/mbang/page?x=mbang") == "https://example.com/mbang/page?x=mbang"
    assert s("MBang AI built this") == "MBang AI built this"
    assert FILTERED in s("as MBang says") and FILTERED in s("Daniel Mbang wrote this")          # the person is still filtered in prose


@pytest.mark.parametrize("typed,want", [("MBANG-TEST", ["MBANG-TEST"]), ("mbang-test", ["mbang-test"]), ("VIP", ["VIP"])])
def test_chat_tag_survives_scrub(env, typed, want):
    o = K.real_owner()
    email = f"test+3{len(typed)}@example.invalid"
    tid, m = K.turn(o, f"add {email} to GHL tagged {typed}")
    ups = env.ghl.bodies("POST", "/contacts/upsert")
    if not ups:   # held for a tap (internal CRM write in live): approve the one card, nothing else
        cards = [q for q in K.queue() if q["meta"].get("ex_action")]
        assert len(cards) == 1, (m["text"], cards)
        assert typed in cards[0]["body"] and FILTERED not in cards[0]["body"]
        assert o.post(f"/api/queue/{cards[0]['id']}/decide", json={"decision": "approved"}).status_code == 200
        ups = env.ghl.bodies("POST", "/contacts/upsert")
    assert len(ups) == 1 and ups[0]["email"] == email and ups[0]["tags"] == want, ups
    created = next(c for c in env.ghl.contacts.values() if c["email"] == email)
    assert created["tags"] == [t.lower() for t in want]                                       # GoHighLevel stores tags lowercased
    assert FILTERED not in m["text"]
