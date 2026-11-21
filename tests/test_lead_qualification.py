"""Package 11: inbound lead scoring and routing through ONE qualification normaliser (agents.sales), used by the Meta lead chain
(chain.py), a member's own lead in chat (member_lead.py) and the legacy sales run.

Reproduced defects (all failed on the old code, see the first two tests): '1.5k' read as 1.5; 'not ready' / 'not now' / 'not me'
matched as positive by substring; a blank form answer could still score; a lead with missing answers could still be hot.
Everything here runs offline (conftest: OPERATOR_DISABLE_LLM=1, temp data dir); fixture data is labelled DEMO."""
import json, time, uuid, pytest
from operator_ai.agents import sales as S

PW = "correct-horse-battery-1"

# ------------------------------------------------------------------ adversarial money parsing
@pytest.mark.parametrize("raw, low, high", [
    ("1.5k", 1500, 1500), ("1.5K", 1500, 1500), ("2,500", 2500, 2500), ("£2k-5k", 2000, 5000), ("10-20k", 10000, 20000),
    ("£2,500-5k", 2500, 5000), ("$20,000/mo", 20000, 20000), ("about £15k a month", 15000, 15000), ("€3.2k", 3200, 3200),
    ("1.5m a year", 125000, 125000), ("£120k per annum", 10000, 10000), ("£3k a week", 13000, 13000),
    ("ten thousand", 10000, 10000), ("5 grand", 5000, 5000), ("two and a half k", 2500, 2500), ("twenty five k", 25000, 25000),
    ("10k in 2024", 10000, 10000), ("15000", 15000, 15000), ("between 4k and 6k", 4000, 6000), ("2k to 3k", 2000, 3000),
])
def test_money_table_decimal_k_ranges_currency_words(raw, low, high):
    p = S.parse_money(raw)
    assert p["status"] == "answered", (raw, p)
    assert p["low"] == pytest.approx(low) and p["high"] == pytest.approx(high), (raw, p)
    assert p["value"] == p["low"]                                              # scoring uses the low end of a range

def test_old_decimal_k_bug_is_gone_and_money_compat_holds():
    assert S.money("1.5k") == 1500 and S.money("1.5k") != 1.5                   # was 1.5 (".replace('k','000')" on '1.5k')
    assert S.money("£15k a month") == 15000 and S.money("$20,000/mo") == 20000 and S.money("10-20k") == 10000
    assert S.money("1.5m a year") == 125000 and S.money(None) == 0 and S.money(20000) == 20000

@pytest.mark.parametrize("raw", ["", None, "?", "-", "n/a", "N/A", "prefer not to say", "idk", "not sure", "tbd", "lots", "enough", "growing fast"])
def test_money_non_answers_are_unknown_never_a_number(raw):
    p = S.parse_money(raw)
    assert p["status"] == "unknown" and p["low"] is None and p["value"] is None, (raw, p)
    assert S.money(raw) == 0

def test_money_stated_none_is_an_answered_zero_and_odd_inputs_are_flagged():
    for raw in ("none yet", "pre-revenue", "zero", "nothing yet", "no revenue yet"):
        p = S.parse_money(raw); assert p["status"] == "answered" and p["low"] == 0, raw
    p = S.parse_money("50k-20k"); assert p["low"] == 20000 and p["high"] == 50000 and "high to low" in p["contradiction"]
    p = S.parse_money("10k or maybe 50k"); assert p["low"] == 10000 and p["high"] == 50000 and "two different figures" in p["contradiction"]
    assert S.parse_money(True)["status"] == "unknown"

# ------------------------------------------------------------------ negation table: never positive
@pytest.mark.parametrize("kind, raw, expect", [
    ("capital", "not ready", "no"), ("capital", "not now", "no"), ("capital", "no", "no"), ("capital", "not yet", "no"), ("capital", "maybe later", "no"),
    ("capital", "we don't have the budget", "no"), ("capital", "no budget", "no"), ("capital", "can't afford it right now", "no"),
    ("timeline", "not now", "later"), ("timeline", "not yet", "later"), ("timeline", "maybe later", "later"), ("timeline", "just looking", "later"),
    ("timeline", "not ready", "later"), ("timeline", "next year", "later"),
    ("decision", "not me", "no"), ("decision", "no, my partner decides", "no"), ("decision", "no", "no"), ("decision", "my boss decides", "no"),
    ("decision", "not my call", "no"), ("decision", "someone else", "no"),
])
def test_negation_is_negative_not_positive(kind, raw, expect):
    r = S.norm_choice(raw, kind)
    assert r["value"] == expect and r["status"] == "answered", (kind, raw, r)
    assert r["value"] not in ("yes", "now")

