"""cap49: member-specific OPERATIONAL growth model, beyond the revenue maths in scaling_plan.py.

    desired volume -> qualified demand -> call slots -> team capacity -> training/ramp lead time -> delivery load and margin

Policy (from the course handoff, in the member's own numbers, never the lesson's):
- Every number comes from the member's data. Where a figure is missing we either report "unknown" or use an illustrative default
  that is listed under "assumptions" with its label; an assumption is NEVER applied silently when the member supplied the value.
- Capacity is per person: workdays a week x hours a day x availability, one call per slot (a slot holds whole calls, so slots per
  day round DOWN), while people needed round UP (ceiling: 2.1 people means a third person, not a fifth of one).
- Cohorts: a PERFORMING rep is modelled on their own (or the team's) conversion; a RAMPING rep on the ramp conversion. A rep whose
  time in seat is shorter than the sales cycle (or the ramp period) is "not assessable yet": a 2-week-old rep on a 30-day cycle is
  never read as underperforming (tk5140uyu9:101).
- A missed target with slots going unused or with training resources missing is an ENABLEMENT finding, not a hire.
- Planned hires are proposals only: a hire-by lead time (hiring lead + ramp) and a budget check, and the owner decides. The model
  carries no action, spend, firing or compensation field; nothing here changes a team, a payroll or a budget.
- Deterministic: same inputs, same output; dates only when the caller passes `as_of`.
- Exact: every ceiling/floor on a count is taken on an exact Decimal (money.ceil_int / floor_int), so 7 sales at a 70% close rate
  need exactly 10 held calls, not 11 (binary 7 / 0.7 = 10.000000000000002 would ceil to 11).
- A NEW offer does not inherit an old offer's close rate: when the member says the offer is new (or the close rate was measured on a
  different offer id), close_pct is treated as unknown for this offer and the old figure is reported as context only.
"""
import datetime as _dt
import math
from . import money as MN

WEEKS_PER_MONTH = 4.33
ROLE_CALL = {"setter": "setting", "closer": "closing", "coach": "closing", "owner": "closing"}   # which call stage a role's slots feed
# Illustrative defaults: labelled `assumption` in the output whenever they are used; never used when the member gave the figure.
DEFAULTS = {"workdays_per_week": 5, "availability_pct": 100, "call_minutes": {"setting": 15, "closing": 45},
            "ramp_close_pct_ratio": 0.5}        # a ramping closer converts at about half the performing cohort until the member measures it
LOW_UTILISATION = 0.6                            # under this share of slots used, the finding is enablement (output), not head-count
FORBIDDEN_KEYS = ("hire", "fire", "dismiss", "terminate", "pay", "salary", "compensation", "bonus", "spend", "budget_change",
                  "action", "post", "send")      # never top-level output keys: this model proposes, the owner acts

def _num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError): return None

class _Ctx:
    def __init__(self):
        self.assumptions, self.unknown = [], []
    def get(self, d, key, default=None, label=None):
        """Member value if present; else the labelled default (recorded as an assumption); else None (recorded as unknown)."""
        v = _num(d.get(key)) if isinstance(d, dict) else None
        if v is not None: return v
        if default is not None:
            self.assumptions.append({"field": label or key, "value": default, "label": "assumption",
                                     "why": "no member figure; illustrative default, replace with your own number"})
            return float(default)
        if (label or key) not in self.unknown: self.unknown.append(label or key)
        return None

