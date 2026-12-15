"""Package 53: sales-team operating cadence, enablement and delegation QA. Offline, deterministic, pure (no DB writes, no AI call).

What the teaching asks for, kept (course/transcripts/1il5gan3u8.txt:302-345,698-759,918-979; 1ipku3qx11.txt:20-41; sd6zyow7rw; tmdpupt9jv):
- a delegated task names WHAT outcome, HOW, the DEADLINE, the RESOURCES/training, the MOTIVATION and the likely BLOCKERS; a handoff missing
  any of them is incomplete and goes back to the owner for completion (it is never issued half-specified);
- daily preparation before calls, collective review of recorded calls, product-knowledge updates: proposed per member, in that member's
  own team size, working hours, workdays and sales cycle (the source's Mon-Sat 9am / twice-weekly rhythm is one example, not a rule);
- new people ramp orientation -> shadow -> supervised lead -> independent on recorded competence evidence, and a cleaner who works old,
  neglected leads owns them (and their commission) only through a recorded transfer row (growth_systems.assign_cleaner, Package 14);
- setter + closer vs closer-only is decided by the ACTUAL daily workload: scheduled calls, new leads, eligible follow-ups, over weeks.
- "what didn't I provide them?": a missed target first prompts a training/resource review.

What was deliberately NOT copied: automatic dismissal ("two weeks and they're out", "fire people in 24 hours"), punishment/shame/peer
pressure, invented bonus or prize amounts ("hunger games", "$500 bonus"), private-life or protected-trait reasoning, the 150-300 dials a
day volumes as targets (the account-safety outbound cap stands), and judging anyone before one full sales cycle has passed.

Every meeting, outreach, pay or personnel matter here is an owner decision (`decision: "owner"`); outputs carry no execution field
(practice_plan.assert_no_execution_fields) and none of capacity_model.FORBIDDEN_KEYS at the top level. Thresholds the member did not
give are labelled assumptions. Missing numbers are "unknown", never a false zero."""
from . import plurals as _pl
import datetime as _dt
import inspect
import math
import re

from . import capacity_model as CM
from . import practice_plan as PP

try:                                    # Package 33 is in progress: its protected-trait list is used when present
    from . import hiring as _H
    _PROTECTED = _H.PROTECTED
except Exception:                       # pragma: no cover
    _H = None
    _PROTECTED = re.compile(r"\b(age|gender|race|religio\w*|disab\w*|pregnan\w*|marital|family|children|health\w*|medical|mental|looks|appearance)\b", re.I)
try:                                    # Package 14: cleaner role (ownership moves only through recorded transfer rows)
    from . import growth_systems as G
    CLEANER_AFTER_DAYS = G.CLEANER_AFTER_DAYS
except Exception:                       # pragma: no cover
    G = None
    CLEANER_AFTER_DAYS = 21
try:                                    # Package 35: the setter league's per-sender daily cap IS the safe outbound cap
    from . import beyond as _B
    OUTBOUND_CAP_PER_SENDER_PER_DAY = int(inspect.signature(_B.setter_league).parameters["cap"].default)
except Exception:                       # pragma: no cover
    _B = None
    OUTBOUND_CAP_PER_SENDER_PER_DAY = 5

UNKNOWN = "unknown"
OWNER = "owner"
HANDOFF_FIELDS = ("outcome", "how", "deadline", "resources", "motivation", "blockers")
STAGES = ("orientation", "shadow", "supervised_lead", "independent")
EVIDENCE_TYPES = ("orientation_done", "call_shadowed", "call_led_supervised", "call_reviewed", "outcome")
# Labelled assumptions, replaced by the owner's own thresholds whenever given.
DEFAULT_THRESHOLDS = {"min_shadowed": 3, "min_led_supervised": 5, "min_reviewed_ok": 2}
DEFAULT_MINUTES = {"per_new_lead": 5, "per_followup": 3}
MIN_HISTORY_DAYS = 10                  # two working weeks of actual daily records before a split is proposed
SOURCE_VOLUME_EXAMPLES = (150, 250, 300)   # dials/day quoted in the teaching: anecdotes, never targets