def test_old_substring_bug_reproduced_on_the_new_code_as_negative():
    # old chain.map_answers: 'ready' in 'not ready' -> capital yes; 'now' in 'not now' -> timeline now; 'me' in 'not me' -> decision yes
    assert S.norm_choice("not ready", "capital")["value"] == "no"
    assert S.norm_choice("not now", "timeline")["value"] == "later"
    assert S.norm_choice("not me / no, my partner decides", "decision")["value"] == "no"
    assert S.norm_choice("yes, ready", "capital")["value"] == "yes" and S.norm_choice("yes, just me", "decision")["value"] == "yes"
    assert S.norm_choice("not a problem, yes", "capital")["value"] == "yes"          # 'not' here negates 'problem', not 'yes'

@pytest.mark.parametrize("kind, raw, expect", [
    ("capital", "yes", "yes"), ("capital", "some", "some"), ("capital", "a bit", "some"), ("capital", "Yes - set aside", "yes"),
    ("timeline", "now", "now"), ("timeline", "asap", "now"), ("timeline", "in 2 months", "1-3 months"), ("timeline", "1-3 months", "1-3 months"), ("timeline", "later", "later"),
    ("decision", "me", "yes"), ("decision", "shared", "shared"), ("decision", "my partner and I", "shared"), ("decision", "i'm the owner", "yes"),
])
def test_plain_answers_still_read(kind, raw, expect):
    assert S.norm_choice(raw, kind)["value"] == expect

# ------------------------------------------------------------------ asked vs answered, nothing synthesised
def test_blank_or_non_answer_is_unknown_and_says_whether_it_was_asked():
    n = S.normalise_answers({"revenue": "", "capital": "?", "timeline": None, "bottleneck": "x"}, asked=["revenue", "capital", "timeline"])
    assert n["unknown"] == ["revenue", "capital", "timeline", "decision"]
    assert n["fields"]["revenue"]["why"] == "asked, not answered" and n["fields"]["timeline"]["why"] == "asked, not answered"
    assert n["fields"]["capital"]["why"] == "non-answer '?'" and n["fields"]["decision"]["why"] == "not asked"
    for k in S.CORE: assert n["fields"][k]["status"] == "unknown" and n["fields"][k]["value"] in (None, "unknown")