def person_capacity(p, ctx=None, idx=0):
    """One person's monthly call slots from THEIR calendar: workdays x hours x availability, whole calls per day (floor)."""
    ctx = ctx or _Ctx(); name = p.get("name") or f"person {idx + 1}"
    role = str(p.get("role") or "unknown").lower(); stage = ROLE_CALL.get(role)
    out = {"name": name, "role": role, "stage": stage, "status": str(p.get("status") or "performing").lower(), "slots_month": None,
           "slots_day": None, "assessable": True, "note": ""}
    if stage is None: out["note"] = "no call stage for this role (delivery/other)"; return out
    hours = ctx.get(p, "hours_per_day", None, f"{name}.hours_per_day")
    days = ctx.get(p, "workdays_per_week", DEFAULTS["workdays_per_week"], f"{name}.workdays_per_week")
    avail = ctx.get(p, "availability_pct", DEFAULTS["availability_pct"], f"{name}.availability_pct")
    mins = ctx.get(p, "call_minutes", DEFAULTS["call_minutes"][stage], f"{name}.call_minutes")
    if hours is None or mins is None or mins <= 0: out["note"] = "call hours unknown: capacity not computed (no false zero)"; return out
    slots_day = MN.floor_int(MN.D(hours) * 60 / MN.D(mins))               # a slot holds a whole call (exact floor)
    out["slots_day"] = slots_day
    out["slots_month"] = MN.floor_int(slots_day * MN.D(days) * MN.D(WEEKS_PER_MONTH) * MN.D(avail) / 100)
    return out

