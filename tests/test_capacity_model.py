"""cap49: operational capacity/growth model. Two contrasting members get different bottlenecks; ramp lead time moves the hire-by date;
people needed round UP; a 2-week rep on a 30-day sales cycle is not judged; enablement vs hire; missing inputs -> unknown (never a false
zero); no spend/hire action fields; deterministic; reconciles to the scaling_plan numbers; defaults are labelled assumptions."""
import json
from operator_ai import capacity_model as CM, hiring

# DEMO figures for two fictional members (not lesson examples): a solo coach and a small agency.
SOLO = {"goal_revenue": 30000, "price": 3000, "show_pct": 70, "close_pct": 25, "booking_pct": 50, "qualified_pct": 40,
        "sales_cycle_days": 14, "horizon_days": 90, "hiring_lead_time_days": 21, "ramp_days": 30,
        "delivery_hours_per_client_month": 8, "delivery_hours_capacity_month": 60, "clients_active": 4,
        "team": [{"name": "Dee", "role": "owner", "hours_per_day": 3, "workdays_per_week": 4, "availability_pct": 100, "call_minutes": 45,
                  "calls_held_last_30": 40, "monthly_cost": 0}], "other_costs_monthly": 2000}
AGENCY = {"goal_revenue": 120000, "price": 4000, "show_pct": 70, "close_pct": 20, "booking_pct": 50, "qualified_pct": 40,
          "sales_cycle_days": 30, "horizon_days": 90, "hiring_lead_time_days": 21, "ramp_days": 30, "hire_monthly_cost": 3000, "hiring_budget_monthly": 7000,
          "delivery_hours_per_client_month": 2, "delivery_hours_capacity_month": 400, "clients_active": 10, "other_costs_monthly": 20000,
          "team": [{"name": "S1", "role": "setter", "hours_per_day": 6, "workdays_per_week": 5, "availability_pct": 90, "call_minutes": 15, "calls_held_last_30": 400, "monthly_cost": 2500},
                   {"name": "S2", "role": "setter", "hours_per_day": 6, "workdays_per_week": 5, "availability_pct": 90, "call_minutes": 15, "calls_held_last_30": 380, "monthly_cost": 2500},
                   {"name": "C1", "role": "closer", "hours_per_day": 6, "workdays_per_week": 5, "availability_pct": 90, "call_minutes": 45, "calls_held_last_30": 140, "monthly_cost": 4000}]}

def test_two_members_different_bottlenecks():
    solo, ag = CM.build(SOLO), CM.build(AGENCY)
    # solo coach: 10 sales -> 40 calls held; 4 slots/day x 4 days x 4.33 = 69 slots; delivery (14 x 8 = 112h vs 60h) is the wall
    assert solo["demand"]["sales"] == 10 and solo["demand"]["calls_held"] == 40 and solo["stages"]["closing"]["capacity_slots_month"] == 69
    assert solo["bottleneck"] == "delivery" and solo["stages"]["delivery"]["status"] == "over"
    # agency: 30 sales -> 150 held / 215 booked / 430 qualified; setters 2 x 467 slots cover it; one closer has 155 slots for 150 calls: tight;
    # delivery 40 x 2 = 80h of 400h. The closing seat, not delivery, is where this member is constrained.
    assert ag["demand"] == {"sales": 30, "calls_held": 150, "calls_booked": 215, "qualified": 430, "leads": 1075}
    assert ag["bottleneck"] == "closing" and ag["stages"]["closing"]["status"] == "tight" and ag["stages"]["setting"]["status"] == "ok"
    assert solo["bottleneck"] != ag["bottleneck"]
    assert ag["finding"] == "none" and ag["proposals"] == []          # tight is not over: no hire proposed for the agency as it stands

def test_ceiling_rounding_and_hire_proposal_without_action_fields():
    m = dict(AGENCY, goal_revenue=240000)                              # 60 sales -> 300 calls held against 155 closer slots
    r = CM.build(m)
    assert r["bottleneck"] == "closing" and r["finding"] == "hiring_need"
    p = r["proposals"][0]
    assert p["role"] == "closer" and p["people_needed_total"] == 2 and p["additional_people"] == 1 and "ceiling" in p["rounding"]
    m2 = dict(m, goal_revenue=260000)                                  # 65 sales -> 325 held: 2.10 closers -> 3, not 2
    p2 = CM.build(m2)["proposals"][0]
    assert p2["people_needed_total"] == 3 and p2["additional_people"] == 2 and p2["rounding"].endswith("ceiling 3")
    # budget is a check, not a spend: 1 x 3000 fits 7000; 2 x 3000 fits too; 3 would not
    assert p["budget"]["fits"] is True and p2["budget"]["fits"] is True
    assert CM.build(dict(m2, hiring_budget_monthly=5000))["proposals"][0]["budget"]["fits"] is False
    assert "exceeds" in CM.build(dict(m2, hiring_budget_monthly=5000))["proposals"][0]["budget"]["note"]
    # no action, spend, firing or pay field anywhere; every proposal is the owner's decision
    for key in CM.FORBIDDEN_KEYS: assert key not in r and key not in p
    assert p["kind"] == "proposal" and p["decision"] == "owner"
    blob = json.dumps(r["proposals"]).lower()                          # the proposals themselves carry no firing/pay/posting language
    for word in ("fire ", "dismiss", "terminate", "salary", "post the listing", "approved"): assert word not in blob
    assert "nothing here hires, dismisses, pays or spends" in r["note"]