PAY_PROMISE = re.compile(r"(\bbonus\w*|\bcommission\w*|\bincentive\w*|\bprize\w*|\bpay ?rise|\braise\b|\bhunger games\b|[£$€]\s?\d|\b\d+\s?%)", re.I)
COERCION = re.compile(r"\b(punish\w*|you'?re out|(?:or|else) (?:you'?re|you are) (?:out|gone|fired)|fire(?:d)? (?:you|them|him|her)|"
                      r"on (?:their|your|his|her) (?:fucking )?ass|peer pressure|being watched|humiliat\w*|name and shame|no excuses?)\b", re.I)
COERCIVE_GUARDS = ("guilt_shame", "unsafe_hours", "hr_payment_automation", "coercive_family", "guaranteed_wealth", "clinical")
DISMISSAL_ASK = re.compile(r"\b(fire|dismiss|terminate|let (?:him|her|them) go|out after|replace (?:him|her|them))\b", re.I)


class IsolationError(PP.IsolationError):
    """A record or person belonging to another member reached this member's plan."""


# ---------------------------------------------------------------------------------------------------------------- helpers
def _num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None

def _s(v): return str(v).strip() if v not in (None, "") else ""

def _date(v):
    try: return _dt.date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError): return None

def _texts(obj):
    if isinstance(obj, dict):
        for v in obj.values(): yield from _texts(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj: yield from _texts(v)
    elif isinstance(obj, str): yield obj

def _coercion_issues(*texts):
    out = []
    for t in texts:
        out += [g for g in PP.guardrails(t) if g in COERCIVE_GUARDS]
        if COERCION.search(t or ""): out.append("coercion")
    return sorted(set(out))

def private_fields(d):
    """Keys of a person/criteria dict that name private-life or protected traits: ignored, never used, reported back."""
    bad = []
    for k in (d or {}):
        words = " ".join(re.split(r"[_\W]+", str(k)))
        if _PROTECTED.search(words) or re.search(r"\b(private|personal|partner|spouse|social|feed|holiday|sleep|lifestyle)\b", words, re.I):
            bad.append(k)
    return bad

def _finish(out):
    """Every output: no execution field anywhere, no capacity-model forbidden key at the top level, owner decides."""
    PP.assert_no_execution_fields(out)
    assert not any(k in out for k in CM.FORBIDDEN_KEYS), [k for k in out if k in CM.FORBIDDEN_KEYS]
    return out

def _own(member_id, item, what):
    mid = (item or {}).get("member_id")
    if mid is not None and member_id is not None and str(mid) != str(member_id):
        raise IsolationError(f"{what} belongs to another member")


# ---------------------------------------------------------------------------------------------------------------- 1. task handoffs
def handoff(task, as_of=None):
    """Check one delegated task. Complete -> a DRAFT handoff the owner approves before it is issued. Missing any of HANDOFF_FIELDS,
    an unparseable/past deadline, a money/bonus promise without owner-approved written terms, or coercive wording -> returned to the
    owner for completion, with the reasons. `blockers` must be stated explicitly ("none known" is a valid statement; empty is not)."""
    t = dict(task or {}); missing, issues = [], []
    for f in HANDOFF_FIELDS:
        v = t.get(f)
        if v is None or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, tuple, dict)) and not v): missing.append(f)
    d = _date(t.get("deadline")) if "deadline" not in missing else None
    if "deadline" not in missing and d is None: issues.append("deadline is not a date (YYYY-MM-DD)")
    ref = _date(as_of) if as_of else None
    if d and ref and d < ref: issues.append(f"deadline {d.isoformat()} is already past")
    motivation = " ".join(_texts(t.get("motivation")))
    pay_terms = _s(t.get("approved_terms_ref"))
    if motivation and PAY_PROMISE.search(motivation) and not pay_terms:
        issues.append("motivation promises money/bonus/commission without owner-approved written terms: state the real agreed terms "
                      "(approved_terms_ref) or use a non-pay motivation; nothing is promised here")
    coerce = _coercion_issues(*_texts({k: t.get(k) for k in HANDOFF_FIELDS + ("notes",)}))
    if coerce: issues.append("coercive or shaming wording (" + ", ".join(coerce) + "): rewrite as support and clear expectations")
    if not _s(t.get("assignee")): missing.append("assignee")
    complete = not missing and not issues
    out = {"kind": "task_handoff", "member_id": t.get("member_id"), "assignee": _s(t.get("assignee")) or UNKNOWN,
           "fields": {f: t.get(f) for f in HANDOFF_FIELDS}, "deadline_date": d.isoformat() if d else None,
           "status": "draft_ready_for_owner_approval" if complete else "returned_for_completion",
           "missing": missing, "issues": issues, "approved": False, "decision": OWNER,
           "pay_terms": ("owner's written agreement " + pay_terms + " (referenced, not created or changed here)") if pay_terms else None,
           "follow_up_check": ("on the deadline: was the outcome met; if not, which of how/resources/training/blockers was missing "
                               "(an enablement question first, never an automatic penalty)"),
           "note": "Delegation draft. Nothing is sent, scheduled or assigned until the owner approves it."}
    return _finish(out)


