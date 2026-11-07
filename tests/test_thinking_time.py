"""Package 51: thinking-time facilitation, priority and time-blocked execution. Offline, deterministic, no LLM, no calendar, no trading.
All member data below is DEMO fixture data invented for the test."""
import json
from operator_ai import thinking_time as TT

# Two contrasting DEMO members
SOLO = {"business_name": "DEMO Dad Fit", "offer": "6-week fat loss coaching for busy dads", "price": 497, "icp": "dads 35-50 with desk jobs",
        "goal": "£20k a month", "revenue_month": 6000, "team": 1, "hours_week": 30, "channel": "Instagram DMs"}
AGENCY = {"business_name": "DEMO Scale Ads", "offer": "", "price": "", "icp": "", "goal": "", "team": 6, "hours_week": 50, "channel": ""}
DIAG_SOLO = {"bottleneck": {"key": "show", "label": "show-up rate", "rate_pct": 40.0, "benchmark": {"min_pct": 60.0}},
             "confidence": {"level": "low"}, "unknowns": {"stages": [{"key": "closed"}], "ads": {"spend": "not given"}}}
COMMITS = [{"title": "Client group call", "due": "2026-11-10", "hours": 2, "start": "10:00", "end": "11:00"},
           {"title": "Sales calls", "hours": 12, "start": "14:00", "end": "16:00"}]


def test_questions_differ_by_constraints_and_name_their_basis():
    a = TT.questions(SOLO, DIAG_SOLO, COMMITS); b = TT.questions(AGENCY, None, [])
    qa = {q["question"] for q in a["questions"]}; qb = {q["question"] for q in b["questions"]}
    assert qa and qb and qa != qb
    assert len(qa & qb) <= 1                       # at most the shared 'be honest with yourself' closer
    assert any("show-up rate" in q["question"] for q in a["questions"])          # built from the diagnostics summary passed in
    assert any("busy dads" in q["question"] for q in a["questions"])             # built from the profile
    assert all(q["basis"] for q in a["questions"])                               # every question says which constraint it came from
    assert b["missing"] and "offer" in b["missing"] and "price" in b["missing"]
    assert any(q["id"] == "offer_clarity" for q in b["questions"])              # a gap becomes a question about the gap, never an invented fact
    assert not any("497" in q["question"] for q in b["questions"])              # cross-member isolation: SOLO's price never leaks into AGENCY's questions
    assert "not" in a["note"] and "member" in a["note"]                          # the member answers offline, not the agent


def test_questions_never_assert_missing_facts():
    out = TT.questions({"offer": "DEMO coaching"}, None, None)
    assert any(q["id"] == "offer_price_unknown" for q in out["questions"])
    assert "price" in out["missing"]
    assert not any(c in q["question"] for q in out["questions"] for c in ("£", "$", "€"))   # no invented price


def test_bottleneck_selection_preserves_uncertainty():
    bn = TT.bottleneck(SOLO, DIAG_SOLO, COMMITS)
    assert bn["name"] == "show-up rate" and bn["confidence"] == "low" and bn["source"] == "diagnostics"
    assert any("low" in u for u in bn["uncertainty"]) and any("not measured" in u for u in bn["uncertainty"])
    bn2 = TT.bottleneck(AGENCY, None, [])
    assert bn2["name"] == "offer clarity" and bn2["confidence"] != "high" and bn2["uncertainty"]
    bn3 = TT.bottleneck({"hours_week": 10}, None, [{"title": "x", "hours": 8}, {"title": "y", "hours": 8}])
    assert bn3["name"] == "capacity" and bn3["evidence"]["committed_hours"] == 16
    bn4 = TT.bottleneck({"offer": "DEMO coaching", "price": 1000}, None, [])      # offer known, nothing measured: no invented bottleneck
    assert bn4["name"] == TT.UNKNOWN and bn4["confidence"] == "none" and bn4["uncertainty"]
    assert TT.bottleneck({}, None, [])["name"] == "offer clarity"                  # nothing on file at all: the gap itself is the constraint


