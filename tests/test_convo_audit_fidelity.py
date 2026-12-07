"""Package 34: sales-call review and coaching loop: source faithfulness x personalisation.

convo_audit: asked != answered, factual vs negated budget, corrected speaker identity, decline/opt-out suppression, why-before-ask
resource explanation (member-specific wording), verbatim quotes, rules-only basis.
call_review: consent negatives (missing, withdrawn, malformed, wrong tenant, wrong call), short/corrupt/unlabelled transcripts refused
before anything is stored, summaries that keep negation and the caller/rep distinction, no invented quotes, basis labels, drills kept.
All offline and deterministic (conftest: OPERATOR_DISABLE_LLM=1, temp data dir). Fixture data is synthetic (DEMO)."""
import re, pytest
from operator_ai import convo_audit as CA

# ----------------------------------------------------------------------------------------------------------- convo_audit
QUAL = """Ana: Hi Priya, what does your clinic look like right now?
Priya: Two chairs, mostly NHS, quiet midweek
Ana: What's the biggest problem that causes?
Priya: Empty chairs on Tuesdays and Wednesdays, staff standing around
Ana: Where do you want this to be in six months?
Priya: Full diary midweek, more private work
Ana: Have you set aside a budget to fix this?
Priya: {BUDGET_REPLY}
Ana: Fair enough. How soon do you want it sorted?
Priya: This quarter"""
def convo(reply): return QUAL.replace("{BUDGET_REPLY}", reply)

def test_asked_but_unanswered_is_not_coverage():
    a = CA.audit(convo("Why do you ask?"))
    q = a["qualification"]["budget"]
    assert q["asked"] and not q["answered"] and a["coverage"]["budget"] is False
    assert a["asked_unanswered"] == ["budget"] and a["budget"]["status"] == "unknown"
    assert any("Asked but never answered: budget" in f for f in a["fixes"])
    assert a["stage"] != "qualified"
    # the answered topics are real coverage, quoted from the prospect's own words
    assert a["coverage"]["situation"] and a["qualification"]["situation"]["said"] == "Two chairs, mostly NHS, quiet midweek"
    assert a["coverage"]["timeline"] and a["qualification"]["timeline"]["said"] == "This quarter"

def test_deflections_and_question_back_do_not_count_as_answers():
    for reply in ("Rather not say", "What do you mean?", "How much is it anyway?", "Not sure"):
        a = CA.audit(convo(reply))
        assert not a["coverage"]["budget"], reply
        assert "budget" in a["asked_unanswered"], reply

@pytest.mark.parametrize("reply,status,amount", [
    ("Honestly there's no budget for this right now", "none", None),
    ("No", "none", None),
    ("Not now, maybe after the refit", "deferred", None),
    ("Maybe £2k but not yet", "stated_deferred", "£2k"),
    ("Around £2,500 if it works", "stated", "£2,500"),
    ("Yes, we have something set aside", "has_budget", None),
])
def test_budget_factual_vs_negated(reply, status, amount):
    a = CA.audit(convo(reply))
    assert a["coverage"]["budget"] is True and "budget" not in a["asked_unanswered"]
    assert a["budget"]["status"] == status and a["budget"]["amount"] == amount and a["budget"]["said"] == reply
    if status in ("none", "deferred", "stated_deferred"):
        assert any("Budget:" in n and reply in n for n in a["notes"]), a["notes"]   # the negation is kept verbatim, not flattened to "budget known"
        assert "budget" not in a["next_message"].lower()                              # never re-asked as if nothing was said
    md = CA.markdown(a)
    assert "**Budget:**" in md and reply in md

def test_negated_budget_never_reads_as_known_amount():
    a = CA.audit(convo("No budget. We're skint until the refit's paid off"))
    assert a["budget"]["status"] == "none" and a["budget"]["amount"] is None
    assert "no budget" in a["budget"]["said"].lower()

# ---- speaker identity
AMB = """Ana: Hi, how are you doing today?
Priya: Good thanks, how are you?
Ana: Great. What made you reach out?
Priya: Saw the ad. How much is it?"""
WRONG = """Priya: Hi Ana, is this the implant marketing thing? How does it work? What does it cost?
Ana: It depends on where you are. What does your clinic look like right now?
Priya: Two chairs. Is it expensive? Do you do payment plans? Who else uses it?
Ana: Let's get to that. What's the biggest problem midweek?
Priya: Empty chairs"""

