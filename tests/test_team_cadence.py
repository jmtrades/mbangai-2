"""Package 53: sales-team operating cadence, enablement and delegation QA. All figures are DEMO data for fictional members, not lesson
examples. Covers: different cadences for different team sizes/cycles; incomplete handoff returned; fabricated bonus / coercion refused;
missed target -> enablement review (not dismissal); cycle-aware judgement; evidence-based progression and commission ownership; workload-
based setter/closer split; no execution fields; the safe outbound cap holds against high-volume teaching examples; cross-member isolation."""
import pytest

from operator_ai import beyond, capacity_model as CM, practice_plan as PP, team_cadence as T

# DEMO: a solo coach on a 14-day cycle vs a 6-person agency on a 45-day cycle.
SOLO = {"member_id": "demo-solo", "sales_cycle_days": 14, "timezone": "Europe/London", "product_change_rate": "monthly",
        "team": [{"member_id": "demo-solo", "name": "Dee", "role": "owner", "workdays": ["Tue", "Wed", "Thu"], "start_hour": 10, "end_hour": 15,
                  "recording_consent": True}]}
AGENCY = {"member_id": "demo-agency", "sales_cycle_days": 45, "timezone": "America/New_York", "escalation_contact": "ops lead (Sam)",
          "team": [{"name": f"Rep{i}", "role": "closer" if i < 3 else "setter", "workdays_per_week": 5, "start_hour": 8 + (i % 2), "end_hour": 17,
                    "recording_consent": i != 4} for i in range(6)]}

GOOD_TASK = {"member_id": "demo-agency", "assignee": "Rep3", "outcome": "20 eligible old leads re-engaged with a value follow-up draft",
             "how": "use the reactivation checklist; drafts go to the approval queue", "deadline": "2026-11-20",
             "resources": ["reactivation checklist", "case-study sheet"], "motivation": "these leads already asked about the offer",
             "blockers": "none known; calendar access confirmed"}


def _exec_free(obj):
    assert PP.execution_fields(obj) == [], PP.execution_fields(obj)
    if isinstance(obj, dict): assert not any(k in obj for k in CM.FORBIDDEN_KEYS)


# ------------------------------------------------------------------------------------------------ cadence
def test_two_members_get_different_cadences():
    a, b = T.propose_cadence(SOLO), T.propose_cadence(AGENCY)
    assert a["team_size"] == 1 and b["team_size"] == 6
    # solo: practice without an invented partner, inside her own hours/days, weekly self-review, monthly product update
    pa = a["people"][0]["daily_preparation"]
    assert "no stand-in partner is invented" in pa["format"] and pa["days"] == ["Tue", "Wed", "Thu"] and "10:00 Europe/London" in pa["when"]
    assert a["collective_review"]["frequency"] == "weekly" and "self-review" in a["collective_review"]["format"]
    assert a["product_knowledge"]["frequency"] == "monthly"
    assert a["performance_review"]["interval_days"] == 14
    # agency: paired role-play, twice-weekly collective review of CONSENTED recordings only, weekly product update, 45-day judgement window
    pb = b["people"][0]["daily_preparation"]
    assert "paired role-play" in pb["format"] and "America/New_York" in pb["when"]
    assert b["collective_review"]["frequency"] == "twice weekly" and b["collective_review"]["eligible_people"] == 5
    assert b["people"][4]["in_collective_review"] is False and "one-to-one review only if they agree" in b["people"][4]["review_note"]
    assert b["product_knowledge"]["frequency"] == "weekly" and "ops lead (Sam)" in b["product_knowledge"]["unknown_answer_rule"]
    assert b["performance_review"]["interval_days"] == 45
    assert a["people"][0]["daily_preparation"]["minutes"] != pb["minutes"]
    # meetings are owner-approved drafts; nothing scheduled
    for c in (a, b):
        assert c["decision"] == "owner" and all(mt["status"] == "draft" and mt["approved"] is False and mt["decision"] == "owner" for mt in c["meeting_drafts"])
        _exec_free(c)


