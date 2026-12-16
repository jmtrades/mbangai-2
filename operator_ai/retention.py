"""Package 32: the taught 5-point client retention star (onboarding, communication, results, reporting, added value), assessed
from REAL owner-recorded client evidence. Rules only, no model. Three hard lines from the teaching and the brief:

- Absent evidence is UNKNOWN. A pillar with no evidence is never counted as a pass or a fail; the star count says how many
  pillars are evidenced strong, and how many are unknown.
- Client-fit exception (course call, 0ayitm2bhk:104-152): a slow or misaligned client is handled by REVIEWING GOALS, COMMUNICATING
  VALUE and MODELLING THE ECONOMICS first; a relationship that covers the rent is never ended before replacement revenue exists.
- The app never terminates, renegotiates, bills or messages anyone. Every output here is a proposal for the owner; drafts go to the
  approval queue only when the owner asks, and the owner sends them. No fake case studies, no coercion, no invented numbers.

Community health (Skool counts, MRR) is a different thing and lives in beyond.community_health(); it is not the client-retention star.
"""
import datetime as dt, json, time
from . import db, guardrails
from .runtime import scrub

PILLARS = ("onboarding", "communication", "results", "reporting", "value")
UNKNOWN, STRONG, AT_RISK = "unknown", "strong", "at_risk"
DECISION_OWNER = "owner decides; the app proposes and never executes"

# pillar -> evidence key -> (label, check(value) -> bool, taught basis). Values the owner has not recorded are simply absent.
def _ge(n): return lambda v: _num(v) is not None and _num(v) >= n
def _le(n): return lambda v: _num(v) is not None and _num(v) <= n
def _true(v): return v is True
def _num(v):
    try: return float(v)
    except (TypeError, ValueError): return None

EVIDENCE = {
    "onboarding": {
        "agreement_signed": ("Signed agreement states what is done and on what terms", _true, "Method: onboarding 1"),
        "onboarding_brief_sent": ("Onboarding instructions sent after signing", _true, "Method: onboarding 2"),
        "assets_folder_received": ("Approved images/videos/testimonials folder received", _true, "Method: onboarding 3; revised sequence esbupucpql:545-615"),
        "logins_received": ("All logins collected up front", _true, "Method: onboarding 4"),
        "admin_access_granted": ("Admin on the ad channels / business manager", _true, "Method: onboarding 5"),
        "launch_days_after_payment": ("Launched same day or the day after payment", _le(1), "Method: onboarding 9-10"),
    },
    "communication": {
        "channel": ("A real-time channel is agreed (not only scheduled calls)", lambda v: bool(str(v or "").strip()), "Method: communication 1"),
        "days_since_last_update": ("An update went out in the last 7 days", _le(7), "Method: communication 2"),
        "update_cadence_days": ("Updates at least weekly", _le(7), "Method: communication 2, 5"),
        "open_disputes": ("No open data or scope dispute", lambda v: _num(v) == 0, "Method: communication 12"),
    },
    "results": {
        "roi_pct_30d": ("Positive return over the last 30 days", lambda v: _num(v) is not None and _num(v) > 0, "Method: results 3 (taught bar: $1 into $2)"),
        "months_positive": ("At least one positive month on record", _ge(1), "Method: results 3"),
        "client_believes_results": ("The client believes the results (a positive ROI they do not believe does not count)", _true, "Method: results 2"),
    },
    "reporting": {
        "shared_dashboard": ("One place the client can look at in real time", _true, "Method: reporting 2"),
        "analytics_sources": ("More than one set of analytics", _ge(2), "Method: reporting 4"),
        "numbers_agreed": ("Client and agency read the same numbers", _true, "Method: reporting 1, 8"),
        "days_since_last_report": ("A report in the last 7 days", _le(7), "Method: reporting 5"),
    },
    "value": {
        "days_since_last_value_touch": ("A non-billable value touch in the last 90 days", _le(90), "Method: added value 1-7"),
        "value_touches_90d": ("At least one value touch in 90 days", _ge(1), "Method: added value 2, 7"),
    },
}
NOTES = {
    "results": "Taught bar is turning $1 into $2 inside the 30-day cycle; a smaller positive return passes 'positive' but is flagged below the bar.",
    "onboarding": "The invoice-first sequence in the teaching was the admitted failure, not the template: gather the VSL, ads and asset folder "
                  "first, then invoice and launch within hours. Adapt to your own delivery; this is an option the teacher chose after one case.",
}