def test_ramp_lead_time_shifts_hire_date():
    m = dict(AGENCY, goal_revenue=240000)
    a = CM.build(dict(m, ramp_days=30))["proposals"][0]
    b = CM.build(dict(m, ramp_days=60))["proposals"][0]
    assert a["lead_time_days"] == 51 and b["lead_time_days"] == 81
    assert a["hire_by_days_from_now"] == 39 and b["hire_by_days_from_now"] == 9 and a["hire_by_days_from_now"] - b["hire_by_days_from_now"] == 30
    late = CM.build(dict(m, ramp_days=90))["proposals"][0]
    assert late["hire_by_days_from_now"] < 0 and "already late" in late["timing"]
    dated = CM.build(dict(m, ramp_days=30), as_of="2026-01-01")["proposals"][0]
    assert dated["hire_by_date"] == "2026-02-09"
    assert "hire_by_date" not in a                                     # no dates unless the caller passes as_of (deterministic)

def test_sales_cycle_exception_ramping_rep_not_judged():
    team = AGENCY["team"] + [{"name": "C2", "role": "closer", "status": "ramping", "days_in_seat": 14, "hours_per_day": 6, "call_minutes": 45, "calls_held_last_30": 10, "monthly_cost": 3000}]
    r = CM.build(dict(AGENCY, team=team, sales_cycle_days=30, ramp_close_pct=8))
    c2 = next(p for p in r["people"] if p["name"] == "C2")
    assert c2["assessable"] is False and "30-day sales cycle" in c2["note"] and "not judged" in c2["note"]
    assert r["cohorts"]["not_assessable_yet"] == ["C2"] and r["cohorts"]["ramping"] == ["C2"] and "C1" in r["cohorts"]["performing"]
    # cohorts carry separate conversion assumptions: ramping uses the member's ramp rate, performing the team rate
    assert c2["close_pct"] == 8 and c2["cohort_basis"] == "ramping cohort"
    assert next(p for p in r["people"] if p["name"] == "C1")["close_pct"] == 20
    # the same rep after one full cycle is assessable
    team2 = AGENCY["team"] + [dict(team[-1], days_in_seat=31)]
    assert next(p for p in CM.build(dict(AGENCY, team=team2, sales_cycle_days=30, ramp_close_pct=8))["people"] if p["name"] == "C2")["assessable"] is True
    # no member ramp rate: the default is used AND labelled as an assumption; with a member rate no such assumption appears
    r2 = CM.build(dict(AGENCY, team=team))
    assert any(a["field"] == "ramp_close_pct" and a["label"] == "assumption" for a in r2["assumptions"])
    assert not any(a["field"] == "ramp_close_pct" for a in r["assumptions"])

def test_enablement_not_hire():
    # over capacity on paper, but the closer used only 30% of slots last month: more output, not more people
    team = [dict(AGENCY["team"][2], calls_held_last_30=45)]
    r = CM.build(dict(AGENCY, goal_revenue=240000, team=AGENCY["team"][:2] + team))
    assert r["finding"] == "enablement" and r["proposals"][0]["what"] == "enablement review" and "fill the calendar" in r["reasons"][0]
    assert not any(p.get("role") for p in r["proposals"])
    # training resources missing: enablement, even when the slots are full
    r2 = CM.build(dict(AGENCY, goal_revenue=240000, training_resources=False))
    assert r2["finding"] == "enablement" and "training resources are missing" in r2["reasons"][0]
    # same gap, full activity, training present: a head-count proposal
    r3 = CM.build(dict(AGENCY, goal_revenue=240000, training_resources=True))
    assert r3["finding"] == "hiring_need" and r3["proposals"][0]["role"] == "closer"
    # a missed target with spare slots and low activity is enablement too, not "none"
    r4 = CM.build(dict(AGENCY, current_revenue=60000, team=AGENCY["team"][:2] + [dict(AGENCY["team"][2], calls_held_last_30=50)]))
    assert r4["finding"] == "enablement" and "32%" in r4["reasons"][0]