# ---------------------------------------------------------------------------------------------------------------- 2. cadence proposal
def _workdays(p):
    wd = p.get("workdays")
    if isinstance(wd, (list, tuple)) and wd: return list(wd)
    n = _num(p.get("workdays_per_week"))
    return f"{int(n)} days a week (which days: ask {p.get('name') or 'them'})" if n else UNKNOWN

def propose_cadence(member):
    """member: {member_id, sales_cycle_days, timezone, product_change_rate ('weekly'|'monthly'|None), escalation_contact,
    team: [{name, role, workdays|workdays_per_week, start_hour, end_hour, recording_consent}]}. Returns a member-specific PROPOSAL:
    per-person daily preparation inside their own hours, collective review sized to the team and limited to consented recordings,
    product-knowledge updates, and a cycle-aware review interval. Meetings are drafts for the owner to approve."""
    m = dict(member or {}); mid = m.get("member_id"); team = list(m.get("team") or [])
    for p in team: _own(mid, p, "team member")
    size = len(team); tz = _s(m.get("timezone")) or UNKNOWN
    cycle = _num(m.get("sales_cycle_days")); assumptions, unknown, ignored = [], [], {}
    if cycle is None: unknown.append("sales_cycle_days")
    people = []
    for i, p in enumerate(team):
        name = _s(p.get("name")) or f"person {i + 1}"
        bad = private_fields(p)
        if bad: ignored[name] = bad
        start, end = _num(p.get("start_hour")), _num(p.get("end_hour"))
        if start is None: unknown.append(f"{name}.start_hour")
        minutes = 30 if size >= 2 else 20       # paired role-play needs two turns; solo practice is shorter
        prep = {"minutes": minutes,
                "format": ("paired role-play with a teammate on this week's objections, then the drill cards due (beyond.drills_due)" if size >= 2
                           else "solo practice: objection drill cards due (beyond.drills_due) and a short recorded rehearsal; no stand-in partner is invented"),
                "when": (f"first {minutes} minutes of {name}'s own working day ({int(start):02d}:00 {tz})" if start is not None
                         else "unknown: ask for their working hours; never before or after them"),
                "days": _workdays(p)}
        if start is not None and end is not None and not (start < end): prep["when"] = "unknown: working hours look inconsistent; ask"
        people.append({"name": name, "role": _s(p.get("role")) or UNKNOWN, "daily_preparation": prep,
                       "in_collective_review": p.get("recording_consent") is True,
                       "review_note": ("their recorded calls can be reviewed by the group (consent on file)" if p.get("recording_consent") is True
                                       else "no recording consent on file: not reviewed in the group; one-to-one review only if they agree")})
    consenting = sum(1 for p in people if p["in_collective_review"])
    if size <= 1: review = {"frequency": "weekly", "format": "self-review of your own consented recordings against the call checklist"}
    elif size <= 4: review = {"frequency": "weekly", "format": "collective review of one consented recording; teammates give constructive feedback"}
    else: review = {"frequency": "twice weekly", "format": "collective review rotating through consented recordings; constructive feedback, no public ranking"}
    review["eligible_people"] = consenting if size > 1 else (1 if people and people[0]["in_collective_review"] else 0)
    if size > 1 and consenting == 0: review["frequency"] = "not proposed until at least one person consents to recording review"
    rate = _s(m.get("product_change_rate")).lower()
    pk = {"frequency": ("weekly" if rate == "weekly" or (not rate and size >= 5) else "fortnightly" if rate in ("fortnightly", "biweekly")
                        else "monthly" if rate == "monthly" else "when an update ships, at most weekly"),
          "content": "what changed in the offer, what makes it different, recent client wins and case-study facts (verified, not invented)",
          "unknown_answer_rule": ("a question nobody can answer from the current product facts goes to "
                                  + (_s(m.get("escalation_contact")) or "the responsible person the owner names")
                                  + "; never invent stock, features or an immediate reply")}
    first_judgement = max(14, int(cycle)) if cycle is not None else None
    perf = {"interval_days": first_judgement, "rule": ("no performance judgement inside one full sales cycle of "
                                                       + (f"{int(cycle)} days" if cycle is not None else "unknown length (ask)")
                                                       + "; a miss opens an enablement review (missed_target_review)")}
    meetings = [{"title": "Daily preparation", "frequency": "each person's workday", "status": "draft", "approved": False, "decision": OWNER},
                {"title": "Call review", "frequency": review["frequency"], "status": "draft", "approved": False, "decision": OWNER},
                {"title": "Product-knowledge update", "frequency": pk["frequency"], "status": "draft", "approved": False, "decision": OWNER}]
    if size >= 2:
        meetings.append({"title": "Weekly goals and KPIs (team)", "frequency": "weekly", "status": "draft", "approved": False, "decision": OWNER})
    out = {"kind": "cadence_proposal", "member_id": mid, "team_size": size, "timezone": tz, "sales_cycle_days": cycle,
           "people": people, "collective_review": review, "product_knowledge": pk, "performance_review": perf,
           "meeting_drafts": meetings, "ignored_private_fields": ignored, "assumptions": assumptions, "unknown": sorted(set(unknown)),
           "decision": OWNER,
           "note": ("A proposal in your team's own hours and cycle. No meeting is created and no invitation goes out until you approve; "
                    "the source's six-day 9am rhythm is an example, not a rule.")}
    return _finish(out)


