"""CLAUDE_CORRECTIONS_d108d5db item 4 (NEW-07, F-18 / LB-12): an opt-out reply is wired. Every inbound path that can carry a prospect's
answer (channels email / SMS / WhatsApp, the flows inbound entry, a reply recorded on a chain lead) calls lead_search, so "please stop"
marks the lead do_not_contact, rejects its pending queue items, and a later search never re-adds it."""
import json, uuid
import pytest
from operator_ai import tenancy, db, lead_search, prospect_finder, member_context, erasure
pytestmark = pytest.mark.usefixtures("lead_auto_add_on")   # JI-04: these tests cover leads already in Leads (owner auto-add on); the default is tests/test_ji04_lead_auto_add_off.py

PW = "correct-horse-battery-1"
ROWS = [
    {"name": "Coach Ana | Online Fitness Coach", "handle": "coachana", "platform": "instagram", "url": "https://instagram.com/coachana", "fit": 70, "niche_match": True, "reasons": ["online fitness coach"]},
    {"name": "Coach Ben | Online Fitness Coach", "handle": "coachben", "platform": "instagram", "url": "https://instagram.com/coachben", "fit": 66, "niche_match": True, "reasons": ["online fitness coach"]},
]
PROFILE = {"offer": "12-week strength coaching for busy parents", "audience": "online fitness coaches", "what_you_sell": "coaching",
           "who_for": "online fitness coaches"}


@pytest.mark.parametrize("text", ["Please stop messaging me", "Not interested, thanks", "unsubscribe please", "stop", "no thanks", "No thanks",
                                  "STOP", "Don't contact me again", "remove me"])
def test_opt_out_wordings_are_recognised(text):
    assert lead_search.is_opt_out(text), text


@pytest.mark.parametrize("text", ["Sounds interesting", "Sounds interesting, tell me more", "no problem, send me the details",
                                  "I can't stop thinking about this", "Yes please"])
def test_interested_replies_are_not_opt_outs(text):
    assert not lead_search.is_opt_out(text), text


@pytest.fixture
def ws(monkeypatch):
    with db.use(db.DB): db.init()
    t = f"n07{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "NEW07 Co (TEST DELETE ME)", "client", owner_username="boss", owner_password=PW)
    monkeypatch.setattr(prospect_finder, "find", lambda icp, plats, limit=10, enrich_pages=False, search=None: [dict(r) for r in ROWS])
    monkeypatch.setattr(lead_search, "opener_text", lambda r, prof, mt="": f"Hi {r.get('handle')}, saw your client wins.")
    monkeypatch.setattr(member_context, "profile", lambda *a, **k: PROFILE)
    with tenancy.use(t):
        yield t


def _find(): return lead_search.find("find 2 online fitness coaches", n=2, user={"username": "boss"}, save=True, search_fn=lambda *a, **k: [])


def _lead(name_part):
    return [r for r in db.q("SELECT id, status FROM leads") if name_part in db.q("SELECT name FROM leads WHERE id=?", (r["id"],), one=True)["name"]][0]


def test_an_inbound_dm_please_stop_end_to_end(ws):
    from operator_ai import flows
    out = _find()
    assert len(out["openers"]) == 2, out["message"]
    ana = _lead("Ana")
    flows.on_inbound("instagram", "@coachana", "Please stop messaging me", f"m-{uuid.uuid4().hex[:6]}")
    assert db.q("SELECT status FROM leads WHERE id=?", (ana["id"],), one=True)["status"] == "do_not_contact"
    q = db.q("SELECT status FROM queue WHERE json_extract(meta,'$.lead_id')=?", (ana["id"],))
    assert q and all(x["status"] == "rejected" for x in q), q
    ben = _lead("Ben")
    assert db.q("SELECT status FROM leads WHERE id=?", (ben["id"],), one=True)["status"] != "do_not_contact"
    db.x("DELETE FROM leads")
    names = [s["name"] for s in _find()["saved"]]
    assert not any("Ana" in n for n in names) and any("Ben" in n for n in names), names


def test_sounds_interesting_changes_nothing(ws):
    from operator_ai import flows
    _find(); ana = _lead("Ana")
    flows.on_inbound("instagram", "@coachana", "Sounds interesting", f"m-{uuid.uuid4().hex[:6]}")
    assert db.q("SELECT status FROM leads WHERE id=?", (ana["id"],), one=True)["status"] != "do_not_contact"
    assert not erasure.is_profile_erased("https://instagram.com/coachana")


def test_an_inbound_email_unsubscribe_suppresses_the_address(ws):
    from operator_ai import channels
    channels.init()
    lid = db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,0)",
               ("Dana", "dana@prospect.invalid", "Lead search: https://dana.invalid", "", json.dumps({}), None, "prospect", "new", 0))
    qid = db.enqueue(None, "outreach", "opener", "email (approval needed)", "dana@prospect.invalid", "First message to Dana", "Hi Dana, saw your work.",
                     meta={"prospect_facing": True, "lead_id": lid, "opener": True})
    channels.email_inbound({"from": "Dana <dana@prospect.invalid>", "subject": "Re: hello", "text": "unsubscribe please\n\nOn Mon, X wrote:\n> Hi"})
    assert db.q("SELECT status FROM leads WHERE id=?", (lid,), one=True)["status"] == "do_not_contact"
    assert db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"] == "rejected"
    assert erasure.is_erased("dana@prospect.invalid")


def test_a_reply_recorded_on_a_chain_lead_that_says_stop_offers_no_booking(ws, monkeypatch):
    from operator_ai import chain, outreach_loop
    chain.init()
    monkeypatch.setattr(outreach_loop, "queue_booking", lambda *a, **k: pytest.fail("a booking DM was queued after an opt-out"))
    lid = db.x("INSERT INTO chain_leads(name,email,stage,loop_id,created,updated) VALUES(?,?,?,?,?,?)", ("Eve", "eve@prospect.invalid", "contacted", 1, 0, 0))
    out = chain.record_reply(lid, "Not interested, thanks")
    assert out.get("opted_out") is True, out
    assert erasure.is_erased("eve@prospect.invalid")