def test_ranking_by_impact_then_speed_keeps_assumptions_and_unknowns():
    cands = [{"title": "Weekly giveaway", "impact": 2, "speed": 5, "confidence": "high"},
             {"title": "Account audit for every member", "impact": 5, "speed": 2, "confidence": "low", "assumptions": ["members want audits"], "unknowns": ["cost per audit"]},
             {"title": "Monthly 1:1 check-in", "impact": 5, "speed": 4, "confidence": "medium"},
             {"title": "Unestimated idea"}]
    r = TT.rank_solutions(cands, assumptions=["retention is the goal"])
    titles = [x["title"] for x in r["ranked"]]
    assert titles[:3] == ["Monthly 1:1 check-in", "Account audit for every member", "Weekly giveaway"]   # impact first, speed second
    audit = r["ranked"][1]
    assert audit["confidence"] == "low" and "unverified" in audit["label"] and "cost per audit" in audit["label"]
    assert "members want audits" in audit["assumptions"] and "retention is the goal" in audit["assumptions"]
    une = r["ranked"][-1]; assert "impact not estimated" in une["unknowns"] and "speed not estimated" in une["unknowns"]
    assert r["uncertainty_preserved"] is True and "not a prediction" in r["note"]
    # contrasting member: different candidates -> different order
    r2 = TT.rank_solutions([{"title": "Hire a setter", "impact": 4, "days": 45}, {"title": "Fix show-up reminders", "impact": 4, "days": 2}])
    assert [x["title"] for x in r2["ranked"]] == ["Fix show-up reminders", "Hire a setter"]


def test_vague_answer_gets_clarification_and_unknown_is_accepted():
    assert TT.clarify("desired_outcome", "I want to grow and do better") is not None
    assert TT.clarify("desired_outcome", "£20,000 a month collected by 31 March 2027, measured in Stripe") is None
    assert TT.clarify("actual_state", "it's kind of meh right now") is not None
    assert TT.clarify("actual_state", "unknown") is None                  # 'unknown' marks missing data instead of inventing it
    assert TT.clarify("root_cause_hypotheses", "sales are down") is not None
    assert TT.clarify("root_cause_hypotheses", "it could be the offer price because objections are about money, or it could be lead quality because setters report cold leads") is None
    assert TT.clarify("next_step", "do stuff") is not None
    s = TT.session("What is truly holding me back?", {"desired_outcome": "more clients", "actual_state": "unknown"},
                   perspectives=[{"from": "mentor", "view": "switch to rev share"}])
    assert "desired_outcome" in s["needs_clarification"] and "actual_state" not in s["needs_clarification"]
    assert set(s["missing"]) == set(TT.SESSION_STEPS) - {"desired_outcome", "actual_state"}
    assert s["status"] == "awaiting_member" and s["performed_by"] == "member"
    assert "not authority" in s["perspectives"][0]["role"]
    assert "member's own" in s["agent_claim"] and "only when the member says so" in s["agent_claim"]
    # even a full set of answers is not 'complete' until the member confirms the offline work was done
    full = {k: "£10k by 1 Jan 2027 measured in Stripe, because the offer could be mispriced or leads could be cold; checked 12 calls; option A costs 2 days" for k in TT.SESSION_STEPS}
    assert TT.session("q", full)["status"] == "answered_not_confirmed"
    assert TT.session("q", full, member_confirms_done=True)["status"] == "complete"
    # setup is a suggestion, not a forced 45-minute / three-a-week rule
    assert "member's choice" in s["setup"]["duration_minutes"] and "member's choice" in s["setup"]["cadence"] and s["setup"]["accessible_alternative"]