def _init():
    db.x("CREATE TABLE IF NOT EXISTS retention_evidence(owner TEXT NOT NULL, client_id TEXT NOT NULL, data TEXT NOT NULL, updated REAL, by TEXT, PRIMARY KEY(owner, client_id))")

def _who(user):
    u = (user or {}).get("username") if isinstance(user, dict) else user
    if not u: raise PermissionError("Sign in first.")
    return str(u)

# ---------------------------------------------------------------- evidence store (owner-bound)
def record(user, client_id, evidence, merge=True):
    """Store what the owner actually knows about one client. Only keys from EVIDENCE plus the economics/contract fields are kept."""
    _init(); o = _who(user); cid = str(client_id or "").strip()
    if not cid: raise ValueError("Give the client an id")
    allowed = {k for p in EVIDENCE.values() for k in p} | set(FIT_FIELDS) | set(CONTRACT_FIELDS)
    data = {k: v for k, v in (evidence or {}).items() if k in allowed}
    if merge:
        prev = db.q("SELECT data FROM retention_evidence WHERE owner=? AND client_id=?", (o, cid), one=True)
        if prev: data = {**json.loads(prev["data"]), **data}
    db.x("INSERT OR REPLACE INTO retention_evidence(owner,client_id,data,updated,by) VALUES(?,?,?,?,?)", (o, cid, json.dumps(data), time.time(), o))
    db.audit(o, "retention_evidence_recorded", f"client:{cid}", f"{len(data)} fields")
    return data

def evidence(user, client_id):
    """This owner's evidence only. Another owner's client id is 'no such client' (never leaks existence)."""
    _init(); o = _who(user)
    r = db.q("SELECT data FROM retention_evidence WHERE owner=? AND client_id=?", (o, str(client_id or "")), one=True)
    if not r: raise ValueError("no such client")
    return json.loads(r["data"])