# ---------------------------------------------------------------------------------------------------------------- 3. evidence-based progression
def _usable(rec, member_id, person):
    """A record counts only if it is recorded (has an id and a source), is not inferred, is this person's, and (for reviews) consented."""
    _own(member_id, rec, "evidence record")
    if _s(rec.get("person")) != person: return "another person's record"
    if rec.get("inferred") or not _s(rec.get("id")) or not _s(rec.get("source")): return "not a recorded fact (no id/source, or inferred)"
    if rec.get("type") not in EVIDENCE_TYPES: return "unknown evidence type"
    if rec.get("type") == "call_reviewed" and rec.get("recording_consent") is not True: return "review without recording consent"
    return None

def progression(person, records, member_id=None, thresholds=None):
    """Proposed ramp stage for one person from ACTUAL recorded evidence: orientation -> shadow -> supervised lead -> independent.
    Time in seat, impressions and inferences never move anyone. The owner decides; nothing changes a role, a calendar or pay."""
    name = _s(person); th = dict(DEFAULT_THRESHOLDS); assumptions = []
    for k, v in DEFAULT_THRESHOLDS.items():
        if thresholds and _num(thresholds.get(k)) is not None: th[k] = int(_num(thresholds[k]))
        else: assumptions.append({"field": k, "value": v, "label": "assumption", "why": "no owner threshold; illustrative default"})
    if thresholds:
        bad = [k for k in private_fields(thresholds)] + [str(v) for v in thresholds.values() if isinstance(v, str) and _PROTECTED.search(v)]
        if bad: raise ValueError("progression criteria must be job-related evidence only; refused: " + ", ".join(map(str, bad)))
    used, rejected, ok_reviews = [], [], 0
    for r in records or []:
        why = _usable(r, member_id, name)
        if why == "another person's record": continue
        (rejected if why else used).append({"id": r.get("id"), "type": r.get("type"), **({"why": why} if why else {})})
        if not why and r.get("type") == "call_reviewed" and r.get("competence_ok") is True: ok_reviews += 1
    c = {t: sum(1 for u in used if u["type"] == t) for t in EVIDENCE_TYPES}
    if not c["orientation_done"]: stage, nxt, gap = "orientation", "shadow", "orientation (offer, assets, case-study facts) not recorded yet"
    elif c["call_shadowed"] < th["min_shadowed"]: stage, nxt, gap = "shadow", "supervised_lead", f"{c['call_shadowed']}/{th['min_shadowed']} shadowed calls recorded"
    elif c["call_led_supervised"] < th["min_led_supervised"] or ok_reviews < th["min_reviewed_ok"]:
        stage, nxt = "supervised_lead", "independent"
        gap = f"{c['call_led_supervised']}/{th['min_led_supervised']} supervised calls led, {ok_reviews}/{th['min_reviewed_ok']} reviewed calls with the competence checklist met"
    else: stage, nxt, gap = "independent", None, "evidence supports independent work; individual practice and call review continue"
    out = {"kind": "progression_proposal", "member_id": member_id, "person": name, "proposed_stage": stage, "next_stage": nxt,
           "evidence_gap": gap, "evidence_counts": c, "reviewed_competence_ok": ok_reviews, "evidence_used": used, "evidence_rejected": rejected,
           "thresholds": th, "assumptions": assumptions, "decision": OWNER,
           "note": "Stage from recorded calls, outcomes and consented reviews only; your decision. Practice continues at every stage."}
    return _finish(out)