def test_speaker_heuristic_is_reported_and_flagged_when_close():
    a = CA.audit(AMB)
    assert a["speaker_basis"] == "question_count" and a["speaker_ambiguous"] is True
    assert any("close call" in n for n in a["notes"]) and "my guess" in CA.markdown(a)

def test_explicit_rep_wins_over_question_count_heuristic():
    guess = CA.audit(WRONG)
    assert guess["rep"] == "Priya" and guess["speaker_basis"] == "question_count"      # the heuristic picks the prospect (she asked more)
    fixed = CA.audit(WRONG, rep="Ana")
    assert fixed["rep"] == "Ana" and fixed["prospect"] == "Priya" and fixed["speaker_basis"] == "explicit" and fixed["speaker_ambiguous"] is False
    assert fixed["coverage"]["situation"] and fixed["coverage"]["problem"]          # now the answers are read from the right side
    assert not any("Who's the rep" in n for n in fixed["notes"])
    assert "(as you told me)" in CA.markdown(fixed)
    assert CA.audit(WRONG, rep="ana")["rep"] == "Ana"                                  # case-insensitive match

def test_rep_label_wins_over_heuristic_and_unknown_rep_is_refused():
    lab = CA.audit(WRONG.replace("Ana:", "Rep:"))
    assert lab["rep"] == "Rep" and lab["speaker_basis"] == "label"
    with pytest.raises(ValueError) as e: CA.audit(WRONG, rep="Bob")
    assert "Bob" in str(e.value) and "Ana" in str(e.value) and "Priya" in str(e.value)

# ---- decline / opt-out suppression
DECLINE = """Rep: Hi Tom, saw you downloaded the guide. What made you grab it?
Tom: Just curious
Rep: What's the biggest thing getting in the way right now?
Tom: Not interested thanks, please stop messaging me
Rep: No problem! One last thing, we have a free workshop Thursday
Rep: Still there?"""
STOPPED = "\n".join(DECLINE.splitlines()[:4])

@pytest.mark.parametrize("no", ["Not interested thanks, please stop messaging me", "STOP", "No thanks, not for me", "Please don't message me again", "unsubscribe"])
def test_explicit_decline_suppresses_follow_up(no):
    a = CA.audit(STOPPED.replace("Not interested thanks, please stop messaging me", no))
    assert a["opted_out"] and a["suppress_follow_up"] and a["opted_out_at_message"] == 4 and a["stage"] == "closed_no"
    assert a["next_message_kind"] == "polite_close" and "?" not in a["next_message"] and not re.search(r"\b(call|book|offer|workshop|programme|program)\b", a["next_message"], re.I)
    txt = " ".join(a["fixes"] + a["notes"] + [a["next_message"]])
    assert "one last useful message" not in txt.lower() and "value-first follow-up" not in txt.lower() and "Ask before (or on) the call" not in txt
    assert any("stopped when they said no" in g for g in a["went_well"])
    md = CA.markdown(a)
    assert "They opted out" in md and "Polite close (send this, then nothing more)" in md and "Suggested next message" not in md

def test_messages_after_the_no_are_a_finding():
    a = CA.audit(DECLINE)
    assert a["opted_out"] and a["messages_after_opt_out"] == 2
    assert any("sent 2 more message(s) after it" in f and "Not interested thanks, please stop messaging me" in f for f in a["fixes"])
    assert a["score"] < CA.audit(STOPPED)["score"]
    assert a["next_message_kind"] == "polite_close"

def test_timing_and_price_objections_are_not_opt_outs():
    a = CA.audit(convo("Not now, money's tight"))
    assert not a["opted_out"] and a["next_message_kind"] != "polite_close"
    assert {o["kind"] for o in a["objections"]} & {"timing", "price"}