# ---------------------------------------------------------------- the star
def assess_evidence(ev):
    """Pure: evidence dict -> per-pillar status. Unknown is unknown."""
    ev = ev or {}; pillars = {}
    for p in PILLARS:
        rows, missing, fails = [], [], 0
        for k, (label, chk, basis) in EVIDENCE[p].items():
            if k not in ev or ev[k] is None: missing.append(k); continue
            ok = bool(chk(ev[k])); fails += (not ok)
            rows.append({"key": k, "label": label, "value": ev[k], "pass": ok, "basis": basis})
        present = len(rows); need = max(1, -(-len(EVIDENCE[p]) // 2))   # at least half the pillar's evidence before it can be called strong
        if not present: status = UNKNOWN
        elif fails: status = AT_RISK
        elif present >= need: status = STRONG
        else: status = UNKNOWN
        flags = []
        if p == "results" and "roi_pct_30d" in ev and _num(ev["roi_pct_30d"]) is not None and 0 < _num(ev["roi_pct_30d"]) < 100:
            flags.append("below the taught $1-into-$2 bar")
        pillars[p] = {"status": status, "evidence": rows, "missing": missing, "flags": flags, "note": NOTES.get(p)}
    strong = [p for p in PILLARS if pillars[p]["status"] == STRONG]
    unknown = [p for p in PILLARS if pillars[p]["status"] == UNKNOWN]
    risk = [p for p in PILLARS if pillars[p]["status"] == AT_RISK]
    return {"stars": len(strong), "of": len(PILLARS), "unknown": unknown, "at_risk": risk, "strong": strong, "pillars": pillars,
            "rule": "A star is a pillar with recorded evidence that all passes. Unknown pillars are not passes and not fails: record the evidence.",
            "framework": "5-point client retention star (onboarding, communication, results, reporting, added value)",
            "decision": DECISION_OWNER}

def assess(user, client_id):
    return {"client_id": str(client_id), **assess_evidence(evidence(user, client_id))}

# ---------------------------------------------------------------- client-fit exception (0ayitm2bhk:104-152)
FIT_FIELDS = ("fee_monthly", "other_mrr", "owner_fixed_costs_monthly", "replacement_revenue_monthly", "goals_aligned", "believes_in_plan", "speed")
def fit_review(ev):
    """A client is slow, misaligned or unprofitable? Review goals, communicate value, model the economics; replace before you end.
    Never a termination or renegotiation: the owner decides, and only after replacement revenue is real."""
    ev = ev or {}
    fee, other, fixed, repl = (_num(ev.get(k)) for k in ("fee_monthly", "other_mrr", "owner_fixed_costs_monthly", "replacement_revenue_monthly"))
    rent_covering = None if None in (other, fixed) else bool(other < fixed)            # without this client the fixed costs are not covered
    replacement = None if None in (fee, repl) else bool(repl >= fee)                  # signed replacement revenue at least the fee
    if rent_covering is None: exit_ok = None
    elif rent_covering: exit_ok = replacement is True          # unknown replacement revenue counts as none: fail closed
    else: exit_ok = True
    steps = [
        {"step": "review_goals", "what": "Sit down and redefine what the client actually wants; check it aligns with what you do and how fast", "basis": "0ayitm2bhk:118-124, 141-144"},
        {"step": "communicate_value", "what": "Reframe: are you communicating the value in a way they believe?", "basis": "0ayitm2bhk:147-150"},
        {"step": "model_economics", "what": "Do the math with them: a simple financial model of what the work returns", "basis": "0ayitm2bhk:150-152"},
        {"step": "replace_before_exit", "what": "If it still does not fit, replace the revenue with a better relationship FIRST; only then consider ending it",
         "basis": "0ayitm2bhk:104-113", "allowed_now": exit_ok},
    ]
    reasons = []
    if rent_covering is None: reasons.append("unknown whether this fee covers the rent: record other_mrr and owner_fixed_costs_monthly")
    elif rent_covering: reasons.append("this fee covers the rent")
    if replacement is None: reasons.append("unknown replacement revenue: record replacement_revenue_monthly (signed, not pipeline)")
    elif not replacement: reasons.append("no signed replacement revenue at or above the fee")
    for k in ("goals_aligned", "believes_in_plan"):
        if k not in ev: reasons.append(f"{k} unknown: have the conversation first")
    return {"rent_covering": rent_covering, "replacement_exists": replacement, "exit_allowed_now": exit_ok,
            "verdict": ("Do not end this relationship now: " + "; ".join(reasons)) if exit_ok is False else
                       ("Unknown: " + "; ".join(reasons)) if exit_ok is None else "Economics allow a change if the conversations fail; the owner decides",
            "steps": steps, "decision": DECISION_OWNER,
            "never": ["auto-terminate", "auto-renegotiate", "auto-bill", "auto-message", "fire a rent-covering client before replacement revenue exists"]}

# ---------------------------------------------------------------- touchpoints: renewal, ascension, win-back (proposals; drafts never sent)
CONTRACT_FIELDS = ("contract_end", "status", "opted_out", "delivered", "next_problem", "months_active", "name")
def _date(v):
    try: return dt.date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError): return None

def _draft(text):
    text = scrub(text); g = guardrails.check(text)
    return {"text": text, "guard": {"blocked": g["blocked"], "flags": [f["rule"] for f in g["flags"]]}}

def touchpoints(ev, assessment=None, today=None):
    """Adapted to what was actually delivered and evidenced. Nothing is proposed that the data does not support."""
    ev = ev or {}; a = assessment or assess_evidence(ev); today = today or dt.date.today()
    status = str(ev.get("status") or "active").lower(); delivered = [str(x) for x in (ev.get("delivered") or [])][:6]
    results_ok = a["pillars"]["results"]["status"] == STRONG
    items = []
    base = {"execution": None, "requires": "owner approval; the owner sends it", "decision": DECISION_OWNER}
    # renewal: ask before the last month (programme best practice), only when the end date is known
    end = _date(ev.get("contract_end"))
    if not end:
        items.append({"kind": "renewal", "status": UNKNOWN, "why": "contract_end not recorded: the renewal window cannot be placed", **base})
    else:
        days = (end - today).days
        if days < 0: items.append({"kind": "renewal", "status": "not_proposed", "why": "contract already ended; see win-back", **base})
        elif days > 60: items.append({"kind": "renewal", "status": "scheduled_later", "why": f"ask before the last month: window opens about {days - 30} days from now", **base})
        else:
            lead = ("Here is what we built together so far: " + ", ".join(delivered) + ". ") if delivered else ""
            if results_ok: text = lead + "Before we get to the last month I'd like to plan the next cycle with you. What do you want the next 90 days to look like?"
            else: text = lead + "Before the last month I'd like a straight review together: what is working, what is not, and what we change. When suits you this week?"
            items.append({"kind": "renewal", "status": "proposed", "why": f"{days} days to contract end; results pillar is {a['pillars']['results']['status']}",
                          "draft": _draft(text), **base})
    # ascension: the next problem they will hit, only on evidenced and believed results
    if status != "active": items.append({"kind": "ascension", "status": "not_proposed", "why": f"client status is {status}", **base})
    elif not results_ok: items.append({"kind": "ascension", "status": "not_proposed", "why": "results are not evidenced strong (or the client does not believe them yet): earn that first", **base})
    elif not ev.get("next_problem"): items.append({"kind": "ascension", "status": UNKNOWN, "why": "next_problem not recorded: name the next bottleneck from the data, not more of the same", **base})
    else:
        items.append({"kind": "ascension", "status": "proposed", "why": "results evidenced and believed; next problem named",
                      "draft": _draft(f"The numbers you have seen are holding. The next thing that will slow you down is {scrub(str(ev['next_problem']))}. Want me to lay out how we would handle that together?"), **base})
    # win-back: only a churned client who has not opted out; one honest message, no urgency, no invented results
    if status != "churned": items.append({"kind": "win_back", "status": "not_proposed", "why": f"client status is {status}", **base})
    elif ev.get("opted_out"): items.append({"kind": "win_back", "status": "suppressed", "why": "opted out: never contact", **base})
    else:
        items.append({"kind": "win_back", "status": "proposed", "why": "churned and not opted out",
                      "draft": _draft("It has been a while. No pitch: I'd like to hear how things went after we stopped, and what you would have wanted done differently. Open to a short call?"), **base})
    # value and billing gestures stay proposals: the SOP's no-charge-after-a-negative-month is an owner decision once financially positioned
    items.append({"kind": "value_gesture", "status": "proposed" if a["pillars"]["value"]["status"] != STRONG else "not_needed",
                  "why": "added-value pillar " + a["pillars"]["value"]["status"], "options": ["book or resource", "an introduction from your network", "handwritten anniversary note"], **base})
    return {"items": items, "rules": ["No automatic billing, credits or messages", "No case studies or numbers that are not in the recorded evidence",
                                      "No pressure, urgency or guilt in any draft", "Opt-out is final for win-back"], "decision": DECISION_OWNER}

def plan(user, client_id, today=None):
    ev = evidence(user, client_id); a = assess_evidence(ev)
    return {"client_id": str(client_id), "star": a, "fit": fit_review(ev), "touchpoints": touchpoints(ev, a, today), "onboarding_sequence": onboarding_sequence()}

def queue_drafts(user, client_id, today=None):
    """Owner asked: put the proposed drafts in the approval queue (channel 'draft (not sent)'). Nothing leaves the app."""
    o = _who(user); p = plan(user, client_id, today); ids = []
    for it in p["touchpoints"]["items"]:
        d = it.get("draft")
        if it["status"] != "proposed" or not d or d["guard"]["blocked"]: continue
        ids.append(db.enqueue(None, "retention", "client retention touchpoint", "draft (not sent)", f"client:{client_id}", f"[DRAFT] {it['kind']} for client {client_id}", d["text"],
                              {"prospect_facing": False, "client_facing": True, "retention": True, "kind": it["kind"], "owner_sends": True}, False))
    db.audit(o, "retention_drafts_queued", f"client:{client_id}", f"{len(ids)} drafts")
    return {"queued": ids, "status": "pending approval; the owner sends", **p}

def onboarding_sequence():
    return {"taught_revision": ["Send the ad hooks, body bullet points and CTA, and the login list", "Client finishes the VSL and films the ads",
                                "Client fills the shared drive with images, testimonials and trust assets", "Then the invoice, then launch within hours"],
            "earlier_sequence": "invoice first, then wait weeks for the VSL and ads: the admitted failure in the teaching (esbupucpql:545-615), not a template",
            "sop_timing": "everything needed collected within about an hour of charging; launch same day or day after (method: onboarding 9-10)",
            "status": "option to adapt to your delivery, not a mandate"}
