"""Package 33: team management around hiring.py: capacity-driven hiring need, drafts (job post, outreach, employment decisions) that
always wait for the owner, a fair review workflow with ramp expectations from the capacity model and a review-cadence proposal.

Policy:
- Member economics decide whether a hire is even the question: capacity_model.build() + hiring.capacity_need() give the finding.
  A solo member under capacity gets "no hire; enablement", never a job post.
- Every job post, outreach message and employment decision is a DRAFT: approval_required True, decision "owner", nothing sent,
  posted, hired or dismissed here. Never buy access, hire, fire or send without authority.
- The default channel (Upwork) is a labelled default, not a mandate: the SOP prefers the owner's network, paid groups, IG/YouTube.
- Review criteria are scorecard outcomes with quotes/numbers; protected traits are refused; a ramping hire is not judged on
  conversion before one full ramp/sales cycle (capacity_model cohort rule).
"""
from . import capacity_model as CM, hiring

DRAFT = {"approval_required": True, "decision": "owner", "status": "draft", "executed": False}

def _draft(**kw):
    out = dict(DRAFT); out.update(kw); return out

def hiring_need(numbers, as_of=None):
    """Member numbers -> capacity model -> hiring.capacity_need -> plain recommendation. Proposals only."""
    model = CM.build(numbers or {}, as_of=as_of)
    need = hiring.capacity_need(model)
    finding = need["need"]
    ramp = _num(numbers.get("ramp_days")) if isinstance(numbers, dict) else None
    lead = _num(numbers.get("hiring_lead_time_days")) if isinstance(numbers, dict) else None
    rec = {"hiring_need": "hire: draft a scorecard for the short role(s) below; the owner decides",
           "enablement": "no hire; enablement: more output from the people you have (calendar fill, training, activity) before adding anyone",
           "demand": "no hire; lead volume is the constraint, not the team",
           "none": "no hire; the current team covers the desired volume",
           "unknown": "unknown; capacity inputs are missing, fill them in before deciding"}[finding if finding in ("hiring_need", "enablement", "demand", "none") else "unknown"]
    out = {"kind": "hiring_need", "finding": finding, "recommendation": rec, "bottleneck": need["bottleneck"], "roles": need["roles"],
           "reasons": need["reasons"], "unknown": need["unknown"], "job_post_warranted": finding == "hiring_need" and bool(need["roles"]),
           "ramp_lead_time_days": ((lead or 0) + (ramp or 0)) if (lead is not None or ramp is not None) else None,
           "enablement_checks": next((p.get("checks") for p in model.get("proposals") or [] if p.get("what") == "enablement review"), None),
           "decision": "owner", "approval_required": True, "model_summary": CM.summary(model)}
    return out

def _num(v):
    try: return float(v)
    except (TypeError, ValueError): return None

def draft_job_post(scorecard, channel=None, queue=False, run=None):
    """A job post DRAFT from a scorecard. `channel` defaults to Upwork, labelled as a default (the SOP prefers other channels)."""
    ch = (channel or hiring.DEFAULT_CHANNEL).strip()
    is_default = channel is None
    sc = scorecard
    lines = [f"{sc['title']} ({sc['company']})", "", "Mission: " + sc["mission"]["text"], "", "Outcomes (in order of importance):",
             *[f"{o['rank']}. {o['outcome']}" for o in sc["outcomes"]], "", "How you work:", *[f"- {c['competency']}" for c in sc["competencies"]],
             "", "Must have:", *[f"- {n['requirement']}" for n in sc["non_negotiables"]]]
    missing = []
    if sc.get("pay"): lines += ["", f"Compensation: {sc['pay']}"]
    else: lines += ["", "Compensation: to be confirmed by the owner before this is posted."]; missing.append("pay")
    lines += ["", "To apply: a short form about the outcomes above; an optional 2-3 minute video (with your consent) or a written answer instead.",
              "", "We welcome applicants of every background; we assess job-related skills only."]
    text = "\n".join(lines)
    out = _draft(kind="job_post", title=f"[DRAFT] {sc['title']}", text=text, posted=False,
                 channel={"name": ch, "default": is_default, "label": ("default channel, not a mandate: the SOP prefers " + "; ".join(hiring.SOP_PREFERRED_CHANNELS)) if is_default else "owner's choice"},
                 sop_preferred_channels=list(hiring.SOP_PREFERRED_CHANNELS), earnings_claims=hiring.flag_earnings_claims(text), missing=missing,
                 note="Draft for the owner to approve and post; nothing is posted from here.")
    if out["earnings_claims"]: out["blocked"] = "post contains an income claim: remove or substantiate before approval"
    if queue:
        from . import db
        out["queue_id"] = db.enqueue(run, "hiring", "job post (you post it)", f"{ch} (draft, not posted)", ch, out["title"][:120], text,
                                     {"prospect_facing": False, "label": "DRAFT, not posted", "rubric": sc["rubric"], "scorecard": sc["role"]})
    return out

def draft_outreach(candidate, scorecard, channel=None):
    """Outreach DRAFT to a public candidate profile: nothing is sent; no contact details are looked up or stored here."""
    name = str((candidate or {}).get("name") or "there").split(" ")[0][:40]
    why = str((candidate or {}).get("why") or "your public work")[:160]
    msg = (f"Hi {name}, I run {scorecard['company']} and we are opening a {scorecard['title']} seat. The mission: {scorecard['mission']['text']} "
           f"I noticed {why}. If that is interesting, the short application is linked below; no obligation either way.")
    return _draft(kind="outreach", to=(candidate or {}).get("url") or name, channel=channel or "the platform the profile is on", text=msg, sent=False,
                  note="Draft only. The owner sends it (or not). No DM/email is sent from here.")

