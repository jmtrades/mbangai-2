"""Package 09: warm-introduction / Cuban Link / referral workflow. Relationships are member-entered and evidenced (no scraping), intro
drafts wait in the queue in the member's voice, stages move only on recorded evidence, a fee needs written terms AND cleared funds, and a
Cuban Link ask never produces an ad manifest or invented sent/deal counts."""
import json
import pytest
from operator_ai import db, referrals as RF, growth_systems as G

U = {"username": "owner", "role": "owner", "id": 1}
PROF = {"owner_name": "Ramsey", "offer": "the DEMO 8-week launch programme", "avatar": "course creators", "result": "a repeatable launch"}

@pytest.fixture(autouse=True)
def _db():
    db.init(); G._init(); RF._init()
    db.x("DELETE FROM ref_contacts"); db.x("DELETE FROM ref_terms"); db.x("DELETE FROM queue WHERE agent='referrals'")

class T:
    def __init__(s, txt=""): s.ev = []; s.user_text = txt; s.tid = None; s.deliverables = []
    def say(s, t, pace=True): s.ev.append(("say", t))
    def emit(s, e, save=True): s.ev.append(("emit", e))
    def step(s, sid, **k): s.ev.append(("step", k))
    def said(s): return "\n".join(e[1] for e in s.ev if e[0] == "say")
    def cards(s, k=None): return [e[1] for e in s.ev if e[0] == "emit" and e[1].get("t") == "card" and (k is None or e[1].get("kind") == k)]

def test_relationship_evidence_is_required_and_links_are_not_relationships():
    with pytest.raises(RF.ReferralError): RF.add_contact(U, "Dana Smith", "")
    with pytest.raises(RF.ReferralError): RF.add_contact(U, "Dana Smith", "https://instagram.com/dana")
    c = RF.add_contact(U, "Dana Smith", "my accountant since 2021", "Smith & Co")
    assert c["degree"] == 1 and c["stage"] == "mapped" and c["stage_log"][0]["evidence"] == "my accountant since 2021"
    assert not hasattr(RF, "scrape") and not hasattr(RF, "followers")   # no graph scraping surface at all

def test_second_degree_only_through_a_named_first_degree_contact():
    with pytest.raises(RF.ReferralError): RF.add_second_degree(U, "Lee Park", 999, "Dana's gym owner")
    dana = RF.add_contact(U, "Dana Smith", "my accountant since 2021")
    with pytest.raises(RF.ReferralError): RF.add_second_degree(U, "Lee Park", dana["id"], "")
    lee = RF.add_second_degree(U, "Lee Park", dana["id"], "runs the gym Dana trains at")
    assert lee["degree"] == 2 and lee["via_id"] == dana["id"] and "via Dana Smith" in lee["how_known"]
    with pytest.raises(RF.ReferralError): RF.add_second_degree(U, "Sam Diaz", lee["id"], "Lee's client")   # a 2nd-degree is not a bridge

def test_intro_drafts_wait_for_approval_and_never_impersonate_the_mutual():
    dana = RF.add_contact(U, "Dana Smith", "my accountant since 2021"); lee = RF.add_second_degree(U, "Lee Park", dana["id"], "runs the gym Dana trains at")
    RF.set_terms(U, 5)
    q = RF.draft_intro(U, lee["id"], PROF)
    assert q["status"] in db.OPEN and q["agent"] == "referrals" and q["recipient"] == "Dana Smith"   # the ASK goes to the named bridge, not to Lee
    assert "Ramsey" in q["body"] and "introducing us" in q["body"] and "5%" in q["body"]           # member's voice; disclosed terms
    assert "I'm Dana" not in q["body"] and "Dana suggested" not in q["body"]
    q1 = RF.draft_intro(U, dana["id"], PROF)
    assert q1["status"] in db.OPEN and q1["recipient"] == "Dana Smith" and "It's Ramsey" in q1["body"]
    assert db.q("SELECT COUNT(*) c FROM queue WHERE agent='referrals' AND status='approved'", one=True)["c"] == 0
    assert RF.get(lee["id"])["stage"] == "mapped"     # a draft is not an 'asked'

def test_stage_transitions_need_evidence_and_go_one_step_at_a_time():
    dana = RF.add_contact(U, "Dana Smith", "my accountant since 2021"); lee = RF.add_second_degree(U, "Lee Park", dana["id"], "runs the gym Dana trains at")
    with pytest.raises(RF.ReferralError): RF.advance(U, lee["id"], "asked", "")
    with pytest.raises(RF.ReferralError): RF.advance(U, lee["id"], "booked", "call booked")          # skipping stages
    assert RF.advance(U, lee["id"], "asked", "asked Dana by text 3 Nov")["stage"] == "asked"
    assert RF.advance(U, lee["id"], "introduced", "Dana forwarded my note 4 Nov")["stage"] == "introduced"
    assert RF.advance(U, lee["id"], "booked", "call booked Tue 10am")["stage"] == "booked"
    assert RF.advance(U, lee["id"], "closed", "signed proposal 7 Nov")["stage"] == "closed"
    with pytest.raises(RF.ReferralError): RF.advance(U, lee["id"], "cleared_funds", "invoice sent")                 # no amount
    with pytest.raises(RF.ReferralError): RF.advance(U, lee["id"], "cleared_funds", "they said they'd pay", amount=3000)   # not cleared
    c = RF.advance(U, lee["id"], "cleared_funds", "Stripe payout received 12 Nov", amount=3000)
    assert c["stage"] == "cleared_funds" and c["cleared_amount"] == 3000 and len(c["stage_log"]) == 6
    with pytest.raises(RF.ReferralError): RF.advance(U, lee["id"], "booked", "again")
    lost = RF.add_contact(U, "Max Lost", "old colleague")
    assert RF.advance(U, lost["id"], "lost", "said no, not now")["stage"] == "lost"

