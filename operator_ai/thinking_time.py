"""Package 51: thinking-time facilitation, priority and time-blocked execution (offline, deterministic, no AI call).

What this does, in the method's own order: (1) write quality questions FROM the member's actual constraints (saved profile, the
diagnostics summary the caller passes in, open commitments), (2) pick the one highest-impact bottleneck and say how sure we are,
(3) rank candidate solutions by impact first and speed second with every assumption and open question kept on the row,
(4) give the member a one-quality-question session structure (desired outcome -> actual state -> symptoms -> competing root-cause
hypotheses -> evidence / missing data -> options and trade-offs -> one bounded next step) that asks for clarification when an answer
is vague and never fills a gap with an invented fact, (5) propose realistic time blocks around existing commitments inside working
hours. Proposals only: nothing here writes to a calendar, sends anything, or touches a trading or financial account.

Honesty rules baked in: the agent prepares the questions and the structure; the offline paper reflection is the member's own and is
never recorded as done unless the member says so. Other people's perspectives (a mentor, a peer, this agent) are critical inputs,
never authority. The teaching foundation is explained in the house style; the originating author of the thinking-time concept is kept
as INTERNAL provenance (optional to show), never as a visible mandate and never as a voice the agent speaks in.

Arithmetic from the source is checked, not copied: 7% of 1,000,000 is 70,000 a year, 5,833.33 a month equivalent; the source's
"7 grand a month" is labelled wrong while its intent (passive income needs far more capital) stands. Context-specific exceptions the
source makes (patience with customers, SMALLER risk when trading) are kept as context; no generic "bigger bets" advice is produced."""
import re
from datetime import datetime, timedelta

UNKNOWN = "unknown"

# Internal provenance: where the practice comes from. Optional to show; never a visible mandate; never a persona.
PROVENANCE = {"teaching": "thinking time as taught in the course (time-blocked, phone away, one quality question, paper, "
                          "solutions ranked by impact and speed)",
              "origin_concept": "Keith Cunningham, The Road Less Stupid (the concept the teaching credits)",
              "visibility": "internal/optional", "mandate": False, "persona": False}
NAMED_PEOPLE = ("keith cunningham", "cunningham", "mbang")
_IMPERSONATION = re.compile(r"\b(i am|i'm|this is|speaking as|acting as|act like|pretend to be|as)\s+(keith|cunningham|mbang)\b", re.I)

SESSION_STEPS = ("desired_outcome", "actual_state", "symptoms", "root_cause_hypotheses", "evidence_missing_data", "options_tradeoffs", "next_step")
STEP_PROMPTS = {
    "desired_outcome": "What exactly do you want to be true, by when? One sentence, with a number if you have one.",
    "actual_state": "What is actually the case today, from an unbiased view? Numbers you have, not impressions.",
    "symptoms": "What are you SEEING (missed target, fewer leads, quiet pipeline)? These are symptoms, not yet the problem.",
    "root_cause_hypotheses": "Write at least two competing explanations for why the gap exists. Keep them as hypotheses.",
    "evidence_missing_data": "For each hypothesis: what evidence do you have, and what data is missing? Mark unknowns as unknown.",
    "options_tradeoffs": "List the options, each with what it costs you (time, money, focus) and what it risks.",
    "next_step": "Pick ONE bounded next step: what, by when, how you will know it worked.",
}
CLARIFY = {
    "desired_outcome": "That is a direction, not an outcome. What would be true, by which date, measured how? If you do not have a number, say 'unknown' and it stays marked as missing.",
    "actual_state": "That reads as a feeling about the situation. What are the actual figures today (volume, rate, revenue, hours)? 'Unknown' is an allowed answer; a guess is not.",
    "symptoms": "Which specific things did you observe, and when? Name them one by one.",
    "root_cause_hypotheses": "Give at least two competing explanations, stated as hypotheses ('it could be X because ...').",
    "evidence_missing_data": "For each hypothesis: what have you actually checked, and what have you not? List what is missing rather than filling it in.",
    "options_tradeoffs": "Each option needs its cost and its risk next to it. What does this one cost you, and what could go wrong?",
    "next_step": "Make it one step with a deadline and a visible result. What exactly, by when, and how would you see it worked?",
}
_HEDGES = ("better", "more", "somehow", "kind of", "sort of", "stuff", "things", "maybe", "not sure", "idk", "whatever", "improve",
           "grow", "scale", "fix it", "get it right", "a lot", "loads", "generally", "basically", "just")