def build(m, as_of=None):
    """m: the member's numbers (see module doc). Returns the model: stages, bottleneck, finding, proposals, assumptions, unknown."""
    m = dict(m or {}); ctx = _Ctx()
    goal = ctx.get(m, "goal_revenue", None, "goal_revenue"); price = ctx.get(m, "price", None, "price")
    show = ctx.get(m, "show_pct", None, "show_pct"); close = ctx.get(m, "close_pct", None, "close_pct")
    book = _num(m.get("booking_pct")); qual = _num(m.get("qualified_pct"))
    cycle = _num(m.get("sales_cycle_days")); ramp_days = _num(m.get("ramp_days"))
    ramp_close = _num(m.get("ramp_close_pct"))
    horizon = _num(m.get("horizon_days")); lead = _num(m.get("hiring_lead_time_days"))
    hire_cost = _num(m.get("hire_monthly_cost")); budget = _num(m.get("hiring_budget_monthly"))
    current_rev = _num(m.get("current_revenue")); training = m.get("training_resources")   # True / False / None
    offer_note = None
    measured_on = m.get("close_pct_offer_id"); offer_id = m.get("offer_id")
    if close is not None and (m.get("new_offer") is True or (measured_on and offer_id and str(measured_on) != str(offer_id))):
        offer_note = {"field": "close_pct", "old_value": close, "measured_on_offer": measured_on, "offer": offer_id,
                      "why": "a new offer does not inherit another offer's close rate; measure it on this offer (calls held -> sales) before planning on it"}
        close = None
        ctx.assumptions = [a for a in ctx.assumptions if a.get("field") != "close_pct"]
        if "close_pct" not in ctx.unknown: ctx.unknown.append("close_pct")
    # ---- demand chain: sales -> calls held -> calls booked -> qualified -> leads
    demand = {"sales": None, "calls_held": None, "calls_booked": None, "qualified": None, "leads": None}
    if goal is not None and price:
        demand["sales"] = MN.ceil_int(MN.D(goal) / MN.D(price))
        if close: demand["calls_held"] = MN.ceil_int(demand["sales"] * 100 / MN.D(close))
        if demand["calls_held"] is not None and show: demand["calls_booked"] = MN.ceil_int(demand["calls_held"] * 100 / MN.D(show))
        if demand["calls_booked"] is not None:
            demand["qualified"] = MN.ceil_int(demand["calls_booked"] * 100 / MN.D(book)) if book else None
            if demand["qualified"] is None and "booking_pct" not in ctx.unknown: ctx.unknown.append("booking_pct")
        if demand["qualified"] is not None:
            demand["leads"] = MN.ceil_int(demand["qualified"] * 100 / MN.D(qual)) if qual else None
            if demand["leads"] is None and "qualified_pct" not in ctx.unknown: ctx.unknown.append("qualified_pct")
    # ---- team capacity per person, cohorts, sales-cycle exception
    people = []
    if ramp_close is None and close is not None and any(str(p.get("status", "")).lower() == "ramping" for p in m.get("team") or []):
        ramp_close = round(close * DEFAULTS["ramp_close_pct_ratio"], 1)
        ctx.assumptions.append({"field": "ramp_close_pct", "value": ramp_close, "label": "assumption",
                                "why": "ramping cohort conversion not measured yet; set to half the performing rate until you have data"})
    for i, p in enumerate(m.get("team") or []):
        pc = person_capacity(p, ctx, i)
        own = _num(p.get("close_pct"))
        if pc["stage"] == "closing":
            pc["close_pct"] = own if own is not None else (ramp_close if pc["status"] == "ramping" else close)
            pc["cohort_basis"] = "own measured rate" if own is not None else ("ramping cohort" if pc["status"] == "ramping" else "team rate")
        seat = _num(p.get("days_in_seat"))
        if pc["status"] == "ramping" and seat is not None:
            floor_days = max(cycle or 0, ramp_days or 0)
            if floor_days and seat < floor_days:
                pc["assessable"] = False
                pc["note"] = (f"{seat:g} days in seat is shorter than the {floor_days:g}-day " + ("sales cycle" if (cycle or 0) >= (ramp_days or 0) else "ramp")
                              + ": not judged on conversion yet (a 2-week rep on a 30-day cycle has not had one full cycle)")
        pc["calls_held_last_30"] = _num(p.get("calls_held_last_30"))
        people.append(pc)
    stages = {}
    for stage, dkey in (("setting", "qualified"), ("closing", "calls_held")):
        ppl = [p for p in people if p["stage"] == stage]
        known = [p for p in ppl if p["slots_month"] is not None]
        cap = sum(p["slots_month"] for p in known) if known else None
        if ppl and not known: cap = None                                        # records missing: unknown, not zero
        need = demand.get(dkey)
        if stage == "setting" and need is None and demand["calls_booked"] is not None and ppl:
            need = demand["calls_booked"]; note = "qualified demand unknown (no booking_pct): booked calls used as the floor of setter work"
        else: note = ""
        used = sum(p["calls_held_last_30"] or 0 for p in known if p["calls_held_last_30"] is not None) if any(p["calls_held_last_30"] is not None for p in known) else None
        util = round(need / cap, 2) if (need is not None and cap) else None
        stages[stage] = {"people": len(ppl), "capacity_slots_month": cap, "demand": need, "utilisation_needed": util,
                         "slots_used_last_30": used, "activity_share": (round(used / cap, 2) if (used is not None and cap) else None),
                         "status": ("unknown" if util is None else "over" if util > 1 else "tight" if util > 0.85 else "ok"), "note": note}
    # delivery load
    hpc = _num(m.get("delivery_hours_per_client_month")); dcap = _num(m.get("delivery_hours_capacity_month"))
    clients = _num(m.get("clients_active")) or 0
    new_clients = demand["sales"] if demand["sales"] is not None else None
    load = (clients + new_clients) * hpc if (hpc is not None and new_clients is not None) else None
    if load is None: ctx.unknown.append("delivery_hours_per_client_month" if hpc is None else "goal/price for delivery load")
    if dcap is None: ctx.unknown.append("delivery_hours_capacity_month")
    dutil = round(load / dcap, 2) if (load is not None and dcap) else None
    stages["delivery"] = {"hours_needed_month": load, "hours_capacity_month": dcap, "utilisation_needed": dutil,
                          "status": ("unknown" if dutil is None else "over" if dutil > 1 else "tight" if dutil > 0.85 else "ok")}
    if demand["leads"] is not None or demand["qualified"] is not None:
        have = _num(m.get("leads_per_month"))
        stages["demand"] = {"leads_needed": demand["leads"], "leads_now": have,
                            "status": ("unknown" if (have is None or demand["leads"] is None) else "over" if have < demand["leads"] else "ok")}
    # ---- bottleneck: the known stage with the highest needed utilisation, order of the chain breaking ties
    ranked = [(s, stages[s]["utilisation_needed"]) for s in ("setting", "closing", "delivery") if stages[s].get("utilisation_needed") is not None]
    bottleneck = max(ranked, key=lambda t: t[1])[0] if ranked else None
    if stages.get("demand", {}).get("status") == "over" and (bottleneck is None or stages[bottleneck]["utilisation_needed"] <= 1): bottleneck = "demand"
    # ---- finding: hiring need vs enablement vs none vs unknown
    finding, reasons = "unknown", []
    if bottleneck is None: reasons.append("capacity inputs missing: " + ", ".join(ctx.unknown[:6]))
    elif bottleneck == "demand": finding, reasons = "demand", ["not enough leads for the desired volume; the team is not the constraint"]
    else:
        st = stages[bottleneck]
        if st["utilisation_needed"] <= 1:
            finding = "none"; reasons.append(f"{bottleneck} capacity covers the desired volume ({st['utilisation_needed']:.0%} of slots needed)")
            if training is False: finding, reasons = "enablement", ["target missed with slots to spare and training resources missing: fix output first"]
            elif current_rev is not None and goal is not None and current_rev < goal and st.get("activity_share") is not None and st["activity_share"] < LOW_UTILISATION:
                finding, reasons = "enablement", [f"target missed while only {st['activity_share']:.0%} of existing {bottleneck} slots were used in the last 30 days: more output from the people you have, not more people"]
        else:
            finding = "hiring_need"; reasons.append(f"{bottleneck} needs {st['utilisation_needed']:.0%} of current slots: head-count is the constraint")
            if training is False: finding, reasons = "enablement", [f"{bottleneck} is over capacity on paper, but training resources are missing: a new person would ramp into the same gap; enable first, then re-run"]
            elif st.get("activity_share") is not None and st["activity_share"] < LOW_UTILISATION:
                finding, reasons = "enablement", [f"{bottleneck} is over capacity on paper, but only {st['activity_share']:.0%} of existing slots were used: fill the calendar before adding people"]
    # ---- hire proposals: ceiling people, ramp lead time, budget; owner decides
    proposals = []
    for stage in ("setting", "closing"):
        st = stages[stage]
        if finding != "hiring_need" or st.get("utilisation_needed") is None or st["utilisation_needed"] <= 1: continue
        per = st["capacity_slots_month"] / st["people"]
        need_people = MN.ceil_int(MN.D(st["demand"]) / MN.D(per)); extra = need_people - st["people"]
        role = "setter" if stage == "setting" else "closer"
        lead_total = (lead or 0) + (ramp_days or 0)
        hire_by = (horizon - lead_total) if horizon is not None else None
        prop = {"kind": "proposal", "decision": "owner", "stage": stage, "role": role, "people_needed_total": need_people, "additional_people": extra,
                "rounding": f"{st['demand']}/{per:g} = {st['demand'] / per:.2f} -> ceiling {need_people}",
                "lead_time_days": lead_total if (lead is not None or ramp_days is not None) else None,
                "hire_by_days_from_now": hire_by, "timing": ("unknown" if hire_by is None else "already late: ramp will finish after the overload date" if hire_by < 0 else f"start the search within {hire_by:g} days so ramp ends before overload"),
                "ramp_note": (f"a ramping {role} counts at {ramp_close or 'unknown'}% conversion until {(ramp_days or cycle or 0):g} days in seat" if stage == "closing" else ""),
                "budget": "unknown", "reason": reasons[0]}
        if ramp_days is None: prop["timing"] += "; ramp_days unknown, lead time is the hiring lead only" if hire_by is not None else ""
        if hire_cost is not None and budget is not None:
            cost = extra * hire_cost
            prop["budget"] = {"monthly_cost": cost, "budget_monthly": budget, "fits": cost <= budget,
                              "note": "within the stated budget" if cost <= budget else "exceeds the stated budget: fewer hires, a later date or more budget are the options; the owner decides"}
        else: ctx.unknown.extend(k for k in ("hire_monthly_cost", "hiring_budget_monthly") if _num(m.get(k)) is None and k not in ctx.unknown)
        proposals.append(prop)
    if finding == "enablement":
        proposals.append({"kind": "proposal", "decision": "owner", "stage": bottleneck, "role": None, "what": "enablement review",
                          "reason": reasons[0], "checks": ["calendar fill vs slots", "training resources present", "daily activity vs the stage standard", "ramping reps judged only after one sales cycle"]})
    # ---- margin at the desired volume
    team_cost = sum(_num(p.get("monthly_cost")) or 0 for p in m.get("team") or []) if all(_num(p.get("monthly_cost")) is not None for p in m.get("team") or []) and m.get("team") else None
    hires_cost = sum(p["budget"]["monthly_cost"] for p in proposals if isinstance(p.get("budget"), dict))
    other = _num(m.get("other_costs_monthly"))
    margin = None
    if goal is not None and team_cost is not None and other is not None:
        margin = {"revenue": goal, "costs": team_cost + hires_cost + other, "net": goal - team_cost - hires_cost - other}
        margin["pct"] = round(100 * margin["net"] / goal, 1) if goal else None
    else: ctx.unknown.extend(k for k in ("team monthly_cost", "other_costs_monthly") if k not in ctx.unknown and (team_cost is None if k.startswith("team") else other is None))
    # ---- dates only when asked, so the model is deterministic
    if as_of and proposals:
        d0 = _dt.date.fromisoformat(as_of)
        for p in proposals:
            if p.get("hire_by_days_from_now") is not None: p["hire_by_date"] = (d0 + _dt.timedelta(days=int(p["hire_by_days_from_now"]))).isoformat()
    ramping = [p for p in people if p["status"] == "ramping"]
    out = {"inputs": {k: m.get(k) for k in ("goal_revenue", "price", "show_pct", "close_pct", "booking_pct", "qualified_pct", "sales_cycle_days", "ramp_days", "horizon_days")},
           "demand": demand, "people": people, "stages": stages, "bottleneck": bottleneck, "finding": finding, "reasons": reasons,
           "cohorts": {"performing": [p["name"] for p in people if p["status"] == "performing" and p["stage"]], "ramping": [p["name"] for p in ramping],
                       "not_assessable_yet": [p["name"] for p in people if not p["assessable"]]},
           "proposals": proposals, "margin": margin, "assumptions": ctx.assumptions, "unknown": sorted(set(ctx.unknown)), "offer_close_rate": offer_note,
           "note": "Proposals in your own numbers; nothing here hires, dismisses, pays or spends. Illustrative defaults are listed under assumptions."}
    assert not any(k in out for k in FORBIDDEN_KEYS)
    return out