def test_time_blocks_respect_commitments_and_working_hours_and_never_write_calendar():
    items = [{"title": "Approve 2 drafts", "minutes": 4}, {"title": "Fix show-up reminders", "minutes": 60}, {"title": "Deep work on offer", "minutes": 240}]
    tb = TT.time_blocks(items, COMMITS, working_hours=("09:00", "17:00"), thinking_minutes=45)
    def mins(t): h, m = t.split(":"); return int(h) * 60 + int(m)
    busy = [(mins(c["start"]), mins(c["end"])) for c in COMMITS]
    for b in tb["blocks"]:
        s, e = mins(b["start"]), mins(b["end"])
        assert 9 * 60 <= s < e <= 17 * 60
        assert all(e <= bs or s >= be for bs, be in busy), b          # never overlaps an existing commitment
        assert b["proposal"] is True
    assert tb["blocks"][0]["kind"] == "thinking" and tb["blocks"][0]["minutes"] == 45
    assert any(u["title"] == "Deep work on offer" for u in tb["unplaced"])   # 240 min does not fit the free gaps: listed, not squeezed
    assert tb["proposal_only"] is True and tb["calendar_write"] is False
    dumped = json.dumps(tb).lower()
    assert not any(f'"{k}"' in dumped for k in TT.CALENDAR_WRITE_FIELDS)
    assert "explicit go-ahead" in tb["note"]
    assert len(tb["commitments_kept"]) == 2
    # no forced thinking block when not asked for
    assert all(b["kind"] != "thinking" for b in TT.time_blocks(items, COMMITS)["blocks"])


def test_arithmetic_correction_seven_percent_of_a_million():
    y = TT.yield_check(1_000_000, 7, claimed_monthly=7000)
    assert y["annual"] == 70000 and y["monthly_equivalent"] == 5833.33
    c = y["corrections"][0]; assert c["verdict"] == "wrong" and c["claimed"] == 7000 and c["correct"] == 5833.33
    assert "point about needing more capital stands" in c["text"]
    assert y["no_execution"] is True and any("compounding" in a for a in y["assumptions"]) and any("tax" in a for a in y["assumptions"])
    assert TT.yield_check(1_000_000, 7, claimed_annual=70000)["corrections"][0]["verdict"] == "as stated"
    bad = TT.yield_check(-1, 7); assert bad["ok"] is False and bad["annual"] == TT.UNKNOWN


def test_context_exceptions_are_context_not_trading_actions():
    cu = TT.context_exceptions("dealing with customers who are slow to decide")
    assert cu["rule"] == "patience" and cu["execution"] == "none"
    tr = TT.context_exceptions("trading my own account")
    assert tr["rule"] == "smaller_risk" and "SMALLER risk" in tr["text"] and "bigger" not in tr["text"].split("not bigger")[0]
    assert tr["no_trading_execution"] is True and tr["no_financial_account_action"] is True
    assert TT.context_exceptions("growing my coaching business") is None     # no generic 'bigger bets' advice


def test_no_named_person_impersonation_or_visible_mandate():
    for payload in (TT.questions(SOLO, DIAG_SOLO, COMMITS), TT.session("q", {"desired_outcome": "£5k by June 2027"}), TT.time_blocks([{"title": "x", "minutes": 10}])):
        vis = TT.visible_text(payload).lower()
        assert not any(n in vis for n in TT.NAMED_PEOPLE)                    # provenance stays internal
        assert TT.persona_check(vis) == []
        assert payload["provenance"]["visibility"] == "internal/optional" and payload["provenance"]["mandate"] is False
    assert TT.persona_check("I am Keith Cunningham and here are your questions") == ["impersonates a named person"]
    assert "turns the source into a visible mandate" in TT.persona_check("You must read the Road Less Stupid before you do this")


def test_office_day_plan_keeps_its_shape_and_only_proposes_blocks():
    from operator_ai import db, office
    db.init()
    from operator_ai import workers; workers.init()
    pl = office.plan_day({"username": "owner", "role": "owner"})
    assert set(pl) == {"greeting", "caught_up", "items", "minutes", "date"}
    assert isinstance(pl["items"], list) and 1 <= len(pl["items"]) <= 7 and isinstance(pl["minutes"], int)
    assert pl["date"].split()[1].isdigit() and not pl["date"].startswith("0")   # 'Friday 7 November', portable on Windows
    for i in pl["items"]:
        assert {"title", "why", "minutes"} <= set(i) and "block" in i
        if i["block"]: assert i["block_proposal_only"] is True
        assert not any(k in i for k in TT.CALENDAR_WRITE_FIELDS)
    assert TT.day_label(__import__("datetime").datetime(2026, 11, 7), with_year=True) == "Saturday 7 November 2026"