def test_no_defaults_are_invented_for_missing_fields_and_unknown_lowers_the_tier():
    s = S.score_lead({"bottleneck": "ads are not booking enough calls"})
    assert s["unknown"] == ["revenue", "capital", "timeline", "decision"] and s["tier"] == "cold" and s["score"] == 15
    assert all(s["fields"][k]["status"] == "unknown" for k in S.CORE) and s["fields"]["revenue"]["value"] is None
    assert all("unknown (not asked)" in w for w in s["breakdown"][:4])
    # would be hot (75 >= 70) if revenue were assumed: one unknown field keeps it out of the hot tier, with the reason stated
    s = S.score_lead({"revenue": "", "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "ads are not booking enough calls"})
    assert s["score"] == 75 and s["tier"] == "warm" and s["unknown"] == ["revenue"]
    assert s["capped"] and "revenue unknown" in s["capped"] and "ask first" in s["capped"] and s["capped"] in s["breakdown"]
    assert s["route"]["route"] == "setter" and any("unanswered: revenue" in r for r in s["route"]["reasons"])
    # the complete answer set still scores exactly as before
    full = S.score_lead({"revenue": "20000", "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "low show-up rate on booked sales calls"})
    assert full["score"] == 100 and full["tier"] == "hot" and full["unknown"] == [] and full["route"]["route"] == "closer"

# ------------------------------------------------------------------ borderline and contradictory answers are listed, not guessed
def test_contradictions_are_listed_and_count_as_unknown():
    s = S.score_lead({"revenue": "50k-20k", "capital": "yes but not ready", "timeline": "now or maybe next year", "decision": "yes and no", "bottleneck": "ads not booking calls"})
    assert len(s["contradictions"]) == 4
    assert any("high to low" in c for c in s["contradictions"]) and any(c.startswith("capital: both 'yes' and 'not ready'") for c in s["contradictions"])
    assert any(c.startswith("timeline: both 'now' and 'maybe next year'") for c in s["contradictions"]) and any(c.startswith("decision: both 'yes' and 'no'") for c in s["contradictions"])
    assert s["unknown"] == ["revenue", "capital", "timeline", "decision"]        # a contradictory answer scores nothing (never resolved by guessing)
    assert s["fields"]["revenue"] == {"value": 20000, "status": "contradictory", "high": 50000}   # ...but what was read stays visible
    assert s["score"] == 15 and s["tier"] == "cold" and "monthly revenue unknown (revenue range typed high to low" in s["breakdown"][0]
    assert all(any(c in r for c in s["contradictions"]) for r in s["route"]["reasons"] if r.startswith("contradiction"))
    assert sum(r.startswith("contradiction to clear up") for r in s["route"]["reasons"]) == 4

def test_borderline_answers_take_the_cautious_reading_and_say_so():
    r = S.norm_choice("yes, some of it", "capital"); assert r["value"] == "some" and "borderline" in r["why"]
    r = S.norm_choice("now, or within 2 months", "timeline"); assert r["value"] == "1-3 months" and "borderline" in r["why"]
    s = S.score_lead({"revenue": "£2k-5k", "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "ads not booking enough calls"})
    assert s["fields"]["revenue"] == {"value": 2000, "status": "answered", "high": 5000} and "scored on the low end" in s["breakdown"][0]

def test_routing_to_nurture_setter_closer_with_reasons():
    assert S.route_lead("hot") == {"route": "closer", "role": "closer", "reasons": ["hot tier -> closer"]}
    r = S.route_lead("warm", ["capital"], ["timeline: both 'now' and 'later'"])
    assert r["route"] == "setter" and r["reasons"][1].startswith("unanswered: capital") and r["reasons"][2].startswith("contradiction to clear up")
    assert S.route_lead("cold")["route"] == "nurture"

# ------------------------------------------------------------------ the member's own lead: negation, questions, no agency pitch
BIZ = {"name": "DEMO Hablamos", "offer": "DEMO 12-week conversational Spanish for expats", "price": "£297",
       "icp": "British expats aged 40-65 who moved to Spain in the last 3 years, tried apps like Duolingo and still freeze in real conversations",
       "questions": ["Which part of Spain are you in", "How often do you get to speak Spanish each week?"]}

def test_member_lead_reads_negation_and_lists_mixed_signals():
    from operator_ai import member_lead as M
    hot = M.score("We moved to Valencia last year and I still can't talk to the neighbours. I tried Duolingo for months. Is the group coaching live, and how much is it all?", BIZ)
    assert hot["tier"] == "hot" and hot["contradictions"] == [] and hot["route"]["route"] == "closer"
    s = M.score("hi, just browsing", BIZ)
    assert s["tier"] == "cold" and s["score"] == 0 and any("not buying yet" in w and "just browsing" in w for w in s["breakdown"])
    s = M.score("Moved to Spain last year. I'm not ready to buy anything yet and I'm not interested in starting now.", BIZ)
    assert s["tier"] == "cold" and not any(w.startswith("+30 buying intent") for w in s["breakdown"]) and not any(w.startswith("+15 timeline: now") for w in s["breakdown"])
    s = M.score("Moved to Spain last year. I want to start now but probably not until next year. How much is it?", BIZ)
    assert s["contradictions"] and any(c.startswith("timeline:") for c in s["contradictions"])
    assert s["tier"] != "hot" and s["route"]["route"] in ("setter", "nurture") and any(r.startswith("clear up: timeline") for r in s["route"]["reasons"])

def test_member_questions_come_from_the_member_profile_not_the_agency_script():
    from operator_ai import member_lead as M
    assert M.member_questions(BIZ) == ["Which part of Spain are you in?", "How often do you get to speak Spanish each week?"]
    assert M.score("hola", BIZ)["questions"] == M.member_questions(BIZ)
    default = M.member_questions({})
    agency = " ".join(q["q"] for q in S.QUESTIONS).lower()
    assert default and not any(w in " ".join(default).lower() for w in ("revenue", "capital", "invest", "ads"))
    assert "revenue" in agency                                                                    # the owner script stays the owner's
    assert M.member_questions({"questions": "Where are you based?\nWhen do you want to start"}) == ["Where are you based?", "When do you want to start?"]

# ------------------------------------------------------------------ tenants: two members never share leads; a draft is not a booking
def _client(scope="empty"):
    from operator_ai import tenancy
    tid = f"c{uuid.uuid4().hex[:8]}"
    tenancy.provision(tid, f"Client {tid} (DEMO)", "client", scope, owner_username="boss", owner_password=PW)
    return tid

def _chain_lead(answers, name="Pat Fictional (DEMO)"):
    from operator_ai import db, chain
    chain.init()
    lid = db.x("INSERT INTO chain_leads(leadgen_id,source,name,email,business,answers,stage,created,updated) VALUES(?,?,?,?,?,?,?,?,?)",
               (f"lg-{uuid.uuid4().hex[:8]}", "meta_lead_ads", name, "pat.demo@example.invalid", "Fictional Fitness (DEMO)", json.dumps(answers), "received", time.time(), time.time()))
    return lid

def test_chain_map_answers_keeps_raw_text_and_qualifies_through_the_normaliser():
    from operator_ai import tenancy, db, chain
    fields = {"full_name": "Pat Fictional", "email": "p@example.invalid", "monthly_revenue": "1.5k", "capital_ready": "not ready",
              "when_can_you_start": "not now", "are_you_the_decision_maker": "not me, my partner decides", "biggest_bottleneck": ""}
    a = chain.map_answers(fields)
    assert a["revenue"] == "1.5k" and a["capital"] == "not ready" and a["asked"] == ["revenue", "capital", "timeline", "decision"]
    blank = chain.map_answers({"full_name": "X", "monthly_revenue": "", "capital_ready": None})
    assert blank["revenue"] == "" and blank["capital"] == "" and blank["asked"] == ["revenue", "capital"]
    t = _client()
    with tenancy.use(t):
        lid = _chain_lead({k: v for k, v in a.items() if k not in ("email", "phone")})
        q = chain.qualify(lid)
        assert q["fields"]["revenue"]["value"] == 1500 and q["fields"]["capital"]["value"] == "no" and q["fields"]["timeline"]["value"] == "later"
        assert q["fields"]["decision"]["value"] == "no" and q["tier"] == "cold" and q["route"]["route"] == "nurture" and q["booked"] is False
        lid2 = _chain_lead({"revenue": "", "capital": "", "timeline": "", "decision": "", "bottleneck": "", "asked": ["revenue", "capital", "timeline", "decision"]})
        q2 = chain.qualify(lid2)
        assert q2["unknown"] == ["revenue", "capital", "timeline", "decision"] and q2["score"] == 0 and q2["tier"] == "cold"
        assert all("asked, not answered" in w for w in q2["breakdown"][:4])
        lid3 = _chain_lead({"revenue": "20000", "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "low show-up rate on booked sales calls"})
        assert chain.qualify(lid3)["route"]["route"] == "closer"
        assert db.q("SELECT stage FROM chain_leads WHERE id=?", (lid3,), one=True)["stage"] == "qualified"

def test_two_members_leads_never_share_state():
    from operator_ai import tenancy, db, settings, member_lead as M
    a, b = _client(), _client()
    with tenancy.use(a):
        settings.put("business", {**BIZ, "name": "DEMO Hablamos A"}, "test")
        la = _chain_lead({"revenue": "20000", "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "low show-up rate on booked sales calls"}, "Lead A (DEMO)")
        qa = __import__("operator_ai.chain", fromlist=["x"]).qualify(la)
        oa = M.run({"name": "DEMO Ana", "message": "DEMO Ana: 'We moved to Valencia last year and still freeze talking to neighbours. How much is the course?'", "demo": 1})
    with tenancy.use(b):
        settings.put("business", {**BIZ, "name": "DEMO Hablamos B", "questions": ["Do you live in Spain full time?"]}, "test")
        lb = _chain_lead({"revenue": "", "capital": "not ready", "timeline": "not now", "decision": "no", "bottleneck": ""}, "Lead B (DEMO)")
        qb = __import__("operator_ai.chain", fromlist=["x"]).qualify(lb)
        ob = M.run({"name": "DEMO Ben", "message": "DEMO Ben: 'just browsing'", "demo": 1})
    assert qa["tier"] == "hot" and qb["tier"] == "cold" and oa["score"]["tier"] != "cold" and ob["score"]["tier"] == "cold"
    assert ob["questions"] == ["Do you live in Spain full time?"] and oa["questions"] == M.member_questions(BIZ)
    with tenancy.use(a):
        assert [r["name"] for r in db.q("SELECT name FROM chain_leads")] == ["Lead A (DEMO)"]
        assert [r["name"] for r in db.q("SELECT name FROM leads")] == ["DEMO Ana"]
        assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == len(oa["queued"]) and all("Hablamos B" not in (r["body"] or "") for r in db.q("SELECT body FROM queue"))
        assert settings.get("business")["name"] == "DEMO Hablamos A"
    with tenancy.use(b):
        assert [r["name"] for r in db.q("SELECT name FROM chain_leads")] == ["Lead B (DEMO)"]
        assert [r["name"] for r in db.q("SELECT name FROM leads")] == ["DEMO Ben"]
        assert db.q("SELECT COUNT(*) n FROM queue", one=True)["n"] == len(ob["queued"])
        assert all("Hablamos A" not in (r["body"] or "") for r in db.q("SELECT body FROM queue"))
    assert a != b and tenancy.get(a)["id"] != tenancy.get(b)["id"]

def test_draft_or_request_is_not_booked_only_a_confirmed_record_is():
    from operator_ai import tenancy, db, chain, settings, member_lead as M
    t = _client()
    with tenancy.use(t):
        lid = _chain_lead({"revenue": "20000", "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "low show-up rate on booked sales calls"})
        chain.qualify(lid)
        assert chain.is_booked(lid) is False and chain.booking_state(lid) == {"booked": False, "bookings": {}, "pending_requests": 0}
        # a proposed invite with a pending queue item: a request, not a booking
        qid = db.enqueue(None, "booking", "calendar-invite", "calendar (local)", "pat.demo@example.invalid", "Call", "DEMO body", {"chain_lead": lid}, demo=True)
        bid = db.x("INSERT INTO chain_bookings(lead_id,queue_id,event_id,start,end,tz,attendee,mode,status,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                   (lid, qid, f"ev-{uuid.uuid4().hex[:8]}", "2026-11-10T10:00:00+00:00", "2026-11-10T10:30:00+00:00", "Europe/London", "pat.demo@example.invalid", "local", "proposed", time.time(), time.time()))
        chain._stage(lid, "invite_proposed")
        assert chain.is_booked(lid) is False and chain.booking_state(lid)["pending_requests"] == 1
        with pytest.raises(ValueError, match="confirmed booking"): chain.mark_outcome(lid, "showed", by="closer")
        with pytest.raises(ValueError, match="confirmed booking"): chain.mark_outcome(lid, "no_show", by="closer")
        # even an approved queue item is not a booking until the event exists
        db.x("UPDATE queue SET status='approved' WHERE id=?", (qid,))
        assert chain.is_booked(lid) is False
        # a failed attempt is not a booking either
        db.x("UPDATE chain_bookings SET status='failed' WHERE id=?", (bid,)); assert chain.is_booked(lid) is False
        assert chain.report()["booked_leads"] == 0
        # only the confirmed record counts
        db.x("UPDATE chain_bookings SET status='created' WHERE id=?", (bid,))
        assert chain.is_booked(lid) is True and chain.booking_state(lid)["booked"] is True and chain.report()["booked_leads"] == 1
        chain.mark_outcome(lid, "showed", by="closer")
        assert db.q("SELECT stage FROM chain_leads WHERE id=?", (lid,), one=True)["stage"] == "showed"
        # the member path: a 'booking' draft in the approval queue is never reported as booked
        settings.put("business", BIZ, "test")
        out = M.run({"name": "DEMO Cara", "message": "DEMO Cara: 'We moved to Spain and I still freeze in conversations. How much is it?'", "request": "book them a call for Thursday at 3pm", "demo": 1})
        # G21: no connected calendar here, so the asked-for time is noted, nothing is booked and no booking row is queued
        assert out["booked"] is False and out["booking"]["status"] == "asked" and out["requested_slot"] and "isn't connected" in out["booking"]["note"]
        assert not db.q("SELECT id FROM queue WHERE kind='booking'")