def commission_owner(lead_id, original_owner=None, transfers=None, outcomes=()):
    """Who owns this lead's commission, from RECORDED rows only: the latest growth_systems transfer row (to_cleaner) wins over the
    original owner; with no transfer row the recorded original owner holds it; with neither it is unknown and the owner decides.
    A date filter or 'they probably worked it' is never ownership. `transfers` None -> read growth_systems.transfers (read-only)."""
    if transfers is None:
        try: transfers = G.transfers(lead_id=lead_id) if G else []
        except Exception: transfers = []
    rows = sorted([t for t in transfers or [] if str(t.get("lead_id")) == str(lead_id) and _s(t.get("to_cleaner")) and t.get("id") is not None],
                  key=lambda t: (_num(t.get("transferred_at")) or 0, _num(t.get("id")) or 0))
    won = [o for o in outcomes or () if str(o.get("lead_id")) == str(lead_id) and _s(o.get("id")) and not o.get("inferred")]
    if rows:
        holder, basis = rows[-1]["to_cleaner"], f"recorded transfer #{rows[-1]['id']} from {rows[-1].get('from_owner') or UNKNOWN}"
    elif _s(original_owner):
        holder, basis = _s(original_owner), "recorded original owner; no transfer row"
    else:
        holder, basis = UNKNOWN, "no recorded owner or transfer: the owner decides"
    out = {"kind": "commission_ownership", "lead_id": lead_id, "holder": holder, "basis": basis,
           "recorded_outcomes": [o.get("id") for o in won], "cleaner_window_days": CLEANER_AFTER_DAYS, "decision": OWNER,
           "note": "Ownership record only; the rate and any payout are the owner's written terms, not set here."}
    return _finish(out)


# ---------------------------------------------------------------------------------------------------------------- 4. setter / closer split
def outbound_limit(requested_per_day, senders=1):
    """Clamp any proposed daily outreach to the safe per-sender cap. Teaching volumes (150-300 a day) never raise it."""
    cap = OUTBOUND_CAP_PER_SENDER_PER_DAY * max(1, int(_num(senders) or 1)); req = _num(requested_per_day)
    allowed = cap if req is None else min(req, cap)
    flag = None
    if req is not None and req > cap:
        flag = (f"{req:g} a day requested is over the {OUTBOUND_CAP_PER_SENDER_PER_DAY}/sender/day account-safety cap; capped at {cap:g}"
                + ("; the teaching's dial counts are anecdotes, not targets" if req in SOURCE_VOLUME_EXAMPLES or req >= 100 else ""))
    return {"requested_per_day": req, "allowed_per_day": allowed, "cap_per_sender_per_day": OUTBOUND_CAP_PER_SENDER_PER_DAY,
            "senders": max(1, int(_num(senders) or 1)), "flag": flag}

