"""Package 35: the local objection drill bank is kept and hardened. Grading updates the right member's card only, due dates are
respected (early grading is practice, not a spaced recall), mastery needs N spaced correct recalls, model/voice is labelled
truthfully (OPERATOR_DISABLE_LLM=1 in tests), conversational role-play stays gated."""
import time
import pytest
from operator_ai import db, beyond

A, B = "member-alpha", "member-beta"
DAY = 86400

@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init(); beyond.init()

def _card(member, now):
    return beyond.drills_due(member=member, now=now)["due"][0]

def test_legacy_shared_deck_migrates_to_per_member_cards():
    # an old database: one deck with no member column
    db.x("DROP TABLE IF EXISTS drill_cards"); beyond._DRILLS_OK.clear()
    db.x("CREATE TABLE drill_cards(id INTEGER PRIMARY KEY, objection TEXT, prompt TEXT, answer_rules TEXT, source TEXT, box INTEGER DEFAULT 0, due REAL, last REAL, reps INTEGER DEFAULT 0, UNIQUE(objection, prompt))")
    db.x("INSERT INTO drill_cards(objection,prompt,answer_rules,source,box,due,reps) VALUES('legacy','legacy prompt','[]','x',2,0,4)")
    beyond._ensure_drills()
    cols = {r["name"] for r in db.q("PRAGMA table_info(drill_cards)")}
    assert {"member", "streak", "mastered_at"} <= cols
    r = db.q("SELECT * FROM drill_cards WHERE objection='legacy'", one=True)
    assert r["member"] == "owner" and r["box"] == 2 and r["reps"] == 4 and r["streak"] == 0 and r["mastered_at"] is None

def test_each_member_gets_their_own_cards_and_grading_cannot_cross_members():
    now = time.time()
    ca, cb = _card(A, now), _card(B, now)
    assert ca["member"] == A and cb["member"] == B and ca["id"] != cb["id"]
    assert ca["objection"] == cb["objection"] and ca["prompt"] == cb["prompt"]          # same drill, separate cards
    with pytest.raises(ValueError, match="no such card"): beyond.drill_grade(ca["id"], "good", member=B, now=now)
    r = beyond.drill_grade(ca["id"], "good", answer="Totally fair. What would need to be true for this to work?", member=A, now=now)
    assert r["member"] == A and r["box"] == 1 and r["counted_as_recall"] is True
    a2 = db.q("SELECT * FROM drill_cards WHERE id=?", (ca["id"],), one=True); b2 = db.q("SELECT * FROM drill_cards WHERE id=?", (cb["id"],), one=True)
    assert a2["box"] == 1 and a2["reps"] == 1 and a2["streak"] == 1
    assert b2["box"] == 0 and b2["reps"] == 0 and b2["streak"] == 0                   # B untouched
    assert all(x["member"] == B for x in beyond.drills_due(member=B, now=now)["due"])

def test_due_dates_and_no_fake_mastery_from_cramming():
    now = time.time(); c = _card(A, now); cid = c["id"]
    for _ in range(5):                                                                  # five 'easy' grades in the same minute
        r = beyond.drill_grade(cid, "easy", member=A, now=now)
    assert r["box"] == 2 and r["streak"] == 1 and r["mastered"] is False                # only the first counted; the rest were early practice
    assert r["counted_as_recall"] is False and "before the card was due" in r["note"] and r["next_in_days"] == 3
    row = db.q("SELECT * FROM drill_cards WHERE id=?", (cid,), one=True); assert row["reps"] == 5 and row["mastered_at"] is None
    assert beyond.drills_due(member=A, now=now)["mastered"] == 0

def test_mastery_requires_spaced_correct_recalls_and_a_miss_resets_it():
    t = time.time() + 1000; c = _card(A, t); cid = c["id"]
    r = beyond.drill_grade(cid, "easy", member=A, now=t); assert r["box"] == 2 and not r["mastered"]
    t += 3 * DAY + 1; r = beyond.drill_grade(cid, "good", member=A, now=t); assert r["box"] == 3 and r["streak"] == 2 and not r["mastered"]
    t += 7 * DAY + 1; r = beyond.drill_grade(cid, "good", member=A, now=t); assert r["streak"] == 3 and r["mastered"] is True
    assert beyond.drills_due(member=A, now=t)["mastered"] == 1
    t += 14 * DAY + 1; r = beyond.drill_grade(cid, "again", member=A, now=t)
    assert r["box"] == 0 and r["streak"] == 0 and r["mastered"] is False and r["next_in_days"] == 0
    assert beyond.drills_due(member=A, now=t)["mastered"] == 0

def test_corrective_scoring_a_price_or_guarantee_sends_the_card_back():
    now = time.time(); c = _card(B, now)
    r = beyond.drill_grade(c["id"], "easy", answer="It's only $500 and we guarantee results", member=B, now=now)
    assert r["guard"]["blocked"] and r["box"] == 0 and r["next_in_days"] == 0 and r["streak"] == 0

def test_model_and_voice_are_labelled_truthfully_and_roleplay_stays_gated():
    d = beyond.drills_due(member=A)
    vp = d["voice_practice"]
    assert vp["available"] is False and vp["status"] == beyond.AI and "no model configured" in vp["reason"] and "typed" in vp["gate"]
    cid = d["due"][0]["id"] if d["due"] else db.q("SELECT id FROM drill_cards WHERE member=?", (A,), one=True)["id"]
    g = beyond.drill_roleplay(cid, member=A)
    assert g["status"] == "gated" and g["prospect_reply"] is None
    u = beyond.drill_roleplay(cid, member=A, opt_in=True)
    assert u["status"] == "unavailable" and u["prospect_reply"] is None and u["available"] is False
    with pytest.raises(ValueError): beyond.drill_roleplay(cid, member=B, opt_in=True)   # not B's card