_NUMERIC_STEPS = ("desired_outcome", "actual_state")

# ------------------------------------------------------------------------------------------------ constraints -> questions
def _str(v): return str(v).strip() if v not in (None, "") else ""
def _num(v):
    try: return float(str(v).replace(",", "").replace("£", "").replace("$", "").replace("€", "").replace("%", ""))
    except (TypeError, ValueError): return None

def constraints(profile=None, diagnostics=None, commitments=None):
    """Flatten what we actually know about this member into named constraints; everything we do not know is listed under 'missing'.
    profile: the saved business profile dict (offer, price, icp/niche, business_name, goal, revenue_month, team, hours_week, channel).
    diagnostics: the summary another module computed (bottleneck {key,label,rate_pct,benchmark}, confidence {level}, unknowns), passed in.
    commitments: [{title, due?, hours?, start?, end?}] already promised work."""
    p, d = profile or {}, diagnostics or {}
    c = {"offer": _str(p.get("offer")), "price": _num(p.get("price")), "icp": _str(p.get("icp") or p.get("niche")), "goal": _str(p.get("goal")),
         "revenue_month": _num(p.get("revenue_month") or p.get("mrr")), "team": _num(p.get("team") or p.get("team_size")),
         "hours_week": _num(p.get("hours_week")), "channel": _str(p.get("channel") or p.get("main_channel")), "stage": _str(p.get("stage"))}
    bn = d.get("bottleneck") or {}
    c["bottleneck"] = {"key": bn.get("key"), "label": bn.get("label") or bn.get("key"), "rate_pct": bn.get("rate_pct"),
                       "benchmark": (bn.get("benchmark") or {}) if isinstance(bn.get("benchmark"), dict) else {}} if bn else None
    c["confidence"] = ((d.get("confidence") or {}).get("level") if isinstance(d.get("confidence"), dict) else d.get("confidence")) or None
    c["data_unknowns"] = _flatten_unknowns(d.get("unknowns"))
    c["commitments"] = [x for x in (commitments or []) if isinstance(x, dict) and _str(x.get("title"))]
    c["committed_hours"] = sum(_num(x.get("hours")) or 0 for x in c["commitments"])
    c["missing"] = sorted(k for k in ("offer", "price", "icp", "goal", "revenue_month", "team", "hours_week", "channel") if c[k] in ("", None))
    return c

def _flatten_unknowns(u):
    out = []
    if isinstance(u, dict):
        for k, v in u.items():
            if isinstance(v, dict): out += [f"{k}.{kk}" for kk in v]
            elif isinstance(v, list): out += [f"{k}.{x.get('key') or x}" if isinstance(x, dict) else f"{k}.{x}" for x in v]
            elif v: out.append(str(k))
    elif isinstance(u, (list, tuple)): out += [str(x) for x in u]
    return out