def split_proposal(workload):
    """workload: {member_id, closer: {name, hours_per_day, call_minutes, ...} (capacity_model person), minutes_per_new_lead,
    minutes_per_followup, requested_outreach_per_day, days: [{date, scheduled_calls, new_leads, eligible_followups}]} -- ACTUAL daily
    records (eligible follow-ups exclude opted-out / never-contact leads). Returns closer_only / setter_plus_closer / cleaner_first /
    second_closer_review / insufficient_history / unknown, as an owner proposal."""
    w = dict(workload or {}); mid = w.get("member_id"); days = [d for d in w.get("days") or [] if isinstance(d, dict)]
    for d in days: _own(mid, d, "workload record")
    assumptions, unknown = [], []
    closer = CM.person_capacity(dict(w.get("closer") or {}, role="closer"))
    call_min = _num((w.get("closer") or {}).get("call_minutes")) or CM.DEFAULTS["call_minutes"]["closing"]
    hours = _num((w.get("closer") or {}).get("hours_per_day"))
    def mins(key, dflt):
        v = _num(w.get(f"minutes_{key}"))
        if v is None:
            assumptions.append({"field": f"minutes_{key}", "value": dflt, "label": "assumption", "why": "no member figure; illustrative"})
            return float(dflt)
        return v
    per_lead, per_fu = mins("per_new_lead", DEFAULT_MINUTES["per_new_lead"]), mins("per_followup", DEFAULT_MINUTES["per_followup"])
    recorded = [d for d in days if all(_num(d.get(k)) is not None for k in ("scheduled_calls", "new_leads", "eligible_followups"))]
    base = {"kind": "split_proposal", "member_id": mid, "days_recorded": len(recorded), "closer": closer["name"],
            "closer_slots_per_day": closer["slots_day"], "assumptions": assumptions, "decision": OWNER,
            "outreach": outbound_limit(w.get("requested_outreach_per_day"), 1)}
    if hours is None: unknown.append("closer.hours_per_day")
    if len(recorded) < MIN_HISTORY_DAYS or hours is None:
        base.update(proposal="insufficient_history" if hours is not None else UNKNOWN, unknown=unknown,
                    reason=(f"{_pl.n(len(recorded), 'day')} of actual workload recorded; workload builds up over weeks, so {MIN_HISTORY_DAYS}+ working days "
                            "are needed before splitting roles" if hours is not None else "closer's working hours unknown"))
        return _finish(base)
    avg = {k: round(sum(_num(d[k]) for d in recorded) / len(recorded), 1) for k in ("scheduled_calls", "new_leads", "eligible_followups")}
    half = len(recorded) // 2
    fu_first = sum(_num(d["eligible_followups"]) for d in recorded[:half]) / max(1, half)
    fu_last = sum(_num(d["eligible_followups"]) for d in recorded[half:]) / max(1, len(recorded) - half)
    growing_backlog = fu_last > fu_first * 1.2 and fu_last - fu_first >= 3
    avail = hours * 60
    load = {"calls_minutes": avg["scheduled_calls"] * call_min, "new_lead_minutes": avg["new_leads"] * per_lead,
            "followup_minutes": avg["eligible_followups"] * per_fu}
    total = sum(load.values())
    base.update(averages=avg, minutes_available=avail, minutes_needed=round(total, 1), followup_backlog_growing=growing_backlog, unknown=unknown)
    if closer["slots_day"] is not None and avg["scheduled_calls"] > closer["slots_day"]:
        prop, why = "second_closer_review", "scheduled calls alone exceed the closer's call slots: run capacity_model for a closer proposal"
    elif total <= avail:
        prop, why = "closer_only", f"{total:.0f} of {avail:.0f} minutes a day: one closer covers calls, new leads and eligible follow-ups"
    elif load["calls_minutes"] + load["new_lead_minutes"] <= avail and growing_backlog:
        prop, why = "cleaner_first", ("calls and new leads fit, but eligible follow-ups are piling up week on week: a new person can start as a "
                                      f"cleaner on leads untouched for {CLEANER_AFTER_DAYS}+ days (owner runs growth_systems.assign_cleaner; ownership "
                                      "moves only by recorded transfer)")
    else:
        prop, why = "setter_plus_closer", (f"{total:.0f} minutes of work a day against {avail:.0f}: new-lead and follow-up work crowds out "
                                           "scheduled calls; a setter would take first contact and eligible follow-ups")
    base.update(proposal=prop, reason=why,
                ramp="any new person ramps orientation -> shadow -> supervised lead on recorded evidence (progression)",
                note="Proposal from your recorded workload; hiring, role changes and pay are your decision.")
    return _finish(base)


