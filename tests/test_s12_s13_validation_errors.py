"""S12 + S13 [MEDIUM] (sandbox wiring run, 1 Dec 2026): ids and recipients are validated before anything is queued, and provider
errors are specific.

At 596beae5 (live): the ghl_full "opportunity" op sent "contactId": null and GoHighLevel created a contactless deal; "tag" sent
POST /contacts/None/tags -> 400 "Contact with id None not found"; an ex-ghl_full card had recipient "". Approving a create_contact
card for an existing email got HTTP 400 "This location does not allow duplicated contacts." and the owner saw only
"NOT SENT: something went wrong while doing it ... tap Retry"; create_contact could not carry tags."""
import json
import pytest
from operator_ai import db, exec_hub as hub
from tests import sbx_kit as K
from tests.standins import ghl as SG


@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner(); K.connect_ghl()
    monkeypatch.setattr(hub, "SYNC", True)
    yield standins


def _ops(g, cid):
    slot = next(s for day in g.free_slot_starts().values() for s in day)
    return [("tag", {"contact_id": cid, "tags": ["MBANG-TEST"]}),
            ("note", {"contact_id": cid, "body": "MBANG-TEST note"}),
            ("message", {"contact_id": cid, "type": "SMS", "message": "MBANG-TEST hello"}),
            ("book", {"calendar_id": SG.CAL, "contact_id": cid, "start": slot, "title": "MBANG-TEST call"}),
            ("enroll", {"contact_ids": [cid], "workflow_id": SG.WF}),
            ("opportunity", {"pipeline_id": SG.PIPE, "stage_id": SG.STG_NEW, "name": "MBANG-TEST deal", "contact_id": cid})]


@pytest.mark.parametrize("bad", [None, "", "None", "null"])
def test_ghl_ops_validate_ids(env, bad):
    g = env.ghl; n0 = len(g.requests)
    with db.use(db.DB):
        for op, payload in _ops(g, bad):
            a = hub.propose("ghl_full", op, payload, K.OWNER)
            assert a["status"] == "failed" and a["error"]["kind"] == "invalid", (op, a)
            assert "real GoHighLevel" in a["error"]["message"] and "nothing was" in a["error"]["message"], a["error"]      # a specific message
        assert not db.q("SELECT 1 FROM ex_actions WHERE status IN ('awaiting','running','done')")
        assert not [q for q in K.queue() if q["meta"].get("ex_action")]                                                # refused BEFORE the queue
    assert len(g.requests) == n0                                                                                       # zero stand-in requests


def test_an_unknown_contact_or_a_taken_slot_is_refused_before_a_card_exists(env):
    g = env.ghl
    with db.use(db.DB):
        for op, payload in _ops(g, "ctDOESNOTEXIST01"):
            a = hub.propose("ghl_full", op, payload, K.OWNER)
            assert a["status"] == "failed", (op, a)
            assert "couldn't find that contact" in a["error"]["message"] and "Contact with id ctDOESNOTEXIST01 not found" in a["error"]["message"], a["error"]
            assert a["error"]["retry"] is False
        assert not [q for q in K.queue() if q["meta"].get("ex_action")]
        taken = next(iter(g.appts.values()))                                              # a slot that already has an appointment
        a = hub.propose("ghl_full", "book", {"calendar_id": SG.CAL, "contact_id": g.jane, "start": taken["startTime"], "title": "MBANG-TEST clash"}, K.OWNER)
        assert a["status"] == "failed" and "no longer free" in a["error"]["message"], a
        a = hub.propose("ghl_full", "book", {"calendar_id": "calNOTinLOCATION1", "contact_id": g.jane, "start": taken["startTime"]}, K.OWNER)
        assert a["status"] == "failed" and "calendar" in a["error"]["message"].lower(), a
    assert [r for r in g.requests if r["method"] != "GET"] == []                         # only reads happened: nothing was written, tagged, sent or booked
    assert all(o.get("contactId") for o in g.opps.values())                              # no contactless deal


def test_cards_name_the_person_not_a_raw_id(env):
    g = env.ghl
    with db.use(db.DB):
        for op, payload in _ops(g, g.jane):
            a = hub.propose("ghl_full", op, payload, K.OWNER)
            if a["status"] != "awaiting": continue                                       # an internal write that ran straight away has no card
            q = db.q("SELECT recipient, body FROM queue WHERE id=(SELECT qid FROM ex_actions WHERE id=?)", (a["id"],), one=True)
            assert q["recipient"] == "MBANG-TEST Jane Full <test+2@example.invalid>", (op, q["recipient"])
            assert "Contact: MBANG-TEST Jane Full <test+2@example.invalid>" in q["body"]
            assert q["recipient"] not in ("", g.jane)


# ------------------------------------------------------------------------------------------------ S13
def _decide(o, qid): return o.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}).json()


def test_create_contact_is_an_upsert_with_tags(env):
    from operator_ai.adapters import ghl
    g = env.ghl; o = K.real_owner()
    with db.use(db.DB):
        new = ghl.propose("create_contact", {"first": "MBANG-TEST New", "last": "Person", "email": "test+50@example.invalid", "tags": ["MBANG-TEST"], "source": "MBang AI"}, "sbx-owner")
        dup = ghl.propose("create_contact", {"first": "MBANG-TEST Sam", "last": "Card", "email": "test+1@example.invalid", "tags": ["MBANG-TEST"]}, "sbx-owner")
    r = _decide(o, new["queue_id"]); assert r["delivery_ok"] is True, r["delivery"]
    body = g.bodies("POST", "/contacts/upsert")[-1]
    assert body["tags"] == ["MBANG-TEST"] and body["source"] == "MBang AI" and "phone" not in body                    # labelled at creation (R7), no phone
    assert g.sent("POST", "/contacts/") == [] or all(r_["path"].endswith("/upsert") for r_ in g.sent("POST", "/contacts/"))
    n = len(g.contacts)
    r = _decide(o, dup["queue_id"])                                                                                    # an email that already exists
    assert r["delivery_ok"] is True and "Already exists as MBANG-TEST Sam Card; I linked that contact instead" in r["delivery"], r["delivery"]
    assert len(g.contacts) == n and "something went wrong" not in r["delivery"]