def test_cadence_unknown_hours_and_private_fields_ignored():
    m = {"member_id": "demo-x", "team": [{"name": "Ana", "role": "setter", "family_status": "two kids", "religion": "x"}]}
    c = T.propose_cadence(m)
    assert c["people"][0]["daily_preparation"]["when"].startswith("unknown") and "sales_cycle_days" in c["unknown"]
    assert set(c["ignored_private_fields"]["Ana"]) == {"family_status", "religion"}
    assert "two kids" not in str(c)


def test_cross_member_isolation():
    leak = dict(SOLO, team=SOLO["team"] + [{"member_id": "demo-agency", "name": "Rep0"}])
    with pytest.raises(T.IsolationError): T.propose_cadence(leak)
    with pytest.raises(T.IsolationError):
        T.progression("Dee", [{"member_id": "demo-agency", "person": "Dee", "id": "r1", "source": "crm", "type": "orientation_done"}], member_id="demo-solo")


# ------------------------------------------------------------------------------------------------ handoffs
def test_complete_handoff_is_owner_draft():
    h = T.handoff(GOOD_TASK, as_of="2026-11-07")
    assert h["status"] == "draft_ready_for_owner_approval" and h["missing"] == [] and h["issues"] == []
    assert h["approved"] is False and h["decision"] == "owner" and h["deadline_date"] == "2026-11-20"
    _exec_free(h)


@pytest.mark.parametrize("field", T.HANDOFF_FIELDS)
def test_incomplete_handoff_returned(field):
    t = dict(GOOD_TASK); t[field] = "" if field != "resources" else []
    h = T.handoff(t, as_of="2026-11-07")
    assert h["status"] == "returned_for_completion" and field in h["missing"]


def test_handoff_bad_deadline_bonus_and_coercion_returned():
    assert "deadline is not a date" in T.handoff(dict(GOOD_TASK, deadline="ASAP"))["issues"][0]
    assert "already past" in T.handoff(dict(GOOD_TASK, deadline="2026-11-01"), as_of="2026-11-07")["issues"][0]
    bonus = T.handoff(dict(GOOD_TASK, motivation="hit it two weeks in a row and you get a $500 bonus"))
    assert bonus["status"] == "returned_for_completion" and "without owner-approved written terms" in bonus["issues"][0]
    ok = T.handoff(dict(GOOD_TASK, motivation="commission per the signed comp plan", approved_terms_ref="comp-plan-2026-v2"))
    assert ok["status"] == "draft_ready_for_owner_approval" and "not created or changed here" in ok["pay_terms"]
    shame = T.handoff(dict(GOOD_TASK, how="get it done or you're out, no excuses"))
    assert shame["status"] == "returned_for_completion" and "coercive" in shame["issues"][0]


# ------------------------------------------------------------------------------------------------ missed target / cycle
def test_missed_target_prompts_enablement_review_not_dismissal():
    r = T.missed_target_review("Rep1", target=8, actual=3, days_observed=60, sales_cycle_days=45,
                               provided={"product_training": False, "roleplay": True, "health_notes": "x"},
                               notes="two weeks under KPI, fire him", member_id="demo-agency")
    assert r["status"] == "enablement_review" and r["decision"] == "owner"
    assert "product-knowledge training on the current offer" in r["gaps_to_fix_first"]
    assert {c["check"]: c["provided"] for c in r["checklist"]}["call_reviews"] == "unknown"     # missing is unknown, not a fault
    assert r["refused"] and "not proposed by this review" in r["refused"][0]
    assert r["ignored_private_fields"] == ["health_notes"]
    text = str(r).lower()
    assert "dismiss" not in str(r.keys()).lower() and "fire" not in str({k: v for k, v in r.items() if k != "refused"}).lower()
    assert "automatic dismissal" in text and "no automatic" in text
    _exec_free(r)