# ---------------------------------------------------------------------------------------------------------------- 5. missed target -> enablement
ENABLEMENT_CHECKS = (("product_training", "product-knowledge training on the current offer"),
                     ("roleplay", "regular role-play / drill practice (beyond.drills_due)"),
                     ("call_reviews", "consented recorded-call reviews with constructive feedback"),
                     ("case_studies", "verified case studies and client-win facts"),
                     ("scripts_process", "a written process / call checklist for the stage"),
                     ("lead_flow", "enough eligible leads and scheduled calls to hit the target"),
                     ("tools_access", "working tools and calendar access"),
                     ("practice_plan", "an individual, consented practice plan (practice_plan)"))

def missed_target_review(person, target, actual, days_observed, sales_cycle_days, provided=None, member_id=None, notes=None):
    """A missed target opens a training/resource review ("what didn't we provide?"), never a dismissal. Inside one full sales cycle
    the result is 'not_assessable_yet'. `provided`: {check_key: True/False/None}; None/missing is unknown, not a fault."""
    t, a, seen, cycle = _num(target), _num(actual), _num(days_observed), _num(sales_cycle_days)
    prov = dict(provided or {}); unknown = []
    bad = private_fields(prov)
    for k in bad: prov.pop(k, None)
    refused = []
    if notes and DISMISSAL_ASK.search(str(notes)): refused.append("dismissal/replacement is not proposed by this review; any personnel decision is the owner's, made lawfully outside this tool")
    refused += [f"wording refused: {g}" for g in _coercion_issues(str(notes or ""))]
    for k, v in (("target", t), ("actual", a), ("days_observed", seen), ("sales_cycle_days", cycle)):
        if v is None: unknown.append(k)
    if t is None or a is None: status, reason = UNKNOWN, "target or actual result not recorded: nothing is judged"
    elif a >= t: status, reason = "on_target", "target met"
    elif cycle is None or seen is None: status, reason = "not_assessable_yet", "sales-cycle length or days observed unknown: no judgement until both are known"
    elif seen < cycle: status, reason = "not_assessable_yet", f"{seen:g} days observed is inside one {cycle:g}-day sales cycle: deals started now have not had time to close"
    else: status, reason = "enablement_review", f"{a:g} of {t:g} after {seen:g} days (>= one {cycle:g}-day cycle): review what training and resources were missing"
    checklist = [{"check": k, "what": w, "provided": (True if prov.get(k) is True else False if prov.get(k) is False else UNKNOWN)}
                 for k, w in ENABLEMENT_CHECKS]
    gaps = [c["what"] for c in checklist if c["provided"] is False]
    out = {"kind": "missed_target_review", "member_id": member_id, "person": _s(person), "status": status, "reason": reason,
           "checklist": checklist if status == "enablement_review" else [],
           "gaps_to_fix_first": gaps if status == "enablement_review" else [],
           "next_review_after_days": (int(cycle) if cycle is not None else None) if status in ("not_assessable_yet", "enablement_review") else None,
           "support": ("one-to-one mentoring conversation about the work, offered, not imposed" if status == "enablement_review" else None),
           "refused": refused, "ignored_private_fields": bad, "unknown": unknown, "decision": OWNER,
           "note": "Enablement first: no automatic dismissal, penalty, pay change or pressure. Any personnel step is the owner's decision."}
    return _finish(out)


# ---------------------------------------------------------------------------------------------------------------- one call
def build(member):
    """Assemble the member's team plan: cadence, handoff checks, progression, split and target reviews (all proposals)."""
    m = dict(member or {}); mid = m.get("member_id")
    out = {"kind": "team_operating_plan", "member_id": mid, "cadence": propose_cadence(m),
           "handoffs": [handoff(dict(h, member_id=h.get("member_id", mid)), as_of=m.get("as_of")) for h in m.get("handoffs") or []],
           "progression": [progression(p.get("name"), m.get("evidence") or [], member_id=mid, thresholds=m.get("thresholds"))
                           for p in m.get("team") or [] if _s(p.get("name"))],
           "split": split_proposal(dict(m.get("workload") or {}, member_id=mid)) if m.get("workload") else None,
           "target_reviews": [missed_target_review(r.get("person"), r.get("target"), r.get("actual"), r.get("days_observed"),
                                                   m.get("sales_cycle_days"), r.get("provided"), member_id=mid, notes=r.get("notes"))
                              for r in m.get("target_results") or []],
           "decision": OWNER, "note": "All proposals and drafts; nothing is sent, scheduled, paid, hired or dismissed."}
    return _finish(out)