def from_scaling_numbers(nums, **extra):
    """Reconcile to the SAME financial targets scaling_plan uses (revenue/price/goal/calls/show/close); extra = the operational inputs."""
    n = dict(nums or {})
    m = {"goal_revenue": n.get("goal"), "price": n.get("price"), "show_pct": n.get("show"), "close_pct": n.get("close"), "current_revenue": n.get("revenue")}
    m.update(extra)
    return {k: v for k, v in m.items() if v is not None}

def summary(model):
    """Short plain-language lines for a card or chat; no advice to hire or fire, only the finding and the proposals."""
    s = model["stages"]; lines = []
    if model["bottleneck"]: lines.append(f"Bottleneck: {model['bottleneck']}.")
    else: lines.append("Bottleneck: unknown until " + ", ".join(model["unknown"][:4]) + " are filled in.")
    lines.append({"hiring_need": "Finding: head-count, see proposals.", "enablement": "Finding: enablement (output or training), not a hire.",
                  "demand": "Finding: lead volume, the team is not the limit.", "none": "Finding: current team covers the desired volume.",
                  "unknown": "Finding: unknown, inputs missing."}[model["finding"]])
    for p in model["proposals"]:
        if p.get("role"): lines.append(f"Proposal: {p['additional_people']} more {p['role']}(s) ({p['rounding']}); {p['timing']}; budget {p['budget'] if isinstance(p['budget'], str) else p['budget']['note']}. Your decision.")
        else: lines.append(f"Proposal: {p['what']} on {p['stage']}: {p['reason']}")
    if model["cohorts"]["not_assessable_yet"]: lines.append("Not judged yet (inside their first sales cycle): " + ", ".join(model["cohorts"]["not_assessable_yet"]) + ".")
    if model["assumptions"]: lines.append("Assumptions (replace with your numbers): " + ", ".join(f"{a['field']}={a['value']}" for a in model["assumptions"][:6]) + ".")
    return lines