# ---- why-before-ask (pgdzgtnbry:5-8,15-35) and member-specific wording
A = {"offer": "Roof Repair Package", "price": 2400, "currency": "GBP", "business_name": "Leeds Roofing Co (DEMO)"}
B = {"offer": "12-week Strength Coaching Programme", "price": "£3,000", "business_name": "Northside Fitness (DEMO)"}

def _reason_before_question(msg):
    why = msg.lower().find("here's why i ask"); q = msg.find("?")
    return 0 <= why < q

def test_unanswered_budget_next_message_explains_the_resource_need_first():
    a = CA.audit(convo("Why do you ask?"))
    assert a["next_message_kind"] == "why_then_ask" and _reason_before_question(a["next_message"])
    low = a["next_message"].lower()
    assert "time and money" in low and "set anything aside" in low
    assert not re.search(r"\b(loan|credit|finance it|payment plan|minimum|50k|50,000)\b", low)   # no universal minimum, no loan/credit promise

def test_two_members_get_their_own_wording_not_each_others():
    base = convo("Why do you ask?")
    a, b = CA.audit(base, member=A), CA.audit(base, member=B)
    assert a["next_message"] != b["next_message"]
    assert "Roof Repair Package is £2,400" in a["next_message"] and "Strength Coaching" not in a["next_message"] and "Northside" not in a["next_message"]
    assert "12-week Strength Coaching Programme is £3,000" in b["next_message"] and "Roof Repair" not in b["next_message"] and "Leeds" not in b["next_message"]
    for m in (a, b):
        assert _reason_before_question(m["next_message"]) and m["next_message"].rstrip().endswith("?")
        assert not re.search(r"\b(loan|credit|guarantee|minimum)\b", m["next_message"], re.I)
    # the call ask is personalised too, and only with the member's own offer
    qa = CA.audit(convo("Around £2,500 if it works").replace("Ana: Fair enough. How soon do you want it sorted?\nPriya: This quarter",
                                                                "Ana: Fair enough. How soon do you want it sorted?\nPriya: This quarter\nAna: Is anyone else involved in the decision?\nPriya: Just me"), member=A)
    assert qa["stage"] == "qualified" and "Roof Repair Package" in qa["next_message"] and "Strength" not in qa["next_message"]

def test_member_profile_without_price_or_offer_stays_honest():
    assert "£" not in CA.budget_ask({"offer": "Clinic Growth Plan"}) and "Clinic Growth Plan takes real time and money" in CA.budget_ask({"offer": "Clinic Growth Plan"})
    assert "Leeds Roofing Co (DEMO) does takes real time and money" in CA.budget_ask({"business_name": "Leeds Roofing Co (DEMO)"})
    g = CA.budget_ask({})
    assert "fixing this properly takes real time and money" in g and g.endswith("?")

# ---- quote fidelity and basis
WALL = "Rep: " + " ".join(["we help clinics fill midweek chairs with a recall system that"] * 10) + " works.\nPriya: ok\nRep: Last chance, only 2 spots left!\nPriya: I need to think about it\nRep: Want to hop on a call?"

@pytest.mark.parametrize("text,kw", [(convo("Why do you ask?"), {}), (convo("Maybe £2k but not yet"), {}), (DECLINE, {}), (WRONG, {"rep": "Ana"}), (AMB, {}), (WALL, {})])
def test_every_quote_exists_in_the_conversation(text, kw):
    a = CA.audit(text, **kw)
    assert a["quotes"] and CA.verify_quotes(a, text) == []
    for o in a["objections"]: assert o["said"] in text
    for q in a["qualification"].values():
        if q["said"] is not None: assert q["said"] in text
    for w in a["walls"]: assert w["starts"] in text and "..." not in w["starts"]
    for p in a["pressure_lines"]: assert p in text
    assert CA.verify_quotes({"quotes": ["words nobody said here"]}, text) == ["words nobody said here"]

def test_basis_is_rules_only_and_labelled():
    a = CA.audit(convo("No"))
    assert a["basis"] == "rules" and a["model_judgment"] is None and a["version"] == "convo_audit@2"
    assert "deterministic checks" in CA.markdown(a) and "No model judgment" in CA.markdown(a)