def questions(profile=None, diagnostics=None, commitments=None, limit=7):
    """Quality questions written from THIS member's constraints. Each carries the constraint(s) it came from ('basis'), so two members
    with different constraints get different questions. No question states a fact we do not have; gaps become questions about the gap."""
    c = constraints(profile, diagnostics, commitments); out = []
    def add(qid, q, basis, kind="root"): out.append({"id": qid, "question": q, "basis": basis, "kind": kind})
    bn = c["bottleneck"]
    if bn and bn.get("key"):
        rate = f" (now {bn['rate_pct']:g}%" + (f", minimum {bn['benchmark']['min_pct']:g}%" if bn["benchmark"].get("min_pct") is not None else "") + ")" if bn.get("rate_pct") is not None else ""
        add("bottleneck_root", f"Your numbers point at {bn['label']}{rate}. That is the symptom: what is truly causing it, and what would have to be true for it to stop being your constraint?", ["diagnostics.bottleneck"])
        if c["confidence"] in ("low", "medium"):
            add("bottleneck_evidence", f"The diagnosis is only {c['confidence']}-confidence. Which single number would you need to see to be sure {bn['label']} is the real bottleneck, and how fast can you get it?", ["diagnostics.confidence"], "evidence")
    for u in c["data_unknowns"][:2]:
        add(f"unknown_{re.sub(r'[^a-z0-9]+', '_', u.lower())}", f"You are running without {u.replace('.', ' ')}. What decision are you making blind because of that, and what is the cheapest way to measure it this week?", [f"diagnostics.unknowns:{u}"], "evidence")
    if c["offer"] and c["price"] is not None:
        add("offer_value", f"If a buyer of '{c['offer'][:80]}' paid {c['price']:,.0f} and it was the best money they spent this year, what exactly happened for them? What in your delivery today falls short of that?", ["profile.offer", "profile.price"])
    elif c["offer"]:
        add("offer_price_unknown", f"You have an offer ('{c['offer'][:80]}') but no price on file. What is it, and what would make it worth more to the people who buy it?", ["profile.offer", "missing:price"])
    else:
        add("offer_clarity", "There is no offer on file. If you had to describe what you sell, to whom, for how much, in one sentence, what would it be? (Write what is true today, not what you hope.)", ["missing:offer"])
    if c["icp"]:
        add("icp_retention", f"What would make a {c['icp'][:60]} client think it is crazy to leave you? Which of those things do you not do yet?", ["profile.icp"])
    if c["goal"] and c["revenue_month"] is not None:
        add("goal_gap", f"Your goal is '{c['goal'][:80]}' and this month sits around {c['revenue_month']:,.0f}. What is truly holding you back from closing that gap: not the first tactical answer, the thing underneath it?", ["profile.goal", "profile.revenue_month"])
    elif c["goal"]:
        add("goal_measure", f"Your goal is '{c['goal'][:80]}' but no current monthly figure is on file. What is it today, honestly, and what does that make the real gap?", ["profile.goal", "missing:revenue_month"], "evidence")
    if c["team"] is not None and c["team"] <= 1:
        add("solo_capacity", "You are doing this alone. Which task that only you do today could be delegated, automated or dropped with no loss to the client, and what has stopped you?", ["profile.team"], "capacity")
    elif c["team"] is not None and c["team"] > 1:
        add("team_clarity", f"With {c['team']:g} people, who owns each number that matters, and where does a dropped ball land on nobody?", ["profile.team"], "capacity")
    if c["hours_week"] is not None and c["committed_hours"] and c["committed_hours"] > c["hours_week"] * 0.8:
        add("overcommitted", f"You have about {c['committed_hours']:g} hours of commitments against {c['hours_week']:g} working hours. Which commitment, if dropped or moved, frees the most time for the bottleneck?", ["commitments", "profile.hours_week"], "capacity")
    for x in c["commitments"][:2]:
        if x.get("due"): add(f"commitment_{re.sub(r'[^a-z0-9]+', '_', x['title'].lower())[:30]}", f"'{x['title']}' is due {x['due']}. Does it move the bottleneck, or is it busyness? What happens if it slips a week?", ["commitments"], "priority")
    if c["channel"]:
        add("channel_gaps", f"Walk your own {c['channel'][:40]} funnel from first touch to purchase: where do people go quiet, and which of your known steps is simply not running?", ["profile.channel"], "funnel")
    add("honest_core", "If you were completely honest with yourself, what do you already know the answer is, and why have you not acted on it?", ["method"], "root")
    return {"questions": out[:limit], "constraints_used": sorted({b for q in out[:limit] for b in q["basis"]}), "missing": c["missing"],
            "note": "Questions are written from what is on file; nothing missing has been assumed. The member answers them offline, on paper, not the agent.",
            "provenance": PROVENANCE}