DECISION_KINDS = ("offer", "decline", "extend_trial", "end_trial", "promote", "end_employment")

def employment_decision(person, kind, evidence=None, review=None, scorecard=None):
    """An employment decision DRAFT for the owner: offer / decline / extend or end a trial / promote / end employment. Every decision
    has to point at scorecard evidence (quotes or numbers); protected traits in the evidence are refused; nothing is executed here."""
    if kind not in DECISION_KINDS: raise ValueError(f"kind must be one of {DECISION_KINDS}")
    ev = hiring.validate_criteria([str(e) for e in (evidence or [])])
    checks = []
    if not ev: checks.append("no scorecard evidence attached: add quotes/numbers against the outcomes before deciding")
    if kind in ("end_trial", "end_employment", "decline"):
        if review and review.get("assessable") is False: checks.append(f"not assessable yet: {review.get('why')}")
        if review and not review.get("reviews_held"): checks.append("no review on record: hold the scheduled review first (fair process)")
        if kind == "end_employment": checks.append("legal/contract check is the owner's: notice, local law, written reasons")
    return _draft(kind="employment_decision", person=str(person)[:80], decision_kind=kind, evidence=ev, fairness_checks=checks,
                  ready_for_owner=not checks, scorecard_role=(scorecard or {}).get("role"),
                  note="Draft only: the owner decides and acts. Nothing is hired, offered, dismissed or messaged from here.")

def review_workflow(hire, numbers=None, model=None):
    """Fair review workflow for one hire: ramp expectations from the capacity model (ramp lead time, ramp conversion basis, when the
    person becomes assessable) and a review-cadence PROPOSAL. Criteria are the scorecard outcomes; protected traits are refused."""
    numbers = dict(numbers or {}); hire = dict(hire or {})
    role = str(hire.get("role") or "unknown").lower()
    team = [dict(hire, status=hire.get("status") or "ramping")]
    m = model or CM.build(dict(numbers, team=team))
    me = next((p for p in m["people"] if p["name"] == team[0].get("name")), m["people"][0] if m["people"] else {})
    ramp = _num(numbers.get("ramp_days")); cycle = _num(numbers.get("sales_cycle_days")); lead = _num(numbers.get("hiring_lead_time_days"))
    floor_days = max(ramp or 0, cycle or 0) or None
    seat = _num(hire.get("days_in_seat"))
    assessable = me.get("assessable", True) if seat is not None else False
    why = (me.get("note") if not assessable and me.get("note") else ("days_in_seat unknown: not judged on conversion until known" if seat is None else "past one full ramp/sales cycle"))
    ramp_exp = {"ramp_days": ramp, "sales_cycle_days": cycle, "assessable_after_days": floor_days, "hiring_lead_time_days": lead,
                "ramp_lead_time_days": ((lead or 0) + (ramp or 0)) if (lead is not None or ramp is not None) else None,
                "conversion_basis": me.get("cohort_basis") or ("ramping cohort" if me.get("stage") == "closing" else "n/a (no call stage)"),
                "ramp_close_pct": me.get("close_pct") if me.get("stage") == "closing" else None,
                "slots_month": me.get("slots_month"), "assumptions": m.get("assumptions"), "unknown": m.get("unknown")}
    cadence = [{"when": "daily, first 2 weeks", "what": "15-min check-in: activity vs the stage standard, blockers; no conversion judgement"},
               {"when": "weekly during ramp", "what": "scorecard outcomes walk-through with the person's own numbers; training gaps logged"},
               {"when": f"day {int(floor_days)} (end of ramp/one sales cycle)" if floor_days else "end of ramp (set ramp_days)", "what": "first conversion review against the ramping-cohort basis, not the performing rate"},
               {"when": "day 90", "what": "full scorecard review: each outcome quoted/measured; decision drafted for the owner"},
               {"when": "monthly after ramp", "what": "outcomes and activity review; development plan"}]
    criteria = hiring.validate_criteria([o["outcome"] for o in (hire.get("scorecard") or {}).get("outcomes", [])] or ["activity vs the stage standard", "scorecard outcomes with quotes/numbers"])
    return _draft(kind="review_workflow", person=hire.get("name"), role=role, ramp_expectations=ramp_exp, assessable=assessable, why=why,
                  cadence_proposal=cadence, criteria=criteria, fairness=["judged on scorecard outcomes with quotes or numbers only",
                  "no conversion judgement before one full ramp/sales cycle", "ramping conversion compared with the ramping cohort, not the performing rate",
                  "no protected or irrelevant traits in any criterion", "every decision is a draft for the owner"],
                  note="Proposal; the owner sets the cadence. Nothing here changes pay, role or employment.")

def team_plan(numbers, role=None, as_of=None):
    """One call for the 'team & hiring' screen: need first; a scorecard + job-post + video drafts ONLY when the model says hire."""
    need = hiring_need(numbers, as_of=as_of)
    out = {"kind": "team_plan", "need": need, "drafts": [], "decision": "owner", "approval_required": True}
    if not need["job_post_warranted"]:
        out["message"] = need["recommendation"]
        if need["finding"] == "enablement": out["enablement_checks"] = need.get("enablement_checks") or ["calendar fill vs slots", "training resources present", "daily activity vs the stage standard"]
        return out
    for r in need["roles"]:
        sc = hiring.build_scorecard(role or r["role"], company=str((numbers or {}).get("company") or "[your business]"))
        out["drafts"].append({"role": r["role"], "additional_people": r["additional_people"], "hire_by_days_from_now": r["hire_by_days_from_now"],
                              "scorecard": sc, "job_post": draft_job_post(sc), "video": hiring.hiring_video_plan(sc), "application": hiring.application_form(sc)})
    out["message"] = need["recommendation"]
    return out