# ----------------------------------------------------------------------------------------------------------- call_review
CALL = ("Closer: Thanks for jumping on. What made you book the call today?\nProspect: My show rate is bad, about a third of people turn up.\n"
        "Closer: What have you tried so far, and what happens if nothing changes over the next six months?\nProspect: I lose money on ads and I burn out every quarter.\n"
        "Closer: Here's how the programme works, step by step, for your situation, including weekly reviews and the scripts.\n"
        "Prospect: Sounds good but I do not have the budget right now and I can't commit this month.\n"
        "Closer: Totally fair. What part of the investment is the concern?\nProspect: I need to think about it. It is not a no, but not now.\n"
        "Closer: Makes sense. What would you need to see to decide, and who else is involved?\nProspect: Just me. Let me get back to you next week on it.")
PARTIES = [{"name": "Ana (DEMO)", "role": "rep", "consented": True, "method": "verbal_on_recording", "at": "2026-10-21T10:00"},
           {"name": "Priya Shah (DEMO)", "role": "prospect", "consented": True, "method": "verbal_on_recording", "at": "2026-10-21T10:00"}]

@pytest.fixture
def cr():
    from operator_ai import db, call_review
    db.init(); call_review.init()
    return call_review

def _calls(db): return db.q("SELECT COUNT(*) n FROM calls", one=True)["n"]
def _audits(db, action): return db.q("SELECT COUNT(*) n FROM audit WHERE action=?", (action,), one=True)["n"]

def test_consent_negatives_refuse_before_anything_is_stored(cr):
    from operator_ai import db
    n = _calls(db)
    with pytest.raises(cr.ConsentError) as e: cr.review(999999, "Ana (DEMO)", "owner", transcript=CALL)
    assert "No consent record" in str(e.value) and _audits(db, "call_refused_no_consent") >= 1
    for bad in ([PARTIES[0]], [PARTIES[0], "Priya"], [PARTIES[0], dict(PARTIES[1], consented=False)], [PARTIES[0], dict(PARTIES[1], method="assumed")],
                [PARTIES[0], dict(PARTIES[1], at="yesterday")], [PARTIES[0], dict(PARTIES[1], name="")]):
        with pytest.raises(ValueError): cr.record_consent("Discovery, Priya", bad, "owner")
    with pytest.raises(ValueError): cr.record_consent("", PARTIES, "owner")
    cid = cr.record_consent("Discovery, Priya", PARTIES, "owner")
    db.x("UPDATE call_consents SET parties=? WHERE id=?", ('[{"name": "Ana (DEMO)", "consented": true, "method": "written", "at": "2026-10-21"}]', cid))   # malformed after the fact
    with pytest.raises(cr.ConsentError) as e: cr.review(cid, "Ana (DEMO)", "owner", transcript=CALL)
    assert "incomplete" in str(e.value) and _audits(db, "call_refused_consent_malformed") >= 1
    db.x("UPDATE call_consents SET parties=? WHERE id=?", ("NOT_JSON", cid))
    with pytest.raises(cr.ConsentError): cr.review(cid, "Ana (DEMO)", "owner", transcript=CALL)
    assert _calls(db) == n

def test_withdrawal_refuses_and_deletes_the_transcript(cr):
    from operator_ai import db
    cid = cr.record_consent("Discovery, Priya", PARTIES, "owner")
    r = cr.review(cid, "Ana (DEMO)", "owner", transcript=CALL)
    assert db.q("SELECT transcript FROM calls WHERE id=?", (r["call_id"],), one=True)["transcript"]
    w = cr.withdraw(cid, "owner"); assert w["withdrawn"] and w["transcripts_deleted"] >= 1
    assert db.q("SELECT transcript FROM calls WHERE id=?", (r["call_id"],), one=True)["transcript"] is None
    with pytest.raises(cr.ConsentError) as e: cr.review(cid, "Ana (DEMO)", "owner", transcript=CALL)
    assert "withdrawn" in str(e.value) and _audits(db, "call_refused_consent_withdrawn") >= 1