# ------------------------------------------------------------------------------------------------ bottleneck + ranking
def bottleneck(profile=None, diagnostics=None, commitments=None):
    """One highest-impact constraint, with how sure we are and what would change the call. Uses the diagnostics summary when it has one;
    otherwise falls back to what the profile says is missing. Never upgrades confidence beyond what the inputs carry."""
    c = constraints(profile, diagnostics, commitments)
    bn = c["bottleneck"]; unc = []
    if bn and bn.get("key"):
        level = c["confidence"] or UNKNOWN
        if level != "high": unc.append(f"diagnostics confidence is {level}; the stage ranking could change with more data")
        if c["data_unknowns"]: unc.append("not measured: " + ", ".join(c["data_unknowns"][:4]))
        return {"name": bn["label"], "source": "diagnostics", "why": "furthest below its minimum in the numbers you gave", "confidence": level,
                "evidence": {"rate_pct": bn.get("rate_pct"), "benchmark_min_pct": bn["benchmark"].get("min_pct")}, "uncertainty": unc,
                "alternatives": c["data_unknowns"][:3]}
    if c["hours_week"] is not None and c["committed_hours"] > c["hours_week"]:
        return {"name": "capacity", "source": "commitments", "why": f"{c['committed_hours']:g} committed hours exceed {c['hours_week']:g} working hours",
                "confidence": "medium", "evidence": {"committed_hours": c["committed_hours"], "hours_week": c["hours_week"]},
                "uncertainty": ["commitment hours are the member's own estimates"], "alternatives": []}
    if "offer" in c["missing"] or "price" in c["missing"]:
        return {"name": "offer clarity", "source": "profile", "why": "no " + " and ".join(k for k in ("offer", "price") if k in c["missing"]) + " on file: nothing downstream can be judged",
                "confidence": "medium", "evidence": {"missing": c["missing"]}, "uncertainty": ["based on what is missing from the profile, not on measured funnel data"], "alternatives": []}
    return {"name": UNKNOWN, "source": "none", "why": "no funnel numbers and no obvious profile gap: run the questions first", "confidence": "none",
            "evidence": {}, "uncertainty": ["no diagnostics summary was given; nothing has been measured"], "alternatives": []}

_CONF = {"high": 3, "medium": 2, "low": 1}

def rank_solutions(candidates, assumptions=None):
    """Rank candidate solutions by impact first, then speed, the way the method says. Each row keeps its own assumptions, confidence and
    open questions; low-confidence rows are labelled, never silently promoted. candidates: [{title, impact 1-5, speed 1-5 (5 = fastest)
    or days, confidence low|medium|high, assumptions [..], unknowns [..]}]. Returns rows sorted best first with rank and a note."""
    rows = []
    for i, s in enumerate(candidates or []):
        if not isinstance(s, dict) or not _str(s.get("title")): continue
        imp = _clamp(_num(s.get("impact")), 1, 5); spd = _clamp(_num(s.get("speed")), 1, 5)
        if spd is None and _num(s.get("days")) is not None:
            d = _num(s["days"]); spd = 5 if d <= 1 else 4 if d <= 7 else 3 if d <= 30 else 2 if d <= 90 else 1
        conf = str(s.get("confidence") or "low").lower()
        if conf not in _CONF: conf = "low"
        unknowns = list(s.get("unknowns") or []); assum = list(s.get("assumptions") or []) + list(assumptions or [])
        if imp is None: unknowns.append("impact not estimated"); imp = 1
        if spd is None: unknowns.append("speed not estimated"); spd = 1
        rows.append({"title": s["title"], "impact": imp, "speed": spd, "confidence": conf, "assumptions": assum, "unknowns": unknowns,
                     "score": round(imp * 10 + spd, 2), "order": i})
    rows.sort(key=lambda r: (-r["impact"], -r["speed"], -_CONF[r["confidence"]], r["order"]))
    for n, r in enumerate(rows, 1):
        r["rank"] = n; r.pop("order", None)
        r["label"] = ("unverified: low confidence" if r["confidence"] == "low" else "partly verified" if r["confidence"] == "medium" else "well supported") + \
                     ("; open: " + ", ".join(r["unknowns"]) if r["unknowns"] else "")
    return {"ranked": rows, "rule": "impact first, speed second, confidence as tie-break; assumptions and unknowns stay on every row",
            "uncertainty_preserved": True, "note": "A ranking is a planning order, not a prediction of results."}