def test_provider_errors_specific(env):
    from operator_ai.adapters import ghl
    from operator_ai import connections
    g = env.ghl; o = K.real_owner()
    DUP = {"message": "This location does not allow duplicated contacts.", "meta": {"contactName": "MBANG-TEST Sam Card", "contactId": g.sam, "matchingField": "email"}}
    cases = []
    with db.use(db.DB):
        # the real 400 from the live run, replayed for the upsert
        cases.append((ghl.propose("create_contact", {"first": "MBANG-TEST Sam", "last": "Card", "email": "test+1@example.invalid"}, "sbx-owner")["queue_id"],
                      ("POST", "/contacts/upsert", 400, DUP), ["Already exists as MBANG-TEST Sam Card", "does not allow duplicated contacts"]))
        # contact not found (S12's real 400)
        cases.append((ghl.propose("add_note", {"contact_id": "ctGONE0000000001", "body": "MBANG-TEST note"}, "sbx-owner")["queue_id"], None,
                      ["couldn't find that contact", "Contact with id ctGONE0000000001 not found"]))
        # the slot was taken between the card and the tap
        slot = next(iter(g.appts.values()))["startTime"]
        cases.append((ghl.propose("book", {"calendar_id": SG.CAL, "contact_id": g.jane, "start": slot, "end": slot, "title": "MBANG-TEST clash"}, "sbx-owner")["queue_id"], None,
                      ["That slot is no longer free"]))
    for qid, fail, wants in cases:
        if fail: g.fail(*fail)
        r = _decide(o, qid)
        assert r["delivery_ok"] is False, r
        for w in wants: assert w in r["delivery"], (w, r["delivery"])
        assert "something went wrong" not in r["delivery"] and "tap Retry" not in r["delivery"]
        assert "retry" not in r["confirmation"], r["confirmation"]                       # Retry is hidden: it could never work
    # 403: the token lacks a scope. 401: the token is not valid.
    with db.use(db.DB):
        K.vault_put("ghl", {"private_token": SG.TOKEN_NO_NOTES})
        q403 = ghl.propose("add_note", {"contact_id": g.jane, "body": "MBANG-TEST note"}, "sbx-owner")["queue_id"]
    r = _decide(o, q403)
    assert "GoHighLevel refused: the token is missing the notes write scope" in r["delivery"] and "retry" not in r["confirmation"], r["delivery"]
    with db.use(db.DB):
        K.vault_put("ghl", {"private_token": "pit-TEST-NOT-REAL-fake-revoked"})
        q401 = ghl.propose("add_note", {"contact_id": g.jane, "body": "MBANG-TEST note 2"}, "sbx-owner")["queue_id"]
    r = _decide(o, q401)
    assert "GoHighLevel refused the token" in r["delivery"] and "retry" not in r["confirmation"], r["delivery"]
    # the executor-hub path (ghl_full) says the same things, with retry: False on the error
    with db.use(db.DB):
        K.vault_put("ghl", {"private_token": SG.TOKEN})
        a = hub.propose("ghl_full", "note", {"contact_id": g.jane, "body": "MBANG-TEST hub note"}, K.OWNER); assert a["status"] == "awaiting", a
        K.vault_put("ghl_full", {"token": SG.TOKEN_NO_NOTES})
        b = hub.propose("ghl_full", "note", {"contact_id": g.jane, "body": "MBANG-TEST hub note 2"}, K.OWNER)
        d = hub.decide(b["id"], "approved", K.OWNER) if b["status"] == "awaiting" else b
        assert d["status"] == "failed" and "missing the notes write scope" in d["error"]["message"] and d["error"]["retry"] is False, d
        K.vault_put("ghl_full", {"token": SG.TOKEN})
    # nothing leaked: no token text in any error shown
    with db.use(db.DB):
        shown = json.dumps([r_["error"] for r_ in db.q("SELECT error FROM ex_actions WHERE error IS NOT NULL")]) + json.dumps([q["meta"] for q in K.queue(status=("approved",))])
    assert "pit-TEST" not in shown


def test_a_busy_provider_still_offers_retry(env):
    from operator_ai import provider_errors as PE
    e = PE.ghl(503, {"message": "Service Unavailable"}, "/contacts/upsert", "POST")
    assert e.retry is True and "busy" in e.plain
    e = PE.ghl(400, {"statusCode": 400, "message": "You cannot create a Custom Field with the same name as an existing Standard Field. In this case, email will conflict with contact.email"},
               "/locations/x/customFields", "POST")
    assert e.retry is False and "standard contact fields" in e.plain and "same name as an existing Standard Field" in e.plain
    g = PE.generic("Google Ads", 400, {"error": {"code": 400, "message": "Request contains an invalid argument.", "details": [{"errors": [{"message": "Mutates cannot be requested for a manager account."}]}]}})
    assert "manager account" in g.plain and g.retry is False