def test_wrong_tenant_and_wrong_call_are_refused(cr, monkeypatch):
    from operator_ai import db, tenancy
    monkeypatch.setattr(tenancy, "current", lambda: {"id": "clinic-a", "kind": "client", "status": "active"})
    cid = cr.record_consent("Discovery, Priya", PARTIES, "owner")
    assert db.q("SELECT tenant FROM call_consents WHERE id=?", (cid,), one=True)["tenant"] == "clinic-a"
    n = _calls(db)
    monkeypatch.setattr(tenancy, "current", lambda: {"id": "clinic-b", "kind": "client", "status": "active"})
    with pytest.raises(cr.ConsentError) as e: cr.review(cid, "Ana (DEMO)", "owner", transcript=CALL)
    assert "different workspace" in str(e.value) and _audits(db, "call_refused_wrong_tenant") >= 1 and _calls(db) == n
    monkeypatch.setattr(tenancy, "current", lambda: {"id": "clinic-a", "kind": "client", "status": "active"})
    with pytest.raises(cr.ConsentError) as e: cr.review(cid, "Ana (DEMO)", "owner", transcript=CALL, call_ref="Some other call")
    assert "different call" in str(e.value) and _audits(db, "call_refused_wrong_call") >= 1 and _calls(db) == n
    assert cr.review(cid, "Ana (DEMO)", "owner", transcript=CALL, call_ref="Discovery, Priya")["call_id"]

@pytest.mark.parametrize("bad,why", [
    ("Closer: hi\nProspect: hello", "80+ words"),
    (" ".join(["Closer: word"] * 100).replace("Closer: word", "\x00\x01\x02\x03 xq") , "corrupt"),
    (" ".join(["lorem ipsum dolor sit amet"] * 20), "who is speaking"),              # 100 words, no labels: rep and prospect can't be told apart
    ("Closer: " + " ".join(["only one person speaks here"] * 20), "who is speaking"),
])
def test_short_corrupt_or_unlabelled_transcripts_are_refused_and_nothing_stored(cr, bad, why):
    from operator_ai import db
    cid = cr.record_consent("Discovery, Priya", PARTIES, "owner"); n = _calls(db)
    with pytest.raises(ValueError) as e: cr.review(cid, "Ana (DEMO)", "owner", transcript=bad)
    assert (why in str(e.value) or (why == "speaker turns" and "who is speaking" in str(e.value))) and _calls(db) == n   # t985u: unlabelled text gets the speaker-labelling refusal and _audits(db, "call_refused_bad_transcript") >= 1
    with pytest.raises(ValueError): cr.review(cid, "Ana (DEMO)", "owner", transcript={"text": CALL})
    with pytest.raises(ValueError): cr.review(cid, "Ana (DEMO)", "owner", transcript=["Closer: hi"] * 100)
    assert _calls(db) == n

def test_summary_keeps_negation_and_who_said_it(cr):
    cid = cr.record_consent("Discovery, Priya", PARTIES, "owner")
    r = cr.review(cid, "Ana (DEMO)", "owner", transcript=CALL)
    s = r["summary"]
    assert s["basis"] == "rules" and s["rep_label"] == "Closer" and s["prospect_labels"] == ["Prospect"] and s["speaker_basis"] == "label"
    negs = [x["said"] for x in s["prospect_said_no_or_not"]]
    assert any("I do not have the budget right now" in x for x in negs) and any("It is not a no, but not now" in x for x in negs)
    assert all(x["speaker"] == "Prospect" for x in s["prospect_said_no_or_not"]) and all(x["speaker"] == "Closer" for x in s["rep_asked"])
    assert not any("Totally fair" in x for x in negs)                                   # the rep's line is never attributed to the prospect
    assert r["speaker"]["basis"] == "label" and r["speaker"]["rep_label"] == "Closer"
    assert r["basis"]["stages"] == "rules" and r["basis"]["summary"] == "rules" and r["basis"]["deep"] is None and r["basis"]["ai_coach"] is None
    assert r["quote_check"]["verified"] and cr.verify_quotes(r, CALL) == []
    assert r["ai_slot"]["status"] == "inactive"