def test_cycle_aware_no_judgement_before_cycle_completes():
    # two weeks of underperformance on a 45-day cycle: not judged
    r = T.missed_target_review("Rep2", target=8, actual=1, days_observed=14, sales_cycle_days=45)
    assert r["status"] == "not_assessable_yet" and r["checklist"] == [] and r["next_review_after_days"] == 45
    # same numbers on a 14-day cycle: an enablement review opens
    assert T.missed_target_review("Rep2", 8, 1, 14, 14)["status"] == "enablement_review"
    assert T.missed_target_review("Rep2", 8, 1, 30, None)["status"] == "not_assessable_yet"
    assert T.missed_target_review("Rep2", None, 1, 30, 14)["status"] == "unknown"


# ------------------------------------------------------------------------------------------------ progression / commission
def _rec(i, typ, **kw): return {"member_id": "demo-agency", "person": "Rep5", "id": f"e{i}", "source": "calendar", "type": typ, **kw}

def test_progression_uses_recorded_evidence_only():
    recs = [_rec(0, "orientation_done")] + [_rec(i, "call_shadowed") for i in range(1, 4)]
    p = T.progression("Rep5", recs, member_id="demo-agency")
    assert p["proposed_stage"] == "supervised_lead" and p["decision"] == "owner"
    assert {a["field"] for a in p["assumptions"]} == set(T.DEFAULT_THRESHOLDS)            # defaults labelled
    # inferred / unsourced / unconsented records never count
    more = recs + [_rec(10 + i, "call_led_supervised") for i in range(5)] + [
        _rec(20, "call_reviewed", recording_consent=True, competence_ok=True),
        _rec(21, "call_reviewed", recording_consent=False, competence_ok=True),
        {**_rec(22, "call_reviewed", recording_consent=True, competence_ok=True), "inferred": True},
        {**_rec(23, "call_reviewed", recording_consent=True, competence_ok=True), "source": ""}]
    p2 = T.progression("Rep5", more, member_id="demo-agency")
    assert p2["proposed_stage"] == "supervised_lead" and p2["reviewed_competence_ok"] == 1 and len(p2["evidence_rejected"]) == 3
    p3 = T.progression("Rep5", more + [_rec(30, "call_reviewed", recording_consent=True, competence_ok=True)], member_id="demo-agency")
    assert p3["proposed_stage"] == "independent"
    # owner thresholds replace defaults; time in seat alone never promotes
    assert T.progression("Rep5", recs, member_id="demo-agency", thresholds={"min_shadowed": 5})["proposed_stage"] == "shadow"
    assert T.progression("Rep5", [], member_id="demo-agency")["proposed_stage"] == "orientation"
    with pytest.raises(ValueError): T.progression("Rep5", recs, thresholds={"min_shadowed": 3, "age_band": "under 30"})
    _exec_free(p3)


def test_commission_ownership_from_recorded_transfers_only():
    tr = [{"id": 7, "lead_id": 42, "from_owner": "Rep0", "to_cleaner": "Rep5", "transferred_at": 100.0}]
    c = T.commission_owner(42, original_owner="Rep0", transfers=tr, outcomes=[{"id": "o1", "lead_id": 42}, {"id": "o2", "lead_id": 42, "inferred": True}])
    assert c["holder"] == "Rep5" and "transfer #7" in c["basis"] and c["recorded_outcomes"] == ["o1"]
    assert T.commission_owner(43, original_owner="Rep0", transfers=tr)["holder"] == "Rep0"
    assert T.commission_owner(44, transfers=[])["holder"] == "unknown"
    # read-only integration with growth_systems on the empty temp workspace: no transfer rows -> original owner holds
    assert T.commission_owner(99, original_owner="Rep1")["holder"] == "Rep1"
    _exec_free(c)