def test_fee_needs_written_terms_and_cleared_funds():
    dana = RF.add_contact(U, "Dana Smith", "my accountant since 2021"); lee = RF.add_second_degree(U, "Lee Park", dana["id"], "runs the gym Dana trains at")
    f = RF.fee_for(U, lee["id"]); assert not f["eligible"] and any("not agreed" in r for r in f["reasons"]) and any("not cleared" in r for r in f["reasons"])
    with pytest.raises(RF.ReferralError): RF.agree_terms(U, dana["id"], "email 1 Nov")    # no terms set yet
    RF.set_terms(U, 5)
    with pytest.raises(RF.ReferralError): RF.agree_terms(U, dana["id"], "she said yes")  # verbal is not written
    RF.agree_terms(U, dana["id"], "email 1 Nov, subject: referral terms, Dana replied yes")
    for st, ev in (("asked", "asked by text"), ("introduced", "Dana forwarded my note"), ("booked", "call Tue"), ("closed", "signed 7 Nov")): RF.advance(U, lee["id"], st, ev)
    f = RF.fee_for(U, lee["id"]); assert not f["eligible"] and f["amount"] is None and any("not cleared" in r for r in f["reasons"])   # closed is not cleared
    RF.advance(U, lee["id"], "cleared_funds", "bank transfer received 12 Nov", amount=3000)
    f = RF.fee_for(U, lee["id"]); assert f["eligible"] and f["amount"] == 150.0 and f["to"] == "Dana Smith" and "email 1 Nov" in f["written_record"]
    direct = RF.fee_for(U, dana["id"]); assert not direct["eligible"] and "no referrer" in direct["reasons"][0]
    t = RF.terms_text(RF.terms(U)); assert "5%" in t and "cleared" in t.lower() and "writing" in t.lower()

def test_cuban_link_ask_maps_five_names_queues_drafts_and_never_makes_an_ad_manifest(monkeypatch):
    from operator_ai import ad_strategies, exec_hub as hub
    def boom(*a, **k): raise AssertionError("a Cuban Link ask must never build an ad manifest")
    monkeypatch.setattr(ad_strategies, "manifest_for", boom)
    for fn in ("thunderdome_manifest", "forester_manifest", "hammer_manifest", "venus_manifest", "harvester_manifest", "cyclic_manifest"): monkeypatch.setattr(ad_strategies, fn, boom)
    n_ads = len(db.q("SELECT id FROM ex_actions WHERE area IN (%s)" % ",".join("?" * len(hub.AD_AREAS)), tuple(hub.AD_AREAS))) if db.q("SELECT name FROM sqlite_master WHERE name='ex_actions'") else 0
    txt = ("Set up the Cuban Link for me, 5% referral fee. My people:\n- Dana Smith (my accountant since 2021)\n- Lee Park - former colleague at Acme\n"
           "- Sam Diaz: runs my gym\n- Priya Nair (my old uni flatmate)\n- Tom Reed (current client)")
    assert G.wants(txt) == "referral" and G.wants("Run the Cuban Link method for my network") == "referral" and G.wants("How should a referral program work?") is None
    t = T(txt); r = G.chat_turn(t, txt, U, None)
    assert r is True
    s = RF.summary(U)
    assert s["first_degree"] == 5 and s["second_degree"] == 0 and s["intro_drafts"]["pending"] == 5 and s["intro_drafts"]["approved"] == 0 and s["fees"] == []
    said = t.said()
    assert "5 names mapped" in said and "valid start" in said and "writing" in said and "5%" in said
    assert "no ads are set up from here" in said and "manifest" not in said.lower() and "audience" not in said.lower()
    assert all(x["status"] in db.OPEN for x in db.q("SELECT status FROM queue WHERE agent='referrals'"))
    if db.q("SELECT name FROM sqlite_master WHERE name='ex_actions'"):
        assert len(db.q("SELECT id FROM ex_actions WHERE area IN (%s)" % ",".join("?" * len(hub.AD_AREAS)), tuple(hub.AD_AREAS))) == n_ads
    assert t.cards("site") and "Referral page" in said   # the hosted tracker + page still get built
    assert RF.terms(U)["pct"] == 5.0

def test_parse_contacts_reads_only_member_typed_lines():
    got = RF.parse_contacts("Dana Smith (my accountant)\nLee Park - former colleague at Acme\nhttps://instagram.com/someone\nrandom words here")
    assert [c["name"] for c in got] == ["Dana Smith", "Lee Park"] and got[1]["company"] == "Acme"
    assert RF.start_note(0).startswith("No names yet") and "valid start" in RF.start_note(5)