def _clamp(v, lo, hi): return None if v is None else max(lo, min(hi, v))

# ------------------------------------------------------------------------------------------------ session structure
def is_vague(step, answer):
    """True when an answer needs clarifying: empty, very short, hedge words with nothing concrete, or (for outcome/actual state) no number
    and no explicit 'unknown'. Saying 'unknown' is a valid, non-vague answer: it marks missing data instead of inventing it."""
    a = _str(answer).lower()
    if not a: return True
    if a in ("unknown", "don't know", "dont know", "not measured", "n/a"): return False
    words = re.findall(r"[a-z0-9£$€%.,]+", a)
    if len(words) < 4: return True
    has_num = bool(re.search(r"\d", a))
    hedged = any(h in a for h in _HEDGES)
    if step in _NUMERIC_STEPS and not has_num and "unknown" not in a: return True
    if step == "root_cause_hypotheses" and len(re.split(r"\b(or|;|\n|\d\)|because)\b", a)) < 3 and not re.search(r"\b(could be|might be|maybe|hypothesis|because)\b", a): return True
    return hedged and not has_num

def clarify(step, answer):
    """The clarification prompt for a vague answer, else None. Never proposes a fact for the member."""
    return CLARIFY.get(step, "Can you make that specific: what, how much, by when?") if is_vague(step, answer) else None

def session(question, answers=None, perspectives=None, member_confirms_done=False):
    """The one-quality-question session as a structured record. answers: {step: text}. perspectives: [{from, view}] from a mentor, peer
    or this agent: recorded as inputs, never as the answer. The record says what the member has not yet answered ('missing'), what needs
    clarifying, and never claims the agent did the member's offline reflection."""
    answers = answers or {}; steps = []; missing = []; needs = {}
    for s in SESSION_STEPS:
        a = _str(answers.get(s))
        row = {"step": s, "prompt": STEP_PROMPTS[s], "answer": a or None}
        if not a: missing.append(s)
        else:
            cq = clarify(s, a)
            if cq: row["clarify"] = cq; needs[s] = cq
        steps.append(row)
    persp = [{"from": _str(p.get("from")) or "other", "view": _str(p.get("view")), "role": "input, not authority: weigh it against your own answer"}
             for p in (perspectives or []) if isinstance(p, dict) and _str(p.get("view"))]
    done = bool(member_confirms_done) and not missing and not needs
    return {"question": _str(question), "steps": steps, "missing": missing, "needs_clarification": needs, "perspectives": persp,
            "performed_by": "member", "status": "complete" if done else ("awaiting_member" if missing or needs else "answered_not_confirmed"),
            "agent_claim": "The agent prepared the question and this structure. The paper thinking time is the member's own work and is "
                           "recorded as done only when the member says so.",
            "setup": {"phone": "away, in another room", "tools": "paper and pen only", "timer": "optional, out of sight", "duration_minutes": "member's choice; the teaching uses about 45",
                      "cadence": "member's choice; the teaching uses about three sessions a week", "accessible_alternative": "voice note or typed answers are fine if paper is not"},
            "provenance": PROVENANCE}

def persona_check(text):
    """Flags any visible named-person impersonation or mandate in text the member will read. Returns a list of problems ([] when clean)."""
    t = str(text or ""); problems = []
    if _IMPERSONATION.search(t): problems.append("impersonates a named person")
    if re.search(r"\b(you must|you have to|mandatory)\b[^.]{0,60}\b(keith|cunningham|book|road less stupid)\b", t, re.I): problems.append("turns the source into a visible mandate")
    return problems