# ------------------------------------------------------------------------------------------------ split + outbound cap
CLOSER = {"name": "C1", "hours_per_day": 6, "call_minutes": 45, "workdays_per_week": 5}
def _days(n, calls, leads, fu, fu_step=0):
    return [{"date": f"2026-10-{i + 1:02d}", "scheduled_calls": calls, "new_leads": leads, "eligible_followups": fu + fu_step * i} for i in range(n)]

def test_split_from_actual_workload():
    short = T.split_proposal({"closer": CLOSER, "days": _days(5, 4, 10, 5)})
    assert short["proposal"] == "insufficient_history"
    light = T.split_proposal({"closer": CLOSER, "days": _days(10, 4, 10, 10), "minutes_per_new_lead": 5, "minutes_per_followup": 3})
    assert light["proposal"] == "closer_only" and light["assumptions"] == []       # 180+50+30 = 260 <= 360 minutes
    heavy = T.split_proposal({"closer": CLOSER, "days": _days(10, 6, 30, 20), "minutes_per_new_lead": 5, "minutes_per_followup": 3})
    assert heavy["proposal"] == "setter_plus_closer"                                # 270+150+60 = 480 > 360
    backlog = T.split_proposal({"closer": CLOSER, "days": _days(10, 4, 10, 10, fu_step=10), "minutes_per_new_lead": 5, "minutes_per_followup": 3})
    assert backlog["proposal"] == "cleaner_first" and backlog["followup_backlog_growing"] and "recorded transfer" in backlog["reason"]
    over = T.split_proposal({"closer": CLOSER, "days": _days(10, 9, 2, 2)})
    assert over["proposal"] == "second_closer_review" and over["closer_slots_per_day"] == 8
    assert T.split_proposal({"closer": {"name": "C1"}, "days": _days(10, 4, 10, 10)})["proposal"] == "unknown"
    for r in (short, light, heavy, backlog, over):
        assert r["decision"] == "owner"; _exec_free(r)


def test_outbound_cap_respected_against_teaching_volumes():
    import inspect
    cap = inspect.signature(beyond.setter_league).parameters["cap"].default
    assert T.OUTBOUND_CAP_PER_SENDER_PER_DAY == cap == 5
    for teaching in (150, 250, 300):
        o = T.outbound_limit(teaching, senders=1)
        assert o["allowed_per_day"] == 5 and "anecdotes, not targets" in o["flag"]
    assert T.outbound_limit(300, senders=2)["allowed_per_day"] == 10
    assert T.outbound_limit(3)["allowed_per_day"] == 3 and T.outbound_limit(3)["flag"] is None
    s = T.split_proposal({"closer": CLOSER, "days": _days(10, 6, 30, 20), "requested_outreach_per_day": 300})
    assert s["outreach"]["allowed_per_day"] == 5


# ------------------------------------------------------------------------------------------------ whole plan
def test_build_has_no_execution_fields_and_owner_decides():
    m = dict(AGENCY, as_of="2026-11-07", handoffs=[GOOD_TASK, dict(GOOD_TASK, blockers="")],
             evidence=[{"member_id": "demo-agency", "person": "Rep0", "id": "x1", "source": "crm", "type": "orientation_done"}],
             workload={"closer": CLOSER, "days": _days(10, 6, 30, 20), "requested_outreach_per_day": 250},
             target_results=[{"person": "Rep1", "target": 8, "actual": 2, "days_observed": 20}])
    plan = T.build(m)
    assert [h["status"] for h in plan["handoffs"]] == ["draft_ready_for_owner_approval", "returned_for_completion"]
    assert plan["target_reviews"][0]["status"] == "not_assessable_yet"              # 20 days inside a 45-day cycle
    assert plan["progression"][0]["proposed_stage"] == "shadow" and plan["split"]["outreach"]["allowed_per_day"] == 5
    assert plan["decision"] == "owner"
    _exec_free(plan)