def test_explicit_rep_name_corrects_the_turn_assignment(cr):
    # two plain names and the PROSPECT speaks first: the first-speaker guess picks Priya (wrong); the rep name given with the review corrects it
    swapped = "Priya: Hi, can you hear me okay?\n" + CALL.replace("Closer:", "Ana:").replace("Prospect:", "Priya:")
    guess = cr.speakers(swapped); assert guess["rep_label"] == "Priya" and guess["basis"] == "first_speaker" and guess["ambiguous"]
    fixed = cr.speakers(swapped, rep="Ana"); assert fixed["rep_label"] == "Ana" and fixed["prospect_labels"] == ["Priya"] and fixed["basis"] == "explicit"
    cid = cr.record_consent("Discovery, Priya", PARTIES, "owner")
    r = cr.review(cid, "Ana", "owner", transcript=swapped)
    assert r["speaker"]["rep_label"] == "Ana" and r["summary"]["rep_label"] == "Ana"
    assert any("I do not have the budget right now" in x["said"] and x["speaker"] == "Priya" for x in r["summary"]["prospect_said_no_or_not"])
    assert all(o["said"] in swapped for o in r["objections"]) and {o["type"] for o in r["objections"]} >= {"price", "think"}
    assert cr.verify_quotes(r, swapped) == []

def test_wrapped_lines_join_the_previous_turn(cr):
    t = cr.split_turns("Closer: What made you book?\nProspect: My show rate is bad,\nabout a third turn up.\nCloser: Okay.")
    assert [x["n"] for x in t] == [1, 2, 3] and t[1]["text"] == "My show rate is bad, about a third turn up." and not t[1]["rep"]

def test_evidenced_objections_still_feed_drills(cr):
    cid = cr.record_consent("Discovery, Priya", PARTIES, "owner")
    r = cr.review(cid, "Ana (DEMO)", "owner", transcript=CALL)
    kinds = {d["objection"] for d in r["drills"]}
    assert {"price", "think"} <= kinds and all(d["said"] in CALL for d in r["drills"])
    rows = cr.list_drills("Ana (DEMO)")
    assert any(x["call_id"] == r["call_id"] for x in rows) and all(isinstance(x["drill"], dict) for x in rows)
    assert cr.verify_quotes({"drills": [{"said": "a line nobody said"}]}, CALL) == [{"where": "drills", "quote": "a line nobody said"}]

def test_model_quotes_not_in_transcript_are_removed_from_the_stored_review(cr, monkeypatch):
    from operator_ai import llm
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(cr, "ai_coach", lambda transcript, res: {"moments": [
        {"line": 7, "said": "Totally fair. What part of the investment is the concern?", "better": "What part of it worries you most?", "why": "isolate", "rules": []},
        {"line": 3, "said": "We guarantee you'll double your show rate", "better": "x", "why": "y", "rules": []}], "tone": "calm"})
    from operator_ai import deep_review
    monkeypatch.setattr(deep_review, "call", lambda *a, **k: None)
    cid = cr.record_consent("Discovery, Priya", PARTIES, "owner")
    r = cr.review(cid, "Ana (DEMO)", "owner", transcript=CALL)
    assert [m["line"] for m in r["ai_coach"]["moments"]] == [7]
    assert not r["quote_check"]["verified"] and r["quote_check"]["removed"][0]["where"] == "ai_coach.moments" and "guarantee" in r["quote_check"]["removed"][0]["quote"]
    assert r["basis"]["ai_coach"].startswith("model") and r["basis"]["stages"] == "rules"


def test_request_line_before_the_first_labelled_turn_is_not_a_corrupt_transcript():
    """A chat message: a request line, then a labelled transcript, is accepted; the same text without speaker labels is still refused."""
    import pytest
    from operator_ai import call_review as CR
    body = " ".join(["Rep: so tell me where you are with your training right now and what made you book this call today.",
                     "Prospect: honestly I work long shifts, two kids, I have tried apps and gyms and I always fall off after three weeks.",
                     "Rep: what would it mean for you if you were consistent for twelve weeks straight, what changes at home?",
                     "Prospect: I would have energy for the kids and stop feeling flat every evening. Price is my worry though."] * 2)
    nl = chr(10)
    assert CR.check_transcript("Review my sales call" + nl + body)
    with pytest.raises(ValueError):
        CR.check_transcript("Review my sales call" + nl + body.replace("Rep: ", "").replace("Prospect: ", ""))   # no labels after the request line