def visible_text(payload):
    """Everything a member would see from a questions()/session()/time_blocks() result, with the internal provenance left out."""
    def walk(v):
        if isinstance(v, dict): return " ".join(walk(x) for k, x in v.items() if k != "provenance")
        if isinstance(v, (list, tuple)): return " ".join(walk(x) for x in v)
        return str(v) if v is not None else ""
    return walk(payload)

# ------------------------------------------------------------------------------------------------ time blocks (proposals only)
_T = re.compile(r"^(\d{1,2}):(\d{2})$")
def _mins(hhmm, default):
    m = _T.match(_str(hhmm))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else default
def _hhmm(m): return f"{m // 60:02d}:{m % 60:02d}"

def time_blocks(items, commitments=None, working_hours=("09:00", "17:00"), thinking_minutes=0, deep_work_minutes=0, gap_minutes=5):
    """Propose where today's items fit around existing commitments, inside working hours. items: [{title, minutes}] in priority order.
    commitments: [{title, start 'HH:MM', end 'HH:MM'}] (fixed; never moved). Optional thinking_minutes / deep_work_minutes add a block of
    each when asked (0 = none: the teaching's 45 minutes is not forced). Returns proposals only, with no calendar-write fields at all;
    what does not fit is listed under 'unplaced' instead of being squeezed in."""
    start, end = _mins(working_hours[0], 9 * 60), _mins(working_hours[1], 17 * 60)
    if end <= start: end = start + 8 * 60
    busy = []
    for c in commitments or []:
        if not isinstance(c, dict): continue
        s, e = _mins(c.get("start"), None), _mins(c.get("end"), None)
        if s is None or e is None or e <= s: continue
        busy.append((s, e, _str(c.get("title")) or "commitment"))
    busy.sort()
    free = []; cur = start
    for s, e, _ in busy:
        if s > cur: free.append([cur, min(s, end)])
        cur = max(cur, e)
    if cur < end: free.append([cur, end])
    todo = [{"title": "Thinking time (paper, phone away)", "minutes": int(thinking_minutes), "kind": "thinking"}] if thinking_minutes else []
    todo += [{"title": "Deep work", "minutes": int(deep_work_minutes), "kind": "deep_work"}] if deep_work_minutes else []
    todo += [{"title": _str(i.get("title")), "minutes": max(5, int(_num(i.get("minutes")) or 5)), "kind": "item"} for i in items or [] if isinstance(i, dict) and _str(i.get("title"))]
    blocks, unplaced = [], []
    for t in todo:
        placed = False
        for slot in free:
            if slot[1] - slot[0] >= t["minutes"]:
                blocks.append({"start": _hhmm(slot[0]), "end": _hhmm(slot[0] + t["minutes"]), "title": t["title"], "minutes": t["minutes"], "kind": t["kind"], "proposal": True})
                slot[0] += t["minutes"] + gap_minutes; placed = True; break
        if not placed: unplaced.append({"title": t["title"], "minutes": t["minutes"], "why": "no free slot inside working hours around your commitments"})
    return {"blocks": blocks, "unplaced": unplaced, "commitments_kept": [{"start": _hhmm(s), "end": _hhmm(e), "title": n} for s, e, n in busy],
            "working_hours": [_hhmm(start), _hhmm(end)], "proposal_only": True, "calendar_write": False, "provenance": PROVENANCE,
            "note": "Proposed blocks for you to put in your own calendar. Adding them to a calendar is a separate action that needs your explicit go-ahead."}

CALENDAR_WRITE_FIELDS = ("event_id", "calendar_id", "attendees", "invite", "invitees", "rsvp", "created_event", "write", "send")

def day_label(dt, with_year=False):
    """'Friday 7 November' (or with year) without the glibc-only %-d directive, which raises ValueError on Windows."""
    return f"{dt:%A} {dt.day} {dt:%B}" + (f" {dt.year}" if with_year else "")

