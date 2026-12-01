"""S3 [BLOCKER] (sandbox wiring run, 1 Dec 2026): every booking carries an explicit notify choice, sends it, and says it on the card.

At 596beae5 both GoHighLevel booking paths sent POST /calendars/events/appointments with NO toNotify (HighLevel's default is true:
the contact's confirmation and the location's automations fire) while the `ghl` card called it "an internal CRM change"."""
import json
import pytest
from operator_ai import db, exec_hub as hub
from tests import sbx_kit as K

WILL = "The contact WILL get a confirmation from GoHighLevel and its automations will run"
NOBODY = "Nobody is notified"


@pytest.fixture
def env(monkeypatch, standins):
    K.sandbox_env(monkeypatch); K.real_owner(); K.connect_ghl()
    monkeypatch.setattr(hub, "SYNC", True)
    yield standins


def _slots(g): return [s for day in g.free_slot_starts().values() for s in day]


def _approve_ghl_card(qid):
    from operator_ai.adapters import ghl
    row = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True); row["meta"] = json.loads(row["meta"] or "{}")
    return ghl.apply(row)


@pytest.mark.parametrize("notify", [True, False])
def test_booking_notify_flag_and_card_truth(env, notify):
    from operator_ai.adapters import ghl
    g = env.ghl; slots = _slots(g)
    with db.use(db.DB):
        # --- the `ghl` adapter path (goal engine, voice setter)
        start = slots[0] if notify else slots[1]
        r = ghl.propose("book", {"calendar_id": K.SG.CAL, "contact_id": g.jane, "start": start, "end": start.replace(":00:00+", ":30:00+") if ":00:00+" in start else start,
                                 "title": "MBANG-TEST strategy call (adapter)", "notify": notify}, "sbx-owner")
        q = db.q("SELECT * FROM queue WHERE id=?", (r["queue_id"],), one=True); meta = json.loads(q["meta"])
        assert (WILL if notify else NOBODY) in q["body"] and (NOBODY if notify else WILL) not in q["body"]
        assert meta["prospect_facing"] is notify and meta["notify"] is notify
        for shown in ("Calendar: TEST Strategy Call", "Contact: MBANG-TEST Jane Full <test+2@example.invalid>", "Europe/London ("):
            assert shown in q["body"], (shown, q["body"])
        assert g.sent("POST", "/calendars/events/appointments") == []                      # nothing is booked before the tap
        _approve_ghl_card(q["id"])
        sent = g.bodies("POST", "/calendars/events/appointments")[-1]
        assert sent["toNotify"] is notify, sent
        # --- the `ghl_full` executor path (chat)
        start2 = slots[2] if notify else slots[3]
        a = hub.propose("ghl_full", "book", {"calendar_id": K.SG.CAL, "contact_id": g.jane, "start": start2, "title": "MBANG-TEST strategy call (hub)", "notify": notify}, K.OWNER)
        assert a["status"] == "awaiting", a
        q2 = db.q("SELECT * FROM queue WHERE id=(SELECT qid FROM ex_actions WHERE id=?)", (a["id"],), one=True); meta2 = json.loads(q2["meta"])
        assert (WILL if notify else NOBODY) in q2["body"] and (NOBODY if notify else WILL) not in q2["body"]
        assert meta2["prospect_facing"] is notify
        for shown in ("Calendar: TEST Strategy Call", "Contact: MBANG-TEST Jane Full <test+2@example.invalid>", "Europe/London ("):
            assert shown in q2["body"], (shown, q2["body"])
        d = hub.decide(a["id"], "approved", K.OWNER); assert d["status"] == "done", d
        sent2 = g.bodies("POST", "/calendars/events/appointments")[-1]
        assert sent2["toNotify"] is notify and sent2["title"] == "MBANG-TEST strategy call (hub)"
        # both ends of the time range use one ISO form (S14)
        for b in (sent, sent2): assert b["startTime"][-6:] == b["endTime"][-6:] and "Z" not in b["startTime"] + b["endTime"]


def test_booking_default_no_notify_in_sandbox(env):
    from operator_ai.adapters import ghl
    g = env.ghl; slots = _slots(g)
    with db.use(db.DB):
        r = ghl.propose("book", {"calendar_id": K.SG.CAL, "contact_id": g.jane, "start": slots[0], "end": slots[0], "title": "MBANG-TEST default (adapter)"}, "sbx-owner")
        q = db.q("SELECT * FROM queue WHERE id=?", (r["queue_id"],), one=True)
        assert NOBODY in q["body"] and json.loads(q["meta"])["prospect_facing"] is False
        _approve_ghl_card(q["id"])
        a = hub.propose("ghl_full", "book", {"calendar_id": K.SG.CAL, "contact_id": g.jane, "start": slots[1], "title": "MBANG-TEST default (hub)"}, K.OWNER)
        q2 = db.q("SELECT body FROM queue WHERE id=(SELECT qid FROM ex_actions WHERE id=?)", (a["id"],), one=True)
        assert NOBODY in q2["body"] and a["payload"]["notify"] is False
        hub.decide(a["id"], "approved", K.OWNER)
    bodies = g.bodies("POST", "/calendars/events/appointments")
    assert len(bodies) == 2 and all(b["toNotify"] is False for b in bodies), bodies
    assert all(a.get("toNotify") is False for a in g.appts.values() if "default" in str(a.get("title")))


def test_google_calendar_booking_says_and_sends_the_same_choice(env):
    from operator_ai import booking_notify as BN
    assert BN.line(True, "google").startswith("The guest WILL get the calendar invite") and BN.line(False, "google") == "Nobody is notified."
    assert BN.resolve(None) is False            # the owner / test workspace: nobody by default
    assert BN.resolve("yes") is True and BN.resolve(False) is False