def test_missing_inputs_unknown_not_zero():
    r = CM.build({"goal_revenue": 50000, "price": 2500})
    assert r["demand"]["sales"] == 20 and r["demand"]["calls_held"] is None
    assert r["bottleneck"] is None and r["finding"] == "unknown" and r["proposals"] == []
    assert {"show_pct", "close_pct", "delivery_hours_capacity_month"} <= set(r["unknown"])
    # a person whose call hours are not recorded has capacity None (no false zero), and the stage stays unknown
    r2 = CM.build(dict(AGENCY, team=[{"name": "X", "role": "closer"}]))
    x = r2["people"][0]
    assert x["slots_month"] is None and "no false zero" in x["note"]
    assert r2["stages"]["closing"]["capacity_slots_month"] is None and r2["stages"]["closing"]["status"] == "unknown" and "X.hours_per_day" in r2["unknown"]
    assert CM.build({})["finding"] == "unknown"
    lines = CM.summary(CM.build({}))
    assert lines[0].startswith("Bottleneck: unknown") and "inputs missing" in lines[1]

def test_assumptions_labelled_and_never_override_member_data():
    p = {"name": "A", "role": "closer", "hours_per_day": 4}            # workdays/availability/call length not given
    r = CM.build(dict(AGENCY, team=[p]))
    fields = {a["field"] for a in r["assumptions"]}
    assert {"A.workdays_per_week", "A.availability_pct", "A.call_minutes"} <= fields and all(a["label"] == "assumption" for a in r["assumptions"])
    r2 = CM.build(dict(AGENCY, team=[dict(p, workdays_per_week=3, availability_pct=50, call_minutes=60)]))
    assert not {a["field"] for a in r2["assumptions"]} & {"A.workdays_per_week", "A.availability_pct", "A.call_minutes"}
    assert r2["people"][0]["slots_day"] == 4 and r2["people"][0]["slots_month"] == 25   # floor(4 x 3 x 4.33 x 0.5) = 25
    assert "Assumptions" in " ".join(CM.summary(r))

def test_reconciles_to_scaling_plan_targets_and_is_deterministic():
    from operator_ai import scaling_plan as SP
    n = SP.parse("revenue 8k, price 1500, goal 20k, 30 calls a month, 80% show up, 12% close")
    m = CM.from_scaling_numbers(n, team=SOLO["team"], horizon_days=90)
    assert m["goal_revenue"] == 20000 and m["price"] == 1500 and m["show_pct"] == 80 and m["close_pct"] == 12 and m["current_revenue"] == 8000
    r = CM.build(m)
    assert r["demand"]["sales"] == 14 and r["demand"]["calls_held"] == 117      # same goal and price as the scaling plan, no lesson rate substituted
    assert r["stages"]["closing"]["demand"] == 117 and r["stages"]["closing"]["capacity_slots_month"] == 69 and r["bottleneck"] == "closing"
    assert json.dumps(CM.build(AGENCY), sort_keys=True) == json.dumps(CM.build(AGENCY), sort_keys=True)
    assert json.dumps(CM.build(SOLO), sort_keys=True) == json.dumps(CM.build(dict(SOLO)), sort_keys=True)

def test_margin_at_desired_volume():
    r = CM.build(dict(AGENCY, goal_revenue=240000))
    assert r["margin"]["revenue"] == 240000 and r["margin"]["costs"] == 9000 + 3000 + 20000 and r["margin"]["pct"] == 86.7
    assert CM.build(dict(AGENCY, other_costs_monthly=None))["margin"] is None

def test_hiring_adapter_is_a_proposal_only():
    need = hiring.capacity_need(CM.build(dict(AGENCY, goal_revenue=260000)))
    assert need["need"] == "hiring_need" and need["bottleneck"] == "closing" and need["roles"][0] == {
        "role": "closer", "additional_people": 2, "hire_by_days_from_now": 39, "budget": "within the stated budget", "reason": need["reasons"][0]}
    assert "proposal only" in need["decision"] and "nothing posted, hired or paid" in need["decision"]
    assert hiring.capacity_need(CM.build(dict(AGENCY, goal_revenue=240000, training_resources=False)))["need"] == "enablement"
    assert hiring.capacity_need(None) == {"need": "unknown", "bottleneck": None, "roles": [], "reasons": [], "unknown": [], "decision": "owner (proposal only; nothing posted, hired or paid)"}
    for key in CM.FORBIDDEN_KEYS: assert key not in need