def plan_items(items, working_hours=("09:00", "17:00"), commitments=None):
    """office.plan_day hook: attach a proposed block to each day-plan item (same item dicts back, in the same order) without changing the
    plan's shape. Items that do not fit get block=None and a 'block_note'. Never a calendar write."""
    tb = time_blocks(items, commitments, working_hours)
    by_title = {}
    for b in tb["blocks"]: by_title.setdefault(b["title"], []).append(b)
    for i in items or []:
        b = (by_title.get(_str(i.get("title"))) or [None]).pop(0) if by_title.get(_str(i.get("title"))) else None
        if b: i["block"] = f"{b['start']}-{b['end']}"; i["block_proposal_only"] = True
        else: i["block"] = None; i["block_note"] = "does not fit inside working hours today"
    return items

# ------------------------------------------------------------------------------------------------ arithmetic + context exceptions
def yield_check(principal=1_000_000, rate_pct=7, claimed_monthly=None, claimed_annual=None, currency=None):
    """A simple annual yield worked out openly. 7% of 1,000,000 = 70,000 a year = 5,833.33 a month equivalent. A claimed figure that does
    not match (the source's '7 grand a month') is labelled wrong; the intent of the passage stands. Assumptions are listed because a real
    payout depends on compounding, payout frequency, currency, tax, fees and risk, none of which this checks. No account is touched."""
    p, r = _num(principal), _num(rate_pct)
    if p is None or r is None or p < 0 or r < 0:
        return {"ok": False, "error": "principal and rate must be non-negative numbers", "annual": UNKNOWN, "monthly_equivalent": UNKNOWN, "no_execution": True}
    annual = round(p * r / 100.0, 2); monthly = round(annual / 12.0, 2)
    cur = currency or ""
    out = {"principal": p, "rate_pct": r, "annual": annual, "monthly_equivalent": monthly, "currency": cur or UNKNOWN,
           "working": f"{r:g}% of {cur}{p:,.0f} = {cur}{annual:,.2f} a year = {cur}{monthly:,.2f} a month equivalent (annual / 12)",
           "assumptions": ["simple annual rate, paid once a year, no compounding", "monthly figure is annual / 12, not a monthly payout promise",
                           "before tax and fees", "currency as given by the member, not assumed", "any yield carries risk; a rate is not a guarantee"],
           "corrections": [], "source_intent_kept": "passive income from capital needs far more capital than it first looks: that point stands",
           "no_execution": True, "ok": True}
    for claimed, period, correct in ((claimed_monthly, "month", monthly), (claimed_annual, "year", annual)):
        c = _num(claimed)
        if c is None: continue
        if abs(c - correct) > 0.005 * max(1.0, correct):
            out["corrections"].append({"claimed": c, "period": period, "correct": correct, "verdict": "wrong",
                                       "text": f"The source says {cur}{c:,.0f} a {period}; {r:g}% of {cur}{p:,.0f} is {cur}{correct:,.2f} a {period}. The sum is corrected; the point about needing more capital stands."})
        else: out["corrections"].append({"claimed": c, "period": period, "correct": correct, "verdict": "as stated"})
    return out

CONTEXT_EXCEPTIONS = {
    "customers": {"rule": "patience", "text": "With customers the teaching makes an exception: patience, not pressure. Give them time to decide; do not push.", "execution": "none"},
    "trading": {"rule": "smaller_risk", "text": "With trading the teaching makes an exception: SMALLER risk per position, not bigger bets. This is context for your own thinking, not trading advice, and nothing here places or sizes a trade.", "execution": "none"},
}

def context_exceptions(context):
    """The source's context-specific exceptions, kept as context. Unknown contexts get no generic 'bigger bets' advice: they get None."""
    k = _str(context).lower()
    for key, v in CONTEXT_EXCEPTIONS.items():
        if key in k or (key == "customers" and ("client" in k or "customer" in k)) or (key == "trading" and ("trade" in k or "market" in k)):
            return {**v, "context": key, "no_trading_execution": True, "no_financial_account_action": True}
    return None
